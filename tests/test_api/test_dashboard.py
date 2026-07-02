from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from backend.api.deps import get_current_user, get_data_service
from backend.domain.models import SensorDataModel, SensorModel, UserModel
from backend.domain.services.data_service import DataService


class FakeDataRepo:
    def __init__(self):
        self._records: list[SensorDataModel] = []
        self._next_id = 1

    async def create(self, data: SensorDataModel) -> SensorDataModel:
        did = f"data-{self._next_id}"
        self._next_id += 1
        data.id = did
        self._records.append(data)
        return data

    async def find_latest(
        self,
        sensor_id: str | None = None,
        sensor_ids: list[str] | None = None,
    ) -> SensorDataModel | None:
        result = list(self._records)
        if sensor_id is not None:
            result = [r for r in result if r.sensor_id == sensor_id]
        elif sensor_ids is not None:
            result = [r for r in result if r.sensor_id in sensor_ids]
        if not result:
            return None
        return max(result, key=lambda r: r.timestamp)

    async def count_all(self) -> int:
        return len(self._records)

    async def count(self, sensor_id: str | None = None, sensor_ids: list[str] | None = None) -> int:
        result = list(self._records)
        if sensor_id is not None:
            result = [r for r in result if r.sensor_id == sensor_id]
        elif sensor_ids is not None:
            result = [r for r in result if r.sensor_id in sensor_ids]
        return len(result)

    async def count_sensors_with_data(self, sensor_ids: list[str] | None = None) -> int:
        records = self._records
        if sensor_ids is not None:
            records = [r for r in records if r.sensor_id in sensor_ids]
        return len({r.sensor_id for r in records})

    async def get_stats(
        self,
        sensor_id: str | None = None,
        sensor_ids: list[str] | None = None,
    ) -> dict:
        matching = list(self._records)
        if sensor_id is not None:
            matching = [r for r in matching if r.sensor_id == sensor_id]
        elif sensor_ids is not None:
            matching = [r for r in matching if r.sensor_id in sensor_ids]
        if not matching:
            return {"avg_temperature": 0.0, "avg_humidity": 0.0, "count": 0}
        temps = [r.temperature for r in matching]
        hums = [r.humidity for r in matching]
        return {
            "avg_temperature": sum(temps) / len(temps),
            "avg_humidity": sum(hums) / len(hums),
            "count": len(matching),
        }


class FakeSensorRepo:
    def __init__(self):
        self._sensors = [
            SensorModel(
                id="sensor-1",
                name="Sensor 1",
                mqtt_topic_prefix="sensor-1",
                owner_id="viewer-dashboard-id",
            ),
            SensorModel(
                id="sensor-2",
                name="Sensor 2",
                mqtt_topic_prefix="sensor-2",
                owner_id="viewer-dashboard-id",
            ),
        ]

    async def find_by_id(self, sensor_id: str) -> SensorModel | None:
        return next((sensor for sensor in self._sensors if sensor.id == sensor_id), None)

    async def find_all(
        self,
        active_only: bool = False,
        owner_id: str | None = None,
    ) -> list[SensorModel]:
        sensors = list(self._sensors)
        if active_only:
            sensors = [s for s in sensors if s.active]
        if owner_id is not None:
            sensors = [s for s in sensors if s.owner_id == owner_id]
        return sensors


@pytest.fixture
def data_repo():
    return FakeDataRepo()


@pytest.fixture
def sensor_repo():
    return FakeSensorRepo()


@pytest.fixture
def viewer_user():
    return UserModel(
        id="viewer-dashboard-id",
        username="viewerdashboard",
        email="viewerdashboard@test.com",
        hashed_password="dummyhash",
        role="viewer",
        disabled=False,
    )


@pytest.fixture(autouse=True)
def override_deps(data_repo, sensor_repo, viewer_user):
    from backend.main import app

    data_service = DataService(data_repo, sensor_repo, ws_manager=None)

    overrides = {
        get_data_service: lambda: data_service,
        get_current_user: lambda: viewer_user,
    }
    app.dependency_overrides.update(overrides)
    yield
    app.dependency_overrides.clear()


class TestDashboard:
    async def test_dashboard_stats(self, client: AsyncClient, data_repo):
        await data_repo.create(
            SensorDataModel(
                sensor_id="sensor-1",
                temperature=24.5,
                humidity=65.0,
                timestamp=datetime.now(UTC),
            )
        )
        await data_repo.create(
            SensorDataModel(
                sensor_id="sensor-2",
                temperature=30.0,
                humidity=50.0,
                timestamp=datetime.now(UTC),
            )
        )
        response = await client.get("/api/v1/dashboard/stats")
        assert response.status_code == 200
        data = response.json()
        assert "latest_temperature" in data
        assert "latest_humidity" in data
        assert "total_readings" in data
        assert "active_sensors" in data
        assert "last_update" in data
        assert data["total_readings"] == 2
        assert data["active_sensors"] == 2

    async def test_dashboard_stats_no_data(self, client: AsyncClient):
        response = await client.get("/api/v1/dashboard/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["latest_temperature"] == 0.0
        assert data["latest_humidity"] == 0.0
        assert data["total_readings"] == 0
        assert data["active_sensors"] == 0
