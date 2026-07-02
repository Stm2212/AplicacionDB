from collections.abc import AsyncGenerator

from fastapi import Cookie, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.websocket.manager import ws_manager
from backend.core.exceptions import ForbiddenException, UnauthorizedException
from backend.core.roles import can_manage_sensors, is_admin, is_super_admin
from backend.core.security import decode_token
from backend.domain.models import UserModel
from backend.domain.services.admin_service import AdminService
from backend.domain.services.auth_service import AuthService
from backend.domain.services.data_service import DataService
from backend.domain.services.sensor_service import SensorService
from backend.infrastructure.database.sql import sql_db_manager
from backend.infrastructure.repositories.company_info_repository import (
    CompanyInfoRepository,
)
from backend.infrastructure.repositories.data_repository import DataRepository
from backend.infrastructure.repositories.sensor_audit_repository import (
    SensorAuditRepository,
)
from backend.infrastructure.repositories.sensor_repository import SensorRepository
from backend.infrastructure.repositories.user_repository import UserRepository

security_scheme = HTTPBearer(auto_error=False)


class _Container:
    sensor_repo = SensorRepository()
    data_repo = DataRepository()
    sensor_audit_repo = SensorAuditRepository()
    company_info_repo = CompanyInfoRepository()
    auth_service: AuthService | None = None
    sensor_service: SensorService | None = None
    data_service: DataService | None = None


_container = _Container()


async def get_db_session() -> AsyncGenerator[AsyncSession]:
    async for session in sql_db_manager.get_session():
        yield session


async def get_user_repo(
    session: AsyncSession = Depends(get_db_session),
) -> UserRepository:
    return UserRepository(session)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    access_token: str | None = Cookie(default=None),
    user_repo: UserRepository = Depends(get_user_repo),
) -> UserModel:
    token = credentials.credentials if credentials else access_token
    if not token:
        raise UnauthorizedException("Not authenticated")
    payload = decode_token(token)
    if payload.get("type") != "access":
        raise UnauthorizedException("Invalid token")
    user_id = payload.get("sub")
    if not user_id:
        raise UnauthorizedException("Invalid token")
    user = await user_repo.find_by_id(user_id)
    if not user or user.disabled:
        raise UnauthorizedException("User not found or disabled")
    return user


async def require_admin(user: UserModel = Depends(get_current_user)) -> UserModel:
    if not is_admin(user.role):
        raise ForbiddenException("Admin access required")
    return user


async def require_super_admin(user: UserModel = Depends(get_current_user)) -> UserModel:
    if not is_super_admin(user.role):
        raise ForbiddenException("Super admin access required")
    return user


async def require_can_manage_sensors(user: UserModel = Depends(get_current_user)) -> UserModel:
    if not can_manage_sensors(user.role):
        raise ForbiddenException("Your role does not allow managing sensors")
    return user


async def get_auth_service(
    user_repo: UserRepository = Depends(get_user_repo),
) -> AuthService:
    return AuthService(user_repo)


async def get_admin_service(
    user_repo: UserRepository = Depends(get_user_repo),
) -> AdminService:
    return AdminService(user_repo)


async def get_sensor_service() -> SensorService:
    if _container.sensor_service is None:
        _container.sensor_service = SensorService(
            _container.sensor_repo,
            _container.data_repo,
            _container.sensor_audit_repo,
        )
    return _container.sensor_service


async def get_data_service() -> DataService:
    if _container.data_service is None:
        _container.data_service = DataService(
            _container.data_repo, _container.sensor_repo, ws_manager
        )
    return _container.data_service


async def get_company_info_repo() -> CompanyInfoRepository:
    return _container.company_info_repo
