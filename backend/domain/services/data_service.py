import csv
import io
import json
from datetime import UTC, datetime
from math import ceil

from backend.api.websocket.manager import WebSocketManager
from backend.core.config import settings
from backend.core.exceptions import BadRequestException, NotFoundException
from backend.core.roles import can_edit_any_sensor, can_view_all_data
from backend.core.security import generate_uuid
from backend.domain.models import SensorDataModel, UserModel
from backend.domain.schemas import (
    DashboardStats,
    DataExportParams,
    PaginatedResponse,
    SensorDataCreate,
)
from backend.infrastructure.repositories.data_repository import DataRepository
from backend.infrastructure.repositories.sensor_repository import SensorRepository


class DataService:
    def __init__(
        self,
        data_repo: DataRepository,
        sensor_repo: SensorRepository,
        ws_manager: WebSocketManager | None = None,
    ):
        self._data_repo = data_repo
        self._sensor_repo = sensor_repo
        self._ws_manager = ws_manager

    def _can_view_all(self, user: UserModel) -> bool:
        return can_view_all_data(user.role)

    def _can_edit_any(self, user: UserModel) -> bool:
        return can_edit_any_sensor(user.role)

    async def _get_allowed_sensor_ids(self, user: UserModel) -> list[str] | None:
        if self._can_view_all(user):
            return None
        sensors = await self._sensor_repo.find_all(owner_id=user.id)
        return [sensor.id for sensor in sensors if sensor.id]

    async def _ensure_can_access_sensor(self, sensor_id: str, user: UserModel) -> None:
        sensor = await self._sensor_repo.find_by_id(sensor_id)
        if not sensor:
            raise NotFoundException(f"Sensor '{sensor_id}' not found")
        if self._can_edit_any(user):
            return
        if sensor.owner_id != user.id:
            raise NotFoundException(f"Sensor '{sensor_id}' not found")

    async def record_data(self, data: SensorDataCreate, user: UserModel) -> SensorDataModel:
        await self._ensure_can_access_sensor(data.sensor_id, user)

        record = SensorDataModel(
            id=generate_uuid(),
            sensor_id=data.sensor_id,
            temperature=data.temperature,
            humidity=data.humidity,
            timestamp=datetime.now(UTC),
        )
        created = await self._data_repo.create(record)

        if self._ws_manager:
            await self._ws_manager.broadcast(
                {
                    "type": "sensor_data",
                    "payload": {
                        "id": created.id,
                        "sensor_id": created.sensor_id,
                        "temperature": created.temperature,
                        "humidity": created.humidity,
                        "timestamp": created.timestamp.isoformat(),
                    },
                }
            )

        return created

    async def get_data(
        self,
        sensor_id: str | None,
        page: int,
        page_size: int,
        start_date: datetime | None,
        end_date: datetime | None,
        user: UserModel,
    ) -> PaginatedResponse:
        allowed_sensor_ids = await self._get_allowed_sensor_ids(user)
        if sensor_id is not None:
            await self._ensure_can_access_sensor(sensor_id, user)
            allowed_sensor_ids = None
        items = await self._data_repo.find(
            sensor_id=sensor_id,
            sensor_ids=allowed_sensor_ids,
            skip=(page - 1) * page_size,
            limit=page_size,
            start_date=start_date,
            end_date=end_date,
        )
        total = await self._data_repo.count(
            sensor_id=sensor_id,
            sensor_ids=allowed_sensor_ids,
            start_date=start_date,
            end_date=end_date,
        )
        total_pages = max(1, ceil(total / page_size))

        return PaginatedResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def get_latest(
        self,
        user: UserModel,
        sensor_id: str | None = None,
    ) -> SensorDataModel | None:
        if sensor_id:
            await self._ensure_can_access_sensor(sensor_id, user)
            return await self._data_repo.find_latest(sensor_id=sensor_id)
        allowed_sensor_ids = await self._get_allowed_sensor_ids(user)
        return await self._data_repo.find_latest(sensor_ids=allowed_sensor_ids)

    async def get_dashboard_stats(self, user: UserModel) -> DashboardStats:
        allowed_sensor_ids = await self._get_allowed_sensor_ids(user)
        latest = await self._data_repo.find_latest(sensor_ids=allowed_sensor_ids)
        if allowed_sensor_ids is None:
            total_readings = await self._data_repo.count_all()
        else:
            total_readings = await self._data_repo.count(sensor_ids=allowed_sensor_ids)
        active_sensors = await self._data_repo.count_sensors_with_data(
            sensor_ids=allowed_sensor_ids
        )
        stats = await self._data_repo.get_stats(sensor_ids=allowed_sensor_ids)

        if latest:
            return DashboardStats(
                latest_temperature=latest.temperature,
                latest_humidity=latest.humidity,
                avg_temperature=stats.get("avg_temperature", 0.0),
                avg_humidity=stats.get("avg_humidity", 0.0),
                total_readings=total_readings,
                active_sensors=active_sensors,
                last_update=latest.timestamp,
            )

        return DashboardStats(
            latest_temperature=0.0,
            latest_humidity=0.0,
            total_readings=0,
            active_sensors=active_sensors,
            last_update=None,
        )

    async def export_data(self, params: DataExportParams, user: UserModel) -> str:
        if params.output_format not in {"json", "csv"}:
            raise BadRequestException("Unsupported export format")
        allowed_sensor_ids = await self._get_allowed_sensor_ids(user)
        if params.sensor_id is not None:
            await self._ensure_can_access_sensor(params.sensor_id, user)
            allowed_sensor_ids = None

        items: list[SensorDataModel] = []
        batch_size = 10000
        skip = 0
        while True:
            batch = await self._data_repo.find(
                sensor_id=params.sensor_id,
                sensor_ids=allowed_sensor_ids,
                start_date=params.start_date,
                end_date=params.end_date,
                skip=skip,
                limit=batch_size,
            )
            if not batch:
                break
            items.extend(batch)
            if len(items) > settings.EXPORT_MAX_ROWS:
                raise BadRequestException(
                    f"Export exceeds maximum row limit ({settings.EXPORT_MAX_ROWS})"
                )
            if len(batch) < batch_size:
                break
            skip += batch_size

        if params.output_format == "csv":
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["id", "sensor_id", "temperature", "humidity", "timestamp"])
            for item in items:
                writer.writerow(
                    [
                        item.id,
                        item.sensor_id,
                        item.temperature,
                        item.humidity,
                        item.timestamp.isoformat(),
                    ]
                )
            return output.getvalue()

        return json.dumps(
            [
                {
                    "id": item.id,
                    "sensor_id": item.sensor_id,
                    "temperature": item.temperature,
                    "humidity": item.humidity,
                    "timestamp": item.timestamp.isoformat(),
                }
                for item in items
            ],
            default=str,
        )

    async def purge_data(
        self,
        keep_last: int = 5,
        sensor_id: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> int:
        return await self._data_repo.purge_filtered(
            keep_last=keep_last,
            sensor_id=sensor_id,
            start_date=start_date,
            end_date=end_date,
        )
