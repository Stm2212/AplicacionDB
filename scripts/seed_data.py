"""Seed sample IoT data.

Creates an admin user in PostgreSQL and sample sensor/data in MongoDB.
"""

import argparse
import asyncio
import random
from datetime import UTC, datetime, timedelta

import bcrypt
from motor.motor_asyncio import AsyncIOMotorClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.infrastructure.database.sql_models import Base, UserTable


async def seed(
    mongo_url: str,
    db_name: str,
    database_url: str,
):
    # --- PostgreSQL: admin user ---
    engine = create_async_engine(database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        result = await session.execute(select(UserTable).where(UserTable.username == "admin"))
        existing = result.scalar_one_or_none()

        if existing:
            print("OK Admin user already exists (admin / admin123)")
        else:
            admin = UserTable(
                username="admin",
                email="admin@iot.local",
                hashed_password=bcrypt.hashpw(b"admin123", bcrypt.gensalt()).decode(),
                role="admin",
                disabled=False,
            )
            session.add(admin)
            await session.commit()
            print("OK Admin user created (admin / admin123)")

    await engine.dispose()

    # --- MongoDB: sensor and data ---
    client = AsyncIOMotorClient(mongo_url)
    db = client[db_name]

    sensor = {
        "name": "ESP32-01",
        "location": "San Cristobal",
        "mqtt_topic_prefix": "esp32-01",
        "sensor_type": "temperature_humidity",
        "active": True,
        "created_at": datetime.now(UTC),
        "updated_at": datetime.now(UTC),
    }
    result = await db.sensors.update_one(
        {"name": "ESP32-01"}, {"$setOnInsert": sensor}, upsert=True
    )
    sensor_id = str(result.upserted_id) if result.upserted_id else None
    if sensor_id is None:
        doc = await db.sensors.find_one({"name": "ESP32-01"}, projection={"_id": 1})
        sensor_id = str(doc["_id"]) if doc else None

    if not sensor_id:
        print("ERROR: Could not determine sensor ID")
        client.close()
        return

    print(f"OK Sample sensor created (ESP32-01, id={sensor_id})")

    entries = []
    now = datetime.now(UTC)
    for i in range(10):
        ts = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=i)
        entries.append(
            {
                "sensor_id": sensor_id,
                "temperature": round(random.uniform(20, 35), 1),
                "humidity": round(random.uniform(40, 80), 1),
                "timestamp": ts,
            }
        )
    await db.sensor_data.insert_many(entries)
    print(f"OK {len(entries)} sample sensor data entries inserted")

    total_sensors = await db.sensors.count_documents({})
    total_data = await db.sensor_data.count_documents({})
    print(f"\nSummary: {total_sensors} sensors, {total_data} data points")

    client.close()


def main():
    parser = argparse.ArgumentParser(description="Seed sample IoT data")
    parser.add_argument(
        "--mongo-url", default="mongodb://mongodb:27017", help="MongoDB connection URL"
    )
    parser.add_argument("--db-name", default="IoT", help="MongoDB database name")
    parser.add_argument(
        "--database-url",
        default="postgresql+asyncpg://postgres:postgres@postgres:5432/iot_users",
        help="PostgreSQL connection URL",
    )
    args = parser.parse_args()
    asyncio.run(seed(args.mongo_url, args.db_name, args.database_url))


if __name__ == "__main__":
    main()
