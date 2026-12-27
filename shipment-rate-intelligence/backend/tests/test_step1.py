import os
from uuid import uuid4

import psycopg
import pytest
from argon2 import PasswordHasher, Type
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app, fetch_jobs
from backend.app.sessions import issue_session, LoginRateLimiter

TEST_SECRET = "test-only-session-secret-that-is-at-least-32-bytes"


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
    def __init__(self, user: dict[str, object] | None = None) -> None:
        self.user = user
        self.auth_lookups: list[str] = []
        self.login_updates: list[tuple[object, object]] = []
        self.revocations = set()
        self.limiter = LoginRateLimiter()

    def session_revoked(self, jti):
        return jti in self.revocations

    def revoke_session(self, jti, expires_at):
        self.revocations.add(jti)

    def login_attempt(self, email, ip, record=False, clear=False):
        if clear:
            self.limiter.record_success(email)
            return 0
        if record:
            self.limiter.record_failure(email, ip)
        return self.limiter.retry_after(email, ip) or 0

    def active_user(self, org_id, user_id):
        return self.user if self.user and self.user['org_id'] == org_id and self.user['id'] == user_id else None

    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def find_user_for_auth(self, email: str) -> dict[str, object] | None:
        self.auth_lookups.append(email)
        if self.user and email == self.user["email"]:
            return self.user
        return None

    def record_successful_login(self, org_id, user_id) -> None:
        self.login_updates.append((org_id, user_id))

    def transaction(self, **_kwargs):
        return FakeTransaction()


def test_health_is_public_and_business_routes_require_a_session() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    app = create_app(settings, FakeDatabase())
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/jobs")
        assert response.status_code == 401
        assert response.json() == {"detail": "Authentication required"}
        assert client.get("/anything-else").status_code == 401


