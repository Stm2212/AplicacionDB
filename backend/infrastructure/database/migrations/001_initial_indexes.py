import logging

from motor.motor_asyncio import AsyncIOMotorDatabase

logger = logging.getLogger(__name__)


async def up(db: AsyncIOMotorDatabase) -> None:
    await db["sensor_data"].create_index([("timestamp", -1)], background=True)
    await db["sensor_data"].create_index([("sensor_id", 1), ("timestamp", -1)], background=True)

    await db["sensors"].create_index([("name", 1)], unique=True, background=True)
    await db["sensors"].create_index([("mqtt_topic_prefix", 1)], unique=True, background=True)

    logger.info("Initial indexes created")
