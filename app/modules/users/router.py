import csv
import io
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import get_db
from app.models.operations import AuditLog
from app.models.user import User, UserRole
from app.modules.auth.dependencies import get_current_user, require_roles

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    school_id: str | None = None
    username: str = Field(min_length=3, max_length=100)
    full_name: str = Field(min_length=1, max_length=200)
    role: UserRole
    temporary_password: str | None = Field(default=None, min_length=12, max_length=200)


class UserUpdate(BaseModel):
    full_name: str | None = None
    role: UserRole | None = None
    is_active: bool | None = None


class CsvImport(BaseModel):
    csv_text: str


@router.get("")
def list_users(search: str | None = None, page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    query = select(User)
    if user.role != UserRole.SUPERADMIN:
        query = query.where(User.school_id == user.school_id)
    if search:
        query = query.where(User.full_name.ilike(f"%{search}%") | User.username.ilike(f"%{search}%"))
    items = db.scalars(query.offset((page - 1) * limit).limit(limit)).all()
    return {"items": [{"id": item.id, "username": item.username, "full_name": item.full_name, "role": item.role, "school_id": item.school_id, "is_active": item.is_active} for item in items], "page": page, "limit": limit}


@router.post("", status_code=201)
def create_user(payload: UserCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    if payload.role in {UserRole.ADMIN, UserRole.SUPERADMIN} and user.role != UserRole.SUPERADMIN:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Admins cannot create privileged roles.", "details": None, "request_id": None})
    if payload.role == UserRole.SUPERADMIN and user.role != UserRole.SUPERADMIN:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only SuperAdmin can create SuperAdmin.", "details": None, "request_id": None})
    school_id = payload.school_id if user.role == UserRole.SUPERADMIN else user.school_id
    if db.scalar(select(User).where(User.username == payload.username)):
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Username already exists.", "details": None, "request_id": None})
    temporary = payload.temporary_password or secrets.token_urlsafe(12)
    item = User(school_id=school_id, username=payload.username, full_name=payload.full_name, role=payload.role, password_hash=hash_password(temporary), is_active=True, must_change_password=True)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "username": item.username, "full_name": item.full_name, "role": item.role, "temporary_password": temporary}


@router.get("/me")
def own_profile(current: User = Depends(get_current_user)):
    return {"id": current.id, "username": current.username, "full_name": current.full_name, "role": current.role, "school_id": current.school_id}


@router.get("/{user_id}")
def get_user(user_id: str, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    item = db.get(User, user_id)
    if item is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "User not found.", "details": None, "request_id": None})
    if current.role == UserRole.STUDENT and current.id != item.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside permitted user scope.", "details": None, "request_id": None})
    if current.role == UserRole.ADMIN and current.school_id != item.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside permitted user scope.", "details": None, "request_id": None})
    if current.role == UserRole.TEACHER and current.school_id != item.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside permitted user scope.", "details": None, "request_id": None})
    return {"id": item.id, "username": item.username, "full_name": item.full_name, "role": item.role, "school_id": item.school_id, "is_active": item.is_active}


@router.patch("/{user_id}")
def update_user(user_id: str, payload: UserUpdate, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    item = db.get(User, user_id)
    if item is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "User not found.", "details": None, "request_id": None})
    if current.role != UserRole.SUPERADMIN and current.school_id != item.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside permitted school.", "details": None, "request_id": None})
    if payload.role in {UserRole.ADMIN, UserRole.SUPERADMIN} and current.role != UserRole.SUPERADMIN:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Admin cannot grant privileged roles.", "details": None, "request_id": None})
    if item.role in {UserRole.ADMIN, UserRole.SUPERADMIN} and current.role != UserRole.SUPERADMIN:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Admin cannot modify privileged accounts.", "details": None, "request_id": None})
    if payload.full_name is not None:
        item.full_name = payload.full_name
    if payload.role is not None:
        item.role = payload.role
    if payload.is_active is not None:
        item.is_active = payload.is_active
    db.commit()
    db.refresh(item)
    return {"id": item.id, "username": item.username, "full_name": item.full_name, "role": item.role, "is_active": item.is_active}


@router.post("/{user_id}/reset-password")
def reset_password(user_id: str, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    item = db.get(User, user_id)
    if item is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "User not found.", "details": None, "request_id": None})
    if current.role != UserRole.SUPERADMIN and current.school_id != item.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})
    if item.role in {UserRole.ADMIN, UserRole.SUPERADMIN} and current.role != UserRole.SUPERADMIN:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Admin cannot reset privileged accounts.", "details": None, "request_id": None})
    temporary = secrets.token_urlsafe(12)
    item.password_hash = hash_password(temporary)
    item.must_change_password = True
    db.add(AuditLog(actor_id=current.id, action="password.reset", resource_type="user", resource_id=item.id, metadata={"admin_generated": True}))
    db.commit()
    return {"user_id": item.id, "temporary_password": temporary, "must_change_password": True}


@router.post("/import-csv")
def import_csv(payload: CsvImport, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    reader = csv.DictReader(io.StringIO(payload.csv_text))
    required = {"username", "full_name"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "CSV requires username and full_name columns.", "details": None, "request_id": None})
    created = []
    for row in reader:
        username = (row.get("username") or "").strip()
        full_name = (row.get("full_name") or "").strip()
        if not username or not full_name:
            continue
        if db.scalar(select(User).where(User.username == username)):
            continue
        temporary = secrets.token_urlsafe(12)
        item = User(
            school_id=current.school_id,
            username=username,
            full_name=full_name,
            role=UserRole.STUDENT,
            password_hash=hash_password(temporary),
            is_active=True,
            must_change_password=True,
        )
        db.add(item)
        db.flush()
        created.append({"id": item.id, "username": username, "temporary_password": temporary})
    db.commit()
    db.add(AuditLog(actor_id=current.id, action="users.import_csv", resource_type="user", resource_id=None, metadata={"created_count": len(created)}))
    db.commit()
    return {"created": created, "count": len(created)}


@router.get("/export/csv")
def export_csv(db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    query = select(User)
    if current.role != UserRole.SUPERADMIN:
        query = query.where(User.school_id == current.school_id)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "username", "full_name", "role", "is_active"])
    for item in db.scalars(query):
        writer.writerow([item.id, item.username, item.full_name, item.role, item.is_active])
    return {"csv_text": output.getvalue()}
