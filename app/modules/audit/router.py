from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.operations import AuditLog
from app.models.user import User, UserRole
from app.modules.auth.dependencies import require_roles

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/logs")
def audit_logs(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    query = select(AuditLog).order_by(AuditLog.created_at.desc())
    items = db.scalars(query.offset((page - 1) * limit).limit(limit)).all()
    return {"items": [{"id": item.id, "actor_id": item.actor_id, "action": item.action, "resource_type": item.resource_type, "resource_id": item.resource_id, "metadata": item.metadata_, "created_at": item.created_at} for item in items], "page": page, "limit": limit}
