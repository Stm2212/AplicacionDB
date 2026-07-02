from fastapi import APIRouter, Depends, Query

from backend.api.deps import get_current_user, get_sensor_service, require_can_manage_sensors
from backend.domain.models import UserModel
from backend.domain.schemas import (
    MessageResponse,
    SensorCreate,
    SensorResponse,
    SensorStatsResponse,
    SensorUpdate,
)
from backend.domain.services.sensor_service import SensorService

router = APIRouter(tags=["sensors"])


@router.post("/sensors", response_model=SensorResponse)
async def create_sensor(
    request: SensorCreate,
    sensor_service: SensorService = Depends(get_sensor_service),
    current_user: UserModel = Depends(get_current_user),
    _: UserModel = Depends(require_can_manage_sensors),
):
    return await sensor_service.register_sensor(request, owner_id=current_user.id)


@router.get("/sensors", response_model=list[SensorResponse])
async def list_sensors(
    current_user: UserModel = Depends(get_current_user),
    active_only: bool = Query(False),
    sensor_service: SensorService = Depends(get_sensor_service),
):
    return await sensor_service.list_sensors(active_only, current_user)


@router.get("/sensors/{sensor_id}", response_model=SensorResponse)
async def get_sensor(
    sensor_id: str,
    current_user: UserModel = Depends(get_current_user),
    sensor_service: SensorService = Depends(get_sensor_service),
):
    return await sensor_service.get_sensor(sensor_id, current_user)


@router.patch("/sensors/{sensor_id}", response_model=SensorResponse)
async def update_sensor(
    sensor_id: str,
    request: SensorUpdate,
    sensor_service: SensorService = Depends(get_sensor_service),
    current_user: UserModel = Depends(get_current_user),
    _: UserModel = Depends(require_can_manage_sensors),
):
    return await sensor_service.update_sensor(sensor_id, request, current_user)


@router.delete("/sensors/{sensor_id}", response_model=MessageResponse)
async def delete_sensor(
    sensor_id: str,
    sensor_service: SensorService = Depends(get_sensor_service),
    current_user: UserModel = Depends(get_current_user),
    _: UserModel = Depends(require_can_manage_sensors),
):
    await sensor_service.delete_sensor(sensor_id, current_user)
    return MessageResponse(message=f"Sensor '{sensor_id}' deleted")


@router.get("/sensors/{sensor_id}/stats", response_model=SensorStatsResponse)
async def get_sensor_stats(
    sensor_id: str,
    current_user: UserModel = Depends(get_current_user),
    sensor_service: SensorService = Depends(get_sensor_service),
):
    return await sensor_service.get_sensor_stats(sensor_id, current_user)
