import getpass
import os
import secrets
from unittest.mock import patch
from uuid import uuid4

import psycopg
from argon2 import PasswordHasher, Type
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.scripts import reset_password


def test_password_reset_rejects_old_password_and_accepts_new_password(monkeypatch) -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for password reset tests")

    suffix = uuid4().hex
    email = f"reset-{suffix}@example.test"
    old_password = secrets.token_urlsafe(24)
    new_password = secrets.token_urlsafe(24)
    fixture: dict[str, object] = {}

    try:
        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO organizations (name, slug, base_currency) "
                    "VALUES (%s, %s, 'PKR') RETURNING id",
                    (f"Password Reset {suffix}", f"password-reset-{suffix[:20]}"),
                )
                org_id = cursor.fetchone()[0]
                fixture["org_id"] = org_id
                cursor.execute("SELECT set_config('app.org_id', %s, true)", (str(org_id),))
                cursor.execute(
                    "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                    "VALUES (%s, %s, %s, 'Reset Test Owner', 'owner') RETURNING id",
                    (org_id, email, PasswordHasher(type=Type.ID).hash(old_password)),
                )
                fixture["user_id"] = cursor.fetchone()[0]

        monkeypatch.setenv("DATABASE_MIGRATION_URL", migration_url)
        with (
            patch("builtins.input", return_value=email),
            patch.object(
                getpass,
                "getpass",
                side_effect=(new_password, new_password),
            ),
        ):
            assert reset_password.main() == 0

        settings = Settings(
            app_env="test",
            database_url=app_url,
            session_secret=secrets.token_urlsafe(32),
            cookie_secure=False,
            cors_origins=(),
        )
        database = Database(settings)
        try:
            with TestClient(create_app(settings, database)) as client:
                old_login = client.post(
                    "/auth/login",
                    json={"email": email, "password": old_password},
                )
                new_login = client.post(
                    "/auth/login",
                    json={"email": email, "password": new_password},
                )

            assert old_login.status_code == 401
            assert new_login.status_code == 200
            assert new_login.json() == {"status": "ok"}
        finally:
            database.close()
    finally:
        if "org_id" in fixture:
            with psycopg.connect(migration_url) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM users WHERE org_id = %s", (fixture["org_id"],))
                    cursor.execute("DELETE FROM organizations WHERE id = %s", (fixture["org_id"],))
