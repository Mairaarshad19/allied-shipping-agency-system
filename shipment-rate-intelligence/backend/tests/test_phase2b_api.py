import os
from decimal import Decimal
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session

TEST_SECRET = "phase2b-only-session-secret-at-least-32-bytes"


def _identity(migration_url: str, label: str):
    suffix = uuid4().hex
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"{label} {suffix}", f"{label.lower().replace(' ', '-')}-{suffix[:24]}"),
            )
            org_id = cursor.fetchone()[0]
            for function in (
                "seed_default_org_settings",
                "seed_default_document_types",
                "seed_default_reminder_rules",
                "seed_default_charge_types",
                "seed_default_event_types",
            ):
                cursor.execute(f"SELECT {function}(%s)", (org_id,))
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_id, f"{label} Client {suffix}"),
            )
            client_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['supplier']) RETURNING id",
                (org_id, f"{label} Supplier {suffix}"),
            )
            supplier_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', %s, 'owner') RETURNING id",
                (org_id, f"{label.lower()}-{suffix}@example.test", f"{label} Owner"),
            )
            owner_id = cursor.fetchone()[0]
    return org_id, owner_id, client_id, supplier_id, suffix


def _client(app_url: str, org_id, user_id, role: str = "owner"):
    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    client = TestClient(create_app(settings, Database(settings)))
    client.__enter__()
    client.cookies.set("asa_session", issue_session(user_id, org_id, role, TEST_SECRET, 900))
    return client


def test_auth_parties_lookups_and_duplicate_name_warning() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for Phase 2B tests")

    org_id, owner_id, _, _, suffix = _identity(migration_url, "Phase2B API")
    api = _client(app_url, org_id, owner_id)
    try:
        me = api.get("/auth/me")
        assert me.status_code == 200
        assert me.json() == {"name": "Phase2B API Owner", "role": "owner"}

        created = api.post(
            "/parties",
            json={
                "name": f"Blue Harbor {suffix}",
                "types": ["supplier", "shipping_line"],
                "phone": "+92 300 0000000",
                "email": "ops@example.test",
                "notes": "Preferred contact",
            },
        )
        assert created.status_code == 201, created.text
        assert created.json()["types"] == ["supplier", "shipping_line"]
        assert created.json()["notes"] == "Preferred contact"

        duplicate = api.post(
            "/parties",
            json={"name": f"  blue harbor {suffix} ", "types": ["supplier"]},
        )
        assert duplicate.status_code == 409
        assert duplicate.headers["X-Duplicate-Name"] == "true"
        assert "already exists" in duplicate.json()["detail"]

        updated = api.patch(
            f"/parties/{created.json()['id']}",
            json={"notes": "Call before pickup"},
        )
        assert updated.status_code == 200
        assert updated.json()["notes"] == "Call before pickup"

        filtered = api.get("/parties", params={"type": "shipping_line", "q": "blue harbor"})
        assert filtered.status_code == 200
        assert [item["id"] for item in filtered.json()["items"]] == [created.json()["id"]]

        lookups = api.get("/lookups")
        assert lookups.status_code == 200, lookups.text
        assert lookups.json()["base_currency"] == "PKR"
        assert lookups.json()["job_number_prefix"]
        assert any(item["code"] == "OCEAN_FREIGHT" for item in lookups.json()["charge_types"])
        assert any("required_import" in item for item in lookups.json()["document_types"])
        assert any(item["code"] == "booking_confirmed" for item in lookups.json()["event_types"])
    finally:
        api.__exit__(None, None, None)


