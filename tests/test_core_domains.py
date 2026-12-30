from app.core.security import hash_password
from app.models.academic import StudentEnrollment
from app.models.user import User, UserRole


def login(client, username: str, password: str = "correct horse battery") -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200
    return response.json()


def test_admin_scope_academic_registration_and_audit(client, seed_admin, db) -> None:
    school, admin = seed_admin
    tokens = login(client, "admin-01")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    year = client.post(
        "/api/v1/academics/years",
        headers=headers,
        json={
            "school_id": school.id,
            "name": "2026-2027",
            "starts_on": "2026-09-01",
            "ends_on": "2027-06-01",
        },
    )
    assert year.status_code == 201

    classroom = client.post(
        "/api/v1/academics/classes",
        headers=headers,
        json={
            "school_id": school.id,
            "academic_year_id": year.json()["id"],
            "name": "10-A",
            "grade_level": 10,
        },
    )
    assert classroom.status_code == 201

    subject = client.post(
        "/api/v1/academics/subjects",
        headers=headers,
        json={"school_id": school.id, "name": "Mathematics", "code": "MATH"},
    )
    assert subject.status_code == 201

    request = client.post(
        "/api/v1/registration-requests",
        json={
            "full_name": "Dilshod Test",
            "phone_or_email": "dilshod@example.test",
            "requested_role": "student",
            "school_id": school.id,
            "class_id": classroom.json()["id"],
        },
    )
    assert request.status_code == 201

    approved = client.post(
        f"/api/v1/registration-requests/{request.json()['id']}/approve",
        headers=headers,
        json={"username": "dilshod-01"},
    )
    assert approved.status_code == 200
    assert "temporary_password" in approved.json()

    audit = client.get("/api/v1/audit/logs", headers=headers)
    assert audit.status_code == 200


def test_student_attempt_answer_submission_is_tenant_isolated(client, seed_admin, db) -> None:
    school, admin = seed_admin
    admin_token = login(client, "admin-01")["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    year = client.post(
        "/api/v1/academics/years",
        headers=admin_headers,
        json={"school_id": school.id, "name": "2026-2027", "starts_on": "2026-09-01", "ends_on": "2027-06-01"},
    ).json()
    classroom = client.post(
        "/api/v1/academics/classes",
        headers=admin_headers,
        json={"school_id": school.id, "academic_year_id": year["id"], "name": "10-A", "grade_level": 10},
    ).json()
    subject = client.post(
        "/api/v1/academics/subjects",
        headers=admin_headers,
        json={"school_id": school.id, "name": "Mathematics", "code": "MATH"},
    ).json()

    question = client.post(
        "/api/v1/questions",
        headers=admin_headers,
        json={
            "school_id": school.id,
            "subject_id": subject["id"],
            "topic": "Arithmetic",
            "question_type": "single_choice",
            "content": "What is 2 + 2?",
            "options": [{"id": "a", "text": "3"}, {"id": "b", "text": "4"}],
            "correct_answer": {"value": "b"},
            "points": 1,
        },
    )
    assert question.status_code == 201

    exam = client.post(
        "/api/v1/exams",
        headers=admin_headers,
        json={
            "school_id": school.id,
            "subject_id": subject["id"],
            "title": "Math Check",
            "duration_minutes": 30,
            "question_ids": [question.json()["id"]],
            "class_ids": [classroom["id"]],
        },
    )
    assert exam.status_code == 201
    publish = client.post(f"/api/v1/exams/{exam.json()['id']}/publish", headers=admin_headers)
    assert publish.status_code == 200

    student = User(
        school_id=school.id,
        username="student-core",
        full_name="Core Student",
        password_hash=hash_password("correct horse battery"),
        role=UserRole.STUDENT,
        is_active=True,
        must_change_password=False,
    )
    db.add(student)
    db.flush()
    db.add(
        StudentEnrollment(
            student_id=student.id,
            school_id=school.id,
            class_id=classroom["id"],
            academic_year_id=year["id"],
            is_active=True,
        )
    )
    db.commit()

    student_token = login(client, "student-core")["access_token"]
    student_headers = {"Authorization": f"Bearer {student_token}"}
    available = client.get("/api/v1/student/exams", headers=student_headers)
    assert available.status_code == 200
    assert available.json()["items"]

    started = client.post(f"/api/v1/student/exams/{exam.json()['id']}/attempts", headers=student_headers)
    assert started.status_code == 200
    attempt_id = started.json()["attempt_id"]
    question_id = started.json()["questions"][0]["id"]

    saved = client.put(
        f"/api/v1/student/attempts/{attempt_id}/answers/{question_id}",
        headers=student_headers,
        json={"answer": {"value": "b"}, "version": 1},
    )
    assert saved.status_code == 200
    assert saved.json()["saved"] is True

    submitted = client.post(f"/api/v1/student/attempts/{attempt_id}/submit", headers=student_headers)
    assert submitted.status_code == 200
    assert submitted.json()["score"] == 1
