from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.academic import StudentEnrollment
from app.models.attempt import AttemptAnswer, AttemptResult, AttemptStatus, ExamAttempt
from app.models.examination import Exam, ExamAssignment, ExamStatus
from app.models.operations import AttemptEvent, AuditLog
from app.models.user import User, UserRole
from app.modules.auth.dependencies import require_roles

router = APIRouter(prefix="/student", tags=["attempts"])


class AnswerSave(BaseModel):
    answer: dict | None = None
    version: int = Field(default=1, ge=1)


def normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def grade_objective(question: dict, answer: dict | None) -> float:
    if not answer:
        return 0
    correct = question.get("correct_answer")
    points = float(question.get("points", 0))
    if question.get("question_type") == "multiple_select":
        selected = answer.get("values", [])
        expected = correct.get("values", []) if isinstance(correct, dict) else []
        return points if set(selected) == set(expected) else 0
    if question.get("question_type") in {"single_choice", "true_false"}:
        selected = answer.get("value")
        expected = correct.get("value") if isinstance(correct, dict) else None
        return points if selected == expected else 0
    if question.get("question_type") == "short_answer":
        selected = str(answer.get("value", "")).strip().lower()
        accepted = correct.get("values", []) if isinstance(correct, dict) else []
        return points if selected in {str(item).strip().lower() for item in accepted} else 0
    return 0


@router.get("/exams")
def available_exams(db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.STUDENT))):
    if current.must_change_password:
        raise HTTPException(status_code=403, detail={"code": "PASSWORD_CHANGE_REQUIRED", "message": "Change your password before accessing exams.", "details": None, "request_id": None})
    enrollment = db.scalar(
        select(StudentEnrollment).where(StudentEnrollment.student_id == current.id, StudentEnrollment.is_active.is_(True))
    )
    if enrollment is None:
        return {"items": [], "page": 1, "limit": 20}
    exam_ids = [item.exam_id for item in db.scalars(select(ExamAssignment).where(ExamAssignment.class_id == enrollment.class_id))]
    if not exam_ids:
        return {"items": [], "page": 1, "limit": 20}
    exams = db.scalars(select(Exam).where(Exam.id.in_(exam_ids), Exam.status.in_([ExamStatus.PUBLISHED, ExamStatus.ACTIVE]))).all()
    return {"items": [{"id": item.id, "title": item.title, "duration_minutes": item.duration_minutes, "starts_at": item.starts_at, "ends_at": item.ends_at} for item in exams], "page": 1, "limit": 20}


@router.post("/exams/{exam_id}/attempts")
def start_attempt(exam_id: str, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.STUDENT))):
    if current.must_change_password:
        raise HTTPException(status_code=403, detail={"code": "PASSWORD_CHANGE_REQUIRED", "message": "Change your password before accessing exams.", "details": None, "request_id": None})
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Exam not found.", "details": None, "request_id": None})
    enrollment = db.scalar(
        select(StudentEnrollment).where(StudentEnrollment.student_id == current.id, StudentEnrollment.class_id.in_(select(ExamAssignment.class_id).where(ExamAssignment.exam_id == exam.id)), StudentEnrollment.is_active.is_(True))
    )
    if enrollment is None:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Exam is not assigned to your class.", "details": None, "request_id": None})
    if exam.status not in {ExamStatus.PUBLISHED, ExamStatus.ACTIVE}:
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Exam is not available.", "details": None, "request_id": None})
    now = datetime.now(UTC)
    if exam.starts_at and normalize_utc(exam.starts_at) > now:
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Exam has not started.", "details": None, "request_id": None})
    if exam.ends_at and normalize_utc(exam.ends_at) <= now:
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Exam availability has ended.", "details": None, "request_id": None})
    active = db.scalar(
        select(ExamAttempt).where(ExamAttempt.exam_id == exam.id, ExamAttempt.student_id == current.id, ExamAttempt.status == AttemptStatus.IN_PROGRESS)
    )
    if active:
        remaining = max(0, int((normalize_utc(active.expires_at) - now).total_seconds()))
        return resume_payload(db, active, exam, remaining)
    prior = db.scalars(select(ExamAttempt).where(ExamAttempt.exam_id == exam.id, ExamAttempt.student_id == current.id)).all()
    if len(prior) >= exam.max_attempts:
        raise HTTPException(status_code=409, detail={"code": "ATTEMPT_LIMIT", "message": "Maximum attempts reached.", "details": None, "request_id": None})
    attempt = ExamAttempt(exam_id=exam.id, student_id=current.id, status=AttemptStatus.IN_PROGRESS, started_at=now, expires_at=now + timedelta(minutes=exam.duration_minutes), attempt_number=len(prior) + 1)
    db.add(attempt)
    db.flush()
    db.add(AttemptEvent(attempt_id=attempt.id, event_type="attempt_started", metadata={"exam_id": exam.id}))
    db.commit()
    db.refresh(attempt)
    return resume_payload(db, attempt, exam, exam.duration_minutes * 60)


