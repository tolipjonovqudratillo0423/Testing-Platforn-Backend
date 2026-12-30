import html

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.examination import Exam
from app.models.operations import PlatformSetting
from app.models.school import School
from app.models.user import User, UserRole
from app.modules.auth.dependencies import require_roles

router = APIRouter(tags=["platform"])


class SettingUpdate(BaseModel):
    value: dict


@router.get("/public/settings")
def public_settings(db: Session = Depends(get_db)):
    keys = {"platform_name", "public_description", "footer", "statistic_visibility"}
    items = db.scalars(select(PlatformSetting).where(PlatformSetting.key.in_(keys))).all()
    safe = {}
    for item in items:
        value = dict(item.value)
        for key, val in list(value.items()):
            if isinstance(val, str):
                value[key] = html.escape(val)
        safe[item.key] = value
    return safe


@router.put("/settings/{key}")
def update_setting(key: str, payload: SettingUpdate, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.SUPERADMIN))):
    item = db.scalar(select(PlatformSetting).where(PlatformSetting.key == key))
    if item is None:
        item = PlatformSetting(key=key, value=payload.value)
    else:
        item.value = payload.value
    db.add(item)
    db.commit()
    return {"key": key, "value": payload.value}


@router.get("/public/stats")
def public_stats(db: Session = Depends(get_db)):
    users = db.query(User).count()
    schools = db.query(School).count()
    exams = db.query(Exam).count()
    return {"students": users, "schools": schools, "exams": exams, "demo": False}
