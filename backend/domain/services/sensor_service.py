from datetime import UTC, datetime

from pymongo.errors import DuplicateKeyError

from backend.core.exceptions import BadRequestException, ConflictException, NotFoundException
from backend.core.roles import can_edit_any_sensor, can_view_all_data
from backend.core.security import generate_uuid
from backend.domain.models import SensorModel, UserModel
from backend.domain.schemas import SensorCreate, SensorStatsResponse, SensorUpdate
from backend.infrastructure.repositories.data_repository import DataRepository
from backend.infrastructure.repositories.sensor_audit_repository import SensorAuditRepository
from backend.infrastructure.repositories.sensor_repository import SensorRepository


class SensorService:
    def __init__(
        self,
        sensor_repo: SensorRepository,
        data_repo: DataRepository,
        audit_repo: SensorAuditRepository | None = None,
    ):
        self._sensor_repo = sensor_repo
        self._data_repo = data_repo
        self._audit_repo = audit_repo

    def _can_view_all(self, user: UserModel) -> bool:
        return can_view_all_data(user.role)

    def _can_edit_any(self, user: UserModel) -> bool:
        return can_edit_any_sensor(user.role)

    def _ensure_can_access(self, sensor: SensorModel, user: UserModel) -> None:
        if self._can_edit_any(user):
            return
        if sensor.owner_id == user.id:
            return
        raise NotFoundException(f"Sensor '{sensor.id}' not found")

    async def _record_audit(
        self,
        sensor_id: str,
        user_id: str | None,
        action: str,
        changes: dict | None = None,
    ) -> None:
        if self._audit_repo is None:
            return
        await self._audit_repo.create(
            sensor_id=sensor_id,
            user_id=user_id or "system",
            action=action,
            changes=changes or {},
        )

    async def register_sensor(self, data: SensorCreate, owner_id: str) -> SensorModel:
        sensor = SensorModel(
            id=generate_uuid(),
            name=data.name,
            location=data.location,
            sensor_type=data.sensor_type,
            mqtt_topic_prefix=data.mqtt_topic_prefix,
            owner_id=owner_id,
            active=True,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        try:
            created = await self._sensor_repo.create(sensor)
        except DuplicateKeyError:
            raise ConflictException("Sensor name or MQTT topic already exists")
        await self._record_audit(
            sensor_id=created.id,
            user_id=owner_id,
            action="created",
            changes={"after": created.model_dump(mode="json")},
        )
        return created

    async def get_sensor(self, sensor_id: str, user: UserModel | None = None) -> SensorModel:
        sensor = await self._sensor_repo.find_by_id(sensor_id)
        if not sensor:
            raise NotFoundException(f"Sensor '{sensor_id}' not found")
        if user is not None:
            self._ensure_can_access(sensor, user)
        return sensor

    async def list_sensors(
        self,
        active_only: bool = False,
        user: UserModel | None = None,
    ) -> list[SensorModel]:
        if user is None or self._can_view_all(user):
            owner_id = None
        else:
            owner_id = user.id
        return await self._sensor_repo.find_all(active_only=active_only, owner_id=owner_id)

    async def update_sensor(
        self,
        sensor_id: str,
        data: SensorUpdate,
        user: UserModel | None = None,
    ) -> SensorModel:
        existing = await self.get_sensor(sensor_id, user)
        update_dict = data.model_dump(exclude_unset=True)
        if not update_dict:
            raise BadRequestException("No fields to update")
        before = {key: getattr(existing, key) for key in update_dict}
        update_dict["updated_at"] = datetime.now(UTC)
        try:
            updated = await self._sensor_repo.update(sensor_id, update_dict)
        except DuplicateKeyError:
            raise ConflictException("Sensor name or MQTT topic already exists")
        if updated is None:
            raise NotFoundException(f"Sensor '{sensor_id}' not found")
        await self._record_audit(
            sensor_id=sensor_id,
            user_id=user.id if user else None,
            action="updated",
            changes={
                "before": before,
                "after": {key: getattr(updated, key) for key in before},
            },
        )
        return updated

    async def delete_sensor(self, sensor_id: str, user: UserModel | None = None) -> None:
        sensor = await self.get_sensor(sensor_id, user)
        deleted_at = datetime.now(UTC)
        deleted = await self._sensor_repo.soft_delete(
            sensor.id,
            deleted_by=user.id if user else "system",
            deleted_at=deleted_at,
        )
        if not deleted:
            raise NotFoundException(f"Sensor '{sensor_id}' not found")
        await self._record_audit(
            sensor_id=sensor_id,
            user_id=user.id if user else None,
            action="deleted",
            changes={
                "before": sensor.model_dump(mode="json"),
                "after": {
                    "active": False,
                    "deleted_at": deleted_at.isoformat(),
                    "deleted_by": user.id if user else "system",
                },
            },
        )

    async def get_sensor_stats(
        self,
        sensor_id: str,
        user: UserModel | None = None,
    ) -> SensorStatsResponse:
        sensor = await self.get_sensor(sensor_id, user)
        latest = await self._data_repo.find_latest(sensor_id=sensor_id)
        count = await self._data_repo.count_by_sensor(sensor_id)

        if latest:
            return SensorStatsResponse(
                sensor_id=sensor_id,
                sensor_name=sensor.name,
                total_readings=count,
                latest_temperature=latest.temperature,
                latest_humidity=latest.humidity,
                last_update=latest.timestamp.isoformat(),
            )
        return SensorStatsResponse(
            sensor_id=sensor_id,
            sensor_name=sensor.name,
            total_readings=count,
        )
