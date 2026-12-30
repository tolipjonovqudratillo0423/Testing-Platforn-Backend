from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.academic import StudentEnrollment, TeacherAssignment
from app.models.attempt import ExamAttempt
from app.models.examination import Exam, ExamAssignment
from app.models.operations import AttemptEvent
from app.models.user import User, UserRole
from app.modules.auth.dependencies import require_roles

router = APIRouter(prefix="/exams", tags=["monitoring"])


class Heartbeat(BaseModel):
    connection_status: str = "connected"


@router.get("/{exam_id}/monitoring")
def monitor_exam(exam_id: str, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))):
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Exam not found.", "details": None, "request_id": None})
    if current.role == UserRole.ADMIN and current.school_id != exam.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})
    assigned_class_ids = [item.class_id for item in db.scalars(select(ExamAssignment).where(ExamAssignment.exam_id == exam_id))]
    assigned_student_ids = {item.student_id for item in db.scalars(select(StudentEnrollment).where(StudentEnrollment.class_id.in_(assigned_class_ids), StudentEnrollment.is_active.is_(True)))}
    if current.role == UserRole.TEACHER:
        allowed = {item.class_id for item in db.scalars(select(TeacherAssignment).where(TeacherAssignment.teacher_id == current.id, TeacherAssignment.subject_id == exam.subject_id, TeacherAssignment.is_active.is_(True)))}
        allowed &= set(assigned_class_ids)
        assigned_student_ids = {item.student_id for item in db.scalars(select(StudentEnrollment).where(StudentEnrollment.class_id.in_(allowed), StudentEnrollment.is_active.is_(True)))}
        if not allowed:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside assigned subject or class.", "details": None, "request_id": None})
    attempts = db.scalars(select(ExamAttempt).where(ExamAttempt.exam_id == exam_id)).all()
    attempt_by_student = {item.student_id: item for item in attempts}
    counts = {"not_started": len(assigned_student_ids - set(attempt_by_student)), "in_progress": 0, "submitted": 0, "expired": 0, "graded": 0}
    now = datetime.now(UTC)
    items = []
    for student_id in assigned_student_ids:
        attempt = attempt_by_student.get(student_id)
        if attempt is None:
            items.append({"student_id": student_id, "status": "not_started"})
            continue
        counts[attempt.status if attempt.status in counts else "in_progress"] += 1
        remaining = max(0, int((attempt.expires_at.replace(tzinfo=UTC) - now).total_seconds())) if attempt.status == "in_progress" else 0
        items.append({"student_id": student_id, "attempt_id": attempt.id, "status": attempt.status, "remaining_seconds": remaining})
    return {"exam_id": exam_id, "total_assigned": len(assigned_student_ids), "counts": counts, "items": items}


@router.post("/attempts/{attempt_id}/heartbeat")
def heartbeat(attempt_id: str, payload: Heartbeat, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.STUDENT))):
    attempt = db.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.student_id != current.id:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Attempt not found.", "details": None, "request_id": None})
    db.add(AttemptEvent(attempt_id=attempt_id, event_type="heartbeat", metadata={"connection_status": payload.connection_status}))
    db.commit()
    return {"attempt_id": attempt_id, "recorded": True}
