from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.academic import StudentEnrollment, TeacherAssignment
from app.models.attempt import AttemptResult, ExamAttempt
from app.models.examination import Exam
from app.models.operations import AuditLog
from app.models.user import User, UserRole
from app.modules.auth.dependencies import require_roles

router = APIRouter(tags=["results"])


class ManualGrade(BaseModel):
    awarded_points: float = Field(ge=0)
    feedback: str | None = None
    released: bool = False


@router.get("/student/results")
def student_results(db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.STUDENT))):
    attempts = db.scalars(select(ExamAttempt).where(ExamAttempt.student_id == current.id)).all()
    items = []
    for attempt in attempts:
        result = db.scalar(select(AttemptResult).where(AttemptResult.attempt_id == attempt.id))
        if result and result.released:
            exam = db.get(Exam, attempt.exam_id)
            items.append({"attempt_id": attempt.id, "exam_title": exam.title if exam else None, "awarded_points": float(result.awarded_points), "maximum_points": float(result.maximum_points), "feedback": result.feedback})
    return {"items": items}


@router.post("/attempts/{attempt_id}/grade")
def manual_grade(attempt_id: str, payload: ManualGrade, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))):
    attempt = db.get(ExamAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Attempt not found.", "details": None, "request_id": None})
    exam = db.get(Exam, attempt.exam_id)
    if current.role == UserRole.TEACHER:
        enrollment = db.scalar(select(StudentEnrollment).where(StudentEnrollment.student_id == attempt.student_id, StudentEnrollment.is_active.is_(True)))
        if enrollment is None:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Student outside scope.", "details": None, "request_id": None})
        assignment = db.scalar(select(TeacherAssignment).where(TeacherAssignment.teacher_id == current.id, TeacherAssignment.subject_id == exam.subject_id, TeacherAssignment.class_id == enrollment.class_id, TeacherAssignment.is_active.is_(True)))
        if assignment is None:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside assigned subject or class.", "details": None, "request_id": None})
    elif current.role == UserRole.ADMIN and current.school_id != exam.school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})
    result = db.scalar(select(AttemptResult).where(AttemptResult.attempt_id == attempt_id))
    if result is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Result not found.", "details": None, "request_id": None})
    if payload.awarded_points > float(result.maximum_points):
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Awarded points exceed maximum.", "details": None, "request_id": None})
    previous = float(result.awarded_points)
    result.awarded_points = payload.awarded_points
    result.feedback = payload.feedback
    result.graded_by_id = current.id
    result.graded_at = datetime.now(UTC)
    result.released = payload.released
    result.status = "graded"
    db.add(AuditLog(actor_id=current.id, action="grade.change", resource_type="attempt_result", resource_id=result.id, metadata={"previous_points": previous, "new_points": payload.awarded_points, "released": payload.released}))
    db.commit()
    return {"attempt_id": attempt_id, "awarded_points": payload.awarded_points, "maximum_points": float(result.maximum_points), "released": payload.released}
