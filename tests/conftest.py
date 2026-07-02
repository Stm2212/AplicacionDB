import asyncio
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.core.security import create_access_token
from backend.domain.models import UserModel
from backend.domain.services.auth_service import AuthService
from backend.domain.services.data_service import DataService
from backend.domain.services.sensor_service import SensorService
from backend.infrastructure.database.sql import SQLDatabaseManager
from backend.infrastructure.repositories.data_repository import DataRepository
from backend.infrastructure.repositories.sensor_repository import SensorRepository
from backend.infrastructure.repositories.user_repository import UserRepository
from backend.main import app


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def settings() -> Settings:
    return Settings(
        MONGODB_DB_NAME="iot_test",
        JWT_SECRET_KEY="test-secret-key-for-testing",
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        REFRESH_TOKEN_EXPIRE_DAYS=7,
    )


@pytest.fixture
async def test_sql_db():
    mgr = SQLDatabaseManager()
    await mgr.connect(database_url="sqlite+aiosqlite://")
    await mgr.init_tables()
    yield mgr
    await mgr.close()


@pytest.fixture
async def db_session(test_sql_db: SQLDatabaseManager) -> AsyncGenerator[AsyncSession, None]:
    async for session in test_sql_db.get_session():
        yield session


class _MockCollection:
    def __init__(self, name: str):
        self.name = name
        self._docs: dict[str, dict] = {}
        self._next_id = 1

    async def find_one(self, filter=None, projection=None, sort=None):
        filter = filter or {}
        for doc in list(self._docs.values()):
            if self._matches(doc, filter):
                return dict(doc)
        return None

    def find(self, filter=None, projection=None, sort=None, skip=0, limit=0):
        filter = filter or {}
        result = [dict(d) for d in self._docs.values() if self._matches(d, filter)]
        if sort:
            for s in sort:
                key, direction = s
                result.sort(key=lambda x, k=key: x.get(k, ""), reverse=direction < 0)
        if skip:
            result = result[skip:]
        if limit:
            result = result[:limit]
        return _MockCursor(result)

    async def insert_one(self, document):
        from bson import ObjectId

        doc = dict(document)
        oid = ObjectId()
        doc["_id"] = oid
        self._docs[str(oid)] = doc
        result = MagicMock()
        result.inserted_id = oid
        return result

    async def find_one_and_update(self, filter, update, return_document=False):
        filter = filter or {}
        for doc_id, doc in list(self._docs.items()):
            if self._matches(doc, filter):
                if "$set" in update:
                    doc.update(update["$set"])
                if return_document:
                    return dict(doc)
                return dict(doc)
        return None

    async def delete_one(self, filter):
        filter = filter or {}
        for doc_id, doc in list(self._docs.items()):
            if self._matches(doc, filter):
                del self._docs[doc_id]
                result = MagicMock()
                result.deleted_count = 1
                return result
        result = MagicMock()
        result.deleted_count = 0
        return result

    async def delete_many(self, filter):
        filter = filter or {}
        to_delete = [doc_id for doc_id, doc in self._docs.items() if self._matches(doc, filter)]
        for doc_id in to_delete:
            del self._docs[doc_id]
        result = MagicMock()
        result.deleted_count = len(to_delete)
        return result

    async def count_documents(self, filter=None):
        filter = filter or {}
        return sum(1 for doc in self._docs.values() if self._matches(doc, filter))

    async def aggregate(self, pipeline):
        return _MockCursor([])

    async def update_one(self, filter, update, upsert=False):
        filter = filter or {}
        for doc_id, doc in list(self._docs.items()):
            if self._matches(doc, filter):
                if "$set" in update:
                    doc.update(update["$set"])
                result = MagicMock()
                result.matched_count = 1
                result.modified_count = 1
                return result
        if upsert:
            doc = dict(update.get("$set", {}))
            doc["_id"] = filter.get("_id", str(len(self._docs) + 1))
            self._docs[str(doc["_id"])] = doc
        result = MagicMock()
        result.matched_count = 0
        result.modified_count = 0
        return result

    async def update_many(self, filter, update):
        filter = filter or {}
        modified = 0
        for doc in list(self._docs.values()):
            if self._matches(doc, filter):
                if "$set" in update:
                    doc.update(update["$set"])
                modified += 1
        result = MagicMock()
        result.modified_count = modified
        return result

    async def create_index(self, keys, **kwargs):
        return None

    def _matches(self, doc: dict, filter: dict) -> bool:
        for key, value in filter.items():
            if key == "_id":
                if str(doc.get("_id")) != str(value):
                    return False
            elif isinstance(value, dict):
                if "$exists" in value:
                    exists = key in doc
                    if exists != value["$exists"]:
                        return False
                elif "$gte" in value or "$lte" in value:
                    doc_val = doc.get(key)
                    if isinstance(doc_val, str):
                        return True
                    lo = value.get("$gte")
                    hi = value.get("$lte")
                    if lo is not None and doc_val < lo:
                        return False
                    if hi is not None and doc_val > hi:
                        return False
                else:
                    if doc.get(key) != value:
                        return False
            else:
                if doc.get(key) != value:
                    return False
        return True


class _MockAsyncIterator:
    def __init__(self, items: list):
        self._items = items
        self._index = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._index >= len(self._items):
            raise StopAsyncIteration
        item = self._items[self._index]
        self._index += 1
        return item


