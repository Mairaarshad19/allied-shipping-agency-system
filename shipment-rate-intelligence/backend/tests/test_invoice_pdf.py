import json
import os
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session

TEST_SECRET = "test-only-session-secret-that-is-at-least-32-bytes"


def _create_identity(migration_url: str, label: str):
    suffix = uuid4().hex
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"{label} {suffix}", f"pdf-{suffix[:24]}"),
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
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', %s, 'owner') RETURNING id",
                (org_id, f"{label.lower()}-{suffix}@example.test", f"{label} Owner"),
            )
            user_id = cursor.fetchone()[0]
    return org_id, user_id, client_id, suffix


def _api_client(app_url: str, org_id, user_id) -> TestClient:
    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    client = TestClient(create_app(settings, Database(settings)))
    client.__enter__()
    client.cookies.set("asa_session", issue_session(user_id, org_id, "owner", TEST_SECRET, 900))
    return client


def _create_job(api: TestClient, client_id, suffix: str) -> str:
    response = api.post(
        "/jobs",
        headers={"Idempotency-Key": f"pdf-job-{suffix}"},
        json={"client_id": str(client_id), "direction": "import", "mode": "sea"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_invoice_pdf_endpoint_access_and_content() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for invoice PDF tests")

    org_id, user_id, client_id, suffix = _create_identity(migration_url, "Invoice PDF")
    other_org, other_user, _, _ = _create_identity(migration_url, "Other Invoice PDF")
    api = _api_client(app_url, org_id, user_id)
    other_api = _api_client(app_url, other_org, other_user)
    try:
        job_id = _create_job(api, client_id, suffix)
        charge = api.post(
            f"/jobs/{job_id}/charges",
            headers={"Idempotency-Key": f"pdf-charge-{suffix}"},
            json={
                "charge_code": "OCEAN_FREIGHT",
                "side": "sell",
                "quantity": "1",
                "unit_amount": "125.00",
                "currency": "PKR",
                "status": "confirmed",
            },
        )
        assert charge.status_code == 201, charge.text
        invoice = api.post(
            f"/jobs/{job_id}/invoices",
            headers={"Idempotency-Key": f"pdf-invoice-{suffix}"},
            json={"charge_ids": [charge.json()["id"]]},
        )
        assert invoice.status_code == 201, invoice.text
        invoice_id = invoice.json()["id"]
        assert api.get(f"/invoices/{invoice_id}/pdf").status_code == 409
        assert other_api.get(f"/invoices/{invoice_id}/pdf").status_code == 404

        issued = api.post(f"/invoices/{invoice_id}/issue", json={})
        assert issued.status_code == 200, issued.text
        payment = api.post(
            f"/invoices/{invoice_id}/payments",
            headers={"Idempotency-Key": f"pdf-payment-{suffix}"},
            json={"amount": "25.00", "currency": "PKR", "method": "bank_transfer"},
        )
        assert payment.status_code == 201, payment.text

        pdf_response = api.get(f"/invoices/{invoice_id}/pdf")
        assert pdf_response.status_code == 200
        assert pdf_response.headers["content-type"] == "application/pdf"
        assert pdf_response.content.startswith(b"%PDF")
        assert invoice.json()["invoice_number"].encode() in pdf_response.content
        assert b"125.0000 PKR" in pdf_response.content
        assert b"Payments received: 25.0000 PKR" in pdf_response.content
        assert b"Balance: 100.0000 PKR" in pdf_response.content
        assert b"PKR equivalent:" not in pdf_response.content
        assert b"[Company name]" in pdf_response.content
        assert other_api.get(f"/invoices/{invoice_id}/pdf").status_code == 404

        voided = api.post(f"/invoices/{invoice_id}/void", json={"reason": "PDF test"})
        assert voided.status_code == 200, voided.text
        assert api.get(f"/invoices/{invoice_id}/pdf").status_code == 409

        api.cookies.clear()
        assert api.get(f"/invoices/{invoice_id}/pdf").status_code == 401
    finally:
        other_api.__exit__(None, None, None)
        api.__exit__(None, None, None)


def test_usd_invoice_pdf_shows_locked_pkr_equivalent() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for invoice PDF tests")

    org_id, user_id, client_id, suffix = _create_identity(migration_url, "USD Invoice PDF")
    api = _api_client(app_url, org_id, user_id)
    try:
        job_id = _create_job(api, client_id, suffix)
        invoice_id = uuid4()
        invoice_number = f"USD-{suffix[:12]}"
        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO invoices
                        (id, org_id, job_id, invoice_number, status, currency, base_currency,
                         fx_rate, fx_source, fx_locked_at, subtotal, tax_total, total, snapshot,
                         client_id, issued_by)
                    VALUES (%s, %s, %s, %s, 'draft', 'USD', 'PKR', 280, 'manual', now(),
                            100, 0, 100, %s, %s, %s)
                    """,
                    (invoice_id, org_id, job_id, invoice_number, json.dumps({"job_id": job_id}), client_id, user_id),
                )
                cursor.execute(
                    """
                    INSERT INTO invoice_lines
                        (org_id, invoice_id, line_no, description, quantity, unit_price, amount, tax_amount)
                    VALUES (%s, %s, 1, 'USD freight', 1, 100, 100, 0)
                    """,
                    (org_id, invoice_id),
                )
                cursor.execute(
                    "UPDATE invoices SET status = 'issued', issue_date = current_date WHERE org_id = %s AND id = %s",
                    (org_id, invoice_id),
                )

        response = api.get(f"/invoices/{invoice_id}/pdf")
        assert response.status_code == 200, response.text
        assert response.content.startswith(b"%PDF")
        assert invoice_number.encode() in response.content
        assert b"Total: 100.0000 USD" in response.content
        assert b"PKR equivalent: 28000.0000 PKR" in response.content
    finally:
        api.__exit__(None, None, None)


def test_invoice_company_settings_are_scoped_and_used_in_pdf() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for invoice PDF tests")

    org_id, user_id, client_id, suffix = _create_identity(migration_url, "Invoice company settings")
    other_org, other_user, _, _ = _create_identity(migration_url, "Other invoice company settings")
    api = _api_client(app_url, org_id, user_id)
    other_api = _api_client(app_url, other_org, other_user)
    fields = {
        "invoice_company_name": " Northstar Logistics ",
        "invoice_address": " 10 Harbor Road ",
        "invoice_phone": " +92 300 1234567 ",
        "invoice_bank_details": " Bank: Example, Account: 12345 ",
        "invoice_footer": " Thank you for your business ",
    }
    try:
        assert api.get("/settings/invoice-company").json() == {key: "" for key in fields}
        assert other_api.get("/settings/invoice-company").json() == {key: "" for key in fields}

        saved = api.put("/settings/invoice-company", json=fields)
        assert saved.status_code == 200, saved.text
        expected = {key: value.strip() for key, value in fields.items()}
        assert saved.json() == expected
        assert api.get("/settings/invoice-company").json() == expected
        assert other_api.get("/settings/invoice-company").json() == {key: "" for key in fields}

        unknown = api.put("/settings/invoice-company", json={**expected, "unknown": "value"})
        assert unknown.status_code == 422
        assert api.put(
            "/settings/invoice-company",
            json={**expected, "invoice_footer": "x" * 501},
        ).status_code == 422

        job_id = _create_job(api, client_id, suffix)
        invoice_id = uuid4()
        invoice_number = f"SETTINGS-{suffix[:12]}"
        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO invoices
                        (id, org_id, job_id, invoice_number, status, currency, base_currency,
                         fx_rate, fx_source, fx_locked_at, subtotal, tax_total, total, snapshot,
                         client_id, issued_by)
                    VALUES (%s, %s, %s, %s, 'draft', 'USD', 'PKR', 280, 'manual', now(),
                            100, 0, 100, %s, %s, %s)
                    """,
                    (invoice_id, org_id, job_id, invoice_number, json.dumps({"job_id": job_id}), client_id, user_id),
                )
                cursor.execute(
                    """
                    INSERT INTO invoice_lines
                        (org_id, invoice_id, line_no, description, quantity, unit_price, amount, tax_amount)
                    VALUES (%s, %s, 1, 'USD freight', 1, 100, 100, 0)
                    """,
                    (org_id, invoice_id),
                )
                cursor.execute(
                    "UPDATE invoices SET status = 'issued', issue_date = current_date WHERE org_id = %s AND id = %s",
                    (org_id, invoice_id),
                )

        pdf_response = api.get(f"/invoices/{invoice_id}/pdf")
        assert pdf_response.status_code == 200, pdf_response.text
        for value in expected.values():
            assert value.encode() in pdf_response.content

        api.cookies.clear()
        assert api.get("/settings/invoice-company").status_code == 401
        assert api.put("/settings/invoice-company", json=expected).status_code == 401
    finally:
        other_api.__exit__(None, None, None)
        api.__exit__(None, None, None)


def test_foreign_currency_charge_invoice_requires_single_locked_currency() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for invoice PDF tests")

    org_id, user_id, client_id, suffix = _create_identity(migration_url, "Foreign invoice")
    api = _api_client(app_url, org_id, user_id)
    try:
        job_id = _create_job(api, client_id, suffix)

        def create_charge(currency: str) -> str:
            response = api.post(
                f"/jobs/{job_id}/charges",
                headers={"Idempotency-Key": f"foreign-{currency.lower()}-{suffix}"},
                json={
                    "charge_code": "OCEAN_FREIGHT",
                    "side": "sell",
                    "quantity": "1",
                    "unit_amount": "100.00",
                    "currency": currency,
                    "status": "confirmed",
                },
            )
            assert response.status_code == 201, response.text
            return response.json()["id"]

        usd_charge_id = create_charge("USD")
        unlocked = api.post(
            f"/jobs/{job_id}/invoices",
            headers={"Idempotency-Key": f"foreign-unlocked-invoice-{suffix}"},
            json={"charge_ids": [usd_charge_id], "currency": "USD"},
        )
        assert unlocked.status_code == 422
        assert unlocked.json()["detail"] == "Lock an exchange rate for every foreign-currency sell charge before invoicing."

        for currency, rate in (("USD", "280"), ("EUR", "300")):
            exchange = api.post(
                "/exchange-rates",
                headers={"Idempotency-Key": f"foreign-rate-{currency.lower()}-{suffix}"},
                json={"base": "PKR", "quote": currency, "rate": rate},
            )
            assert exchange.status_code == 201, exchange.text

        locked_usd = api.post(f"/charges/{usd_charge_id}/lock-rate", json={})
        assert locked_usd.status_code == 200, locked_usd.text
        eur_charge_id = create_charge("EUR")
        locked_eur = api.post(f"/charges/{eur_charge_id}/lock-rate", json={})
        assert locked_eur.status_code == 200, locked_eur.text

        mixed = api.post(
            f"/jobs/{job_id}/invoices",
            headers={"Idempotency-Key": f"foreign-mixed-invoice-{suffix}"},
            json={"charge_ids": [usd_charge_id, eur_charge_id], "currency": "USD"},
        )
        assert mixed.status_code == 422
        assert mixed.json()["detail"] == "Invoice charges must all use the same currency."

        invoice = api.post(
            f"/jobs/{job_id}/invoices",
            headers={"Idempotency-Key": f"foreign-usd-invoice-{suffix}"},
            json={"charge_ids": [usd_charge_id], "currency": "USD"},
        )
        assert invoice.status_code == 201, invoice.text
        assert invoice.json()["status"] == "draft"
        assert invoice.json()["currency"] == "USD"
        assert invoice.json()["total"] == "100.0000"

        issued = api.post(f"/invoices/{invoice.json()['id']}/issue", json={})
        assert issued.status_code == 200, issued.text

        pdf = api.get(f"/invoices/{invoice.json()['id']}/pdf")
        assert pdf.status_code == 200, pdf.text
        assert b"Total: 100.0000 USD" in pdf.content
        assert b"PKR equivalent: 28000.0000 PKR" in pdf.content
    finally:
        api.__exit__(None, None, None)
