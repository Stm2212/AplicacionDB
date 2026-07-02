import pytest
from fastapi import HTTPException, Request
from httpx import AsyncClient

from backend.api.deps import get_auth_service, get_current_user
from backend.core.security import create_access_token, decode_token, hash_password
from backend.domain.models import UserModel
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
        if not user:
            return None
        for key, value in data.items():
            if hasattr(user, key) and key not in ("id", "created_at"):
                setattr(user, key, value)
        return user

    async def delete(self, user_id: str) -> bool:
        if user_id not in self._users:
            return False
        del self._users[user_id]
        return True


@pytest.fixture
def fake_repo():
    return FakeUserRepo()


@pytest.fixture(autouse=True)
def override_auth_deps(fake_repo):
    auth_service = AuthService(fake_repo)
    app = __import__("backend.main", fromlist=["app"]).app

    async def mock_get_current_user(request: Request) -> UserModel:
        auth = request.headers.get("Authorization")
        if not auth or not auth.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Not authenticated")
        token = auth.split(" ", 1)[1]
        payload = decode_token(token)
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        user = await fake_repo.find_by_id(user_id)
        if not user or user.disabled:
            raise HTTPException(status_code=401, detail="User not found or disabled")
        return user

    overrides = {
        get_auth_service: lambda: auth_service,
        get_current_user: mock_get_current_user,
    }
    app.dependency_overrides.update(overrides)
    yield
    app.dependency_overrides.clear()


class TestRegisterEndpoint:
    async def test_register_endpoint(self, client: AsyncClient):
        payload = {
            "full_name": "New User",
            "username": "newuser",
            "email": "newuser@test.com",
            "password": "testpass123",
        }
        response = await client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"

    async def test_register_duplicate(self, client: AsyncClient, fake_repo):
        from backend.domain.models import UserModel

        await fake_repo.create(
            UserModel(
                full_name="Dup User",
                username="dupuser",
                email="dup@test.com",
                hashed_password=hash_password("pass"),
            )
        )
        payload = {
            "full_name": "Dup User",
            "username": "dupuser",
            "email": "dup@test.com",
            "password": "testpass123",
        }
        response = await client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 409
        assert "already exists" in response.text


class TestLoginEndpoint:
    async def test_login_endpoint(self, client: AsyncClient, fake_repo):
        await fake_repo.create(
            UserModel(
                username="loginuser",
                email="login@test.com",
                hashed_password=hash_password("correctpass"),
            )
        )
        payload = {"username": "loginuser", "password": "correctpass"}
        response = await client.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data

    async def test_login_invalid(self, client: AsyncClient):
        payload = {"username": "nobody", "password": "wrongpass"}
        response = await client.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 401


