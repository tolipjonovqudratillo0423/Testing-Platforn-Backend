from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.modules.academics.router import router as academics_router
from app.modules.attempts.router import router as attempts_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.examinations.router import router as examinations_router
from app.modules.monitoring.router import router as monitoring_router
from app.modules.registration.router import router as registration_router
from app.modules.results.router import router as results_router
from app.modules.settings.router import router as settings_router
from app.modules.users.router import router as users_router

app = FastAPI(
    title="Al-Khwarizmi Testing Platform API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict):
        detail = exc.detail
    else:
        detail = {
            "code": "HTTP_ERROR",
            "message": str(exc.detail),
            "details": None,
            "request_id": request.headers.get("x-request-id"),
        }
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": detail},
    )


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "error": {
                "code": "DATABASE_ERROR",
                "message": "The database is temporarily unavailable.",
                "details": None,
                "request_id": request.headers.get("x-request-id"),
            }
        },
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth_router, prefix="/api/v1")
app.include_router(academics_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(registration_router, prefix="/api/v1")
app.include_router(examinations_router, prefix="/api/v1")
app.include_router(attempts_router, prefix="/api/v1")
app.include_router(results_router, prefix="/api/v1")
app.include_router(monitoring_router, prefix="/api/v1")
app.include_router(settings_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
