import os
from uuid import uuid4

import psycopg
import pytest


def _urls() -> tuple[str, str]:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        pytest.skip("DATABASE_URL and DATABASE_MIGRATION_URL are required")
    return migration_url, app_url


def test_app_user_cannot_update_proposal_status_directly() -> None:
    _, app_url = _urls()
    with psycopg.connect(app_url) as connection:
        with connection.transaction():
            connection.execute("SELECT set_config('app.org_id', %s, true)", (str(uuid4()),))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute("UPDATE chat_proposals SET status = 'confirmed' WHERE false")


def test_reject_refuses_proposal_from_another_organization() -> None:
    migration_url, app_url = _urls()
    suffix = uuid4().hex
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Perm A {suffix}", f"perm-a-{suffix[:27]}"),
            )
            org_a = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Perm B {suffix}", f"perm-b-{suffix[:27]}"),
            )
            org_b = cursor.fetchone()[0]
    with psycopg.connect(app_url) as connection:
        with connection.transaction():
            connection.execute("SELECT set_config('app.org_id', %s, true)", (str(org_a),))
            with pytest.raises(psycopg.errors.RaiseException, match="does not match app.org_id"):
                connection.execute(
                    "SELECT reject_chat_proposal(%s, %s, %s, %s)",
                    (str(org_b), str(uuid4()), str(uuid4()), "test"),
                )
