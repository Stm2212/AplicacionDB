import pytest
from httpx import AsyncClient

from backend.api.deps import (
    get_admin_service,
    get_current_user,
    get_data_service,
    get_user_repo,
)
from backend.core.security import create_access_token, hash_password
from backend.domain.models import UserModel
from backend.domain.services.admin_service import AdminService


class FakeUserRepo:
    def __init__(self):
        self._users: dict[str, UserModel] = {}
        self._next_id = 1

    async def list_all(self) -> list[UserModel]:
        return list(self._users.values())

    async def create(self, user: UserModel) -> UserModel:
        uid = f"user-{self._next_id}"
        self._next_id += 1
        user.id = uid
        self._users[uid] = user
        return user

    async def find_by_id(self, user_id: str) -> UserModel | None:
        return self._users.get(user_id)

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

    async def update(self, user_id: str, data: dict) -> UserModel | None:
        user = self._users.get(user_id)
        if user:
            for k, v in data.items():
                setattr(user, k, v)
        return user

    async def delete(self, user_id: str) -> bool:
        if user_id in self._users:
            del self._users[user_id]
            return True
        return False


@pytest.fixture
def user_repo():
    return FakeUserRepo()


@pytest.fixture
def admin_user():
    return UserModel(
        id="admin-test-id",
        username="admin",
        email="admin@test.com",
        hashed_password=hash_password("pass"),
        role="admin",
        disabled=False,
    )


@pytest.fixture
def super_admin_user():
    return UserModel(
        id="super-admin-test-id",
        username="superadmin",
        email="superadmin@test.com",
        hashed_password=hash_password("pass"),
        role="super_admin",
        disabled=False,
    )


@pytest.fixture
def viewer_user():
    return UserModel(
        id="viewer-test-id",
        username="viewer",
        email="viewer@test.com",
        hashed_password=hash_password("pass"),
        role="viewer",
        disabled=False,
    )


@pytest.fixture(autouse=True)
def override_admin_deps(user_repo):
    from backend.main import app

    admin_service = AdminService(user_repo)

    overrides = {
        get_admin_service: lambda: admin_service,
        get_user_repo: lambda: user_repo,
    }
    app.dependency_overrides.update(overrides)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def admin_auth(admin_user):
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield


@pytest.fixture
def super_admin_auth(super_admin_user):
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: super_admin_user
    yield


@pytest.fixture
def viewer_auth(viewer_user):
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: viewer_user
    yield


@pytest.fixture
def admin_headers(admin_user):
    token = create_access_token({"sub": admin_user.id, "role": admin_user.role})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def super_admin_headers(super_admin_user):
    token = create_access_token({
        "sub": super_admin_user.id, "role": super_admin_user.role
    })
    return {"Authorization": f"Bearer {token}"}


class FakeDataService:
    async def purge_data(self, **kwargs) -> int:
        return 3


@pytest.fixture
def mock_data_service():
    from backend.main import app

    app.dependency_overrides[get_data_service] = lambda: FakeDataService()
    yield


class TestPurgeEndpoint:
    async def test_purge_requires_admin(self, client: AsyncClient, viewer_auth):
        response = await client.post(
            "/api/v1/admin/purge", json={"keep_last": 5}
        )
        assert response.status_code == 403

    async def test_purge_as_admin(
        self, client: AsyncClient, admin_headers, admin_auth, mock_data_service,
    ):
        response = await client.post(
            "/api/v1/admin/purge",
            json={"keep_last": 5},
            headers=admin_headers,
        )
        assert response.status_code == 200


