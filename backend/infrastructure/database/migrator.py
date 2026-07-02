import importlib
import os
from datetime import UTC, datetime

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from backend.core.logging import get_logger
from backend.infrastructure.database.mongo import db_manager

logger = get_logger(__name__)

MIGRATIONS_DIR = os.path.join(os.path.dirname(__file__), "migrations")


async def get_applied_migrations(db: AsyncIOMotorDatabase) -> set[str]:
    try:
        cursor = db["_migrations"].find(sort=[("name", 1)])
        docs = await cursor.to_list(length=None)
        return {doc["name"] for doc in docs}
    except PyMongoError:
        return set()


async def mark_migration(db: AsyncIOMotorDatabase, name: str) -> None:
    await db["_migrations"].update_one(
        {"name": name},
        {"$set": {"name": name, "applied_at": datetime.now(UTC).isoformat()}},
        upsert=True,
    )


async def run_migrations(db: AsyncIOMotorDatabase) -> None:
    applied = await get_applied_migrations(db)

    if not os.path.isdir(MIGRATIONS_DIR):
        logger.info("No migrations directory found")
        return

    migration_files = sorted(
        f.replace(".py", "")
        for f in os.listdir(MIGRATIONS_DIR)
        if f.endswith(".py") and f != "__init__.py"
    )

    for name in migration_files:
        if name in applied:
            logger.debug("Migration %s already applied, skipping", name)
            continue

        logger.info("Applying migration: %s", name)
        module = importlib.import_module(f"backend.infrastructure.database.migrations.{name}")
        await module.up(db)
        try:
            await mark_migration(db, name)
        except PyMongoError:
            logger.warning("Could not mark migration %s (non-critical)", name)
        logger.info("Migration %s applied successfully", name)

    logger.info("All migrations up to date")


async def init_db() -> None:
    await run_migrations(db_manager.db)
    logger.info("Database initialized")


async def close_mongo() -> None:
    await db_manager.close()
    logger.info("Disconnected from MongoDB")
