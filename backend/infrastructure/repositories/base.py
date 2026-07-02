from motor.motor_asyncio import AsyncIOMotorCollection

from backend.infrastructure.database.mongo import db_manager


class BaseRepository:
    def __init__(self, collection_name: str) -> None:
        self._collection_name = collection_name

    @property
    def _collection(self) -> AsyncIOMotorCollection:
        return db_manager.db[self._collection_name]

    async def count(self, filter_dict: dict | None = None) -> int:
        return await self._collection.count_documents(filter_dict or {})

    async def exists(self, filter: dict) -> bool:
        doc = await self._collection.find_one(filter, projection={"_id": 1})
        return doc is not None

    async def delete_many(self, filter: dict) -> int:
        result = await self._collection.delete_many(filter)
        return result.deleted_count
