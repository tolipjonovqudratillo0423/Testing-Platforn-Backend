from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.models.refresh_session import RefreshSession
from app.models.user import User


def utc_now() -> datetime:
    return datetime.now(UTC)


def normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def issue_refresh_session(db: Session, user: User) -> tuple[str, RefreshSession]:
    raw_token = create_refresh_token()
    session = RefreshSession(
        user_id=user.id,
        token_hash=hash_refresh_token(raw_token),
        expires_at=utc_now() + timedelta(days=settings.refresh_token_days),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return raw_token, session


def issue_access_token(user: User) -> str:
    return create_access_token(user.id, user.role)


def rotate_refresh_token(db: Session, raw_token: str) -> tuple[str, str, User] | None:
    token_hash = hash_refresh_token(raw_token)
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == token_hash))
    if session is None:
        return None
    if session.revoked_at is not None:
        return None
    if normalize_utc(session.expires_at) <= utc_now():
        return None

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        return None

    new_raw_token = create_refresh_token()
    now = utc_now()
    session.revoked_at = now
    session.replaced_by_hash = hash_refresh_token(new_raw_token)
    db.add(
        RefreshSession(
            user_id=user.id,
            token_hash=session.replaced_by_hash,
            expires_at=now + timedelta(days=settings.refresh_token_days),
        )
    )
    db.commit()
    return issue_access_token(user), new_raw_token, user


def revoke_refresh_token(db: Session, raw_token: str) -> bool:
    token_hash = hash_refresh_token(raw_token)
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == token_hash))
    if session is None or session.revoked_at is not None:
        return False
    session.revoked_at = utc_now()
    db.commit()
    return True


def change_password(db: Session, user: User, current_password: str, new_password: str) -> bool:
    if not verify_password(current_password, user.password_hash):
        return False
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    db.add(user)
    db.commit()
    db.refresh(user)
    return True
