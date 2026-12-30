from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.academic import (
    AcademicYear,
    ClassRoom,
    StudentEnrollment,
    Subject,
    TeacherAssignment,
)
from app.models.user import User, UserRole
from app.modules.auth.dependencies import get_current_user, require_roles

router = APIRouter(prefix="/academics", tags=["academics"])


class AcademicYearCreate(BaseModel):
    school_id: str
    name: str = Field(min_length=1, max_length=100)
    starts_on: date
    ends_on: date


class ClassCreate(BaseModel):
    school_id: str
    academic_year_id: str
    name: str = Field(min_length=1, max_length=100)
    grade_level: int = Field(ge=1, le=12)


class SubjectCreate(BaseModel):
    school_id: str
    name: str = Field(min_length=1, max_length=150)
    code: str = Field(min_length=1, max_length=50)


class AssignmentCreate(BaseModel):
    teacher_id: str
    school_id: str
    subject_id: str
    class_id: str


class EnrollmentCreate(BaseModel):
    student_id: str
    school_id: str
    class_id: str
    academic_year_id: str


def enforce_school(user: User, school_id: str) -> None:
    if user.role != UserRole.SUPERADMIN and user.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN", "message": "Outside school scope.", "details": None, "request_id": None})


@router.post("/years", status_code=201)
def create_year(payload: AcademicYearCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    enforce_school(user, payload.school_id)
    year = AcademicYear(school_id=payload.school_id, name=payload.name, starts_on=payload.starts_on, ends_on=payload.ends_on)
    db.add(year)
    db.commit()
    db.refresh(year)
    return {"id": year.id, "name": year.name, "starts_on": str(year.starts_on), "ends_on": str(year.ends_on)}


@router.get("/years")
def list_years(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = select(AcademicYear)
    if user.role != UserRole.SUPERADMIN:
        query = query.where(AcademicYear.school_id == user.school_id)
    return [{"id": item.id, "name": item.name, "school_id": item.school_id} for item in db.scalars(query)]


@router.post("/classes", status_code=201)
def create_class(payload: ClassCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    enforce_school(user, payload.school_id)
    item = ClassRoom(school_id=payload.school_id, academic_year_id=payload.academic_year_id, name=payload.name, grade_level=payload.grade_level)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "name": item.name, "school_id": item.school_id}


@router.get("/classes")
def list_classes(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = select(ClassRoom)
    if user.role != UserRole.SUPERADMIN:
        query = query.where(ClassRoom.school_id == user.school_id)
    return [{"id": item.id, "name": item.name, "grade_level": item.grade_level} for item in db.scalars(query)]


@router.post("/subjects", status_code=201)
def create_subject(payload: SubjectCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    enforce_school(user, payload.school_id)
    item = Subject(school_id=payload.school_id, name=payload.name, code=payload.code)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "name": item.name, "code": item.code}


@router.get("/subjects")
def list_subjects(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = select(Subject)
    if user.role != UserRole.SUPERADMIN:
        query = query.where(Subject.school_id == user.school_id)
    return [{"id": item.id, "name": item.name, "code": item.code} for item in db.scalars(query)]


@router.post("/assignments", status_code=201)
def create_assignment(payload: AssignmentCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    enforce_school(user, payload.school_id)
    item = TeacherAssignment(teacher_id=payload.teacher_id, school_id=payload.school_id, subject_id=payload.subject_id, class_id=payload.class_id)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "teacher_id": item.teacher_id, "subject_id": item.subject_id, "class_id": item.class_id}


@router.post("/enrollments", status_code=201)
def create_enrollment(payload: EnrollmentCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERADMIN))):
    enforce_school(user, payload.school_id)
    item = StudentEnrollment(student_id=payload.student_id, school_id=payload.school_id, class_id=payload.class_id, academic_year_id=payload.academic_year_id)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "student_id": item.student_id, "class_id": item.class_id}
