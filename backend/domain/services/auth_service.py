from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
)
from backend.core.roles import ROLE_ADMIN
from backend.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_uuid,
    hash_password,
    verify_password,
)
from backend.domain.models import UserModel
from backend.domain.schemas import (
    RegisterRequest,
    TokenResponse,
    UpdateProfileRequest,
)
from backend.infrastructure.repositories.user_repository import UserRepository


class AuthService:
    def __init__(self, user_repo: UserRepository):
        self._user_repo = user_repo

    async def register(self, request: RegisterRequest) -> UserModel:
        existing = await self._user_repo.find_by_username(request.username)
        if existing:
            raise ConflictException(f"Username '{request.username}' already exists")

        existing_email = await self._user_repo.find_by_email(request.email)
        if existing_email:
            raise ConflictException(f"Email '{request.email}' already exists")

        user_count = await self._user_repo.count()
        if user_count > 0:
            raise ForbiddenException("Registration is closed. Contact your administrator.")

        user = UserModel(
            id=generate_uuid(),
            full_name=request.full_name,
            username=request.username,
            email=request.email,
            hashed_password=hash_password(request.password),
            role=ROLE_ADMIN,
            disabled=False,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        try:
            return await self._user_repo.create(user)
        except IntegrityError:
            raise ConflictException(f"Username '{request.username}' or email already exists")
        except SQLAlchemyError:
            raise BadRequestException("Database error during registration. Please try again.")

    async def authenticate(self, username: str, password: str) -> UserModel:
        user = await self._user_repo.find_by_username(username)
        if not user:
            raise UnauthorizedException("Invalid username or password")
        if not verify_password(password, user.hashed_password):
            raise UnauthorizedException("Invalid username or password")
        if user.disabled:
            raise UnauthorizedException("Account is disabled")
        return user

    def create_tokens(self, user: UserModel) -> TokenResponse:
        payload = {"sub": user.id, "role": user.role}
        access_token = create_access_token(payload)
        refresh_token = create_refresh_token(payload)
        return TokenResponse(access_token=access_token, refresh_token=refresh_token)

    async def refresh_access_token(self, refresh_token: str) -> TokenResponse:
        payload = decode_token(refresh_token)
        if payload.get("type") != "refresh":
            raise UnauthorizedException("Invalid refresh token")
        user_id = payload.get("sub")
        if not user_id:
            raise UnauthorizedException("Invalid refresh token")

        user = await self._user_repo.find_by_id(user_id)
        if not user:
            raise NotFoundException("User not found")
        if user.disabled:
            raise UnauthorizedException("Account is disabled")
        return self.create_tokens(user)

    async def update_profile(self, user_id: str, request: UpdateProfileRequest) -> UserModel:
        update_data = request.model_dump(exclude_unset=True)
        if not update_data:
            raise BadRequestException("No fields to update")
        if "username" in update_data:
            existing = await self._user_repo.find_by_username(update_data["username"])
            if existing and existing.id != user_id:
                raise ConflictException(f"Username '{update_data['username']}' already exists")
        if "email" in update_data:
            existing = await self._user_repo.find_by_email(update_data["email"])
            if existing and existing.id != user_id:
                raise ConflictException(f"Email '{update_data['email']}' already exists")
        update_data["updated_at"] = datetime.now(UTC)
        updated = await self._user_repo.update(user_id, update_data)
        if not updated:
            raise NotFoundException("User not found")
        return updated

    async def change_password(
        self, user_id: str, current_password: str, new_password: str
    ) -> UserModel:
        user = await self._user_repo.find_by_id(user_id)
        if not user:
            raise NotFoundException("User not found")
        if not verify_password(current_password, user.hashed_password):
            raise UnauthorizedException("Current password is incorrect")
        updated = await self._user_repo.update(
            user_id,
            {"hashed_password": hash_password(new_password), "updated_at": datetime.now(UTC)},
        )
        if not updated:
            raise NotFoundException("User not found")
        return updated

    async def delete_account(self, user_id: str) -> None:
        user = await self._user_repo.find_by_id(user_id)
        if not user:
            raise NotFoundException("User not found")
        await self._user_repo.delete(user_id)
