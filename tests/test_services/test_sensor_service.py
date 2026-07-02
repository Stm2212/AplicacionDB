from datetime import UTC, datetime

import pytest

from backend.core.exceptions import BadRequestException, NotFoundException
from backend.domain.models import SensorDataModel, SensorModel, UserModel
from backend.domain.schemas import SensorCreate, SensorUpdate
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


class FakeAuditRepo:
    def __init__(self):
        self.logs: list[dict] = []

    async def create(self, sensor_id: str, user_id: str, action: str, changes=None):
        self.logs.append(
            {
                "sensor_id": sensor_id,
                "user_id": user_id,
                "action": action,
                "changes": changes or {},
            }
        )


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

    async def find_latest(self, sensor_id: str | None = None) -> SensorDataModel | None:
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
def audit_repo():
    return FakeAuditRepo()


@pytest.fixture
def service(sensor_repo, data_repo, audit_repo):
    return SensorService(sensor_repo, data_repo, audit_repo)


@pytest.fixture
def viewer_user():
    return UserModel(
        id="viewer-1",
        username="viewer",
        email="viewer@test.com",
        hashed_password="dummyhash",
        role="viewer",
    )


@pytest.fixture
def other_user():
    return UserModel(
        id="viewer-2",
        username="other",
        email="other@test.com",
        hashed_password="dummyhash",
        role="viewer",
    )


@pytest.fixture
def admin_user():
    return UserModel(
        id="admin-1",
        username="admin",
        email="admin@test.com",
        hashed_password="dummyhash",
        role="admin",
    )


class TestRegisterSensor:
    async def test_register_sensor(self, service: SensorService, viewer_user, audit_repo):
        data = SensorCreate(
            name="Test Sensor",
            location="Living Room",
            sensor_type="temperature_humidity",
            mqtt_topic_prefix="esp32-test",
        )
        sensor = await service.register_sensor(data, owner_id=viewer_user.id)
        assert sensor.id is not None
        assert sensor.name == "Test Sensor"
        assert sensor.location == "Living Room"
        assert sensor.owner_id == viewer_user.id
        assert sensor.active is True
        assert audit_repo.logs[-1]["action"] == "created"
        assert audit_repo.logs[-1]["user_id"] == viewer_user.id


class TestGetSensor:
    async def test_get_sensor(self, service: SensorService, sensor_repo):
        s = SensorModel(name="GetTest", mqtt_topic_prefix="sensor/get", location="Kitchen")
        created = await sensor_repo.create(s)
        result = await service.get_sensor(created.id)
        assert result.id == created.id
        assert result.name == "GetTest"

    async def test_get_sensor_not_found(self, service: SensorService):
        with pytest.raises(NotFoundException, match="not found"):
            await service.get_sensor("nonexistent-id")

    async def test_get_sensor_rejects_non_owner(
        self, service: SensorService, sensor_repo, other_user
    ):
        created = await sensor_repo.create(
            SensorModel(name="Private", mqtt_topic_prefix="sensor/private", owner_id="viewer-1")
        )
        with pytest.raises(NotFoundException, match="not found"):
            await service.get_sensor(created.id, other_user)


class TestListSensors:
    async def test_list_sensors(self, service: SensorService, sensor_repo):
        await sensor_repo.create(SensorModel(name="A", mqtt_topic_prefix="sensor/a"))
        await sensor_repo.create(SensorModel(name="B", mqtt_topic_prefix="sensor/b"))
        sensors = await service.list_sensors()
        assert len(sensors) == 2

    async def test_list_sensors_active_only(self, service: SensorService, sensor_repo):
        s1 = SensorModel(name="Active1", mqtt_topic_prefix="sensor/active1", active=True)
        s2 = SensorModel(name="Inactive", mqtt_topic_prefix="sensor/inactive", active=False)
        s3 = SensorModel(name="Active2", mqtt_topic_prefix="sensor/active2", active=True)
        await sensor_repo.create(s1)
        await sensor_repo.create(s2)
        await sensor_repo.create(s3)
        active = await service.list_sensors(active_only=True)
        assert len(active) == 2
        assert all(s.active for s in active)

    async def test_list_sensors_filters_by_owner(
        self, service: SensorService, sensor_repo, viewer_user
    ):
        await sensor_repo.create(
            SensorModel(name="Mine", mqtt_topic_prefix="sensor/mine", owner_id="viewer-1")
        )
        await sensor_repo.create(
            SensorModel(name="Other", mqtt_topic_prefix="sensor/other", owner_id="viewer-2")
        )
        sensors = await service.list_sensors(user=viewer_user)
        assert [s.name for s in sensors] == ["Mine"]

    async def test_admin_lists_all(self, service: SensorService, sensor_repo, admin_user):
        await sensor_repo.create(
            SensorModel(name="Mine", mqtt_topic_prefix="sensor/mine", owner_id="viewer-1")
        )
        await sensor_repo.create(
            SensorModel(name="Legacy", mqtt_topic_prefix="sensor/legacy", owner_id="system")
        )
        sensors = await service.list_sensors(user=admin_user)
        assert {s.name for s in sensors} == {"Mine", "Legacy"}


