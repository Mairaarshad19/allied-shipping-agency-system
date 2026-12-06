import json
import os
from datetime import date
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session

TEST_SECRET = "test-only-session-secret-that-is-at-least-32-bytes"


def _setup_org():
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for accounts UI tests")

    suffix = uuid4().hex
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Accounts UI {suffix}", f"accounts-ui-{suffix[:24]}"),
            )
            org_id = cursor.fetchone()[0]
            cursor.execute("SELECT seed_default_org_settings(%s)", (org_id,))
            cursor.execute("SELECT seed_default_charge_types(%s)", (org_id,))
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_id, f"UI Client {suffix}"),
            )
            client_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['supplier']) RETURNING id",
                (org_id, f"UI Supplier {suffix}"),
            )
            supplier_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', 'UI Owner', 'owner') RETURNING id",
                (org_id, f"accounts-ui-{suffix}@example.test"),
            )
            user_id = cursor.fetchone()[0]

    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    client = TestClient(create_app(settings, Database(settings)))
    client.cookies.set("asa_session", issue_session(user_id, org_id, "owner", TEST_SECRET, 900))
    return migration_url, app_url, org_id, client_id, supplier_id, user_id, client


def _create_job(client: TestClient, client_id, **details):
    response = client.post(
        "/jobs",
        headers={"Idempotency-Key": f"accounts-ui-{uuid4().hex}"},
        json={"client_id": str(client_id), "destination": "Jebel Ali", **details},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_home_lists_only_active_jobs_and_applies_each_operations_rule() -> None:
    _, _, _, client_id, _, _, client = _setup_org()
    with client:
        default_job = _create_job(client, client_id)
        docs_complete = _create_job(client, client_id)
        all_complete = _create_job(client, client_id)
        closed_job = _create_job(client, client_id)
        for job, values in (
            (docs_complete, {
                "bl_status": "bl_confirmed",
                "gp_shared": True,
                "bank_certificate_status": "received",
            }),
            (all_complete, {
                "bl_status": "bl_confirmed",
                "gp_shared": True,
                "bank_certificate_status": "delivered",
            }),
            (closed_job, {"bl_status": "bl_confirmed", "gp_shared": True, "bank_certificate_status": "delivered"}),
        ):
            updated = client.put(f"/jobs/{job['id']}/operations", json=values)
            assert updated.status_code == 200, updated.text
        closed_response = client.patch(f"/jobs/{closed_job['id']}/status", json={"status": "loaded"})
        assert closed_response.status_code == 200, closed_response.text

        home = client.get("/home")
        assert home.status_code == 200, home.text
        payload = home.json()
        active_ids = {row["id"] for row in payload["active_shipments"]["rows"]}
        docs_ids = {row["id"] for row in payload["pending_documentation"]["rows"]}
        bank_ids = {row["id"] for row in payload["pending_bank_certificates"]["rows"]}
        assert active_ids == {default_job["id"], docs_complete["id"], all_complete["id"]}
        assert docs_ids == {default_job["id"]}
        assert bank_ids == {default_job["id"], docs_complete["id"]}
        for key, ids in (
            ("active_shipments", active_ids),
            ("pending_documentation", docs_ids),
            ("pending_bank_certificates", bank_ids),
        ):
            assert payload[key]["count"] == len(ids)
            assert all(
                {"id", "job_number", "client_name", "destination"} <= row.keys()
                for row in payload[key]["rows"]
            )

        dashboard = client.get("/dashboard")
        assert dashboard.status_code == 200


def test_operations_put_is_partial_and_job_get_includes_ui_fields() -> None:
    _, _, _, client_id, _, _, client = _setup_org()
    with client:
        job = _create_job(
            client,
            client_id,
            shipper_name="Operations UI Shipper",
            shipping_line_name="Operations UI Line",
            container_count=4,
            container_size="20",
        )
        first = client.put(
            f"/jobs/{job['id']}/operations",
            json={"bl_status": "checking_copy", "gp_shared": True},
        )
        assert first.status_code == 200, first.text
        second = client.put(
            f"/jobs/{job['id']}/operations",
            json={"bank_certificate_status": "received"},
        )
        assert second.status_code == 200, second.text
        assert second.json() == {
            "bl_status": "checking_copy",
            "gp_shared": True,
            "bank_certificate_status": "received",
        }
        vessel = client.patch(f"/jobs/{job['id']}/vessel", json={"vessel_name": "Accounts Vessel"})
        assert vessel.status_code == 200, vessel.text

        details = client.get(f"/jobs/{job['id']}")
        assert details.status_code == 200, details.text
        body = details.json()
        assert body["operations"] == second.json()
        assert body["shipper_name"] == "Operations UI Shipper"
        assert body["shipping_line_name"] == "Operations UI Line"
        assert body["container_count"] == 4
        assert body["container_size"] == "20"
        assert body["vessel_name"] == "Accounts Vessel"
        assert body["status_label"] == "At port"

        empty_job = _create_job(client, client_id)
        empty_details = client.get(f"/jobs/{empty_job['id']}").json()
        assert empty_details["operations"] == {
            "bl_status": None,
            "gp_shared": False,
            "bank_certificate_status": None,
        }

        invalid = client.put(f"/jobs/{job['id']}/operations", json={"bl_status": "final"})
        assert invalid.status_code == 422


def test_accounts_totals_overdue_strings_profit_completeness_and_details() -> None:
    migration_url, _, org_id, client_id, supplier_id, user_id, client = _setup_org()
    with client:
        job = _create_job(client, client_id, shipper_name="Accounts Sender")
        closed_job = _create_job(client, client_id)
        closed = client.patch(f"/jobs/{closed_job['id']}/status", json={"status": "loaded"})
        assert closed.status_code == 200

        with psycopg.connect(migration_url) as connection:
            overdue_id = uuid4()
            overdue_number = f"UI-OVERDUE-{uuid4().hex[:8]}"
            due_date = date(2000, 1, 1)
            connection.execute(
                """
                INSERT INTO invoices
                    (id, org_id, job_id, invoice_number, status, currency, base_currency,
                     fx_rate, fx_source, fx_locked_at, subtotal, tax_total, total, snapshot,
                     client_id, issued_by, issue_date, due_date)
                VALUES (%s, %s, %s, %s, 'issued', 'PKR', 'PKR', 1, 'identity', now(),
                        1250, 0, 1250, %s, %s, %s, %s, %s)
                """,
                (
                    overdue_id,
                    org_id,
                    job["id"],
                    overdue_number,
                    json.dumps({"ui_test": True}),
                    client_id,
                    user_id,
                    date(1999, 12, 1),
                    due_date,
                ),
            )
            connection.execute(
                """
                INSERT INTO supplier_bills (org_id, job_id, supplier_id, bill_number, currency, amount)
                VALUES (%s, %s, %s, %s, 'PKR', 700)
                """,
                (org_id, job["id"], supplier_id, f"UI-BILL-{uuid4().hex[:8]}"),
            )
            charge_type_id = connection.execute(
                "SELECT id FROM charge_types WHERE org_id = %s ORDER BY code LIMIT 1",
                (org_id,),
            ).fetchone()[0]
            expected_client_name = connection.execute(
                "SELECT name FROM parties WHERE org_id = %s AND id = %s",
                (org_id, client_id),
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO job_charges
                    (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency)
                VALUES (%s, %s, %s, 'buy', 1, 100, 100, 'USD')
                """,
                (org_id, job["id"], charge_type_id),
            )

        summary = client.get("/accounts/summary")
        assert summary.status_code == 200, summary.text
        totals = summary.json()
        assert totals["total_receivable_pkr"] == "1250.0000"
        assert totals["total_payable_pkr"] == "700.0000"
        overdue = totals["overdue_invoices"]
        assert overdue["count"] == 1
        assert overdue["total_pkr"] == "1250.0000"
        assert overdue["rows"] == [{
            "invoice_number": overdue_number,
            "job_number": job["job_number"],
            "client_name": expected_client_name,
            "due_date": due_date.isoformat(),
            "balance_pkr": "1250.0000",
        }]

        jobs = client.get("/accounts/jobs")
        assert jobs.status_code == 200, jobs.text
        listing = next(row for row in jobs.json()["items"] if row["id"] == job["id"])
        assert listing["payable_pkr"] == "700.0000"
        assert listing["receivable_pkr"] == "1250.0000"
        assert listing["profit_incomplete"] is True
        assert listing["profit_pkr"] is None
        assert all(row["id"] != closed_job["id"] for row in jobs.json()["items"])

        detail = client.get(f"/accounts/jobs/{job['id']}")
        assert detail.status_code == 200, detail.text
        account = detail.json()
        assert account["shipper_name"] == "Accounts Sender"
        assert account["client_name"].startswith("UI Client ")
        assert account["status"] == "Pending"
        assert account["payable_pkr"] == "700.0000"
        assert account["receivable_pkr"] == "1250.0000"
        assert account["profit_pkr"] is None
        assert account["profit_incomplete"] is True

        closed_detail = client.get(f"/accounts/jobs/{closed_job['id']}")
        assert closed_detail.status_code == 200
        assert closed_detail.json()["status"] == "Closed"


def test_other_organization_gets_empty_lists_and_job_not_found() -> None:
    _, app_url, org_id, client_id, _, _, client = _setup_org()
    _, _, other_org_id, _, _, other_user_id, _ = _setup_org()
    with client:
        job = _create_job(client, client_id)
        client.cookies.set(
            "asa_session",
            issue_session(other_user_id, other_org_id, "owner", TEST_SECRET, 900),
        )
        assert client.get("/home").json()["active_shipments"]["rows"] == []
        assert client.get("/accounts/jobs").json()["items"] == []
        assert client.get(f"/accounts/jobs/{job['id']}").status_code == 404
        assert client.get(f"/jobs/{job['id']}").status_code == 404
