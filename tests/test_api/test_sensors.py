import pytest
from httpx import AsyncClient

from backend.api.deps import get_current_user, get_sensor_service
from backend.core.security import create_access_token
from backend.domain.models import SensorModel, UserModel
from backend.domain.services.sensor_service import SensorService


class FakeSensorRepo:
    def __init__(self):
        self._sensors: dict[str, SensorModel] = {}
        self._next_id = 1

    async def create(self, sensor: SensorModel) -> SensorModel:
        sid = f"sensor-{self._next_id}"
        self._next_id += 1
        sensor.id = sid
        self._sensors[sid] = sensor
        return sensor

    async def find_by_id(self, sensor_id: str) -> SensorModel | None:
        sensor = self._sensors.get(sensor_id)
        if sensor and sensor.deleted_at is None:
            return sensor
        return None

    async def find_all(
        self,
        active_only: bool = False,
        owner_id: str | None = None,
    ) -> list[SensorModel]:
        sensors = [s for s in self._sensors.values() if s.deleted_at is None]
        if active_only:
            sensors = [s for s in sensors if s.active]
        if owner_id is not None:
            sensors = [s for s in sensors if s.owner_id == owner_id]
        return sensors

    async def find_active(self) -> list[SensorModel]:
        return [s for s in self._sensors.values() if s.active]

    async def update(self, sensor_id: str, data: dict) -> SensorModel | None:
        sensor = self._sensors.get(sensor_id)
        if sensor is None:
            return None
        for k, v in data.items():
            setattr(sensor, k, v)
        return sensor

    async def delete(self, sensor_id: str) -> bool:
        if sensor_id in self._sensors:
            del self._sensors[sensor_id]
            return True
        return False

    async def soft_delete(self, sensor_id: str, deleted_by: str, deleted_at) -> bool:
        sensor = self._sensors.get(sensor_id)
        if sensor is None or sensor.deleted_at is not None:
            return False
        sensor.active = False
        sensor.deleted_at = deleted_at
        sensor.deleted_by = deleted_by
        sensor.updated_at = deleted_at
        return True


class FakeDataRepo:
    def __init__(self):
        self._records = []
        self._next_id = 1

    async def create(self, data):
        did = f"data-{self._next_id}"
        self._next_id += 1
        data.id = did
        self._records.append(data)
        return data

    async def find_latest(self, sensor_id: str | None = None):
        matching = list(self._records)
        if sensor_id is not None:
            matching = [r for r in matching if r.sensor_id == sensor_id]
        if not matching:
            return None
        return max(matching, key=lambda r: r.timestamp)

    async def count_by_sensor(self, sensor_id: str) -> int:
        return sum(1 for r in self._records if r.sensor_id == sensor_id)

    async def delete_by_sensor(self, sensor_id: str) -> int:
        before = len(self._records)
        self._records = [r for r in self._records if r.sensor_id != sensor_id]
        return before - len(self._records)


@pytest.fixture
def sensor_repo():
    return FakeSensorRepo()


@pytest.fixture
def data_repo():
    return FakeDataRepo()


@pytest.fixture
def admin_user():
    return UserModel(
        id="admin-sensor-id",
        username="adminsensor",
        email="adminsensor@test.com",
        hashed_password="dummyhash",
        role="admin",
        disabled=False,
    )


@pytest.fixture
def viewer_user():
    return UserModel(
        id="viewer-sensor-id",
        username="viewersensor",
        email="viewersensor@test.com",
        hashed_password="dummyhash",
        role="viewer",
        disabled=False,
    )


@pytest.fixture
def other_user():
    return UserModel(
        id="other-sensor-id",
        username="othersensor",
        email="othersensor@test.com",
        hashed_password="dummyhash",
        role="viewer",
        disabled=False,
    )


@pytest.fixture(autouse=True)
def override_deps(sensor_repo, data_repo):
    from backend.main import app

    sensor_service = SensorService(sensor_repo, data_repo)

    overrides = {
        get_sensor_service: lambda: sensor_service,
    }
    app.dependency_overrides.update(overrides)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def admin_auth_override(admin_user):
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield


@pytest.fixture
def viewer_auth_override(viewer_user):
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: viewer_user
    yield


@pytest.fixture
def admin_headers(admin_user):
    token = create_access_token({"sub": admin_user.id, "role": admin_user.role})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def viewer_headers(viewer_user):
    token = create_access_token({"sub": viewer_user.id, "role": viewer_user.role})
    return {"Authorization": f"Bearer {token}"}


