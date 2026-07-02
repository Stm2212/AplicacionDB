import asyncio

from fastapi import WebSocket

from backend.core.config import settings
from backend.core.logging import get_logger

logger = get_logger(__name__)


class WebSocketManager:
    def __init__(self):
        self._connections: dict[WebSocket, set[str] | None] = {}
        self._heartbeat_task: asyncio.Task | None = None

    async def connect(self, websocket: WebSocket, allowed_sensor_ids: set[str] | None = None):
        await websocket.accept()
        self._connections[websocket] = allowed_sensor_ids
        logger.info(f"WebSocket client connected. Total: {len(self._connections)}")

    def disconnect(self, websocket: WebSocket):
        self._connections.pop(websocket, None)
        logger.info(f"WebSocket client disconnected. Total: {len(self._connections)}")

    @staticmethod
    def _can_receive(data: dict, allowed_sensor_ids: set[str] | None) -> bool:
        if allowed_sensor_ids is None:
            return True
        if data.get("type") != "sensor_data":
            return True
        sensor_id = data.get("payload", {}).get("sensor_id")
        return sensor_id in allowed_sensor_ids

    async def broadcast(self, data: dict):
        dead = []
        for conn, allowed_sensor_ids in list(self._connections.items()):
            if not self._can_receive(data, allowed_sensor_ids):
                continue
            try:
                await conn.send_json(data)
            except Exception:
                dead.append(conn)
        for conn in dead:
            self._connections.pop(conn, None)

    async def _heartbeat(self):
        while True:
            await asyncio.sleep(settings.WS_HEARTBEAT_INTERVAL)
            dead = []
            for conn in list(self._connections):
                try:
                    await conn.send_json({"type": "ping"})
                except Exception as e:
                    logger.debug("Heartbeat send failed: %s", e)
                    dead.append(conn)
            for conn in dead:
                self._connections.pop(conn, None)

    async def start_heartbeat(self):
        self._heartbeat_task = asyncio.create_task(self._heartbeat())

    async def stop_heartbeat(self):
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass


ws_manager = WebSocketManager()