def test_booking_551_multicurrency_charges_invoices_payments_and_tenant_isolation() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for Phase 2B tests")

    org_id, owner_id, client_id, _, suffix = _identity(migration_url, "Phase2B Finance")
    other_org, other_owner, _, _, _ = _identity(migration_url, "Phase2B Other")
    api = _client(app_url, org_id, owner_id)
    try:
        job_response = api.post(
            "/jobs",
            headers={"Idempotency-Key": f"p2b-job-{suffix}"},
            json={
                "client_id": str(client_id),
                "direction": "import",
                "mode": "sea",
                "origin": "KRPKE",
                "destination": "AEJEA",
                "legacy_booking_id": "551",
            },
        )
        assert job_response.status_code == 201, job_response.text
        job_id = job_response.json()["id"]
        dashboard = api.get("/dashboard")
        assert dashboard.status_code == 200, dashboard.text
        assert dashboard.json()["active_jobs_total"] >= 1
        assert any(job["job_id"] == job_id for job in dashboard.json()["job_profit"])

        container = api.post(
            f"/jobs/{job_id}/containers",
            headers={"Idempotency-Key": f"p2b-container-{suffix}"},
            json={"size_type": "40"},
        )
        assert container.status_code == 201, container.text
        assert container.json()["container_number"] is None

        fx = api.post(
            "/exchange-rates",
            headers={"Idempotency-Key": f"p2b-fx-{suffix}"},
            json={"base": "PKR", "quote": "USD", "rate": "280.00000000"},
        )
        assert fx.status_code == 201, fx.text

        buying = api.post(
            f"/jobs/{job_id}/charges",
            headers={"Idempotency-Key": f"p2b-buy-{suffix}"},
            json={
                "charge_code": "OCEAN_FREIGHT",
                "side": "buy",
                "quantity": "1",
                "unit_amount": "100.00",
                "currency": "USD",
                "status": "confirmed",
            },
        )
        assert buying.status_code == 201, buying.text
        locked = api.post(f"/charges/{buying.json()['id']}/lock-rate", json={})
        assert locked.status_code == 200, locked.text
        assert locked.json()["exchange_rate_to_base"] == "280.00000000"

        selling_charges = []
        for index, amount in enumerate(("100.00", "250.00"), start=1):
            selling = api.post(
                f"/jobs/{job_id}/charges",
                headers={"Idempotency-Key": f"p2b-sell-{index}-{suffix}"},
                json={
                    "charge_code": "OCEAN_FREIGHT",
                    "side": "sell",
                    "quantity": "1",
                    "unit_amount": amount,
                    "currency": "PKR",
                    "status": "confirmed",
                },
            )
            assert selling.status_code == 201, selling.text
            selling_charges.append(selling.json())

        detail = api.get(f"/jobs/{job_id}")
        assert detail.status_code == 200, detail.text
        assert isinstance(detail.json()["profit"]["profit_base"], str)
        assert detail.json()["profit"]["profit_base"] == "-27650.00"
        assert detail.json()["profit"]["profit_incomplete"] is False
        assert detail.json()["next_actions"] is not None

        issued_invoices = []
        for index, charge in enumerate(selling_charges, start=1):
            invoice = api.post(
                f"/jobs/{job_id}/invoices",
                headers={"Idempotency-Key": f"p2b-invoice-{index}-{suffix}"},
                json={"charge_ids": [charge["id"]]},
            )
            assert invoice.status_code == 201, invoice.text
            issued = api.post(f"/invoices/{invoice.json()['id']}/issue", json={})
            assert issued.status_code == 200, issued.text
            issued_invoices.append(issued.json())

        for index, (invoice, total) in enumerate(zip(issued_invoices, ("100.00", "250.00")), start=1):
            total_amount = Decimal(total)
            first = f"{total_amount * Decimal('0.4'):.2f}"
            second = f"{total_amount * Decimal('0.6'):.2f}"
            for payment_index, amount in enumerate((first, second), start=1):
                payment = api.post(
                    f"/invoices/{invoice['id']}/payments",
                    headers={"Idempotency-Key": f"p2b-payment-{index}-{payment_index}-{suffix}"},
                    json={"amount": amount, "currency": "PKR", "method": "bank_transfer"},
                )
                assert payment.status_code == 201, payment.text
            overpayment = api.post(
                f"/invoices/{invoice['id']}/payments",
                headers={"Idempotency-Key": f"p2b-overpay-{index}-{suffix}"},
                json={"amount": "0.01", "currency": "PKR", "method": "bank_transfer"},
            )
            assert overpayment.status_code == 409

        final_detail = api.get(f"/jobs/{job_id}")
        assert final_detail.status_code == 200
        assert {invoice["status"] for invoice in final_detail.json()["invoices"]} == {"issued"}
        assert all(Decimal(invoice["balance"]) == 0 for invoice in final_detail.json()["invoices"])
        assert final_detail.json()["financial_status"] == "paid"
        assert len(final_detail.json()["invoices"]) == 2
        assert api.patch(f"/invoices/{issued_invoices[0]['id']}", json={"total": "1.00"}).status_code == 404

        other_api = _client(app_url, other_org, other_owner)
        try:
            assert other_api.get(f"/jobs/{job_id}").status_code == 404
        finally:
            other_api.__exit__(None, None, None)
    finally:
        api.__exit__(None, None, None)
