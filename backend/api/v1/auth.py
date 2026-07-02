from fastapi import APIRouter, Cookie, Depends, Request, Response

from backend.api.deps import get_auth_service, get_current_user
from backend.core.config import settings
from backend.core.exceptions import UnauthorizedException
from backend.domain.models import UserModel
from backend.domain.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserResponse,
)
from backend.domain.services.auth_service import AuthService

router = APIRouter(tags=["auth"])


def _set_token_cookies(response: Response, tokens: TokenResponse) -> None:
    response.set_cookie(
        key="access_token",
        value=tokens.access_token,
        httponly=True,
        samesite="lax",
        secure=not settings.DEBUG,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    if tokens.refresh_token:
        response.set_cookie(
            key="refresh_token",
            value=tokens.refresh_token,
            httponly=True,
            samesite="lax",
            secure=not settings.DEBUG,
            max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
            path="/api/v1/auth/refresh",
        )


def _clear_token_cookies(response: Response) -> None:
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/api/v1/auth/refresh")


@router.post("/auth/register", response_model=TokenResponse)
async def register(
    request: Request,
    body: RegisterRequest,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
):
    user = await auth_service.register(body)
    tokens = auth_service.create_tokens(user)
    _set_token_cookies(response, tokens)
    return tokens


@router.post("/auth/login", response_model=TokenResponse)
async def login(
    request: Request,
    body: LoginRequest,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
):
    user = await auth_service.authenticate(body.username, body.password)
    tokens = auth_service.create_tokens(user)
    _set_token_cookies(response, tokens)
    return tokens


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = None,
    refresh_token: str | None = Cookie(default=None),
    auth_service: AuthService = Depends(get_auth_service),
):
    token = body.refresh_token if body else refresh_token
    if not token:
        raise UnauthorizedException("Refresh token is required")
    tokens = await auth_service.refresh_access_token(token)
    _set_token_cookies(response, tokens)
    return tokens


@router.post("/auth/logout")
async def logout(
    response: Response,
):
    _clear_token_cookies(response)
    return {"message": "Logged out"}


@router.get("/auth/me", response_model=UserResponse)
async def get_me(
    current_user: UserModel = Depends(get_current_user),
):
    return current_user


@router.put("/auth/me", response_model=UserResponse)
async def update_profile(
    body: UpdateProfileRequest,
    current_user: UserModel = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
):
    return await auth_service.update_profile(current_user.id, body)


@router.post("/auth/change-password", response_model=MessageResponse)
async def change_password(
    body: ChangePasswordRequest,
    current_user: UserModel = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
):
    await auth_service.change_password(current_user.id, body.current_password, body.new_password)
    return MessageResponse(message="Password changed successfully")


@router.delete("/auth/me", response_model=MessageResponse)
async def delete_account(
    current_user: UserModel = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
):
    await auth_service.delete_account(current_user.id)
    return MessageResponse(message="Account deleted successfully")
