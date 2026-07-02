from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from backend.api.deps import get_current_user, get_data_service, require_can_manage_sensors
from backend.core.config import settings
from backend.core.exceptions import BadRequestException, NotFoundException
from backend.domain.models import UserModel
from backend.domain.schemas import (
    DataExportParams,
    MessageResponse,
    PaginatedResponse,
    SensorDataCreate,
    SensorDataResponse,
)
from backend.domain.services.data_service import DataService
from backend.infrastructure.mqtt.client import mqtt_client

router = APIRouter(tags=["data"])


@router.post("/data", response_model=SensorDataResponse)
async def record_data(
    request: SensorDataCreate,
    current_user: UserModel = Depends(get_current_user),
    data_service: DataService = Depends(get_data_service),
    _: UserModel = Depends(require_can_manage_sensors),
):
    return await data_service.record_data(request, current_user)


@router.get("/data", response_model=PaginatedResponse)
async def get_data(
    current_user: UserModel = Depends(get_current_user),
    sensor_id: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    data_service: DataService = Depends(get_data_service),
):
    try:
        start = datetime.fromisoformat(start_date) if start_date else None
        end = datetime.fromisoformat(end_date) if end_date else None
    except ValueError as e:
        raise BadRequestException(f"Invalid date format: {e}")
    return await data_service.get_data(sensor_id, page, page_size, start, end, current_user)


@router.get("/data/latest", response_model=SensorDataResponse | None)
async def get_latest(
    current_user: UserModel = Depends(get_current_user),
    sensor_id: str | None = Query(None),
    data_service: DataService = Depends(get_data_service),
):
    result = await data_service.get_latest(current_user, sensor_id)
    if result is None:
        raise NotFoundException("No data found")
    return result


@router.get("/data/export")
async def export_data(
    current_user: UserModel = Depends(get_current_user),
    sensor_id: str | None = Query(None),
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    output_format: str = Query("json"),
    format_: str | None = Query(None, alias="format"),
    data_service: DataService = Depends(get_data_service),
):
    try:
        start = datetime.fromisoformat(start_date) if start_date else None
        end = datetime.fromisoformat(end_date) if end_date else None
    except ValueError as e:
        raise BadRequestException(f"Invalid date format: {e}")
    selected_format = format_ or output_format
    params = DataExportParams(
        sensor_id=sensor_id,
        start_date=start,
        end_date=end,
        output_format=selected_format,
    )
    content = await data_service.export_data(params, current_user)
    if selected_format == "csv":
        return Response(
            content=content,
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=sensor_data.csv"},
        )
    return Response(content=content, media_type="application/json")


@router.post("/data/trigger", response_model=MessageResponse)
async def trigger_data_collection(
    current_user: UserModel = Depends(get_current_user),
):
    """Trigger MQTT force command (requires auth)."""
    if not settings.MQTT_TOPIC_SEND:
        raise BadRequestException("MQTT_TOPIC_SEND is not configured")
    await mqtt_client.publish(settings.MQTT_TOPIC_SEND, "force")
    return MessageResponse(message="Data collection triggered")
