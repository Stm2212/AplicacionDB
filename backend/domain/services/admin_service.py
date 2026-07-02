from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from backend.core.exceptions import ConflictException, ForbiddenException, NotFoundException
from backend.core.roles import ADMIN_CREATABLE_ROLES, ROLE_ADMIN, ROLE_SUPER_ADMIN
from backend.core.security import hash_password
from backend.domain.models import UserModel
from backend.domain.schemas import CreateUserByAdmin, UpdateUserByAdmin
from backend.infrastructure.repositories.user_repository import UserRepository


class AdminService:
    def __init__(self, user_repo: UserRepository):
        self._user_repo = user_repo

    async def list_users(self) -> list[UserModel]:
        return await self._user_repo.list_all()

    async def get_user(self, user_id: str) -> UserModel:
        user = await self._user_repo.find_by_id(user_id)
        if not user:
            raise NotFoundException(f"User '{user_id}' not found")
        return user

    async def create_user(self, request: CreateUserByAdmin, current_user: UserModel) -> UserModel:
        existing = await self._user_repo.find_by_username(request.username)
        if existing:
            raise ConflictException(f"Username '{request.username}' already exists")
        existing_email = await self._user_repo.find_by_email(request.email)
        if existing_email:
            raise ConflictException(f"Email '{request.email}' already exists")

        if current_user.role == ROLE_ADMIN and request.role not in ADMIN_CREATABLE_ROLES:
            raise ForbiddenException(
                f"Admin cannot create users with role '{request.role}'. "
                f"Allowed roles: {', '.join(ADMIN_CREATABLE_ROLES)}"
            )
        if request.role == ROLE_SUPER_ADMIN and current_user.role != ROLE_SUPER_ADMIN:
            raise ForbiddenException("Only super_admin can create super_admin users")

        user = UserModel(
            id=None,
            full_name=request.full_name,
            username=request.username,
            email=request.email,
            hashed_password=hash_password(request.password),
            role=request.role,
            disabled=False,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        try:
            return await self._user_repo.create(user)
        except IntegrityError:
            raise ConflictException("Username or email already exists")

    async def update_user(
        self, user_id: str, request: UpdateUserByAdmin, current_user: UserModel
    ) -> UserModel:
        update_data = request.model_dump(exclude_unset=True)
        if not update_data:
            raise ConflictException("No fields to update")
        if "username" in update_data:
            existing = await self._user_repo.find_by_username(update_data["username"])
            if existing and existing.id != user_id:
                raise ConflictException(f"Username '{update_data['username']}' already exists")
        if "email" in update_data:
            existing = await self._user_repo.find_by_email(update_data["email"])
            if existing and existing.id != user_id:
                raise ConflictException(f"Email '{update_data['email']}' already exists")
        if "role" in update_data:
            target = await self.get_user(user_id)
            if target.role == ROLE_SUPER_ADMIN and current_user.role != ROLE_SUPER_ADMIN:
                raise ForbiddenException("Cannot change the role of a super_admin")
            if current_user.role == ROLE_ADMIN and update_data["role"] not in ADMIN_CREATABLE_ROLES:
                raise ForbiddenException(
                    f"Admin cannot set role to '{update_data['role']}'. "
                    f"Allowed roles: {', '.join(ADMIN_CREATABLE_ROLES)}"
                )
            if update_data["role"] == ROLE_SUPER_ADMIN and current_user.role != ROLE_SUPER_ADMIN:
                raise ForbiddenException("Only super_admin can assign super_admin role")
        update_data["updated_at"] = datetime.now(UTC)
        updated = await self._user_repo.update(user_id, update_data)
        if not updated:
            raise NotFoundException(f"User '{user_id}' not found")
        return updated

    async def disable_user(self, user_id: str) -> UserModel:
        user = await self._user_repo.update(
            user_id, {"disabled": True, "updated_at": datetime.now(UTC)}
        )
        if not user:
            raise NotFoundException(f"User '{user_id}' not found")
        return user

    async def delete_user(self, user_id: str) -> None:
        user = await self._user_repo.find_by_id(user_id)
        if not user:
            raise NotFoundException(f"User '{user_id}' not found")
        await self._user_repo.delete(user_id)