class TestUpdateSensor:
    async def test_update_sensor(
        self, service: SensorService, sensor_repo, viewer_user, audit_repo
    ):
        s = SensorModel(
            name="Original",
            mqtt_topic_prefix="sensor/orig",
            location="Room",
            owner_id=viewer_user.id,
        )
        created = await sensor_repo.create(s)
        update = SensorUpdate(name="Updated", location="New Room")
        result = await service.update_sensor(created.id, update, viewer_user)
        assert result.name == "Updated"
        assert result.location == "New Room"
        assert audit_repo.logs[-1]["action"] == "updated"
        assert audit_repo.logs[-1]["changes"]["before"]["name"] == "Original"
        assert audit_repo.logs[-1]["changes"]["after"]["name"] == "Updated"

    async def test_update_rejects_non_owner(self, service: SensorService, sensor_repo, other_user):
        created = await sensor_repo.create(
            SensorModel(name="Private", mqtt_topic_prefix="sensor/private", owner_id="viewer-1")
        )
        with pytest.raises(NotFoundException, match="not found"):
            await service.update_sensor(created.id, SensorUpdate(name="Nope"), other_user)

    async def test_update_no_fields(self, service: SensorService, sensor_repo):
        s = SensorModel(name="NoUpdate", mqtt_topic_prefix="sensor/noupdate")
        created = await sensor_repo.create(s)
        with pytest.raises(BadRequestException, match="No fields to update"):
            await service.update_sensor(created.id, SensorUpdate())


class TestDeleteSensor:
    async def test_delete_sensor(
        self, service: SensorService, sensor_repo, viewer_user, audit_repo
    ):
        s = SensorModel(name="DeleteMe", mqtt_topic_prefix="esp32-del", owner_id=viewer_user.id)
        created = await sensor_repo.create(s)
        await service.delete_sensor(created.id, viewer_user)
        assert await sensor_repo.find_by_id(created.id) is None
        assert sensor_repo._sensors[created.id].deleted_by == viewer_user.id
        assert sensor_repo._sensors[created.id].deleted_at is not None
        assert audit_repo.logs[-1]["action"] == "deleted"

    async def test_delete_rejects_non_owner(self, service: SensorService, sensor_repo, other_user):
        created = await sensor_repo.create(
            SensorModel(name="Private", mqtt_topic_prefix="sensor/private", owner_id="viewer-1")
        )
        with pytest.raises(NotFoundException, match="not found"):
            await service.delete_sensor(created.id, other_user)


class TestGetSensorStats:
    async def test_get_sensor_stats(self, service: SensorService, sensor_repo, data_repo):
        s = SensorModel(name="StatsSensor", mqtt_topic_prefix="esp32-stats")
        created = await sensor_repo.create(s)
        await data_repo.create(
            SensorDataModel(
                sensor_id=created.id,
                temperature=23.5,
                humidity=60.0,
                timestamp=datetime.now(UTC),
            )
        )
        stats = await service.get_sensor_stats(created.id)
        assert stats.sensor_id == created.id
        assert stats.sensor_name == "StatsSensor"
        assert stats.total_readings >= 1
        assert stats.latest_temperature == 23.5
        assert stats.latest_humidity == 60.0