class TestListUsers:
    async def test_list_users_requires_admin(
        self, client: AsyncClient, viewer_auth
    ):
        response = await client.get("/api/v1/admin/users")
        assert response.status_code == 403

    async def test_list_users_as_admin(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        await user_repo.create(UserModel(
            username="u1", email="u1@test.com",
            hashed_password="h", role="viewer",
        ))
        await user_repo.create(UserModel(
            username="u2", email="u2@test.com",
            hashed_password="h", role="operator",
        ))
        response = await client.get(
            "/api/v1/admin/users", headers=admin_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 2
        usernames = {u["username"] for u in data}
        assert "u1" in usernames
        assert "u2" in usernames


class TestGetUser:
    async def test_get_user_by_id(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        u = await user_repo.create(UserModel(
            username="target", email="t@test.com",
            hashed_password="h", role="viewer",
        ))
        response = await client.get(
            f"/api/v1/admin/users/{u.id}", headers=admin_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert data["username"] == "target"

    async def test_get_user_not_found(
        self, client: AsyncClient, admin_headers, admin_auth
    ):
        response = await client.get(
            "/api/v1/admin/users/nonexistent", headers=admin_headers
        )
        assert response.status_code == 404


class TestCreateUser:
    async def test_create_user_as_admin(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        payload = {
            "full_name": "New User", "username": "newbie", "email": "newbie@test.com",
            "password": "pass123", "role": "operator",
        }
        response = await client.post(
            "/api/v1/admin/users", json=payload, headers=admin_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert data["username"] == "newbie"
        assert data["role"] == "operator"
        assert data["disabled"] is False

    async def test_create_user_invalid_role(
        self, client: AsyncClient, admin_headers, admin_auth
    ):
        payload = {
            "full_name": "Bad User", "username": "bad", "email": "bad@test.com",
            "password": "pass123", "role": "god",
        }
        response = await client.post(
            "/api/v1/admin/users", json=payload, headers=admin_headers
        )
        assert response.status_code == 422

    async def test_create_user_duplicate(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        await user_repo.create(UserModel(
            full_name="Dup User", username="dup", email="dup@test.com", hashed_password="h"
        ))
        payload = {
            "full_name": "Dup User", "username": "dup", "email": "dup2@test.com",
            "password": "pass123", "role": "viewer",
        }
        response = await client.post(
            "/api/v1/admin/users", json=payload, headers=admin_headers
        )
        assert response.status_code == 409


class TestUpdateUser:
    async def test_update_user_role(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        u = await user_repo.create(UserModel(
            username="changeme", email="c@test.com",
            hashed_password="h", role="viewer",
        ))
        payload = {"role": "operator"}
        response = await client.put(
            f"/api/v1/admin/users/{u.id}",
            json=payload,
            headers=admin_headers,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["role"] == "operator"

    async def test_update_user_invalid_role(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        u = await user_repo.create(UserModel(
            username="badrole", email="b@test.com",
            hashed_password="h", role="viewer",
        ))
        payload = {"role": "hacker"}
        response = await client.put(
            f"/api/v1/admin/users/{u.id}",
            json=payload,
            headers=admin_headers,
        )
        assert response.status_code == 422

    async def test_update_user_not_found(
        self, client: AsyncClient, admin_headers, admin_auth
    ):
        response = await client.put(
            "/api/v1/admin/users/nonexistent",
            json={"role": "admin"},
            headers=admin_headers,
        )
        assert response.status_code == 404


class TestDisableUser:
    async def test_disable_user(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        u = await user_repo.create(UserModel(
            username="tobedisabled", email="d@test.com",
            hashed_password="h", role="viewer",
        ))
        response = await client.post(
            f"/api/v1/admin/users/{u.id}/disable", headers=admin_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert data["disabled"] is True

    async def test_disable_not_found(
        self, client: AsyncClient, admin_headers, admin_auth
    ):
        response = await client.post(
            "/api/v1/admin/users/nonexistent/disable",
            headers=admin_headers,
        )
        assert response.status_code == 404


class TestDeleteUser:
    async def test_delete_requires_super_admin(
        self, client: AsyncClient, user_repo, admin_headers, admin_auth
    ):
        u = await user_repo.create(UserModel(
            username="victim", email="v@test.com", hashed_password="h"
        ))
        response = await client.delete(
            f"/api/v1/admin/users/{u.id}", headers=admin_headers
        )
        assert response.status_code == 403

    async def test_delete_as_super_admin(
        self, client: AsyncClient, user_repo,
        super_admin_headers, super_admin_auth
    ):
        u = await user_repo.create(UserModel(
            username="victim", email="v@test.com", hashed_password="h"
        ))
        response = await client.delete(
            f"/api/v1/admin/users/{u.id}",
            headers=super_admin_headers,
        )
        assert response.status_code == 200
        data = response.json()
        assert "deleted" in data["message"]

    async def test_delete_not_found(
        self, client: AsyncClient,
        super_admin_headers, super_admin_auth
    ):
        response = await client.delete(
            "/api/v1/admin/users/nonexistent",
            headers=super_admin_headers,
        )
        assert response.status_code == 404
