import asyncio

import pytest

from backend.core.exceptions import ConflictException, UnauthorizedException
from backend.core.security import create_access_token, hash_password, verify_password
from backend.domain.models import UserModel
from backend.domain.schemas import RegisterRequest, TokenResponse
from backend.domain.services.auth_service import AuthService


class FakeUserRepo:
    def __init__(self):
        self._users: dict[str, UserModel] = {}
        self._next_id = 1

    async def count(self) -> int:
        return len(self._users)

    async def create(self, user: UserModel) -> UserModel:
        uid = f"user-{self._next_id}"
        self._next_id += 1
        user.id = uid
        self._users[uid] = user
        return user

    async def find_by_username(self, username: str) -> UserModel | None:
        for u in self._users.values():
            if u.username == username:
                return u
        return None

    async def find_by_email(self, email: str) -> UserModel | None:
        for u in self._users.values():
            if u.email == email:
                return u
        return None

    async def find_by_id(self, user_id: str) -> UserModel | None:
        return self._users.get(user_id)

    async def update(self, user_id: str, data: dict) -> UserModel | None:
        user = self._users.get(user_id)
        if user:
            for k, v in data.items():
                setattr(user, k, v)
        return user


@pytest.fixture
def fake_repo():
    return FakeUserRepo()


@pytest.fixture
def auth_service(fake_repo):
    return AuthService(fake_repo)


class TestRegister:
    async def test_register_user(self, auth_service: AuthService):
        request = RegisterRequest(
            full_name="New User", username="newuser", email="new@test.com", password="secret123"
        )
        user = await auth_service.register(request)
        assert user.id is not None
        assert user.full_name == "New User"
        assert user.username == "newuser"
        assert user.email == "new@test.com"
        assert user.role == "admin"  # first user becomes admin
        assert user.disabled is False
        assert verify_password("secret123", user.hashed_password)

    async def test_register_duplicate_username(self, auth_service: AuthService):
        request1 = RegisterRequest(
            full_name="User One", username="dupuser", email="first@test.com", password="secret123"
        )
        await auth_service.register(request1)
        request2 = RegisterRequest(
            full_name="User Two", username="dupuser", email="second@test.com", password="secret456"
        )
        with pytest.raises(ConflictException, match="already exists"):
            await auth_service.register(request2)

    async def test_register_duplicate_email(self, auth_service: AuthService):
        request1 = RegisterRequest(
            full_name="User One", username="user1", email="dup@test.com", password="secret123"
        )
        await auth_service.register(request1)
        request2 = RegisterRequest(
            full_name="User Two", username="user2", email="dup@test.com", password="secret456"
        )
        with pytest.raises(ConflictException, match="already exists"):
            await auth_service.register(request2)


class TestAuthenticate:
    async def test_authenticate_valid(self, auth_service: AuthService):
        request = RegisterRequest(
            full_name="Valid User",
            username="validuser", email="valid@test.com", password="mypassword"
        )
        await auth_service.register(request)
        user = await auth_service.authenticate("validuser", "mypassword")
        assert user.username == "validuser"
        assert user.disabled is False

    async def test_authenticate_invalid_password(self, auth_service: AuthService):
        request = RegisterRequest(
            full_name="Pass User",
            username="passuser", email="pass@test.com", password="correctpass"
        )
        await auth_service.register(request)
        with pytest.raises(UnauthorizedException, match="Invalid username or password"):
            await auth_service.authenticate("passuser", "wrongpass")

    async def test_authenticate_nonexistent_user(self, auth_service: AuthService):
        with pytest.raises(UnauthorizedException, match="Invalid username or password"):
            await auth_service.authenticate("nobody", "anypass")


class TestCreateTokens:
    def test_create_tokens(self, auth_service: AuthService):
        user = UserModel(
            id="token-user-id",
            username="tokenuser",
            email="token@test.com",
            hashed_password=hash_password("pass"),
        )
        tokens = auth_service.create_tokens(user)
        assert isinstance(tokens, TokenResponse)
        assert tokens.access_token
        assert tokens.refresh_token
        assert tokens.token_type == "bearer"


class TestRefresh:
    async def test_refresh_access_token(self, auth_service: AuthService, fake_repo):
        user = UserModel(
            id="refresh-user-id",
            username="refreshuser",
            email="refresh@test.com",
            hashed_password=hash_password("pass"),
        )
        created = await fake_repo.create(user)
        initial_tokens = auth_service.create_tokens(created)
        await asyncio.sleep(1)  # ensure different iat timestamp
        new_tokens = await auth_service.refresh_access_token(initial_tokens.refresh_token)
        assert new_tokens.access_token
        assert new_tokens.refresh_token
        assert new_tokens.access_token != initial_tokens.access_token

    async def test_refresh_invalid_token(self, auth_service: AuthService):
        with pytest.raises(UnauthorizedException):
            await auth_service.refresh_access_token("invalid.token.here")


class TestGetCurrentUser:
    async def test_get_current_user_valid(self, fake_repo):
        from fastapi.security import HTTPAuthorizationCredentials

        from backend.api.deps import get_current_user

        user = UserModel(
            id="current-user-id",
            username="currentuser",
            email="current@test.com",
            hashed_password=hash_password("pass"),
        )
        created = await fake_repo.create(user)
        token = create_access_token({"sub": created.id, "role": created.role})
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        result = await get_current_user(credentials=credentials, user_repo=fake_repo)
        assert result.id == created.id
        assert result.username == "currentuser"

    async def test_get_current_user_disabled(self, fake_repo):
        from fastapi.security import HTTPAuthorizationCredentials

        from backend.api.deps import get_current_user

        user = UserModel(
            id="disabled-user-id",
            username="disableduser",
            email="disabled@test.com",
            hashed_password=hash_password("pass"),
            disabled=True,
        )
        created = await fake_repo.create(user)
        token = create_access_token({"sub": created.id, "role": created.role})
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        from backend.core.exceptions import UnauthorizedException

        with pytest.raises(UnauthorizedException, match="disabled"):
            await get_current_user(credentials=credentials, user_repo=fake_repo)
