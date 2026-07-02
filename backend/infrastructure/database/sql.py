from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.core.config import settings
from backend.core.logging import get_logger
from backend.infrastructure.database.sql_models import Base

logger = get_logger(__name__)


class SQLDatabaseManager:
    def __init__(self) -> None:
        self._engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None

    async def connect(self, database_url: str | None = None) -> None:
        url = database_url or settings.DATABASE_URL
        if not url.startswith(("postgresql+", "sqlite+")):
            scheme = url.split("://")[0] if "://" in url else "missing"
            msg = f"Unsupported database URL scheme: {scheme}"
            raise ValueError(msg)
        kwargs: dict = {"echo": False}
        if "sqlite" not in url:
            kwargs["pool_size"] = settings.DATABASE_POOL_SIZE
            kwargs["max_overflow"] = settings.DATABASE_MAX_OVERFLOW
        self._engine = create_async_engine(url, **kwargs)
        self._session_factory = async_sessionmaker(
            self._engine, class_=AsyncSession, expire_on_commit=False
        )

    async def init_tables(self) -> None:
        if self._engine is None:
            msg = "Database not connected. Call connect() first."
            raise RuntimeError(msg)
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            dialect = self._engine.dialect.name
            if dialect == "postgresql":
                await conn.execute(
                    text(
                        "ALTER TABLE users "
                        "ADD COLUMN IF NOT EXISTS full_name "
                        "VARCHAR(255) NOT NULL DEFAULT ''"
                    )
                )

    async def get_session(self) -> AsyncGenerator[AsyncSession]:
        if self._session_factory is None:
            msg = "Database not connected. Call connect() first."
            raise RuntimeError(msg)
        async with self._session_factory() as session:
            yield session

    async def ping(self) -> bool:
        if self._engine is None:
            return False
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def close(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._session_factory = None


sql_db_manager = SQLDatabaseManager()
