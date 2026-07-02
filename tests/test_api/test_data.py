from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from backend.api.deps import get_current_user, get_data_service
from backend.core.security import create_access_token
from backend.domain.models import SensorDataModel, SensorModel, UserModel
from backend.domain.services.data_service import DataService

TEST_SENSOR_ID = "65374665e75f1271d62ffcc4"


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

    async def find(
        self,
        sensor_id: str | None = None,
        sensor_ids: list[str] | None = None,
        skip: int = 0,
        limit: int = 100,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        sort: list | None = None,
    ) -> list[SensorDataModel]:
        result = list(self._records)
        if sensor_id is not None:
            result = [r for r in result if r.sensor_id == sensor_id]
        elif sensor_ids is not None:
            result = [r for r in result if r.sensor_id in sensor_ids]
        if start_date is not None:
            result = [r for r in result if r.timestamp >= start_date]
        if end_date is not None:
            result = [r for r in result if r.timestamp <= end_date]
        result.sort(key=lambda r: r.timestamp, reverse=True)
        return result[skip : skip + limit]

    async def count(
        self,
        sensor_id: str | None = None,
        sensor_ids: list[str] | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> int:
        result = list(self._records)
        if sensor_id is not None:
            result = [r for r in result if r.sensor_id == sensor_id]
        elif sensor_ids is not None:
            result = [r for r in result if r.sensor_id in sensor_ids]
        if start_date is not None:
            result = [r for r in result if r.timestamp >= start_date]
        if end_date is not None:
            result = [r for r in result if r.timestamp <= end_date]
        return len(result)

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

    async def find_latest_by_sensor(self, sensor_id: str) -> SensorDataModel | None:
        return await self.find_latest(sensor_id)

    async def count_all(self) -> int:
        return len(self._records)

    async def count_sensors_with_data(self, sensor_ids: list[str] | None = None) -> int:
        records = self._records
        if sensor_ids is not None:
            records = [r for r in records if r.sensor_id in sensor_ids]
        return len({r.sensor_id for r in records})

    async def get_stats(self, sensor_id: str | None = None, sensor_ids: list[str] | None = None):
        result = list(self._records)
        if sensor_id is not None:
            result = [r for r in result if r.sensor_id == sensor_id]
        elif sensor_ids is not None:
            result = [r for r in result if r.sensor_id in sensor_ids]
        if not result:
            return {"avg_temperature": 0.0, "avg_humidity": 0.0, "count": 0}
        return {
            "avg_temperature": sum(r.temperature for r in result) / len(result),
            "avg_humidity": sum(r.humidity for r in result) / len(result),
            "count": len(result),
        }


class FakeSensorRepo:
    def __init__(self):
        self._sensors: dict[str, SensorModel] = {}
        sensor = SensorModel(
            id=TEST_SENSOR_ID,
            name="Test Sensor",
            mqtt_topic_prefix="esp32-test",
            location="Test",
            owner_id="viewer-data-id",
        )
        self._sensors[TEST_SENSOR_ID] = sensor

    async def find_by_id(self, sensor_id: str) -> SensorModel | None:
        return self._sensors.get(sensor_id)

    async def find_all(
        self,
        active_only: bool = False,
        owner_id: str | None = None,
    ) -> list[SensorModel]:
        sensors = list(self._sensors.values())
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
        id="viewer-data-id",
        username="viewerdata",
        email="viewerdata@test.com",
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


@pytest.fixture
def viewer_headers(viewer_user):
    token = create_access_token({"sub": viewer_user.id, "role": viewer_user.role})
    return {"Authorization": f"Bearer {token}"}


class TestRecordData:
    async def test_record_data_no_auth(self, client: AsyncClient):
        payload = {"sensor_id": TEST_SENSOR_ID, "temperature": 22.5, "humidity": 60.0}
        response = await client.post("/api/v1/data", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["sensor_id"] == TEST_SENSOR_ID
        assert data["temperature"] == 22.5
        assert data["humidity"] == 60.0


class TestGetData:
    async def test_get_data_with_auth(self, client: AsyncClient, data_repo, viewer_headers):
        for i in range(3):
            await data_repo.create(
                SensorDataModel(
                    sensor_id=TEST_SENSOR_ID,
                    temperature=float(20 + i),
                    humidity=float(50 + i),
                    timestamp=datetime.now(UTC),
                )
            )
        response = await client.get("/api/v1/data", headers=viewer_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 3
        assert len(data["items"]) >= 3

    async def test_get_data_unauthorized(self, client: AsyncClient):
        response = await client.get("/api/v1/data")
        assert response.status_code == 200


class TestGetLatest:
    async def test_get_latest(self, client: AsyncClient, data_repo):
        await data_repo.create(
            SensorDataModel(
                sensor_id=TEST_SENSOR_ID,
                temperature=15.0,
                humidity=45.0,
                timestamp=datetime(2025, 1, 1, 0, 0, 0),
            )
        )
        await data_repo.create(
            SensorDataModel(
                sensor_id=TEST_SENSOR_ID,
                temperature=25.0,
                humidity=55.0,
                timestamp=datetime(2025, 6, 1, 0, 0, 0),
            )
        )
        response = await client.get("/api/v1/data/latest")
        assert response.status_code == 200
        data = response.json()
        assert data["temperature"] == 25.0
        assert data["humidity"] == 55.0


class TestExport:
    async def test_export_csv(self, client: AsyncClient, data_repo):
        await data_repo.create(
            SensorDataModel(
                sensor_id="sensor-1",
                temperature=22.0,
                humidity=55.0,
                timestamp=datetime(2025, 6, 1, 12, 0, 0),
            )
        )
        response = await client.get("/api/v1/data/export?format=csv")
        assert response.status_code == 200
        assert "text/csv" in response.headers.get("content-type", "")

    async def test_export_json(self, client: AsyncClient, data_repo):
        await data_repo.create(
            SensorDataModel(
                sensor_id="sensor-1",
                temperature=22.0,
                humidity=55.0,
                timestamp=datetime(2025, 6, 1, 12, 0, 0),
            )
        )
        response = await client.get("/api/v1/data/export?format=json")
        assert response.status_code == 200
        assert "application/json" in response.headers.get("content-type", "")
