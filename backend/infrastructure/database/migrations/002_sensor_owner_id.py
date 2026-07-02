import logging

from motor.motor_asyncio import AsyncIOMotorDatabase

logger = logging.getLogger(__name__)


async def up(db: AsyncIOMotorDatabase) -> None:
    result = await db["sensors"].update_many(
        {"owner_id": {"$exists": False}},
        {"$set": {"owner_id": "system"}},
    )
    await db["sensors"].create_index([("owner_id", 1)], background=True)
    logger.info("Sensor owner_id migration updated %s documents", result.modified_count)
