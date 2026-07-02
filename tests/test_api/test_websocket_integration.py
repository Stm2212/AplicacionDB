from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import WebSocket, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.v1.dashboard import dashboard_websocket
from backend.core.security import create_access_token
from backend.domain.models import SensorModel, UserModel
from backend.infrastructure.database.sql import sql_db_manager


def _make_mock_ws(token: str | None = None) -> MagicMock:
    ws = MagicMock(spec=WebSocket)
    ws.cookies = {}
    if token:
        ws.cookies["access_token"] = token
    ws.accept = AsyncMock()
    ws.close = AsyncMock()
    ws.receive_text = AsyncMock(side_effect=Exception("Connection closed"))
    ws.send_json = AsyncMock()
    return ws


@pytest.fixture(autouse=True)
def _patch_ws_manager():
    with patch("backend.api.v1.dashboard.ws_manager") as mock_mgr:
        async def _connect(ws, **kw):
            await ws.accept()
        mock_mgr.connect = AsyncMock(side_effect=_connect)
        mock_mgr.disconnect = MagicMock()
        yield mock_mgr


@pytest.fixture(autouse=True)
def _patch_sql_session():
    async def _fake_session():
        yield AsyncMock(spec=AsyncSession)

    with patch.object(sql_db_manager, "get_session", return_value=_fake_session()):
        yield


class TestWebSocketAuth:
    async def test_accepts_valid_token(self, _patch_ws_manager):
        user = UserModel(
            id="ws-test-id", username="wsuser", email="ws@test.com",
            hashed_password="hash", role="admin", disabled=False,
        )
        token = create_access_token({"sub": user.id, "role": user.role})
        ws = _make_mock_ws(token)

        with patch("backend.api.v1.dashboard.UserRepository") as mock_repo_class:
            mock_repo = MagicMock()
            mock_repo.find_by_id = AsyncMock(return_value=user)
            mock_repo_class.return_value = mock_repo
            await dashboard_websocket(ws)

        _patch_ws_manager.connect.assert_called_once()

    async def test_rejects_missing_token(self, _patch_ws_manager):
        ws = _make_mock_ws(token=None)
        await dashboard_websocket(ws)

        ws.close.assert_called_once_with(code=status.WS_1008_POLICY_VIOLATION)
        _patch_ws_manager.connect.assert_not_called()

    async def test_rejects_refresh_token(self, _patch_ws_manager):
        token = create_access_token({"sub": "user-id", "role": "viewer", "type": "refresh"})
        ws = _make_mock_ws(token)
        await dashboard_websocket(ws)

        ws.close.assert_called_once_with(code=status.WS_1008_POLICY_VIOLATION)
        _patch_ws_manager.connect.assert_not_called()

    async def test_rejects_disabled_user(self, _patch_ws_manager):
        token = create_access_token({"sub": "disabled-id", "role": "viewer"})
        ws = _make_mock_ws(token)

        with patch("backend.api.v1.dashboard.UserRepository") as mock_repo_class:
            mock_repo = MagicMock()
            mock_repo.find_by_id = AsyncMock(return_value=UserModel(
                id="disabled-id", username="disabled", email="d@test.com",
                hashed_password="h", role="viewer", disabled=True,
            ))
            mock_repo_class.return_value = mock_repo
            await dashboard_websocket(ws)

        ws.close.assert_called_once_with(code=status.WS_1008_POLICY_VIOLATION)
        _patch_ws_manager.connect.assert_not_called()

    async def test_connects_viewer_with_own_sensors(self, _patch_ws_manager):
        token = create_access_token({"sub": "viewer-ws-id", "role": "viewer"})
        ws = _make_mock_ws(token)

        user = UserModel(
            id="viewer-ws-id", username="viewerws", email="v@test.com",
            hashed_password="h", role="viewer", disabled=False,
        )

        with (
            patch("backend.api.v1.dashboard.UserRepository") as mock_repo_class,
            patch("backend.api.v1.dashboard.SensorRepository") as mock_sensor_class,
        ):
            mock_repo = MagicMock()
            mock_repo.find_by_id = AsyncMock(return_value=user)
            mock_repo_class.return_value = mock_repo

            mock_sensor = MagicMock()
            mock_sensor.find_all = AsyncMock(return_value=[
                SensorModel(id="own-1", name="S1", mqtt_topic_prefix="s1", owner_id=user.id),
                SensorModel(id="own-2", name="S2", mqtt_topic_prefix="s2", owner_id=user.id),
            ])
            mock_sensor_class.return_value = mock_sensor
            await dashboard_websocket(ws)

        _patch_ws_manager.connect.assert_called_once()
        _call_kwargs = _patch_ws_manager.connect.call_args.kwargs
        assert _call_kwargs["allowed_sensor_ids"] == {"own-1", "own-2"}

    async def test_connects_admin_with_all_sensors(self, _patch_ws_manager):
        token = create_access_token({"sub": "admin-ws-id", "role": "admin"})
        ws = _make_mock_ws(token)

        user = UserModel(
            id="admin-ws-id", username="adminws", email="a@test.com",
            hashed_password="h", role="admin", disabled=False,
        )

        with patch("backend.api.v1.dashboard.UserRepository") as mock_repo_class:
            mock_repo = MagicMock()
            mock_repo.find_by_id = AsyncMock(return_value=user)
            mock_repo_class.return_value = mock_repo
            await dashboard_websocket(ws)

        _patch_ws_manager.connect.assert_called_once()
        _call_kwargs = _patch_ws_manager.connect.call_args.kwargs
        assert _call_kwargs["allowed_sensor_ids"] is None