class _MockCursor:
    def __init__(self, items: list):
        self._items = items

    def sort(self, *args, **kwargs):
        if len(args) == 2 and isinstance(args[0], str):
            key, direction = args
            self._items = sorted(
                self._items,
                key=lambda x, k=key: x.get(k) if x.get(k) is not None else "",
                reverse=(direction < 0),
            )
        return self

    def skip(self, n):
        self._items = self._items[n:]
        return self

    def limit(self, n):
        self._items = self._items[:n]
        return self

    async def to_list(self, length=None):
        if length:
            return self._items[:length]
        return self._items

    def __aiter__(self):
        return _MockAsyncIterator(self._items)


class _MockDatabase:
    def __init__(self):
        self._collections: dict[str, _MockCollection] = {}

    def __getitem__(self, name: str) -> _MockCollection:
        if name not in self._collections:
            self._collections[name] = _MockCollection(name)
        return self._collections[name]

    async def command(self, cmd):
        return {"ok": 1}


class _MockDatabaseManager:
    def __init__(self):
        self._client = MagicMock()
        self._db = _MockDatabase()

    async def connect(self):
        pass

    async def close(self):
        pass

    @property
    def db(self):
        return self._db

    async def ping(self):
        return True


@pytest.fixture
def db_manager():
    mgr = _MockDatabaseManager()
    with patch("backend.infrastructure.database.mongo.db_manager", mgr):
        yield mgr


@pytest.fixture
def test_db(db_manager):
    return db_manager.db


@pytest.fixture
async def client():
    from asgi_lifespan import LifespanManager

    mock_dbm = _MockDatabaseManager()
    sql_mgr = SQLDatabaseManager()
    with (
        patch("backend.infrastructure.database.mongo.db_manager", mock_dbm),
        patch("backend.infrastructure.database.migrator.db_manager", mock_dbm),
        patch("backend.infrastructure.database.sql.sql_db_manager", sql_mgr),
        patch("backend.core.config.settings.DATABASE_URL", "sqlite+aiosqlite://"),
        patch("backend.infrastructure.mqtt.client.mqtt_client.start", new_callable=AsyncMock),
        patch("backend.infrastructure.mqtt.client.mqtt_client.disconnect", new_callable=AsyncMock),
    ):
        async with LifespanManager(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                yield ac
    await sql_mgr.close()


@pytest.fixture
async def user_repo(db_session: AsyncSession) -> UserRepository:
    return UserRepository(db_session)


@pytest.fixture
def sensor_repo() -> SensorRepository:
    repo = SensorRepository()
    with patch.object(repo, "_collection", _MockCollection("sensors")):
        yield repo


@pytest.fixture
def data_repo() -> DataRepository:
    repo = DataRepository()
    with patch.object(repo, "_collection", _MockCollection("sensor_data")):
        yield repo


@pytest.fixture
def auth_service(user_repo: UserRepository) -> AuthService:
    return AuthService(user_repo)


@pytest.fixture
def sensor_service(sensor_repo: SensorRepository, data_repo: DataRepository) -> SensorService:
    return SensorService(sensor_repo, data_repo)


@pytest.fixture
def data_service(data_repo: DataRepository, sensor_repo: SensorRepository) -> DataService:
    return DataService(data_repo, sensor_repo, ws_manager=None)


@pytest.fixture
def admin_user() -> UserModel:
    return UserModel(
        id="admin-test-id",
        username="admin",
        email="admin@test.com",
        hashed_password="$2b$12$abcdefghijklmnopqrstuv",  # placeholder hash
        role="admin",
        disabled=False,
    )


@pytest.fixture
def viewer_user() -> UserModel:
    return UserModel(
        id="viewer-test-id",
        username="viewer",
        email="viewer@test.com",
        hashed_password="$2b$12$abcdefghijklmnopqrstuv",
        role="viewer",
        disabled=False,
    )


@pytest.fixture
def operator_user() -> UserModel:
    return UserModel(
        id="operator-test-id",
        username="operator",
        email="operator@test.com",
        hashed_password="$2b$12$abcdefghijklmnopqrstuv",
        role="operator",
        disabled=False,
    )


@pytest.fixture
def maintenance_user() -> UserModel:
    return UserModel(
        id="maintenance-test-id",
        username="maintenance",
        email="maintenance@test.com",
        hashed_password="$2b$12$abcdefghijklmnopqrstuv",
        role="maintenance",
        disabled=False,
    )


@pytest.fixture
def super_admin_user() -> UserModel:
    return UserModel(
        id="super-admin-test-id",
        username="superadmin",
        email="superadmin@test.com",
        hashed_password="$2b$12$abcdefghijklmnopqrstuv",
        role="super_admin",
        disabled=False,
    )


@pytest.fixture
def admin_token(admin_user: UserModel) -> str:
    return create_access_token({"sub": admin_user.id, "role": admin_user.role})


@pytest.fixture
def viewer_token(viewer_user: UserModel) -> str:
    return create_access_token({"sub": viewer_user.id, "role": viewer_user.role})


@pytest.fixture
def operator_token(operator_user: UserModel) -> str:
    return create_access_token({"sub": operator_user.id, "role": operator_user.role})


@pytest.fixture
def maintenance_token(maintenance_user: UserModel) -> str:
    return create_access_token({"sub": maintenance_user.id, "role": maintenance_user.role})


@pytest.fixture
def super_admin_token(super_admin_user: UserModel) -> str:
    return create_access_token({"sub": super_admin_user.id, "role": super_admin_user.role})


@pytest.fixture
def admin_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def viewer_headers(viewer_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {viewer_token}"}


@pytest.fixture
def operator_headers(operator_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {operator_token}"}


@pytest.fixture
def maintenance_headers(maintenance_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {maintenance_token}"}


@pytest.fixture
def super_admin_headers(super_admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {super_admin_token}"}
