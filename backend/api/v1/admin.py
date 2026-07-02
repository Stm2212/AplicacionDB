from fastapi import APIRouter, Depends

from backend.api.deps import (
    get_admin_service,
    get_company_info_repo,
    get_data_service,
    get_user_repo,
    require_admin,
    require_super_admin,
)
from backend.core.exceptions import BadRequestException
from backend.core.roles import is_super_admin as _is_super_admin
from backend.domain.models import UserModel
from backend.domain.schemas import (
    CompanyInfoResponse,
    CompanyInfoUpdate,
    CreateUserByAdmin,
    MessageResponse,
    PurgeRequest,
    UpdateUserByAdmin,
    UserResponse,
)
from backend.domain.services.admin_service import AdminService
from backend.domain.services.data_service import DataService
from backend.infrastructure.repositories.company_info_repository import (
    CompanyInfoRepository,
)
from backend.infrastructure.repositories.user_repository import UserRepository

router = APIRouter(tags=["admin"])


@router.post("/admin/purge", response_model=MessageResponse)
async def purge_data(
    request: PurgeRequest,
    data_service: DataService = Depends(get_data_service),
    admin: UserModel = Depends(require_admin),
):
    deleted = await data_service.purge_data(
        keep_last=request.keep_last,
        sensor_id=request.sensor_id,
        start_date=request.start_date,
        end_date=request.end_date,
    )
    return MessageResponse(
        message=f"Purged {deleted} records (kept last {request.keep_last})",
    )


@router.get("/admin/users", response_model=list[UserResponse])
async def list_users(
    admin: UserModel = Depends(require_admin),
    user_repo: UserRepository = Depends(get_user_repo),
):
    users = await user_repo.list_all()
    return [
        UserResponse(
            id=u.id,
            full_name=u.full_name,
            username=u.username,
            email=u.email,
            role=u.role,
            disabled=u.disabled,
            created_at=u.created_at,
        )
        for u in users
    ]


@router.get("/admin/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: str,
    admin: UserModel = Depends(require_admin),
    admin_service: AdminService = Depends(get_admin_service),
):
    return await admin_service.get_user(user_id)


@router.post("/admin/users", response_model=UserResponse)
async def create_user(
    body: CreateUserByAdmin,
    admin: UserModel = Depends(require_admin),
    admin_service: AdminService = Depends(get_admin_service),
):
    return await admin_service.create_user(body, admin)


@router.put("/admin/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: str,
    body: UpdateUserByAdmin,
    admin: UserModel = Depends(require_admin),
    admin_service: AdminService = Depends(get_admin_service),
):
    target = await admin_service.get_user(user_id)
    if _is_super_admin(target.role) and not _is_super_admin(admin.role):
        raise BadRequestException("Cannot modify a super admin")
    return await admin_service.update_user(user_id, body, admin)


@router.post("/admin/users/{user_id}/disable", response_model=UserResponse)
async def disable_user(
    user_id: str,
    admin: UserModel = Depends(require_admin),
    admin_service: AdminService = Depends(get_admin_service),
):
    if admin.id and admin.id == user_id:
        raise BadRequestException("Cannot disable your own account")
    target = await admin_service.get_user(user_id)
    if _is_super_admin(target.role) and not _is_super_admin(admin.role):
        raise BadRequestException("Cannot disable a super admin")
    return await admin_service.disable_user(user_id)


@router.delete("/admin/users/{user_id}", response_model=MessageResponse)
async def delete_user(
    user_id: str,
    admin: UserModel = Depends(require_super_admin),
    admin_service: AdminService = Depends(get_admin_service),
):
    user = await admin_service.get_user(user_id)
    if user.id == admin.id:
        raise BadRequestException("Cannot delete your own account")
    await admin_service.delete_user(user_id)
    return MessageResponse(message=f"User '{user_id}' deleted")


@router.get("/admin/company-info", response_model=CompanyInfoResponse)
async def get_company_info(
    admin: UserModel = Depends(require_admin),
    repo: CompanyInfoRepository = Depends(get_company_info_repo),
):
    info = await repo.get()
    if info is None:
        return CompanyInfoResponse(
            address="Cochabamba 1422",
            manager="Ing. Petroff",
            branch="San Cristobal",
            company_name="DesingTools",
        )
    return CompanyInfoResponse(
        address=info.address,
        manager=info.manager,
        branch=info.branch,
        company_name=info.company_name,
        updated_at=info.updated_at,
        updated_by=info.updated_by,
    )


@router.put("/admin/company-info", response_model=CompanyInfoResponse)
async def update_company_info(
    body: CompanyInfoUpdate,
    admin: UserModel = Depends(require_admin),
    repo: CompanyInfoRepository = Depends(get_company_info_repo),
):
    data = body.model_dump(exclude_unset=True)
    if not data:
        raise BadRequestException("No fields to update")
    info = await repo.upsert(data, admin.id)
    return CompanyInfoResponse(
        address=info.address,
        manager=info.manager,
        branch=info.branch,
        company_name=info.company_name,
        updated_at=info.updated_at,
        updated_by=info.updated_by,
    )
