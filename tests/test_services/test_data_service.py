import json
from datetime import UTC, datetime

import pytest

from backend.core.exceptions import NotFoundException
from backend.domain.models import SensorDataModel, SensorModel, UserModel
from backend.domain.schemas import DashboardStats, DataExportParams, SensorDataCreate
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

    async def count_all(self) -> int:
        return len(self._records)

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

    async def purge(self, keep_last: int = 5) -> int:
        if len(self._records) <= keep_last:
            return 0
        self._records.sort(key=lambda r: r.timestamp, reverse=True)
        to_remove = self._records[keep_last:]
        self._records = self._records[:keep_last]
        return len(to_remove)

    async def purge_filtered(
        self,
        keep_last: int = 5,
        sensor_id: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> int:
        matching = list(self._records)
        if sensor_id is not None:
            matching = [r for r in matching if r.sensor_id == sensor_id]
        if start_date is not None:
            matching = [r for r in matching if r.timestamp >= start_date]
        if end_date is not None:
            matching = [r for r in matching if r.timestamp <= end_date]
        matching.sort(key=lambda r: r.timestamp, reverse=True)
        to_remove = set(id(r) for r in matching[keep_last:])
        before = len(self._records)
        self._records = [r for r in self._records if id(r) not in to_remove]
        return before - len(self._records)


class FakeSensorRepo:
    def __init__(self):
        self._sensors: dict[str, SensorModel] = {}
        sensor = SensorModel(
            id=TEST_SENSOR_ID,
            name="Test Sensor",
            mqtt_topic_prefix="esp32-test",
            location="Test",
            owner_id="viewer-test-id",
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
def service(data_repo, sensor_repo):
    return DataService(data_repo, sensor_repo, ws_manager=None)


@pytest.fixture
def admin_user():
    return UserModel(
        id="admin-test-id",
        username="admin",
        email="admin@test.com",
        hashed_password="dummyhash",
        role="admin",
    )


@pytest.fixture
def viewer_user():
    return UserModel(
        id="viewer-test-id",
        username="viewer",
        email="viewer@test.com",
        hashed_password="dummyhash",
        role="viewer",
    )


@pytest.fixture
def other_user():
    return UserModel(
        id="other-test-id",
        username="other",
        email="other@test.com",
        hashed_password="dummyhash",
        role="viewer",
    )


class TestRecordData:
    async def test_record_data(self, service: DataService, viewer_user):
        data = SensorDataCreate(sensor_id=TEST_SENSOR_ID, temperature=25.0, humidity=55.0)
        record = await service.record_data(data, viewer_user)
        assert record.id is not None
        assert record.sensor_id == TEST_SENSOR_ID
        assert record.temperature == 25.0
        assert record.humidity == 55.0
        assert record.timestamp is not None

    async def test_record_data_rejects_other_owner(self, service: DataService, other_user):
        data = SensorDataCreate(sensor_id=TEST_SENSOR_ID, temperature=25.0, humidity=55.0)
        with pytest.raises(NotFoundException):
            await service.record_data(data, other_user)


class TestGetData:
    async def test_get_data(self, service: DataService, data_repo, viewer_user):
        for i in range(5):
            await data_repo.create(
                SensorDataModel(
                    sensor_id=TEST_SENSOR_ID,
                    temperature=20.0 + i,
                    humidity=50.0 + i,
                    timestamp=datetime.now(UTC),
                )
            )
        result = await service.get_data(
            sensor_id=None, page=1, page_size=3, start_date=None, end_date=None, user=viewer_user
        )
        assert result.total == 5
        assert len(result.items) == 3
        assert result.page == 1
        assert result.page_size == 3
        assert result.total_pages == 2

    async def test_get_data_filters_viewer_sensors(
        self, service: DataService, data_repo, sensor_repo, viewer_user
    ):
        sensor_repo._sensors["other-sensor"] = SensorModel(
            id="other-sensor",
            name="Other Sensor",
            mqtt_topic_prefix="esp32-other",
            owner_id="other-test-id",
        )
        await data_repo.create(
            SensorDataModel(sensor_id=TEST_SENSOR_ID, temperature=20.0, humidity=50.0)
        )
        await data_repo.create(
            SensorDataModel(sensor_id="other-sensor", temperature=30.0, humidity=60.0)
        )
        result = await service.get_data(
            sensor_id=None, page=1, page_size=10, start_date=None, end_date=None, user=viewer_user
        )
        assert result.total == 1
        assert result.items[0].sensor_id == TEST_SENSOR_ID


class TestGetLatest:
    async def test_get_latest(self, service: DataService, data_repo, viewer_user):
        await data_repo.create(
            SensorDataModel(
                sensor_id=TEST_SENSOR_ID,
                temperature=10.0,
                humidity=30.0,
                timestamp=datetime(2025, 1, 1, 0, 0, 0),
            )
        )
        await data_repo.create(
            SensorDataModel(
                sensor_id=TEST_SENSOR_ID,
                temperature=20.0,
                humidity=40.0,
                timestamp=datetime(2025, 1, 2, 0, 0, 0),
            )
        )
        latest = await service.get_latest(viewer_user)
        assert latest is not None
        assert latest.temperature == 20.0
        assert latest.humidity == 40.0

    async def test_get_latest_no_data(self, service: DataService, viewer_user):
        latest = await service.get_latest(viewer_user)
        assert latest is None


class TestDashboardStats:
    async def test_get_dashboard_stats(self, service: DataService, data_repo, viewer_user):
        await data_repo.create(
            SensorDataModel(
                sensor_id=TEST_SENSOR_ID,
                temperature=22.0,
                humidity=45.0,
                timestamp=datetime.now(UTC),
            )
        )
        await data_repo.create(
            SensorDataModel(
                sensor_id=TEST_SENSOR_ID,
                temperature=30.0,
                humidity=50.0,
                timestamp=datetime.now(UTC),
            )
        )
        stats = await service.get_dashboard_stats(viewer_user)
        assert isinstance(stats, DashboardStats)
        assert stats.total_readings == 2
        assert stats.active_sensors == 1
        assert stats.latest_temperature == 30.0
        assert stats.latest_humidity == 50.0

    async def test_get_dashboard_stats_no_data(self, service: DataService, viewer_user):
        stats = await service.get_dashboard_stats(viewer_user)
        assert stats.latest_temperature == 0.0
        assert stats.latest_humidity == 0.0
        assert stats.total_readings == 0
        assert stats.last_update is None


class TestPurgeData:
    async def test_purge_data(self, service: DataService, data_repo):
        for i in range(10):
            await data_repo.create(
                SensorDataModel(
                    sensor_id=TEST_SENSOR_ID,
                    temperature=float(i),
                    humidity=float(i * 2),
                    timestamp=datetime.now(UTC),
                )
            )
        deleted = await service.purge_data(keep_last=3)
        assert deleted == 7
        remaining = await data_repo.count_all()
        assert remaining == 3


class TestExport:
    async def test_export_json(self, service: DataService, data_repo, viewer_user):
        await data_repo.create(
            SensorDataModel(
                id="exp-1",
                sensor_id=TEST_SENSOR_ID,
                temperature=25.0,
                humidity=60.0,
                timestamp=datetime(2025, 6, 1, 12, 0, 0),
            )
        )
        params = DataExportParams(format="json")
        output = await service.export_data(params, viewer_user)
        data = json.loads(output)
        assert len(data) == 1
        assert data[0]["temperature"] == 25.0
        assert data[0]["humidity"] == 60.0

    async def test_export_csv(self, service: DataService, data_repo, viewer_user):
        await data_repo.create(
            SensorDataModel(
                id="exp-2",
                sensor_id=TEST_SENSOR_ID,
                temperature=25.0,
                humidity=60.0,
                timestamp=datetime(2025, 6, 1, 12, 0, 0),
            )
        )
        params = DataExportParams(format="csv")
        output = await service.export_data(params, viewer_user)
        assert "id,sensor_id,temperature,humidity,timestamp" in output
        assert "25.0" in output
        assert "60.0" in output
