from datetime import UTC, datetime

from backend.domain.models import CompanyInfoModel
from backend.infrastructure.repositories.base import BaseRepository


class CompanyInfoRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__("company_info")

    async def get(self) -> CompanyInfoModel | None:
        doc = await self._collection.find_one()
        if doc is None:
            return None
        doc["id"] = str(doc.pop("_id"))
        return CompanyInfoModel(**doc)

    async def upsert(self, data: dict, user_id: str) -> CompanyInfoModel:
        data["updated_at"] = datetime.now(UTC)
        data["updated_by"] = user_id
        doc = await self._collection.find_one_and_update(
            {},
            {"$set": data},
            upsert=True,
            return_document=True,
        )
        doc["id"] = str(doc.pop("_id"))
        return CompanyInfoModel(**doc)
