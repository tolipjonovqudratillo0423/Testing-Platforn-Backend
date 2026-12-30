from datetime import UTC, datetime
from secrets import token_urlsafe

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import get_db
from app.models.operations import AuditLog
from app.models.registration import RegistrationRequest, RegistrationStatus
from app.models.user import User, UserRole
from app.modules.auth.dependencies import require_roles

router = APIRouter(prefix="/registration-requests", tags=["registration"])


class RegistrationCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    phone_or_email: str = Field(min_length=3, max_length=200)
    requested_role: str
    school_id: str
    class_id: str | None = None
    notes: str | None = None
    proposed_subject_ids: list[str] = []


class Approval(BaseModel):
    username: str = Field(min_length=3, max_length=100)


class Rejection(BaseModel):
    reason: str | None = None


@router.post("", status_code=201)
def create_request(payload: RegistrationCreate, db: Session = Depends(get_db)):
    if payload.requested_role not in {UserRole.STUDENT, UserRole.TEACHER}:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Requested role is not public-registration eligible.", "details": None, "request_id": None})
    duplicate = db.scalar(
        select(RegistrationRequest).where(
            RegistrationRequest.phone_or_email == payload.phone_or_email,
            RegistrationRequest.school_id == payload.school_id,
            RegistrationRequest.status == RegistrationStatus.PENDING,
        )
    )
    if duplicate:
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "A pending request already exists.", "details": None, "request_id": None})
    item = RegistrationRequest(
        school_id=payload.school_id,
        full_name=payload.full_name,
        phone_or_email=payload.phone_or_email,
        requested_role=payload.requested_role,
        class_id=payload.class_id,
        notes=payload.notes,
        proposed_subject_ids=payload.proposed_subject_ids,
        status=RegistrationStatus.PENDING,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "status": item.status, "requested_role": item.requested_role, "created_at": item.created_at}


@router.get("")
def list_requests(status_filter: str | None = Query(None, alias="status"), db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    query = select(RegistrationRequest)
    if current.role != UserRole.SUPERADMIN:
        query = query.where(RegistrationRequest.school_id == current.school_id)
    if status_filter:
        query = query.where(RegistrationRequest.status == status_filter)
    return [{"id": item.id, "status": item.status, "full_name": item.full_name, "requested_role": item.requested_role, "school_id": item.school_id} for item in db.scalars(query)]


@router.get("/{request_id}")
def get_request(request_id: str, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    item = db.get(RegistrationRequest, request_id)
    if item is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Registration request not found.", "details": None, "request_id": None})
    if current.role != UserRole.SUPERADMIN and current.school_id != item.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})
    return {"id": item.id, "status": item.status, "full_name": item.full_name, "requested_role": item.requested_role, "school_id": item.school_id}


@router.post("/{request_id}/approve")
def approve_request(request_id: str, payload: Approval, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    item = db.get(RegistrationRequest, request_id)
    if item is None or item.status != RegistrationStatus.PENDING:
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Request is unavailable.", "details": None, "request_id": None})
    if current.role != UserRole.SUPERADMIN and current.school_id != item.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})
    if db.scalar(select(User).where(User.username == payload.username)):
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Username already exists.", "details": None, "request_id": None})
    temporary_password = token_urlsafe(12)
    created = User(
        school_id=item.school_id,
        username=payload.username,
        full_name=item.full_name,
        role=item.requested_role,
        password_hash=hash_password(temporary_password),
        must_change_password=True,
        is_active=True,
    )
    db.add(created)
    db.flush()
    item.status = RegistrationStatus.APPROVED
    item.reviewed_by_id = current.id
    item.reviewed_at = datetime.now(UTC)
    db.add(AuditLog(actor_id=current.id, action="registration.approve", resource_type="registration_request", resource_id=item.id, metadata={"requested_role": item.requested_role, "created_user_id": created.id}))
    db.commit()
    db.refresh(created)
    return {"id": item.id, "status": item.status, "created_user_id": created.id, "temporary_password": temporary_password}


@router.post("/{request_id}/reject")
def reject_request(request_id: str, payload: Rejection, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    item = db.get(RegistrationRequest, request_id)
    if item is None or item.status != RegistrationStatus.PENDING:
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Request is unavailable.", "details": None, "request_id": None})
    if current.role != UserRole.SUPERADMIN and current.school_id != item.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})
    item.status = RegistrationStatus.REJECTED
    item.reviewed_by_id = current.id
    item.reviewed_at = datetime.now(UTC)
    item.review_reason = payload.reason
    db.add(AuditLog(actor_id=current.id, action="registration.reject", resource_type="registration_request", resource_id=item.id, metadata={"reason": payload.reason}))
    db.commit()
    return {"id": item.id, "status": item.status}