def test_development_api_docs_are_available_but_business_routes_stay_protected() -> None:
    settings = Settings(
        app_env="development",
        database_url="postgresql://unused",
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    with TestClient(create_app(settings, FakeDatabase())) as client:
        docs = client.get("/docs")
        assert docs.status_code == 200
        assert "SwaggerUIBundle" in docs.text
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/jobs").status_code == 401


def test_login_failures_are_indistinguishable_and_verify_hashes() -> None:
    user_id = uuid4()
    org_id = uuid4()
    correct_password = "a-long-test-password"
    password_hash = PasswordHasher(type=Type.ID).hash(correct_password)
    database = FakeDatabase(
        {
            "id": user_id,
            "org_id": org_id,
            "email": "known@example.test",
            "password_hash": password_hash,
            "role": "owner",
            "is_active": True,
            "locked_until": None,
        }
    )
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    with TestClient(create_app(settings, database)) as client:
        unknown = client.post(
            "/auth/login",
            json={"email": "missing@example.test", "password": "a-long-test-password"},
        )
        wrong_password = client.post(
            "/auth/login",
            json={"email": "known@example.test", "password": "not-the-password"},
        )
    assert unknown.status_code == wrong_password.status_code == 401
    assert unknown.json() == wrong_password.json() == {"detail": "Invalid email or password"}
    assert database.auth_lookups == ["missing@example.test", "known@example.test"]


def test_login_sets_secure_session_cookie_and_authorizes_jobs() -> None:
    user_id = uuid4()
    org_id = uuid4()
    password = "a-long-test-password"
    database = FakeDatabase(
        {
            "id": user_id,
            "org_id": org_id,
            "email": "owner@example.test",
            "password_hash": PasswordHasher(type=Type.ID).hash(password),
            "role": "owner",
            "is_active": True,
            "locked_until": None,
        }
    )
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    with TestClient(create_app(settings, database)) as client:
        login = client.post(
            "/auth/login",
            json={"email": "owner@example.test", "password": password},
        )
        cookie = login.headers["set-cookie"]
        jobs = client.get("/jobs")
    assert login.status_code == 200
    assert login.json() == {"status": "ok"}
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Secure" not in cookie
    assert jobs.status_code == 200
    assert jobs.json()["items"] == []
    assert database.login_updates == [(org_id, user_id)]


def test_session_secret_rejects_empty_placeholder_and_short_values() -> None:
    for secret in ("", "replace-with-32-random-bytes", "short"):
        with pytest.raises(RuntimeError):
            Settings(
                app_env="test",
                database_url="postgresql://unused",
                session_secret=secret,
                cookie_secure=False,
                cors_origins=(),
            )


def test_login_rate_limit_blocks_sixth_attempt_and_does_not_disclose_email() -> None:
    password = "a-long-test-password"
    user = {
        "id": uuid4(),
        "org_id": uuid4(),
        "email": "known@example.test",
        "password_hash": PasswordHasher(type=Type.ID).hash(password),
        "role": "owner",
        "is_active": True,
        "locked_until": None,
    }
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    known_database = FakeDatabase(user)
    unknown_database = FakeDatabase()
    with TestClient(create_app(settings, known_database)) as known_client:
        for _ in range(5):
            failed = known_client.post(
                "/auth/login",
                json={"email": user["email"], "password": "wrong-password"},
            )
            assert failed.status_code == 401
        known_limited = known_client.post(
            "/auth/login",
            json={"email": user["email"], "password": password},
        )
    with TestClient(create_app(settings, unknown_database)) as unknown_client:
        for _ in range(5):
            failed = unknown_client.post(
                "/auth/login",
                json={"email": "missing@example.test", "password": "wrong-password"},
            )
            assert failed.status_code == 401
        unknown_limited = unknown_client.post(
            "/auth/login",
            json={"email": "missing@example.test", "password": password},
        )
    assert known_limited.status_code == unknown_limited.status_code == 429
    assert known_limited.json() == unknown_limited.json()
    assert known_limited.headers["retry-after"] == unknown_limited.headers["retry-after"]


def test_success_resets_email_counter_and_logout_revokes_replayed_cookie() -> None:
    password = "a-long-test-password"
    user = {
        "id": uuid4(),
        "org_id": uuid4(),
        "email": "owner@example.test",
        "password_hash": PasswordHasher(type=Type.ID).hash(password),
        "role": "owner",
        "is_active": True,
        "locked_until": None,
    }
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    with TestClient(create_app(settings, FakeDatabase(user))) as client:
        for _ in range(4):
            assert client.post(
                "/auth/login",
                json={"email": user["email"], "password": "wrong-password"},
            ).status_code == 401
        assert client.post(
            "/auth/login",
            json={"email": user["email"], "password": password},
        ).status_code == 200
        for _ in range(5):
            fifth_failure = client.post(
                "/auth/login",
                json={"email": user["email"], "password": "wrong-password"},
            )
        assert fifth_failure.status_code == 401
        assert client.post(
            "/auth/login",
            json={"email": user["email"], "password": "wrong-password"},
        ).status_code == 429

    with TestClient(create_app(settings, FakeDatabase(user))) as logout_client:
        assert logout_client.post(
            "/auth/login",
            json={"email": user["email"], "password": password},
        ).status_code == 200
        replayed_cookie = logout_client.cookies.get("asa_session")
        assert replayed_cookie
        assert logout_client.post("/auth/logout").status_code == 200
        logout_client.cookies.set("asa_session", replayed_cookie)
        assert logout_client.get("/jobs").status_code == 401


def test_jobs_are_isolated_by_rls_using_real_fixture_data() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for the RLS test")

    suffix = uuid4().hex
    fixture_ids: list[str] = []
    owner_email = f"rls-owner-{suffix}@example.test"
    owner_password = "test-only-owner-password"
    owner_password_hash = PasswordHasher(type=Type.ID).hash(owner_password)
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
            cursor.execute(
                """
                INSERT INTO users (org_id, email, password_hash, full_name, role)
                VALUES (%s, %s, %s, 'RLS Test Owner', 'owner')
                RETURNING id
                """,
                (org_a, owner_email, owner_password_hash),
            )
            user_a = cursor.fetchone()[0]
            fixture_ids.extend((str(job_a), str(client_a), str(user_a)))

    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    database = Database(settings)
    try:
        with TestClient(create_app(settings, database)) as client:
            assert fetch_jobs(database) == []
            org_a_jobs = fetch_jobs(database, org_id=org_a)
            assert len(org_a_jobs) == 1
            assert org_a_jobs[0]["id"] == job_a
            assert fetch_jobs(database, org_id=org_b) == []

            unauthenticated = client.get("/jobs")
            assert unauthenticated.status_code == 401
            login = client.post(
                "/auth/login",
                json={"email": owner_email, "password": owner_password},
            )
            assert login.status_code == 200
            assert "HttpOnly" in login.headers["set-cookie"]
            assert len(client.get("/jobs").json()["items"]) == 1

            client.cookies.set(
                "asa_session",
                issue_session(user_a, org_b, "owner", TEST_SECRET, 900),
            )
            assert client.get("/jobs").status_code == 401
    finally:
        with psycopg.connect(migration_url) as migrator:
            with migrator.cursor() as cursor:
                cursor.execute("DELETE FROM jobs WHERE id = ANY(%s::uuid[])", (fixture_ids[2:3],))
                cursor.execute("DELETE FROM parties WHERE id = ANY(%s::uuid[])", (fixture_ids[3:4],))
                cursor.execute("DELETE FROM users WHERE id = ANY(%s::uuid[])", (fixture_ids[4:5],))
                cursor.execute("DELETE FROM org_counters WHERE org_id = ANY(%s::uuid[])", (fixture_ids[:2],))
                cursor.execute("DELETE FROM organizations WHERE id = ANY(%s::uuid[])", (fixture_ids[:2],))
