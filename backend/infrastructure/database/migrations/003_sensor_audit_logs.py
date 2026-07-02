import logging

from motor.motor_asyncio import AsyncIOMotorDatabase

logger = logging.getLogger(__name__)


async def up(db: AsyncIOMotorDatabase) -> None:
    await db["sensors"].create_index([("deleted_at", 1)], background=True)
    await db["sensor_audit_logs"].create_index(
        [("sensor_id", 1), ("created_at", -1)], background=True
    )
    await db["sensor_audit_logs"].create_index(
        [("user_id", 1), ("created_at", -1)], background=True
    )
    logger.info("Sensor audit indexes created")
