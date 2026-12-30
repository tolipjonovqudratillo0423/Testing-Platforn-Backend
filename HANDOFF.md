# Backend Handoff

## Current implementation state

- FastAPI app is runnable with `/health` and `/docs`.
- SQLAlchemy models exist for schools, users, and refresh sessions.
- Alembic migration `20261230_0001_initial_auth` creates the initial tables.
- Core authentication is implemented: login, access/refresh JWT, refresh-token rotation, logout, `/auth/me`, password change, and Argon2 hashing.
- Docker Compose configuration defines PostgreSQL 16 and the API.
- 8 pytest cases cover health, authentication, academic structure, registration, and exam attempt/submission.
- Academic, user, registration, question/exam, attempt, result, monitoring, settings, and audit modules are implemented.

## What works

- `./venv/bin/pytest -q` (8 passed)
- `./venv/bin/ruff check app tests`
- `./venv/bin/ruff format app tests`
- SQLite Alembic upgrade/downgrade smoke check

## What does not work yet

- Live PostgreSQL runtime smoke check is blocked by unavailable Docker/PostgreSQL tooling.
- Actual 200-user Locust load metrics are not run.
- PostgreSQL-specific constraints and concurrency should be verified in a real PostgreSQL instance.

## Last verified commands

```bash
./venv/bin/pytest -q
./venv/bin/ruff check app tests
DATABASE_URL=sqlite:///./test-migrations.db ./venv/bin/alembic upgrade head
DATABASE_URL=sqlite:///./test-migrations.db ./venv/bin/alembic downgrade base
```

## Start and seed

```bash
cp .env.example .env
./venv/bin/alembic upgrade head
./venv/bin/python -m app.core.seed
./venv/bin/uvicorn app.main:app --reload
```

## Locust command

```bash
./venv/bin/locust -f locustfile.py --host http://127.0.0.1:8000
```

This is a 200-user scenario template. It can verify health/login behavior; it does not claim that the platform supports 200 users until run against PostgreSQL and reported with measured results.

## Migration state

- Initial migration is pending against PostgreSQL until `alembic upgrade head` is run there.
- Initial and core migrations passed SQLite upgrade/downgrade smoke checks.

## Important locations

- App entry: `app/main.py`
- Configuration: `app/core/config.py`
- Authentication: `app/modules/auth/`
- Database models: `app/models/`
- Migration: `alembic/versions/20261230_0001_initial_auth.py`
- Tests: `tests/`
- Shared handoff: `../testing-platform-docs/PROGRESS.md`

## Next task

Run PostgreSQL migrations and integration tests, then execute Locust with 200 simultaneous users. Add concurrency/replay tests for refresh tokens and submissions, and add PostgreSQL-specific uniqueness/row-lock behavior before production deployment.
