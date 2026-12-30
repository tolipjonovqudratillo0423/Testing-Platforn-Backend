from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import School, User
from app.models.user import UserRole


@pytest.fixture
def db_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def db(db_engine) -> Generator[Session, None, None]:
    with Session(db_engine) as session:
        yield session


@pytest.fixture
def client(db_engine) -> Generator[TestClient, None, None]:
    def override_get_db():
        with Session(db_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def seed_user(db: Session) -> User:
    school = School(name="Test School", slug="test-school")
    db.add(school)
    db.flush()
    user = User(
        school_id=school.id,
        username="student-01",
        full_name="Test Student",
        password_hash=hash_password("correct horse battery"),
        role=UserRole.STUDENT,
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def seed_admin(db: Session) -> tuple[School, User]:
    school = School(name="Admin Test School", slug="admin-test-school")
    db.add(school)
    db.flush()
    user = User(
        school_id=school.id,
        username="admin-01",
        full_name="Test Admin",
        password_hash=hash_password("correct horse battery"),
        role=UserRole.ADMIN,
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return school, user
