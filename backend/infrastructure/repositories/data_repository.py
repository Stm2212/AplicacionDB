from datetime import datetime
from typing import Any

from backend.domain.models import SensorDataModel
from backend.infrastructure.repositories.base import BaseRepository


class DataRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__("sensor_data")

    @staticmethod
    def _doc_to_model(doc: dict[str, Any]) -> SensorDataModel:
        d = dict(doc)
        d["id"] = str(d.pop("_id"))
        return SensorDataModel(**d)

    async def create(self, data: SensorDataModel) -> SensorDataModel:
        doc = data.model_dump(exclude={"id"}, exclude_none=True)
        result = await self._collection.insert_one(doc)
        data.id = str(result.inserted_id)
        return data

    async def find_latest(
        self,
        sensor_id: str | None = None,
        sensor_ids: list[str] | None = None,
    ) -> SensorDataModel | None:
        filter_query = {}
        if sensor_id is not None:
            filter_query["sensor_id"] = sensor_id
        elif sensor_ids is not None:
            if not sensor_ids:
                return None
            filter_query["sensor_id"] = {"$in": sensor_ids}
        doc = await self._collection.find_one(filter_query, sort=[("timestamp", -1)])
        if doc is None:
            return None
        return self._doc_to_model(doc)

    async def count_all(self) -> int:
        return await self._collection.count_documents({})

    async def count_by_sensor(self, sensor_id: str) -> int:
        return await self._collection.count_documents({"sensor_id": sensor_id})

    async def count_sensors_with_data(self, sensor_ids: list[str] | None = None) -> int:
        if sensor_ids is not None and not sensor_ids:
            return 0
        pipeline = []
        if sensor_ids is not None:
            pipeline.append({"$match": {"sensor_id": {"$in": sensor_ids}}})
        pipeline.extend([{"$group": {"_id": "$sensor_id"}}, {"$count": "count"}])
        result = await self._collection.aggregate(pipeline).to_list(length=1)
        return result[0]["count"] if result else 0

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
        filter_query: dict[str, Any] = {}
        if sensor_id is not None:
            filter_query["sensor_id"] = sensor_id
        elif sensor_ids is not None:
            if not sensor_ids:
                return []
            filter_query["sensor_id"] = {"$in": sensor_ids}
        if start_date is not None or end_date is not None:
            date_filter: dict[str, Any] = {}
            if start_date is not None:
                date_filter["$gte"] = start_date
            if end_date is not None:
                date_filter["$lte"] = end_date
            if date_filter:
                filter_query["timestamp"] = date_filter
        cursor = self._collection.find(filter_query)
        if sort:
            cursor = cursor.sort(sort)
        else:
            cursor = cursor.sort("timestamp", -1)
        cursor = cursor.skip(skip).limit(limit)
        docs = await cursor.to_list(length=limit)
        return [self._doc_to_model(doc) for doc in docs]

    async def count(
        self,
        sensor_id: str | None = None,
        sensor_ids: list[str] | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> int:
        filter_query: dict[str, Any] = {}
        if sensor_id is not None:
            filter_query["sensor_id"] = sensor_id
        elif sensor_ids is not None:
            if not sensor_ids:
                return 0
            filter_query["sensor_id"] = {"$in": sensor_ids}
        if start_date is not None or end_date is not None:
            date_filter: dict[str, Any] = {}
            if start_date is not None:
                date_filter["$gte"] = start_date
            if end_date is not None:
                date_filter["$lte"] = end_date
            if date_filter:
                filter_query["timestamp"] = date_filter
        return await self._collection.count_documents(filter_query)

    async def purge(self, keep_last: int = 5) -> int:
        return await self.purge_filtered(keep_last=keep_last)

    async def purge_filtered(
        self,
        keep_last: int = 5,
        sensor_id: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> int:
        filter_query: dict[str, Any] = {}
        if sensor_id is not None:
            filter_query["sensor_id"] = sensor_id
        if start_date is not None or end_date is not None:
            date_filter: dict[str, Any] = {}
            if start_date is not None:
                date_filter["$gte"] = start_date
            if end_date is not None:
                date_filter["$lte"] = end_date
            filter_query["timestamp"] = date_filter

        total_deleted = 0
        batch_size = 1000
        while True:
            ids = []
            async for doc in (
                self._collection.find(filter_query, projection={"_id": 1})
                .sort("timestamp", -1)
                .skip(keep_last)
                .limit(batch_size)
            ):
                ids.append(doc["_id"])
            if not ids:
                break
            result = await self._collection.delete_many({"_id": {"$in": ids}})
            total_deleted += result.deleted_count
        return total_deleted

    async def delete_by_sensor(self, sensor_id: str) -> int:
        result = await self._collection.delete_many({"sensor_id": sensor_id})
        return result.deleted_count

    async def get_stats(
        self,
        sensor_id: str | None = None,
        sensor_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        pipeline: list[dict[str, Any]] = []
        if sensor_id is not None:
            pipeline.append({"$match": {"sensor_id": sensor_id}})
        elif sensor_ids is not None:
            if not sensor_ids:
                return {
                    "avg_temperature": 0.0,
                    "avg_humidity": 0.0,
                    "min_temperature": 0.0,
                    "max_temperature": 0.0,
                    "min_humidity": 0.0,
                    "max_humidity": 0.0,
                    "count": 0,
                }
            pipeline.append({"$match": {"sensor_id": {"$in": sensor_ids}}})
        pipeline.append(
            {
                "$group": {
                    "_id": None,
                    "avg_temperature": {"$avg": "$temperature"},
                    "avg_humidity": {"$avg": "$humidity"},
                    "min_temperature": {"$min": "$temperature"},
                    "max_temperature": {"$max": "$temperature"},
                    "min_humidity": {"$min": "$humidity"},
                    "max_humidity": {"$max": "$humidity"},
                    "count": {"$sum": 1},
                },
            },
        )
        result = await self._collection.aggregate(pipeline).to_list(length=1)
        if result:
            stats: dict[str, Any] = result[0]
            stats.pop("_id", None)
            return stats
        return {
            "avg_temperature": 0.0,
            "avg_humidity": 0.0,
            "min_temperature": 0.0,
            "max_temperature": 0.0,
            "min_humidity": 0.0,
            "max_humidity": 0.0,
            "count": 0,
        }
