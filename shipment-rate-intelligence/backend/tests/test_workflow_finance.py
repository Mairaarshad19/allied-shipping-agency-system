import os
from decimal import Decimal
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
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
            user_id = cursor.fetchone()[0]
    return org_id, user_id, client_id, supplier_id, suffix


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


def test_documents_finance_reminders_and_proposals_end_to_end() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for workflow endpoint tests")

    org_id, user_id, client_id, supplier_id, suffix = _create_identity(migration_url, "Workflow")
    other_org, other_user, _, _, _ = _create_identity(migration_url, "Other Workflow")
    api = _api_client(app_url, org_id, user_id)
    try:
        job_response = api.post(
            "/jobs",
            headers={"Idempotency-Key": f"workflow-job-{suffix}"},
            json={
                "client_id": str(client_id),
                "direction": "import",
                "mode": "sea",
                "origin": "Karachi",
                "destination": "Jebel Ali",
                "reason": "workflow test",
            },
        )
        assert job_response.status_code == 201, job_response.text
        job_id = job_response.json()["id"]

        document = api.post(
            f"/jobs/{job_id}/documents",
            headers={"Idempotency-Key": f"workflow-doc-{suffix}"},
            json={"document_code": "bl_draft", "title": "Draft bill of lading"},
        )
        assert document.status_code == 201, document.text
        document_id = document.json()["id"]
        version = api.post(
            f"/documents/{document_id}/versions",
            headers={"Idempotency-Key": f"workflow-version-{suffix}"},
            json={
                "filename": "bl-draft.pdf",
                "mime": "application/pdf",
                "size_bytes": 128,
                "sha256": "a" * 64,
                "storage_key": f"metadata/{suffix}/bl-draft.pdf",
                "status": "approved",
            },
        )
        assert version.status_code == 201, version.text
        forwarded = api.post(
            f"/documents/{document_id}/forwards",
            headers={"Idempotency-Key": f"workflow-forward-{suffix}"},
            json={"version_id": version.json()["id"], "to_contact": "client@example.test", "channel": "email"},
        )
        assert forwarded.status_code == 201, forwarded.text

        charges = []
        for index, amount in enumerate(("100.00", "200.00"), start=1):
            charge = api.post(
                f"/jobs/{job_id}/charges",
                headers={"Idempotency-Key": f"workflow-charge-{index}-{suffix}"},
                json={
                    "charge_code": "OCEAN_FREIGHT",
                    "side": "sell",
                    "quantity": "1",
                    "unit_amount": amount,
                    "currency": "PKR",
                    "status": "confirmed",
                },
            )
            assert charge.status_code == 201, charge.text
            charges.append(charge.json())

        invoices = []
        for index, charge in enumerate(charges, start=1):
            invoice = api.post(
                f"/jobs/{job_id}/invoices",
                headers={"Idempotency-Key": f"workflow-invoice-{index}-{suffix}"},
                json={"charge_ids": [charge["id"]]},
            )
            assert invoice.status_code == 201, invoice.text
            assert Decimal(invoice.json()["total"]) == Decimal(charge["amount"])
            issued = api.post(f"/invoices/{invoice.json()['id']}/issue", json={})
            assert issued.status_code == 200, issued.text
            invoices.append(issued.json())

        for index, (invoice, first, second) in enumerate(zip(invoices, ("40.00", "80.00"), ("60.00", "120.00")), start=1):
            for payment_index, amount in enumerate((first, second), start=1):
                payment = api.post(
                    f"/invoices/{invoice['id']}/payments",
                    headers={"Idempotency-Key": f"workflow-inv-payment-{index}-{payment_index}-{suffix}"},
                    json={"amount": amount, "currency": "PKR", "method": "bank_transfer"},
                )
                assert payment.status_code == 201, payment.text
            overpayment = api.post(
                f"/invoices/{invoice['id']}/payments",
                headers={"Idempotency-Key": f"workflow-overpay-{index}-{suffix}"},
                json={"amount": "0.01", "currency": "PKR", "method": "bank_transfer"},
            )
            assert overpayment.status_code == 409
            assert overpayment.json()["detail"] == "Payment exceeds the outstanding balance."
            assert api.patch(f"/invoices/{invoice['id']}", json={"total": "0.01"}).status_code == 404

        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*), sum(balance) FROM invoice_balance WHERE org_id = %s AND job_id = %s",
                    (org_id, job_id),
                )
                assert cursor.fetchone() == (2, 0)
                cursor.execute("SELECT financial_status FROM jobs WHERE org_id = %s AND id = %s", (org_id, job_id))
                assert cursor.fetchone()[0] == "paid"
                cursor.execute("SELECT count(*) FROM invoices WHERE org_id = %s AND job_id = %s", (org_id, job_id))
                invoice_count_before = cursor.fetchone()[0]

        duplicate_charge_invoice = api.post(
            f"/jobs/{job_id}/invoices",
            headers={"Idempotency-Key": f"workflow-duplicate-charge-{suffix}"},
            json={"charge_ids": [charges[0]["id"]]},
        )
        assert duplicate_charge_invoice.status_code == 409
        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM invoices WHERE org_id = %s AND job_id = %s", (org_id, job_id))
                assert cursor.fetchone()[0] == invoice_count_before

        bill = api.post(
            f"/jobs/{job_id}/supplier-bills",
            headers={"Idempotency-Key": f"workflow-bill-{suffix}"},
            json={
                "supplier_id": str(supplier_id),
                "bill_number": f"BILL-{suffix[:10]}",
                "currency": "USD",
                "lines": [{"description": "Ocean freight", "quantity": "1", "unit_price": "10.00"}],
            },
        )
        assert bill.status_code == 201, bill.text
        foreign_payment = api.post(
            f"/supplier-bills/{bill.json()['id']}/payments",
            headers={"Idempotency-Key": f"workflow-bill-payment-{suffix}"},
            json={
                "amount": "10.00",
                "currency": "USD",
                "method": "bank_transfer",
                "exchange_rate_to_base": "280.00000000",
            },
        )
        assert foreign_payment.status_code == 201, foreign_payment.text
        assert foreign_payment.json()["exchange_rate_to_base"] == "280.00000000"
        assert foreign_payment.json()["amount_base"] == "2800.0000"

        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO reminders (org_id, job_id, rule_code, message, severity, due_at, dedupe_key)
                    VALUES (%s, %s, 'document_missing', 'Test reminder', 'warn', now(), %s)
                    RETURNING id
                    """,
                    (org_id, job_id, f"workflow-test-{suffix}"),
                )
                reminder_id = cursor.fetchone()[0]
                cursor.execute(
                    """
                    INSERT INTO chat_proposals (org_id, action_type, job_id, payload, summary)
                    VALUES (%s, 'add_event', %s, %s, 'Confirm booking event')
                    RETURNING id
                    """,
                    (
                        org_id,
                        job_id,
                        Jsonb({
                            "event_type": "booking_confirmed",
                            "occurred_at": "2026-01-01T00:00:00Z",
                            "notes": "confirmed",
                        }),
                    ),
                )
                proposal_id = cursor.fetchone()[0]
                cursor.execute(
                    """
                    INSERT INTO chat_proposals (org_id, action_type, job_id, payload, summary)
                    VALUES (%s, 'add_event', %s, %s, 'Reject test proposal')
                    RETURNING id
                    """,
                    (org_id, job_id, Jsonb({"event_type": "booking_confirmed", "occurred_at": "2026-01-02T00:00:00Z"})),
                )
                rejected_proposal_id = cursor.fetchone()[0]

        snoozed = api.post(
            f"/reminders/{reminder_id}/snooze",
            json={"until_at": "2099-01-01T00:00:00Z", "reason": "waiting for paperwork"},
        )
        assert snoozed.status_code == 200, snoozed.text
        assert snoozed.json()["status"] == "snoozed"
        assert api.post("/reminders/evaluate", json={}).status_code == 200
        proposal = api.get("/chat/proposals?status=pending")
        assert proposal.status_code == 200, proposal.text
        assert any(item["id"] == str(proposal_id) for item in proposal.json()["items"])
        confirmed = api.post(f"/chat/proposals/{proposal_id}/confirm")
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == "confirmed"
        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM shipment_events WHERE org_id = %s AND job_id = %s", (org_id, job_id))
                events_before_replay = cursor.fetchone()[0]
        replayed = api.post(f"/chat/proposals/{proposal_id}/confirm")
        assert replayed.status_code == 200, replayed.text
        with psycopg.connect(migration_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM shipment_events WHERE org_id = %s AND job_id = %s", (org_id, job_id))
                assert cursor.fetchone()[0] == events_before_replay
        rejected = api.post(
            f"/chat/proposals/{rejected_proposal_id}/reject",
            json={"reason": "Not approved"},
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["status"] == "rejected"

        other_api = _api_client(app_url, other_org, other_user)
        try:
            assert other_api.get(f"/jobs/{job_id}").status_code == 404
            assert other_api.post(
                f"/invoices/{invoices[0]['id']}/payments",
                headers={"Idempotency-Key": f"other-payment-{suffix}"},
                json={"amount": "1.00", "currency": "PKR", "method": "bank_transfer"},
            ).status_code == 404
            assert other_api.post(
                f"/documents/{document_id}/versions",
                headers={"Idempotency-Key": f"other-version-{suffix}"},
                json={
                    "filename": "x.pdf",
                    "mime": "application/pdf",
                    "size_bytes": 1,
                    "sha256": "b" * 64,
                    "storage_key": f"other/{suffix}",
                },
            ).status_code == 404
            assert other_api.post(f"/reminders/{reminder_id}/done", json={}).status_code == 404
            assert other_api.post(f"/chat/proposals/{proposal_id}/confirm").status_code == 404
        finally:
            other_api.__exit__(None, None, None)
    finally:
        api.__exit__(None, None, None)


def test_confirmed_sell_charge_can_only_be_invoiced_once() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for workflow endpoint tests")

    org_id, user_id, client_id, _, suffix = _create_identity(migration_url, "Invoice once")
    api = _api_client(app_url, org_id, user_id)
    try:
        job_response = api.post(
            "/jobs",
            headers={"Idempotency-Key": f"invoice-once-job-{suffix}"},
            json={"client_id": str(client_id), "direction": "import", "mode": "sea"},
        )
        assert job_response.status_code == 201, job_response.text
        job_id = job_response.json()["id"]

        charge_response = api.post(
            f"/jobs/{job_id}/charges",
            headers={"Idempotency-Key": f"invoice-once-charge-{suffix}"},
            json={
                "charge_code": "OCEAN_FREIGHT",
                "side": "sell",
                "quantity": "1",
                "unit_amount": "125.00",
                "currency": "PKR",
                "status": "estimate",
            },
        )
        assert charge_response.status_code == 201, charge_response.text
        charge = charge_response.json()

        confirmed = api.patch(
            f"/charges/{charge['id']}",
            json={"version": charge["version"], "status": "confirmed"},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == "confirmed"

        invoice_response = api.post(
            f"/jobs/{job_id}/invoices",
            headers={"Idempotency-Key": f"invoice-once-first-{suffix}"},
            json={"charge_ids": [charge["id"]]},
        )
        assert invoice_response.status_code == 201, invoice_response.text
        assert invoice_response.json()["status"] == "draft"

        issued = api.post(f"/invoices/{invoice_response.json()['id']}/issue", json={})
        assert issued.status_code == 200, issued.text
        assert issued.json()["status"] == "issued"

        duplicate = api.post(
            f"/jobs/{job_id}/invoices",
            headers={"Idempotency-Key": f"invoice-once-duplicate-{suffix}"},
            json={"charge_ids": [charge["id"]]},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == "One or more selected sell charges have already been invoiced."

        job = api.get(f"/jobs/{job_id}")
        assert job.status_code == 200, job.text
        assert next(item for item in job.json()["charges"] if item["id"] == charge["id"])["is_invoiced"] is True
    finally:
        api.__exit__(None, None, None)
