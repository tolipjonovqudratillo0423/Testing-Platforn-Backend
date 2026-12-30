import time

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    LoginRequest,
    LoginResponse,
    LoginUser,
    RefreshRequest,
    RefreshResponse,
    UserProfile,
)
from app.modules.auth.service import (
    authenticate_user,
    change_password,
    issue_access_token,
    issue_refresh_session,
    revoke_refresh_token,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
login_attempts: dict[str, list[float]] = {}


def error_response(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message, "details": None, "request_id": None},
    )


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse:
    now = time.monotonic()
    recent = [timestamp for timestamp in login_attempts.get(payload.username, []) if now - timestamp < 60]
    if len(recent) >= 10:
        raise error_response(
            "RATE_LIMITED",
            "Too many login attempts. Try again later.",
            status.HTTP_429_TOO_MANY_REQUESTS,
        )
    recent.append(now)
    login_attempts[payload.username] = recent
    user = authenticate_user(db, payload.username, payload.password)
    if user is None:
        raise error_response(
            "INVALID_CREDENTIALS",
            "Username or password is incorrect.",
            status.HTTP_401_UNAUTHORIZED,
        )
    login_attempts.pop(payload.username, None)

    refresh_token, _ = issue_refresh_session(db, user)
    response.set_cookie(
        "refresh_token",
        refresh_token,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="lax",
        max_age=settings.refresh_token_days * 24 * 60 * 60,
    )
    return LoginResponse(
        access_token=issue_access_token(user),
        expires_in=settings.access_token_minutes * 60,
        refresh_token=refresh_token,
        user=LoginUser(
            id=user.id,
            username=user.username,
            full_name=user.full_name,
            role=user.role,
            school_id=user.school_id,
            must_change_password=user.must_change_password,
        ),
    )


@router.post("/refresh", response_model=RefreshResponse)
def refresh(
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
    refresh_cookie: str | None = Cookie(default=None, alias="refresh_token"),
) -> RefreshResponse:
    raw_token = (payload.refresh_token if payload else None) or refresh_cookie
    if not raw_token:
        raise error_response(
            "UNAUTHORIZED", "A refresh token is required.", status.HTTP_401_UNAUTHORIZED
        )

    rotated = rotate_refresh_token(db, raw_token)
    if rotated is None:
        raise error_response(
            "TOKEN_EXPIRED",
            "The refresh token is invalid or expired.",
            status.HTTP_401_UNAUTHORIZED,
        )
    access_token, new_refresh_token, _ = rotated
    if response is not None:
        response.set_cookie(
            "refresh_token",
            new_refresh_token,
            httponly=True,
            secure=settings.refresh_cookie_secure,
            samesite="lax",
            max_age=settings.refresh_token_days * 24 * 60 * 60,
        )
    return RefreshResponse(
        access_token=access_token,
        expires_in=settings.access_token_minutes * 60,
        refresh_token=new_refresh_token,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
    refresh_cookie: str | None = Cookie(default=None, alias="refresh_token"),
) -> None:
    raw_token = (payload.refresh_token if payload else None) or refresh_cookie
    if raw_token:
        revoke_refresh_token(db, raw_token)
    response.delete_cookie("refresh_token")


@router.get("/me", response_model=UserProfile)
def me(current_user: User = Depends(get_current_user)) -> UserProfile:
    return UserProfile(
        id=current_user.id,
        username=current_user.username,
        full_name=current_user.full_name,
        role=current_user.role,
        school_id=current_user.school_id,
        must_change_password=current_user.must_change_password,
    )


@router.post("/change-password", response_model=ChangePasswordResponse)
def change_password_endpoint(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ChangePasswordResponse:
    changed = change_password(
        db,
        current_user,
        payload.current_password,
        payload.new_password,
    )
    if not changed:
        raise error_response(
            "INVALID_CREDENTIALS",
            "The current password is incorrect.",
            status.HTTP_400_BAD_REQUEST,
        )
    return ChangePasswordResponse(
        message="Password updated successfully.",
        must_change_password=False,
    )
