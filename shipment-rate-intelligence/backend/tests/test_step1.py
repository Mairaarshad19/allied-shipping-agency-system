import os
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app, fetch_jobs


class FakeConnection:
    def execute(self, query: str, params: tuple[str, ...] = ()) -> "FakeConnection":
        self.query = query
        self.params = params
        return self

    def fetchall(self) -> list[dict[str, object]]:
        return []


class FakeTransaction:
    def __enter__(self) -> FakeConnection:
        return FakeConnection()

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        return None


class FakeDatabase:
    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def check(self) -> bool:
        return True

    def transaction(self, **_kwargs):
        return FakeTransaction()


def test_health_works() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        jwt_secret="test-secret",
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    app = create_app(settings, FakeDatabase())
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_jobs_are_isolated_by_rls_using_real_fixture_data() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for the RLS test")

    suffix = uuid4().hex
    fixture_ids: list[str] = []
    with psycopg.connect(migration_url) as migrator:
        with migrator.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO organizations (name, slug, base_currency)
                VALUES (%s, %s, 'PKR')
                RETURNING id
                """,
                (f"RLS Test {suffix}", f"rls-test-{suffix[:24]}"),
            )
            org_a = cursor.fetchone()[0]
            cursor.execute(
                """
                INSERT INTO organizations (name, slug, base_currency)
                VALUES (%s, %s, 'PKR')
                RETURNING id
                """,
                (f"RLS Other {suffix}", f"rls-other-{suffix[:23]}"),
            )
            org_b = cursor.fetchone()[0]
            fixture_ids.extend((str(org_a), str(org_b)))

            cursor.execute(
                """
                INSERT INTO parties (org_id, name, party_types)
                VALUES (%s, %s, ARRAY['client'])
                RETURNING id
                """,
                (org_a, f"RLS Client {suffix}"),
            )
            client_a = cursor.fetchone()[0]
            cursor.execute(
                """
                INSERT INTO jobs (org_id, client_id, mode, origin, destination)
                VALUES (%s, %s, 'sea', 'Karachi', 'Jebel Ali')
                RETURNING id
                """,
                (org_a, client_a),
            )
            job_a = cursor.fetchone()[0]
            fixture_ids.extend((str(job_a), str(client_a)))

    settings = Settings(
        app_env="test",
        database_url=app_url,
        jwt_secret="test-only-secret-long-enough-for-validation",
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    database = Database(settings)
    database.open()
    try:
        assert fetch_jobs(database) == []
        org_a_jobs = fetch_jobs(database, org_id=str(org_a))
        assert len(org_a_jobs) == 1
        assert str(org_a_jobs[0]["id"]) == str(job_a)
        assert fetch_jobs(database, org_id=str(org_b)) == []
    finally:
        database.close()
        with psycopg.connect(migration_url) as migrator:
            with migrator.cursor() as cursor:
                cursor.execute("DELETE FROM jobs WHERE id = ANY(%s::uuid[])", (fixture_ids[2:3],))
                cursor.execute("DELETE FROM parties WHERE id = ANY(%s::uuid[])", (fixture_ids[3:4],))
                cursor.execute("DELETE FROM org_counters WHERE org_id = ANY(%s::uuid[])", (fixture_ids[:2],))
                cursor.execute("DELETE FROM organizations WHERE id = ANY(%s::uuid[])", (fixture_ids[:2],))
