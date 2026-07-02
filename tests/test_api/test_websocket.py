import asyncio
from unittest.mock import AsyncMock

import pytest

from backend.api.websocket.manager import WebSocketManager
from backend.core.config import settings


@pytest.fixture
def ws_manager():
    return WebSocketManager()


class TestConnectDisconnect:
    async def test_connect(self, ws_manager: WebSocketManager):
        mock_ws = AsyncMock()
        await ws_manager.connect(mock_ws)
        assert len(ws_manager._connections) == 1
        mock_ws.accept.assert_called_once()

    async def test_disconnect(self, ws_manager: WebSocketManager):
        mock_ws = AsyncMock()
        await ws_manager.connect(mock_ws)
        ws_manager.disconnect(mock_ws)
        assert len(ws_manager._connections) == 0

    async def test_disconnect_not_connected(self, ws_manager: WebSocketManager):
        mock_ws = AsyncMock()
        ws_manager.disconnect(mock_ws)
        assert len(ws_manager._connections) == 0


class TestBroadcast:
    async def test_broadcast_sends_to_all(self, ws_manager: WebSocketManager):
        mock_ws1 = AsyncMock()
        mock_ws2 = AsyncMock()
        await ws_manager.connect(mock_ws1)
        await ws_manager.connect(mock_ws2)

        data = {"type": "sensor_data", "payload": {"temperature": 25.0}}
        await ws_manager.broadcast(data)

        mock_ws1.send_json.assert_called_once_with(data)
        mock_ws2.send_json.assert_called_once_with(data)

    async def test_broadcast_removes_dead_connections(self, ws_manager: WebSocketManager):
        mock_live = AsyncMock()
        mock_dead = AsyncMock()
        mock_dead.send_json = AsyncMock(side_effect=Exception("Connection lost"))

        await ws_manager.connect(mock_live)
        await ws_manager.connect(mock_dead)

        await ws_manager.broadcast({"type": "ping"})

        assert len(ws_manager._connections) == 1
        assert mock_live in ws_manager._connections

    async def test_broadcast_filters_sensor_data(self, ws_manager: WebSocketManager):
        mock_allowed = AsyncMock()
        mock_blocked = AsyncMock()
        await ws_manager.connect(mock_allowed, allowed_sensor_ids={"sensor-1"})
        await ws_manager.connect(mock_blocked, allowed_sensor_ids={"sensor-2"})

        data = {"type": "sensor_data", "payload": {"sensor_id": "sensor-1"}}
        await ws_manager.broadcast(data)

        mock_allowed.send_json.assert_called_once_with(data)
        mock_blocked.send_json.assert_not_called()

    async def test_broadcast_empty(self, ws_manager: WebSocketManager):
        await ws_manager.broadcast({"type": "ping"})
        assert len(ws_manager._connections) == 0


class TestHeartbeat:
    async def test_start_stop_heartbeat(self, ws_manager: WebSocketManager):
        await ws_manager.start_heartbeat()
        assert ws_manager._heartbeat_task is not None
        assert not ws_manager._heartbeat_task.done()

        await ws_manager.stop_heartbeat()
        assert ws_manager._heartbeat_task is None or ws_manager._heartbeat_task.done()

    async def test_heartbeat_sends_ping(self, ws_manager: WebSocketManager):
        mock_ws = AsyncMock()
        await ws_manager.connect(mock_ws)

        original_interval = settings.WS_HEARTBEAT_INTERVAL
        settings.WS_HEARTBEAT_INTERVAL = 0.1

        try:
            await ws_manager.start_heartbeat()
            await asyncio.sleep(0.2)
            mock_ws.send_json.assert_called_with({"type": "ping"})
        finally:
            await ws_manager.stop_heartbeat()
            settings.WS_HEARTBEAT_INTERVAL = original_interval

    async def test_heartbeat_removes_dead(self, ws_manager: WebSocketManager):
        mock_dead = AsyncMock()
        mock_dead.send_json = AsyncMock(side_effect=Exception("Gone"))
        await ws_manager.connect(mock_dead)

        original_interval = settings.WS_HEARTBEAT_INTERVAL
        settings.WS_HEARTBEAT_INTERVAL = 0.1

        try:
            await ws_manager.start_heartbeat()
            await asyncio.sleep(0.2)
            assert len(ws_manager._connections) == 0
        finally:
            await ws_manager.stop_heartbeat()
            settings.WS_HEARTBEAT_INTERVAL = original_interval
