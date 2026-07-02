from bson import ObjectId
from bson.errors import InvalidId

from backend.domain.models import SensorModel
from backend.infrastructure.repositories.base import BaseRepository


class SensorRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__("sensors")

    async def create(self, sensor: SensorModel) -> SensorModel:
        doc = sensor.model_dump(exclude={"id"}, exclude_none=True)
        result = await self._collection.insert_one(doc)
        sensor.id = str(result.inserted_id)
        return sensor

    async def find_by_id(self, sensor_id: str) -> SensorModel | None:
        try:
            oid = ObjectId(sensor_id)
        except InvalidId:
            return None
        doc = await self._collection.find_one({"_id": oid, "deleted_at": None})
        if doc is None:
            return None
        doc["id"] = str(doc.pop("_id"))
        return SensorModel(**doc)

    async def find_by_topic_prefix(self, prefix: str) -> SensorModel | None:
        doc = await self._collection.find_one({"mqtt_topic_prefix": prefix, "deleted_at": None})
        if doc is None:
            return None
        doc["id"] = str(doc.pop("_id"))
        return SensorModel(**doc)

    async def find_all(
        self,
        active_only: bool = False,
        owner_id: str | None = None,
    ) -> list[SensorModel]:
        filter_query = {"deleted_at": None}
        if active_only:
            filter_query["active"] = True
        if owner_id is not None:
            filter_query["owner_id"] = owner_id
        docs = await self._collection.find(filter_query).to_list(length=None)
        sensors: list[SensorModel] = []
        for doc in docs:
            doc["id"] = str(doc.pop("_id"))
            sensors.append(SensorModel(**doc))
        return sensors

    async def update(self, sensor_id: str, data: dict) -> SensorModel | None:
        try:
            oid = ObjectId(sensor_id)
        except InvalidId:
            return None
        doc = await self._collection.find_one_and_update(
            {"_id": oid},
            {"$set": data},
            return_document=True,
        )
        if doc is None:
            return None
        doc["id"] = str(doc.pop("_id"))
        return SensorModel(**doc)

    async def delete(self, sensor_id: str) -> bool:
        try:
            oid = ObjectId(sensor_id)
        except InvalidId:
            return False
        result = await self._collection.delete_one({"_id": oid})
        return result.deleted_count > 0

    async def soft_delete(self, sensor_id: str, deleted_by: str, deleted_at) -> bool:
        try:
            oid = ObjectId(sensor_id)
        except InvalidId:
            return False
        result = await self._collection.update_one(
            {"_id": oid, "deleted_at": None},
            {
                "$set": {
                    "active": False,
                    "deleted_at": deleted_at,
                    "deleted_by": deleted_by,
                    "updated_at": deleted_at,
                }
            },
        )
        return result.modified_count > 0

    async def count_active(self) -> int:
        return await self.count({"active": True})
