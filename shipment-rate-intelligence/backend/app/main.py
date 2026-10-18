from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .config import Settings, load_settings
from .db import Database


class JobListResponse(BaseModel):
    jobs: list[dict[str, object]]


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

    app = FastAPI(title="Allied Shipping Agency API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET"],
        allow_headers=["Content-Type"],
    )

    def get_database(request: Request) -> Database:
        return request.app.state.database

    @app.get("/health")
    def health(db: Database = Depends(get_database)) -> dict[str, str]:
        db.check()
        return {"status": "ok"}

    @app.get("/jobs", response_model=JobListResponse)
    def list_jobs(db: Database = Depends(get_database)) -> JobListResponse:
        with db.transaction() as connection:
            rows = connection.execute(
                """
                SELECT id, job_number, client_id, operational_status, financial_status
                FROM jobs
                ORDER BY created_at DESC, id DESC
                LIMIT 100
                """
            ).fetchall()
        return JobListResponse(jobs=[dict(row) for row in rows])

    return app


app = create_app()
