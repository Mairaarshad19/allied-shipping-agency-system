import secrets
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, Request
from fastapi import HTTPException, Query
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import Error as PsycopgError
from pydantic import BaseModel

from .config import Settings, load_settings
from .db import Database
from .read_models import dashboard as read_dashboard
from .read_models import job_detail as read_job_detail
from .read_models import (
    account_job_detail,
    accounts_jobs,
    accounts_summary,
    home_lists,
    json_safe,
    search_jobs,
)
from .sessions import LoginRateLimiter, SessionClaims, SessionRevocations, issue_session, read_session

logger = logging.getLogger(__name__)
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
    development_docs = app_settings.app_env.lower() == "development"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app_database.open()
        app.state.database = app_database
        reminder_task = None
        if os.getenv("REMINDER_EVALUATION_ENABLED", "false").lower() == "true":
            async def evaluate_for_all_active_orgs():
                while True:
                    await asyncio.sleep(900)
                    try:
                        await asyncio.to_thread(_evaluate_all_active_org_reminders, app_database)
                    except Exception:
                        logger.exception("Scheduled reminder evaluation failed")

            reminder_task = asyncio.create_task(evaluate_for_all_active_orgs())
        try:
            yield
        finally:
            if reminder_task is not None:
                reminder_task.cancel()
                try:
                    await reminder_task
                except asyncio.CancelledError:
                    pass
            app_database.close()

    app = FastAPI(
        title="Allied Shipping Agency API",
        lifespan=lifespan,
        docs_url="/docs" if development_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if development_docs else None,
    )
    app.state.login_limiter = LoginRateLimiter()
    app.state.session_revocations = SessionRevocations()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def require_session(request: Request, call_next):
        development_doc_paths = {"/docs", "/openapi.json", "/docs/oauth2-redirect"}
        if (
            request.method == "OPTIONS"
            or request.url.path in PUBLIC_PATHS
            or (development_docs and request.url.path in development_doc_paths)
        ):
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

    @app.exception_handler(PsycopgError)
    async def hide_database_error(request: Request, exc: PsycopgError):
        if exc.sqlstate == "P0001" and exc.diag.message_primary == "payment would overpay the balance":
            return JSONResponse(status_code=409, content={"detail": "Payment exceeds the outstanding balance."})
        if exc.sqlstate == "P0001" and exc.diag.message_primary == "payment currency must match the receivable or bill":
            return JSONResponse(status_code=422, content={"detail": "Payment currency must match the invoice or bill."})
        if exc.sqlstate == "23505" and exc.diag.constraint_name == "parties_name_uq":
            return JSONResponse(
                status_code=409,
                content={"detail": "A party with this name already exists. Choose a different name."},
                headers={"X-Duplicate-Name": "true"},
            )
        if exc.sqlstate == "23505":
            return JSONResponse(status_code=409, content={"detail": "A record with those details already exists."})
        if exc.sqlstate in {"23503", "23514", "23502"}:
            return JSONResponse(status_code=422, content={"detail": "One or more linked or required values are invalid."})
        return JSONResponse(status_code=400, content={"detail": "The database could not complete this request."})

    def get_database(request: Request) -> Database:
        return request.app.state.database

    def session_claims(request: Request) -> SessionClaims:
        return request.state.session

    def read_transaction(db: Database, request: Request, claims: SessionClaims):
        return db.transaction(
            org_id=claims.org_id,
            user_id=claims.user_id,
            request_id=request.headers.get("X-Request-Id"),
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/auth/me")
    def current_user(request: Request, db: Database = Depends(get_database)):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            user = connection.execute(
                """
                SELECT full_name AS name, role
                FROM users WHERE org_id = %s AND id = %s AND is_active
                """,
                (claims.org_id, claims.user_id),
            ).fetchone()
        if user is None:
            raise HTTPException(status_code=401, detail=AUTH_REQUIRED)
        return dict(user)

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
    def list_jobs(
        request: Request,
        q: str | None = Query(default=None, min_length=1, max_length=200),
        status: str | None = Query(default=None, max_length=40),
        financial_status: str | None = Query(default=None, max_length=40),
        client_id: UUID | None = None,
        container_no: str | None = Query(default=None, max_length=200),
        client: str | None = Query(default=None, max_length=200),
        destination: str | None = Query(default=None, max_length=200),
        job_no: str | None = Query(default=None, max_length=200),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        db: Database = Depends(get_database),
    ):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            result = search_jobs(
                connection,
                claims.org_id,
                q,
                status,
                financial_status,
                client_id,
                limit,
                offset,
                container_no,
                client,
                destination,
                job_no,
            )
        return JSONResponse(content=json_safe(result))

    @app.get("/dashboard")
    def dashboard(
        request: Request,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        db: Database = Depends(get_database),
    ):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            result = read_dashboard(connection, claims.org_id, limit, offset)
        return JSONResponse(content=json_safe(result))

    @app.get("/home")
    def home(request: Request, db: Database = Depends(get_database)):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            result = home_lists(connection, claims.org_id)
        return JSONResponse(content=json_safe(result))

    @app.get("/accounts/summary")
    def get_accounts_summary(request: Request, db: Database = Depends(get_database)):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            result = accounts_summary(connection, claims.org_id)
        return JSONResponse(content=json_safe(result))

    @app.get("/accounts/jobs")
    def get_accounts_jobs(request: Request, db: Database = Depends(get_database)):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            result = accounts_jobs(connection, claims.org_id)
        return JSONResponse(content=json_safe({"items": result}))

    @app.get("/accounts/jobs/{job_id}")
    def get_account_job(job_id: UUID, request: Request, db: Database = Depends(get_database)):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            result = account_job_detail(connection, claims.org_id, job_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return JSONResponse(content=json_safe(result))

    @app.get("/jobs/{job_id}")
    def get_job(
        job_id: UUID,
        request: Request,
        db: Database = Depends(get_database),
    ):
        claims = session_claims(request)
        with read_transaction(db, request, claims) as connection:
            result = read_job_detail(connection, claims.org_id, job_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return JSONResponse(content=json_safe(result))

    from .write_routes import router as write_router
    from .workflow_finance_routes import router as workflow_finance_router
    from .parties_routes import router as parties_router

    from .invoices_pdf import router as invoices_pdf_router
    from .invoice_company_routes import router as invoice_company_router

    from .chat import router as chat_router
    from .reports import router as reports_router
    from .files import router as files_router

    app.include_router(write_router)
    app.include_router(workflow_finance_router)
    app.include_router(parties_router)
    app.include_router(invoices_pdf_router)
    app.include_router(invoice_company_router)
    app.include_router(chat_router)
    app.include_router(reports_router)
    app.include_router(files_router)
    return app


def _evaluate_all_active_org_reminders(database: Database) -> None:
    with database.transaction(change_reason="Scheduled reminder evaluation") as connection:
        connection.execute("SELECT evaluate_all_active_org_reminders(now())")


app = create_app()