class TestMeEndpoint:
    async def test_me_endpoint(self, client: AsyncClient, fake_repo):
        user = await fake_repo.create(
            UserModel(
                username="meuser",
                email="me@test.com",
                hashed_password=hash_password("pass"),
                role="admin",
            )
        )
        token = create_access_token({"sub": user.id, "role": user.role})
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.get("/api/v1/auth/me", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["username"] == "meuser"
        assert data["email"] == "me@test.com"

    async def test_me_unauthorized(self, client: AsyncClient):
        response = await client.get("/api/v1/auth/me")
        assert response.status_code == 401


class TestRefreshEndpoint:
    async def test_refresh_endpoint(self, client: AsyncClient, fake_repo):
        from backend.core.security import create_refresh_token

        user = await fake_repo.create(
            UserModel(
                username="refreshuser",
                email="refresh@test.com",
                hashed_password=hash_password("pass"),
            )
        )
        refresh_token = create_refresh_token({"sub": user.id, "role": user.role})
        payload = {"refresh_token": refresh_token}
        response = await client.post("/api/v1/auth/refresh", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data

    async def test_refresh_endpoint_uses_cookie(self, client: AsyncClient, fake_repo):
        from backend.core.security import create_refresh_token

        user = await fake_repo.create(
            UserModel(
                username="cookieuser",
                email="cookie@test.com",
                hashed_password=hash_password("pass"),
            )
        )
        refresh_token = create_refresh_token({"sub": user.id, "role": user.role})
        response = await client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": refresh_token},
        )
        assert response.status_code == 200
        assert "access_token" in response.cookies

    async def test_logout_clears_cookies(self, client: AsyncClient):
        response = await client.post("/api/v1/auth/logout")
        assert response.status_code == 200
        assert "access_token" in response.headers.get("set-cookie", "")


class TestUpdateProfileEndpoint:
    async def test_update_profile(self, client: AsyncClient, fake_repo):
        user = await fake_repo.create(
            UserModel(
                username="upduser",
                email="upd@test.com",
                hashed_password=hash_password("pass"),
                role="viewer",
            )
        )
        token = create_access_token({"sub": user.id, "role": user.role})
        headers = {"Authorization": f"Bearer {token}"}
        body = {"full_name": "Updated Name"}
        response = await client.put("/api/v1/auth/me", json=body, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["full_name"] == "Updated Name"

    async def test_update_profile_empty_body(self, client: AsyncClient, fake_repo):
        user = await fake_repo.create(
            UserModel(
                username="nochang",
                email="nochang@test.com",
                hashed_password=hash_password("pass"),
            )
        )
        token = create_access_token({"sub": user.id, "role": user.role})
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.put("/api/v1/auth/me", json={}, headers=headers)
        assert response.status_code == 400

    async def test_update_profile_conflict_username(self, client: AsyncClient, fake_repo):
        await fake_repo.create(
            UserModel(
                username="existing",
                email="existing@test.com",
                hashed_password=hash_password("pass"),
            )
        )
        user2 = await fake_repo.create(
            UserModel(
                username="other",
                email="other@test.com",
                hashed_password=hash_password("pass"),
            )
        )
        token = create_access_token({"sub": user2.id, "role": user2.role})
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.put(
            "/api/v1/auth/me", json={"username": "existing"}, headers=headers
        )
        assert response.status_code == 409

    async def test_update_profile_unauthorized(self, client: AsyncClient):
        response = await client.put("/api/v1/auth/me", json={"full_name": "X"})
        assert response.status_code == 401


class TestChangePasswordEndpoint:
    async def test_change_password(self, client: AsyncClient, fake_repo):
        user = await fake_repo.create(
            UserModel(
                username="changepass",
                email="changepass@test.com",
                hashed_password=hash_password("oldpass"),
            )
        )
        token = create_access_token({"sub": user.id, "role": user.role})
        headers = {"Authorization": f"Bearer {token}"}
        body = {"current_password": "oldpass", "new_password": "newpass123"}
        response = await client.post("/api/v1/auth/change-password", json=body, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["message"] == "Password changed successfully"

    async def test_change_password_wrong_current(self, client: AsyncClient, fake_repo):
        user = await fake_repo.create(
            UserModel(
                username="wrongpass",
                email="wrongpass@test.com",
                hashed_password=hash_password("realpass"),
            )
        )
        token = create_access_token({"sub": user.id, "role": user.role})
        headers = {"Authorization": f"Bearer {token}"}
        body = {"current_password": "notreal", "new_password": "newpass123"}
        response = await client.post("/api/v1/auth/change-password", json=body, headers=headers)
        assert response.status_code == 401

    async def test_change_password_unauthorized(self, client: AsyncClient):
        body = {"current_password": "x", "new_password": "y" * 6}
        response = await client.post("/api/v1/auth/change-password", json=body)
        assert response.status_code == 401


class TestDeleteAccountEndpoint:
    async def test_delete_account(self, client: AsyncClient, fake_repo):
        user = await fake_repo.create(
            UserModel(
                username="deluser",
                email="del@test.com",
                hashed_password=hash_password("pass"),
            )
        )
        token = create_access_token({"sub": user.id, "role": user.role})
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.delete("/api/v1/auth/me", headers=headers)
        assert response.status_code == 200
        assert response.json()["message"] == "Account deleted successfully"
        assert await fake_repo.find_by_id(user.id) is None

    async def test_delete_account_unauthorized(self, client: AsyncClient):
        response = await client.delete("/api/v1/auth/me")
        assert response.status_code == 401
