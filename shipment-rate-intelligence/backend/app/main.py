import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .config import Settings, load_settings
from .db import Database
from .sessions import LoginRateLimiter, SessionClaims, SessionRevocations, issue_session, read_session

SESSION_COOKIE_NAME = "asa_session"
LOGIN_FAILURE = "Invalid email or password"
AUTH_REQUIRED = "Authentication required"
PUBLIC_PATHS = {"/health", "/auth/login"}
PASSWORD_HASHER = PasswordHasher(type=Type.ID)
DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


class JobListResponse(BaseModel):
    jobs: list[dict[str, object]]


class LoginRequest(BaseModel):
    email: str
    password: str


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(password_hash, password)
    except VerificationError:
        return False


def fetch_jobs(
    db: Database,
    org_id: UUID | None = None,
    user_id: UUID | None = None,
) -> list[dict[str, Any]]:
    with db.transaction(org_id=org_id, user_id=user_id) as connection:
        rows = connection.execute(
            """
            SELECT id, job_number, client_id, operational_status, financial_status
            FROM jobs
            ORDER BY created_at DESC, id DESC
            LIMIT 100
            """
        ).fetchall()
    return [dict(row) for row in rows]


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    app_settings = settings or load_settings()
    app_database = database or Database(app_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app_database.open()
        app.state.database = app_database
        try:
            yield
        finally:
            app_database.close()

    app = FastAPI(
        title="Allied Shipping Agency API",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.login_limiter = LoginRateLimiter()
    app.state.session_revocations = SessionRevocations()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def require_session(request: Request, call_next):
        if request.method == "OPTIONS" or request.url.path in PUBLIC_PATHS:
            return await call_next(request)
        claims = read_session(request.cookies.get(SESSION_COOKIE_NAME), app_settings.session_secret)
        if claims is None or request.app.state.session_revocations.contains(claims.jti):
            return JSONResponse(status_code=401, content={"detail": AUTH_REQUIRED})
        request.state.session = claims
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def hide_login_validation_details(request: Request, exc: RequestValidationError):
        if request.url.path == "/auth/login":
            return JSONResponse(status_code=401, content={"detail": LOGIN_FAILURE})
        return await request_validation_exception_handler(request, exc)

    def get_database(request: Request) -> Database:
        return request.app.state.database

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/auth/login")
    def login(request: Request, body: LoginRequest, db: Database = Depends(get_database)):
        email = body.email.strip().lower()
        if not email or len(email) > 320 or not body.password or len(body.password) > 1024:
            return JSONResponse(status_code=401, content={"detail": LOGIN_FAILURE})

        limiter: LoginRateLimiter = app.state.login_limiter
        client_ip = request.client.host if request.client else "unknown"
        retry_after = limiter.retry_after(email, client_ip)
        if retry_after is not None:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many login attempts. Try again later."},
                headers={"Retry-After": str(retry_after)},
            )

        user = db.find_user_for_auth(email)
        password_hash = user["password_hash"] if user is not None else DUMMY_PASSWORD_HASH
        password_matches = verify_password(password_hash, body.password)
        is_active = bool(user and user["is_active"])
        locked_until = user["locked_until"] if user is not None else None
        is_locked = locked_until is not None and locked_until > datetime.now(timezone.utc)
        if user is None or not password_matches or not is_active or is_locked:
            limiter.record_failure(email, client_ip)
            return JSONResponse(status_code=401, content={"detail": LOGIN_FAILURE})

        limiter.record_success(email)
        user_id = UUID(str(user["id"]))
        org_id = UUID(str(user["org_id"]))
        db.record_successful_login(org_id, user_id)
        token = issue_session(
            user_id=user_id,
            org_id=org_id,
            role=str(user["role"]),
            secret=app_settings.session_secret,
            lifetime_seconds=app_settings.session_ttl_seconds,
        )
        response = JSONResponse(content={"status": "ok"})
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=app_settings.session_ttl_seconds,
            httponly=True,
            secure=app_settings.cookie_secure,
            samesite="lax",
            path="/",
        )
        return response

    @app.post("/auth/logout")
    def logout(request: Request):
        claims: SessionClaims = request.state.session
        app.state.session_revocations.revoke(claims.jti, claims.expires_at)
        response = JSONResponse(content={"status": "ok"})
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            httponly=True,
            secure=app_settings.cookie_secure,
            samesite="lax",
            path="/",
        )
        return response

    @app.get("/jobs", response_model=JobListResponse)
    def list_jobs(request: Request, db: Database = Depends(get_database)) -> JobListResponse:
        claims: SessionClaims = request.state.session
        return JobListResponse(jobs=fetch_jobs(db, org_id=claims.org_id, user_id=claims.user_id))

    return app


app = create_app()
