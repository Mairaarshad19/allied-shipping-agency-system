import os
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session

TEST_SECRET = "test-only-session-secret-that-is-at-least-32-bytes"


def test_dashboard_job_search_and_detail_use_tenant_scoped_reads() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for read endpoint tests")

    suffix = uuid4().hex
    fixture: dict[str, object] = {}
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Reads {suffix}", f"reads-{suffix[:27]}"),
            )
            org_a = cursor.fetchone()[0]
            fixture["org_a"] = org_a
            cursor.execute("SELECT seed_default_org_settings(%s)", (org_a,))
            cursor.execute("SELECT seed_default_charge_types(%s)", (org_a,))
            cursor.execute("SELECT seed_default_document_types(%s)", (org_a,))
            cursor.execute("SELECT seed_default_reminder_rules(%s)", (org_a,))
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Reads Other {suffix}", f"reads-other-{suffix[:22]}"),
            )
            org_b = cursor.fetchone()[0]
            fixture["org_b"] = org_b
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_a, f"Reads Client {suffix}"),
            )
            client_a = cursor.fetchone()[0]
            fixture["client_a"] = client_a
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_b, f"Reads Other Client {suffix}"),
            )
            client_b = cursor.fetchone()[0]
            fixture["client_b"] = client_b
            cursor.execute(
                """
                INSERT INTO jobs (org_id, client_id, mode, direction, origin, destination, pol, pod)
                VALUES (%s, %s, 'sea', 'import', 'Karachi', 'Jebel Ali', 'KHI', 'JEA')
                RETURNING id, job_number
                """,
                (org_a, client_a),
            )
            job_a, job_number = cursor.fetchone()
            fixture["job_a"] = job_a
            fixture["job_number"] = job_number
            cursor.execute(
                """
                INSERT INTO jobs (org_id, client_id, mode, direction, origin, destination)
                VALUES (%s, %s, 'sea', 'export', 'Jebel Ali', 'Karachi')
                RETURNING id
                """,
                (org_b, client_b),
            )
            job_b = cursor.fetchone()[0]
            fixture["job_b"] = job_b
            cursor.execute(
                "INSERT INTO job_references (org_id, job_id, reference_type, reference_value) "
                "VALUES (%s, %s, 'legacy_booking_id', '551') RETURNING id",
                (org_a, job_a),
            )
            fixture["reference_id"] = cursor.fetchone()[0]
            container_number = f"ABCD{int(suffix[:12], 16) % 10_000_000:07d}"
            cursor.execute(
                """
                INSERT INTO containers (org_id, job_id, size_type, container_number)
                VALUES (%s, %s, '20', %s) RETURNING id
                """,
                (org_a, job_a, container_number),
            )
            fixture["container_id"] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT id FROM charge_types WHERE org_id = %s AND code = 'OCEAN_FREIGHT'",
                (org_a,),
            )
            charge_type_id = cursor.fetchone()[0]
            cursor.execute(
                """
                INSERT INTO job_charges
                    (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
                VALUES (%s, %s, %s, 'sell', 1, 125.50, 125.50, 'PKR', 'confirmed')
                RETURNING id
                """,
                (org_a, job_a, charge_type_id),
            )
            fixture["charge_id"] = cursor.fetchone()[0]
            cursor.execute(
                """
                INSERT INTO reminders (org_id, job_id, rule_code, message, severity, due_at, dedupe_key)
                VALUES (%s, %s, 'container_number_missing', 'Fixture reminder', 'urgent', now(), %s)
                RETURNING id
                """,
                (org_a, job_a, f"reads-{suffix}"),
            )
            fixture["reminder_id"] = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', 'Reads Owner', 'owner') RETURNING id",
                (org_a, f"reads-{suffix}@example.test"),
            )
            fixture["user_id"] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT profit_base FROM job_profit WHERE org_id = %s AND job_id = %s",
                (org_a, job_a),
            )
            expected_profit = cursor.fetchone()[0]
            cursor.execute(
                "SELECT receivable_base, payable_base FROM job_outstanding WHERE org_id = %s AND job_id = %s",
                (org_a, job_a),
            )
            expected_outstanding = cursor.fetchone()

    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    database = Database(settings)
    try:
        with TestClient(create_app(settings, database)) as client:
            client.cookies.set(
                "asa_session",
                issue_session(fixture["user_id"], fixture["org_a"], "owner", TEST_SECRET, 900),
            )
            booking = client.get("/jobs", params={"q": "551"})
            job_number_search = client.get("/jobs", params={"q": fixture["job_number"]})
            container_search = client.get("/jobs", params={"q": container_number})
            assert booking.status_code == job_number_search.status_code == container_search.status_code == 200
            assert [row["id"] for row in booking.json()["items"]] == [str(fixture["job_a"])]
            assert [row["id"] for row in job_number_search.json()["items"]] == [str(fixture["job_a"])]
            assert [row["id"] for row in container_search.json()["items"]] == [str(fixture["job_a"])]

            dashboard = client.get("/dashboard").json()
            status_counts = {row["operational_status"]: row["job_count"] for row in dashboard["active_jobs_by_status"]}
            assert status_counts["new"] == 1
            assert len(dashboard["open_reminders"]) == 1
            assert dashboard["open_reminders"][0]["id"] == str(fixture["reminder_id"])
            assert dashboard["missing_documents"]

            detail_response = client.get(f"/jobs/{fixture['job_a']}")
            assert detail_response.status_code == 200, detail_response.text
            detail = detail_response.json()
            assert detail["profit"]["profit_base"] == format(expected_profit, "f")
            assert detail["outstanding"]["receivable_base"] == format(expected_outstanding[0], "f")
            assert detail["outstanding"]["payable_base"] == format(expected_outstanding[1], "f")
            assert isinstance(detail["charges"][0]["amount"], str)
            assert detail["charges"][0]["amount"] == "125.50"

            other_tenant = client.get(f"/jobs/{fixture['job_b']}")
            assert other_tenant.status_code == 404
    finally:
        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM reminders WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM job_charge_revisions WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM job_charges WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM job_references WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM containers WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM jobs WHERE org_id = ANY(%s::uuid[])", ([fixture["org_a"], fixture["org_b"]],))
                cursor.execute("DELETE FROM parties WHERE org_id = ANY(%s::uuid[])", ([fixture["org_a"], fixture["org_b"]],))
                cursor.execute("DELETE FROM users WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM org_counters WHERE org_id = ANY(%s::uuid[])", ([fixture["org_a"], fixture["org_b"]],))
                cursor.execute("DELETE FROM org_settings WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM document_types WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM reminder_rules WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM charge_types WHERE org_id = %s", (fixture["org_a"],))
                cursor.execute("DELETE FROM organizations WHERE id = ANY(%s::uuid[])", ([fixture["org_a"], fixture["org_b"]],))
