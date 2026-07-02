import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.domain.models import UserModel
from backend.infrastructure.database.sql_models import UserTable


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _to_domain(row: UserTable) -> UserModel:
        return UserModel(
            id=str(row.id),
            full_name=row.full_name,
            username=row.username,
            email=row.email,
            hashed_password=row.hashed_password,
            role=row.role,
            disabled=row.disabled,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def create(self, user: UserModel) -> UserModel:
        row = UserTable(
            id=uuid.UUID(user.id) if user.id else None,
            full_name=user.full_name,
            username=user.username,
            email=user.email,
            hashed_password=user.hashed_password,
            role=user.role,
            disabled=user.disabled,
        )
        self._session.add(row)
        try:
            await self._session.commit()
        except SQLAlchemyError:
            await self._session.rollback()
            raise
        await self._session.refresh(row)
        return self._to_domain(row)

    async def find_by_id(self, user_id: str) -> UserModel | None:
        try:
            uid = uuid.UUID(user_id)
        except ValueError:
            return None
        result = await self._session.execute(select(UserTable).where(UserTable.id == uid))
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return self._to_domain(row)

    async def find_by_username(self, username: str) -> UserModel | None:
        result = await self._session.execute(
            select(UserTable).where(UserTable.username == username)
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return self._to_domain(row)

    async def find_by_email(self, email: str) -> UserModel | None:
        result = await self._session.execute(select(UserTable).where(UserTable.email == email))
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return self._to_domain(row)

    async def count(self) -> int:
        result = await self._session.execute(select(func.count(UserTable.id)))
        return result.scalar_one()

    async def list_all(self) -> list[UserModel]:
        result = await self._session.execute(select(UserTable).order_by(UserTable.created_at))
        rows = result.scalars().all()
        return [self._to_domain(row) for row in rows]

    async def update(self, user_id: str, data: dict) -> UserModel | None:
        try:
            uid = uuid.UUID(user_id)
        except ValueError:
            return None
        result = await self._session.execute(select(UserTable).where(UserTable.id == uid))
        row = result.scalar_one_or_none()
        if row is None:
            return None
        for key, value in data.items():
            if hasattr(row, key) and key not in ("id", "created_at"):
                setattr(row, key, value)
        try:
            await self._session.commit()
        except SQLAlchemyError:
            await self._session.rollback()
            raise
        await self._session.refresh(row)
        return self._to_domain(row)

    async def delete(self, user_id: str) -> bool:
        try:
            uid = uuid.UUID(user_id)
        except ValueError:
            return False
        result = await self._session.execute(select(UserTable).where(UserTable.id == uid))
        row = result.scalar_one_or_none()
        if row is None:
            return False
        await self._session.delete(row)
        try:
            await self._session.commit()
        except SQLAlchemyError:
            await self._session.rollback()
            raise
        return True
