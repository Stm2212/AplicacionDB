"""Create an admin user in PostgreSQL."""

import argparse
import asyncio

import bcrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.infrastructure.database.sql_models import Base, UserTable


async def create_admin(
    database_url: str,
    username: str,
    password: str,
    email: str | None,
):
    engine = create_async_engine(database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        result = await session.execute(select(UserTable).where(UserTable.username == username))
        existing = result.scalar_one_or_none()

        if existing:
            print(f"User '{username}' already exists")
            await engine.dispose()
            return

        user = UserTable(
            username=username,
            email=email or f"{username}@iot.local",
            hashed_password=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode(),
            role="admin",
            disabled=False,
        )
        session.add(user)
        await session.commit()
        print(f"Admin user '{username}' created successfully")

    await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Create an admin user in PostgreSQL")
    parser.add_argument(
        "--database-url",
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/iot_users",
        help="PostgreSQL connection URL",
    )
    parser.add_argument("--username", default=None, help="Admin username")
    parser.add_argument("--password", default=None, help="Admin password")
    parser.add_argument("--email", default=None, help="Admin email")
    args = parser.parse_args()

    username = args.username or input("Username: ").strip()
    password = args.password or input("Password: ").strip()
    email = args.email or input("Email (optional): ").strip() or None

    asyncio.run(create_admin(args.database_url, username, password, email))


if __name__ == "__main__":
    main()
