import os
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session

TEST_SECRET = "test-only-session-secret-that-is-at-least-32-bytes"


def test_profit_report_is_tenant_scoped_and_flags_missing_fx() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for profit report tests")

    suffix = uuid4().hex
    fixture: dict[str, object] = {}
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Profit {suffix}", f"profit-{suffix[:27]}"),
            )
            org_a = cursor.fetchone()[0]
            for seed in ("seed_default_org_settings", "seed_default_charge_types"):
                cursor.execute(f"SELECT {seed}(%s)", (org_a,))
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Profit Other {suffix}", f"profit-other-{suffix[:21]}"),
            )
            org_b = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_a, f"Profit Client {suffix}"),
            )
            client_a = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_b, f"Profit Other Client {suffix}"),
            )
            client_b = cursor.fetchone()[0]
            cursor.execute(
                "SELECT id FROM charge_types WHERE org_id = %s AND code = 'OCEAN_FREIGHT'",
                (org_a,),
            )
            charge_type_a = cursor.fetchone()[0]

            # Complete job in org A: PKR sell 125.50, no buy, so profit = 125.50.
            cursor.execute(
                """
                INSERT INTO jobs (org_id, client_id, mode, direction, origin, destination)
                VALUES (%s, %s, 'sea', 'import', 'Karachi', 'Jebel Ali') RETURNING id, job_number
                """,
                (org_a, client_a),
            )
            job_complete, job_number_complete = cursor.fetchone()
            fixture["job_complete_number"] = job_number_complete
            cursor.execute(
                """
                INSERT INTO job_charges
                    (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
                VALUES (%s, %s, %s, 'sell', 1, 125.50, 125.50, 'PKR', 'confirmed')
                """,
                (org_a, job_complete, charge_type_a),
            )

            # Incomplete job in org A: USD charge with no exchange rate locked.
            cursor.execute(
                """
                INSERT INTO jobs (org_id, client_id, mode, direction, origin, destination)
                VALUES (%s, %s, 'sea', 'import', 'Karachi', 'Jebel Ali') RETURNING id, job_number
                """,
                (org_a, client_a),
            )
            job_incomplete, job_number_incomplete = cursor.fetchone()
            fixture["job_incomplete_number"] = job_number_incomplete
            cursor.execute(
                """
                INSERT INTO job_charges
                    (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
                VALUES (%s, %s, %s, 'sell', 1, 300.00, 300.00, 'USD', 'confirmed')
                """,
                (org_a, job_incomplete, charge_type_a),
            )

            # Job in org B must never appear for org A.
            cursor.execute(
                """
                INSERT INTO jobs (org_id, client_id, mode, direction, origin, destination)
                VALUES (%s, %s, 'sea', 'export', 'Jebel Ali', 'Karachi') RETURNING job_number
                """,
                (org_b, client_b),
            )
            fixture["other_org_number"] = cursor.fetchone()[0]

            cursor.execute(
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', 'Profit Owner', 'owner') RETURNING id",
                (org_a, f"profit-{suffix}@example.test"),
            )
            user_a = cursor.fetchone()[0]

    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    database = Database(settings)
    with TestClient(create_app(settings, database)) as client:
        client.cookies.set(
            "asa_session",
            issue_session(user_a, org_a, "owner", TEST_SECRET, 900),
        )
        everything = client.get("/reports/job-profit")
        assert everything.status_code == 200
        items = {row["job_number"]: row for row in everything.json()["items"]}

        complete = items[fixture["job_complete_number"]]
        assert complete["profit_incomplete"] is False
        assert complete["profit_base"] == "125.50"

        incomplete = items[fixture["job_incomplete_number"]]
        assert incomplete["profit_incomplete"] is True
        assert incomplete["profit_base"] is None
        assert incomplete["sell_total_base"] is None
        assert incomplete["charges_missing_rate"] >= 1

        assert fixture["other_org_number"] not in items

        only_incomplete = client.get("/reports/job-profit", params={"incomplete": "true"})
        assert only_incomplete.status_code == 200
        numbers = [row["job_number"] for row in only_incomplete.json()["items"]]
        assert fixture["job_incomplete_number"] in numbers
        assert fixture["job_complete_number"] not in numbers

        export = client.get("/reports/job-profit.csv")
        assert export.status_code == 200
        assert export.headers["content-type"].startswith("text/csv")
        lines = export.text.strip().splitlines()
        assert lines[0].startswith("job_number,")
        assert any(line.startswith(f"{fixture['job_complete_number']},") and ",125.50," in line for line in lines)
        incomplete_line = next(line for line in lines if line.startswith(f"{fixture['job_incomplete_number']},"))
        assert ",true," in incomplete_line
