from typing import Any

from backend.domain.models import SensorAuditLogModel
from backend.infrastructure.repositories.base import BaseRepository


class SensorAuditRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__("sensor_audit_logs")

    async def create(
        self,
        sensor_id: str,
        user_id: str,
        action: str,
        changes: dict[str, Any] | None = None,
    ) -> SensorAuditLogModel:
        log = SensorAuditLogModel(
            sensor_id=sensor_id,
            user_id=user_id,
            action=action,
            changes=changes or {},
        )
        doc = log.model_dump(exclude={"id"}, exclude_none=True)
        result = await self._collection.insert_one(doc)
        log.id = str(result.inserted_id)
        return log
