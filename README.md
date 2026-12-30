# Al-Khwarizmi Testing Platform — Backend

This repository contains the initial FastAPI backend for the Al-Khwarizmi Testing Platform.

## Current state

- FastAPI application bootstrap, health endpoint, SQLAlchemy models, and Alembic migrations exist.
- Authentication endpoints for login, refresh, logout, `/auth/me`, and password change are implemented.
- Academic structure, users, registration, question/exam snapshots, attempts, grading, monitoring, settings, public stats, and audit modules are implemented.
- PostgreSQL, Docker Compose, OpenAPI, and pytest support are configured.
- `example/TaskFlow-API/` is an untracked third-party reference example, not part of the Al-Khwarizmi platform.

## Canonical documentation

Read the shared project documentation at [`../testing-platform-docs/`](../testing-platform-docs/):

- [Project overview](../testing-platform-docs/README.md)
- [Agent guidelines](../testing-platform-docs/AGENTS.md)
- [Progress and handoff](../testing-platform-docs/PROGRESS.md)
- [Requirements and RBAC](../testing-platform-docs/REQUIREMENTS.md)
- [API contract](../testing-platform-docs/API_CONTRACT.md)
- [Architecture decisions](../testing-platform-docs/DECISIONS.md)
- [Structure](../testing-platform-docs/STRUCTURE.md)
- [Design](../testing-platform-docs/DESIGN.md)

Do not begin implementation without checking shared [PROGRESS.md](../testing-platform-docs/PROGRESS.md) and the relevant proposed/accepted decisions.