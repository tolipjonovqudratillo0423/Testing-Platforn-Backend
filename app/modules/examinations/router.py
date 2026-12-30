from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.academic import TeacherAssignment
from app.models.examination import (
    Exam,
    ExamAssignment,
    ExamQuestion,
    ExamStatus,
    Question,
    QuestionType,
)
from app.models.operations import AuditLog
from app.models.user import User, UserRole
from app.modules.auth.dependencies import get_current_user, require_roles

router = APIRouter(prefix="", tags=["examinations"])


class QuestionCreate(BaseModel):
    school_id: str
    subject_id: str
    topic: str = Field(min_length=1, max_length=200)
    question_type: QuestionType
    content: str = Field(min_length=1)
    options: list[dict] | None = None
    correct_answer: dict | None = None
    explanation: str | None = None
    points: float = Field(gt=0)
    difficulty: str = "medium"


class ExamCreate(BaseModel):
    school_id: str
    subject_id: str
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    duration_minutes: int = Field(ge=1)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    max_attempts: int = Field(default=1, ge=1)
    randomize_questions: bool = False
    question_ids: list[str] = []
    class_ids: list[str] = []


def school_allowed(user: User, school_id: str) -> None:
    if user.role != UserRole.SUPERADMIN and user.school_id != school_id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})


def teacher_allowed(user: User, subject_id: str, class_ids: list[str], db: Session) -> None:
    if user.role != UserRole.TEACHER:
        return
    for class_id in class_ids:
        assignment = db.scalar(
            select(TeacherAssignment).where(
                TeacherAssignment.teacher_id == user.id,
                TeacherAssignment.subject_id == subject_id,
                TeacherAssignment.class_id == class_id,
                TeacherAssignment.is_active.is_(True),
            )
        )
        if assignment is None:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Unassigned subject or class.", "details": None, "request_id": None})


@router.post("/questions", status_code=201)
def create_question(payload: QuestionCreate, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))):
    school_allowed(current, payload.school_id)
    if payload.question_type in {QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_SELECT, QuestionType.TRUE_FALSE} and not payload.correct_answer:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Objective questions require a correct answer.", "details": None, "request_id": None})
    item = Question(
        school_id=payload.school_id,
        subject_id=payload.subject_id,
        topic=payload.topic,
        question_type=payload.question_type,
        content=payload.content,
        options=payload.options,
        correct_answer=payload.correct_answer,
        explanation=payload.explanation,
        points=payload.points,
        difficulty=payload.difficulty,
        created_by_id=current.id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    db.add(AuditLog(actor_id=current.id, action="question.create", resource_type="question", resource_id=item.id, metadata={"subject_id": item.subject_id}))
    db.commit()
    return {"id": item.id, "question_type": item.question_type, "content": item.content, "points": float(item.points)}


@router.get("/questions")
def list_questions(subject_id: str | None = None, db: Session = Depends(get_db), current: User = Depends(get_current_user)):
    query = select(Question)
    if current.role != UserRole.SUPERADMIN:
        query = query.where(Question.school_id == current.school_id)
    if subject_id:
        query = query.where(Question.subject_id == subject_id)
    items = db.scalars(query.limit(100)).all()
    if current.role == UserRole.STUDENT:
        return [{"id": item.id, "topic": item.topic, "question_type": item.question_type, "content": item.content, "options": item.options, "points": float(item.points)} for item in items]
    return [{"id": item.id, "topic": item.topic, "question_type": item.question_type, "content": item.content, "options": item.options, "correct_answer": item.correct_answer, "points": float(item.points)} for item in items]


@router.post("/exams", status_code=201)
def create_exam(payload: ExamCreate, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))):
    school_allowed(current, payload.school_id)
    teacher_allowed(current, payload.subject_id, payload.class_ids, db)
    if payload.starts_at and payload.ends_at and payload.ends_at <= payload.starts_at:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Exam end time must be after start time.", "details": None, "request_id": None})
    if not payload.question_ids:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "An exam must contain at least one question.", "details": None, "request_id": None})
    questions = db.scalars(select(Question).where(Question.id.in_(payload.question_ids))).all()
    if len(questions) != len(set(payload.question_ids)):
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "One or more questions do not exist.", "details": None, "request_id": None})
    for question in questions:
        if question.school_id != payload.school_id or question.subject_id != payload.subject_id:
            raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Question is outside exam scope.", "details": None, "request_id": None})
    snapshot = [{"id": question.id, "topic": question.topic, "question_type": question.question_type, "content": question.content, "options": question.options, "correct_answer": question.correct_answer, "points": float(question.points)} for question in questions]
    exam = Exam(
        school_id=payload.school_id,
        subject_id=payload.subject_id,
        title=payload.title,
        description=payload.description,
        duration_minutes=payload.duration_minutes,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        max_attempts=payload.max_attempts,
        randomize_questions=payload.randomize_questions,
        question_snapshot=snapshot,
        total_points=sum(float(item["points"]) for item in snapshot),
        created_by_id=current.id,
        status=ExamStatus.DRAFT,
    )
    db.add(exam)
    db.flush()
    for position, question in enumerate(questions):
        db.add(ExamQuestion(exam_id=exam.id, question_id=question.id, position=position, points=question.points))
    for class_id in payload.class_ids:
        db.add(ExamAssignment(exam_id=exam.id, class_id=class_id))
    db.add(AuditLog(actor_id=current.id, action="exam.create", resource_type="exam", resource_id=exam.id, metadata={"subject_id": exam.subject_id}))
    db.commit()
    db.refresh(exam)
    return {"id": exam.id, "title": exam.title, "status": exam.status, "total_points": float(exam.total_points)}


@router.post("/exams/{exam_id}/publish")
def publish_exam(exam_id: str, db: Session = Depends(get_db), current: User = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))):
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Exam not found.", "details": None, "request_id": None})
    school_allowed(current, exam.school_id)
    if current.role == UserRole.TEACHER:
        class_ids = [item.class_id for item in db.scalars(select(ExamAssignment).where(ExamAssignment.exam_id == exam.id))]
        teacher_allowed(current, exam.subject_id, class_ids, db)
    if exam.status != ExamStatus.DRAFT:
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Only draft exams can be published.", "details": None, "request_id": None})
    if not exam.question_snapshot:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Cannot publish an exam without questions.", "details": None, "request_id": None})
    exam.status = ExamStatus.PUBLISHED
    exam.published_at = datetime.now(UTC)
    db.add(AuditLog(actor_id=current.id, action="exam.publish", resource_type="exam", resource_id=exam.id, metadata={"status": exam.status}))
    db.commit()
    return {"id": exam.id, "status": exam.status}