class TestCreateSensor:
    async def test_create_sensor_as_viewer(
        self, client: AsyncClient, viewer_headers, viewer_auth_override, viewer_user
    ):
        payload = {
            "name": "New Sensor",
            "location": "Garage",
            "sensor_type": "temperature_humidity",
            "mqtt_topic_prefix": "esp32-garage",
        }
        response = await client.post("/api/v1/sensors", json=payload, headers=viewer_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "New Sensor"
        assert data["location"] == "Garage"
        assert data["owner_id"] == viewer_user.id
        assert data["active"] is True

    async def test_create_sensor_unauthorized(self, client: AsyncClient):
        payload = {
            "name": "No Auth Sensor",
            "location": "Nowhere",
            "sensor_type": "temperature_humidity",
            "mqtt_topic_prefix": "esp32-noauth",
        }
        response = await client.post("/api/v1/sensors", json=payload)
        assert response.status_code == 401


class TestListSensors:
    async def test_list_sensors_filters_viewer(
        self, client: AsyncClient, sensor_repo, viewer_auth_override, viewer_user
    ):
        from backend.domain.models import SensorModel

        await sensor_repo.create(
            SensorModel(name="S1", mqtt_topic_prefix="sensor/s1", owner_id=viewer_user.id)
        )
        await sensor_repo.create(
            SensorModel(name="S2", mqtt_topic_prefix="sensor/s2", owner_id="other-sensor-id")
        )
        response = await client.get("/api/v1/sensors")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "S1"

    async def test_list_sensors_admin_sees_all(
        self, client: AsyncClient, sensor_repo, admin_auth_override
    ):
        from backend.domain.models import SensorModel

        await sensor_repo.create(
            SensorModel(name="S1", mqtt_topic_prefix="sensor/s1", owner_id="u1")
        )
        await sensor_repo.create(
            SensorModel(name="Legacy", mqtt_topic_prefix="sensor/legacy", owner_id="system")
        )
        response = await client.get("/api/v1/sensors")
        assert response.status_code == 200
        data = response.json()
        assert {s["name"] for s in data} == {"S1", "Legacy"}


class TestGetSensor:
    async def test_get_sensor_owner(
        self, client: AsyncClient, sensor_repo, viewer_auth_override, viewer_user
    ):
        from backend.domain.models import SensorModel

        s = await sensor_repo.create(
            SensorModel(name="GetMe", mqtt_topic_prefix="sensor/getme", owner_id=viewer_user.id)
        )
        response = await client.get(f"/api/v1/sensors/{s.id}")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "GetMe"

    async def test_get_sensor_rejects_non_owner(
        self, client: AsyncClient, sensor_repo, viewer_auth_override
    ):
        from backend.domain.models import SensorModel

        s = await sensor_repo.create(
            SensorModel(name="Other", mqtt_topic_prefix="sensor/other", owner_id="other-sensor-id")
        )
        response = await client.get(f"/api/v1/sensors/{s.id}")
        assert response.status_code == 404


class TestUpdateSensor:
    async def test_update_sensor(
        self, client: AsyncClient, sensor_repo, viewer_headers, viewer_auth_override, viewer_user
    ):
        from backend.domain.models import SensorModel

        s = await sensor_repo.create(
            SensorModel(name="OldName", mqtt_topic_prefix="sensor/old", owner_id=viewer_user.id)
        )
        payload = {"name": "NewName"}
        response = await client.patch(
            f"/api/v1/sensors/{s.id}", json=payload, headers=viewer_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "NewName"

    async def test_update_sensor_rejects_non_owner(
        self, client: AsyncClient, sensor_repo, viewer_headers, viewer_auth_override
    ):
        from backend.domain.models import SensorModel

        s = await sensor_repo.create(
            SensorModel(name="Other", mqtt_topic_prefix="sensor/other", owner_id="other-sensor-id")
        )
        response = await client.patch(
            f"/api/v1/sensors/{s.id}", json={"name": "Nope"}, headers=viewer_headers
        )
        assert response.status_code == 404


class TestDeleteSensor:
    async def test_delete_sensor(
        self, client: AsyncClient, sensor_repo, viewer_headers, viewer_auth_override, viewer_user
    ):
        from backend.domain.models import SensorModel

        s = await sensor_repo.create(
            SensorModel(name="DeleteMe", mqtt_topic_prefix="esp32-del", owner_id=viewer_user.id)
        )
        response = await client.delete(f"/api/v1/sensors/{s.id}", headers=viewer_headers)
        assert response.status_code == 200
        data = response.json()
        assert "deleted" in data["message"]

    async def test_delete_sensor_rejects_non_owner(
        self, client: AsyncClient, sensor_repo, viewer_headers, viewer_auth_override
    ):
        from backend.domain.models import SensorModel

        s = await sensor_repo.create(
            SensorModel(name="Other", mqtt_topic_prefix="sensor/other", owner_id="other-sensor-id")
        )
        response = await client.delete(f"/api/v1/sensors/{s.id}", headers=viewer_headers)
        assert response.status_code == 404


class TestGetSensorStats:
    async def test_get_sensor_stats(
        self, client: AsyncClient, sensor_repo, data_repo, viewer_auth_override, viewer_user
    ):
        from datetime import UTC, datetime

        from backend.domain.models import SensorDataModel, SensorModel

        s = await sensor_repo.create(
            SensorModel(
                name="StatsSensor", mqtt_topic_prefix="esp32-stats", owner_id=viewer_user.id
            )
        )
        await data_repo.create(
            SensorDataModel(
                sensor_id=s.id,
                temperature=21.0,
                humidity=55.0,
                timestamp=datetime.now(UTC),
            )
        )
        response = await client.get(f"/api/v1/sensors/{s.id}/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["sensor_id"] == s.id
        assert "total_readings" in data
