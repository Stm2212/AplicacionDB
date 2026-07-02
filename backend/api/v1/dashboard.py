from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status

from backend.api.deps import get_current_user, get_data_service
from backend.api.websocket.manager import ws_manager
from backend.core.roles import can_view_all_data
from backend.core.security import decode_token
from backend.domain.models import UserModel
from backend.domain.schemas import DashboardStats
from backend.domain.services.data_service import DataService
from backend.infrastructure.database.sql import sql_db_manager
from backend.infrastructure.repositories.sensor_repository import SensorRepository
from backend.infrastructure.repositories.user_repository import UserRepository

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/stats", response_model=DashboardStats)
async def get_dashboard_stats(
    current_user: UserModel = Depends(get_current_user),
    data_service: DataService = Depends(get_data_service),
):
    return await data_service.get_dashboard_stats(current_user)


@router.websocket("/dashboard/ws")
async def dashboard_websocket(websocket: WebSocket):
    token = websocket.cookies.get("access_token")
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    try:
        allowed_sensor_ids: set[str] | None = None
        payload = decode_token(token)
        if payload.get("type") != "access":
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        user_id = payload.get("sub")
        if not user_id:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        async for session in sql_db_manager.get_session():
            user = await UserRepository(session).find_by_id(user_id)
            if not user or user.disabled:
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return
            if not can_view_all_data(user.role):
                sensors = await SensorRepository().find_all(owner_id=user.id)
                allowed_sensor_ids = {sensor.id for sensor in sensors if sensor.id}
            break
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws_manager.connect(websocket, allowed_sensor_ids=allowed_sensor_ids)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