def resume_payload(db: Session, attempt: ExamAttempt, exam: Exam, remaining: int) -> dict:
    questions = []
    for item in exam.question_snapshot:
        question = dict(item)
        question.pop("correct_answer", None)
        questions.append(question)
    saved = {answer.question_id: answer.answer for answer in db.scalars(select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id))}
    return {"attempt_id": attempt.id, "status": attempt.status, "remaining_seconds": remaining, "questions": questions, "saved_answers": saved}


@router.put("/attempts/{attempt_id}/answers/{question_id}")
def save_answer(attempt_id: str, question_id: str, payload: AnswerSave, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.STUDENT))):
    if current.must_change_password:
        raise HTTPException(status_code=403, detail={"code": "PASSWORD_CHANGE_REQUIRED", "message": "Change your password before accessing exams.", "details": None, "request_id": None})
    attempt = db.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.student_id != current.id:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Attempt not found.", "details": None, "request_id": None})
    if attempt.status != AttemptStatus.IN_PROGRESS:
        raise HTTPException(status_code=409, detail={"code": "ATTEMPT_FINALIZED", "message": "Attempt is no longer editable.", "details": None, "request_id": None})
    if normalize_utc(attempt.expires_at) <= datetime.now(UTC):
        attempt.status = AttemptStatus.EXPIRED
        db.commit()
        raise HTTPException(status_code=409, detail={"code": "ATTEMPT_EXPIRED", "message": "Attempt time has expired.", "details": None, "request_id": None})
    existing = db.scalar(select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt_id, AttemptAnswer.question_id == question_id))
    if existing:
        if payload.version < existing.version:
            raise HTTPException(status_code=409, detail={"code": "STALE_SAVE", "message": "A newer answer version exists.", "details": None, "request_id": None})
        existing.answer = payload.answer
        existing.version = existing.version + 1
        db.add(existing)
    else:
        existing = AttemptAnswer(attempt_id=attempt_id, question_id=question_id, answer=payload.answer, version=payload.version)
        db.add(existing)
    db.flush()
    db.add(AttemptEvent(attempt_id=attempt_id, event_type="answer_saved", metadata={"question_id": question_id}))
    db.commit()
    db.refresh(existing)
    return {"question_id": question_id, "saved": True, "version": existing.version}


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(attempt_id: str, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.STUDENT))):
    if current.must_change_password:
        raise HTTPException(status_code=403, detail={"code": "PASSWORD_CHANGE_REQUIRED", "message": "Change your password before accessing exams.", "details": None, "request_id": None})
    attempt = db.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.student_id != current.id:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Attempt not found.", "details": None, "request_id": None})
    if attempt.status in {AttemptStatus.SUBMITTED, AttemptStatus.GRADED}:
        existing = db.scalar(select(AttemptResult).where(AttemptResult.attempt_id == attempt.id))
        return {"attempt_id": attempt.id, "status": attempt.status, "submitted_at": attempt.submitted_at, "idempotent": True, "result": existing.id if existing else None}
    if normalize_utc(attempt.expires_at) <= datetime.now(UTC):
        attempt.status = AttemptStatus.EXPIRED
        db.commit()
        raise HTTPException(status_code=409, detail={"code": "ATTEMPT_EXPIRED", "message": "Attempt time has expired.", "details": None, "request_id": None})
    exam = db.get(Exam, attempt.exam_id)
    answers = {item.question_id: item.answer for item in db.scalars(select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id))}
    awarded = 0
    for question in exam.question_snapshot:
        awarded += grade_objective(question, answers.get(question["id"]))
    maximum = float(exam.total_points)
    has_manual = any(question["question_type"] in {"long_answer"} for question in exam.question_snapshot)
    status_value = "manual_pending" if has_manual else "automatically_graded"
    attempt.status = AttemptStatus.SUBMITTED if has_manual else AttemptStatus.GRADED
    attempt.submitted_at = datetime.now(UTC)
    db.add(attempt)
    db.flush()
    result = AttemptResult(attempt_id=attempt.id, awarded_points=awarded, maximum_points=maximum, status=status_value)
    db.add(result)
    db.flush()
    db.add(AttemptEvent(attempt_id=attempt.id, event_type="attempt_submitted", metadata={"automatic_points": awarded}))
    db.add(AuditLog(actor_id=current.id, action="attempt.submit", resource_type="exam_attempt", resource_id=attempt.id, metadata={"exam_id": exam.id}))
    db.commit()
    db.refresh(result)
    return {"attempt_id": attempt.id, "status": attempt.status, "submitted_at": attempt.submitted_at, "score": float(result.awarded_points), "maximum": maximum}
