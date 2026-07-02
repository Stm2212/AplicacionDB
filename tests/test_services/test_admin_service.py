import pytest

from backend.core.exceptions import ConflictException, NotFoundException
from backend.core.roles import ROLE_ADMIN, ROLE_SUPER_ADMIN
from backend.domain.models import UserModel
from backend.domain.schemas import CreateUserByAdmin, UpdateUserByAdmin
from backend.domain.services.admin_service import AdminService


class FakeUserRepo:
    def __init__(self):
        self._users: dict[str, UserModel] = {}
        self._next_id = 1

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

    async def list_all(self) -> list[UserModel]:
        return list(self._users.values())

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
def fake_repo():
    return FakeUserRepo()


@pytest.fixture
def admin_service(fake_repo):
    return AdminService(fake_repo)


class TestListUsers:
    async def test_list_users_empty(self, admin_service: AdminService):
        users = await admin_service.list_users()
        assert users == []

    async def test_list_users_with_data(
        self, admin_service: AdminService, fake_repo
    ):
        await fake_repo.create(UserModel(
            username="a", email="a@test.com", hashed_password="h"
        ))
        await fake_repo.create(UserModel(
            username="b", email="b@test.com", hashed_password="h"
        ))
        users = await admin_service.list_users()
        assert len(users) == 2


class TestGetUser:
    async def test_get_user_found(
        self, admin_service: AdminService, fake_repo
    ):
        u = await fake_repo.create(UserModel(
            username="target", email="t@test.com", hashed_password="h"
        ))
        result = await admin_service.get_user(u.id)
        assert result.id == u.id
        assert result.username == "target"

    async def test_get_user_not_found(self, admin_service: AdminService):
        with pytest.raises(NotFoundException):
            await admin_service.get_user("nonexistent")


class TestCreateUser:
    async def test_create_user(self, admin_service: AdminService):
        current_user = UserModel(
            id="super", username="super", email="super@test.com",
            hashed_password="h", role=ROLE_SUPER_ADMIN,
        )
        request = CreateUserByAdmin(
            full_name="New User", username="new", email="new@test.com",
            password="pass123", role="operator",
        )
        user = await admin_service.create_user(request, current_user)
        assert user.username == "new"
        assert user.email == "new@test.com"
        assert user.role == "operator"
        assert user.disabled is False
        assert user.id is not None

    async def test_create_duplicate_username(
        self, admin_service: AdminService, fake_repo
    ):
        current_user = UserModel(
            id="super", username="super", email="super@test.com",
            hashed_password="h", role=ROLE_SUPER_ADMIN,
        )
        await fake_repo.create(UserModel(
            username="dup", email="other@test.com", hashed_password="h"
        ))
        request = CreateUserByAdmin(
            full_name="Dup User", username="dup", email="new@test.com", password="pass123"
        )
        with pytest.raises(ConflictException):
            await admin_service.create_user(request, current_user)

    async def test_create_duplicate_email(
        self, admin_service: AdminService, fake_repo
    ):
        current_user = UserModel(
            id="super", username="super", email="super@test.com",
            hashed_password="h", role=ROLE_SUPER_ADMIN,
        )
        await fake_repo.create(UserModel(
            username="other", email="dup@test.com", hashed_password="h"
        ))
        request = CreateUserByAdmin(
            full_name="New User", username="new", email="dup@test.com", password="pass123"
        )
        with pytest.raises(ConflictException):
            await admin_service.create_user(request, current_user)


class TestUpdateUser:
    async def test_update_role(
        self, admin_service: AdminService, fake_repo
    ):
        current_user = UserModel(
            id="super", username="super", email="super@test.com",
            hashed_password="h", role=ROLE_SUPER_ADMIN,
        )
        u = await fake_repo.create(UserModel(
            username="changeme", email="c@test.com",
            hashed_password="h", role="viewer",
        ))
        request = UpdateUserByAdmin(role="operator")
        result = await admin_service.update_user(u.id, request, current_user)
        assert result.role == "operator"

    async def test_update_not_found(self, admin_service: AdminService):
        current_user = UserModel(
            id="super", username="super", email="super@test.com",
            hashed_password="h", role=ROLE_SUPER_ADMIN,
        )
        request = UpdateUserByAdmin(role="admin")
        with pytest.raises(NotFoundException):
            await admin_service.update_user("nonexistent", request, current_user)


class TestDisableUser:
    async def test_disable_user(
        self, admin_service: AdminService, fake_repo
    ):
        u = await fake_repo.create(UserModel(
            username="tobedisabled",
            email="d@test.com",
            hashed_password="h",
        ))
        result = await admin_service.disable_user(u.id)
        assert result.disabled is True

    async def test_disable_not_found(self, admin_service: AdminService):
        with pytest.raises(NotFoundException):
            await admin_service.disable_user("nonexistent")


class TestDeleteUser:
    async def test_delete_user(
        self, admin_service: AdminService, fake_repo
    ):
        u = await fake_repo.create(UserModel(
            username="tobedeleted",
            email="del@test.com",
            hashed_password="h",
        ))
        await admin_service.delete_user(u.id)
        result = await fake_repo.find_by_id(u.id)
        assert result is None

    async def test_delete_not_found(self, admin_service: AdminService):
        with pytest.raises(NotFoundException):
            await admin_service.delete_user("nonexistent")
