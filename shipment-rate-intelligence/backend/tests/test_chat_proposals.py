"""Phase 3 step 1: POST /chat/message with the FakeProvider.

The fake provider reads ``FAKE:<json>`` from the user text, so each test scripts the
"AI answer" without any vendor. Data is created per test with unique values.
"""
import json
import os

import psycopg
import pytest

from backend.app.chat.provider import ProviderResult
from backend.tests.test_workflow_finance import _api_client, _create_identity


@pytest.fixture(autouse=True)
def fake_provider(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "fake")


def _urls() -> tuple[str, str]:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for chat tests")
    return migration_url, app_url


def _setup(label: str):
    migration_url, app_url = _urls()
    org_id, user_id, client_id, _, suffix = _create_identity(migration_url, label)
    api = _api_client(app_url, org_id, user_id)
    job = api.post(
        "/jobs",
        headers={"Idempotency-Key": f"chat-job-{suffix}"},
        json={"client_id": str(client_id), "direction": "import", "mode": "sea",
              "origin": "Karachi", "destination": "Jebel Ali", "reason": "chat test"},
    )
    assert job.status_code == 201, job.text
    return migration_url, api, org_id, user_id, job.json(), suffix


def _say(api, text: str, **extra):
    return api.post("/chat/message", json={"text": text, **extra})


def _fake(**data) -> str:
    return "update " + "FAKE:" + json.dumps(data)


def _count(migration_url: str, sql: str, params: tuple) -> int:
    with psycopg.connect(migration_url) as connection:
        return connection.execute(sql, params).fetchone()[0]


EVENT = {"event_type": "gate_in", "occurred_at": "2026-10-24T14:30"}


def test_note_and_charge_proposals_confirm_once():
    migration_url, api, org_id, _, job, _ = _setup("ChatFinance")
    try:
        for action, payload, table in (
            ("add_note", {"notes": "Client called"}, "job_notes"),
            ("add_charge", {"charge_code": "OTHER", "description": "Handling", "side": "sell", "amount": "120.00", "currency": "PKR"}, "job_charges"),
        ):
            response = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type=action, payload=payload))
            assert response.status_code == 200, response.text
            proposal = response.json()["proposal"]["id"]
            for _ in range(2):
                saved = api.post(f"/chat/proposals/{proposal}/confirm")
                assert saved.status_code == 200, saved.text
            assert _count(migration_url, f"SELECT count(*) FROM {table} WHERE org_id=%s AND job_id=%s", (org_id, job["id"])) == 1
        detail = api.get(f"/jobs/{job['id']}")
        assert detail.status_code == 200, detail.text
        assert any(row['detail'] == 'Client called' for row in detail.json()['history'])
    finally:
        api.__exit__(None, None, None)


@pytest.mark.parametrize("provider_name", ["gemini", "ollama"])
def test_current_info_search_sends_only_public_query_and_skips_selected_jobs(monkeypatch, provider_name):
    _, api, _, _, job, _ = _setup("ChatSearch")
    query = "What is the latest shipping news in Pakistan?"
    search_calls = []
    provider_calls = []
    search_results = [{"title": "Public source", "url": "https://example.com/news", "content": "Public result"}]

    class StubProvider:
        def complete(self, messages):
            provider_calls.append(messages)
            return ProviderResult(kind="question", question="Here is the current public information.")

    monkeypatch.setenv("CHAT_PROVIDER", provider_name)
    monkeypatch.setenv("JINA_API_KEY", "test-jina-key")
    monkeypatch.setattr("backend.app.chat.routes.get_provider", StubProvider)

    def fake_search(search_query, api_key):
        search_calls.append((search_query, api_key))
        return search_results

    monkeypatch.setattr("backend.app.chat.routes.search_public_web", fake_search)

    try:
        response = _say(api, query)
        assert response.status_code == 200, response.text
        assert search_calls == [(query, "test-jina-key")]
        context = json.loads(provider_calls[0][0].content)
        assert context["public_web_search_results"] == search_results
        assert "job_number" not in context

        response = _say(api, query, job_id=job["id"])
        assert response.status_code == 200, response.text
        assert len(search_calls) == 1
    finally:
        api.__exit__(None, None, None)


def test_payment_proposal_uses_invoice_balance_and_confirms_once():
    migration_url, api, org_id, _, job, suffix = _setup("ChatPayment")
    try:
        charge = api.post(f"/jobs/{job['id']}/charges", headers={"Idempotency-Key": f"pay-charge-{suffix}"},
                          json={"charge_code": "OTHER", "side": "sell", "quantity": "1", "unit_amount": "100", "currency": "PKR", "status": "confirmed"})
        assert charge.status_code == 201, charge.text
        invoice = api.post(f"/jobs/{job['id']}/invoices", headers={"Idempotency-Key": f"pay-invoice-{suffix}"}, json={"charge_ids": [charge.json()['id']]})
        assert invoice.status_code == 201, invoice.text
        invoice_id = invoice.json()['id']
        issued = api.post(f"/invoices/{invoice_id}/issue", json={})
        assert issued.status_code == 200, issued.text
        response = _say(api, _fake(kind="proposal", job_query=job['job_number'], action_type="record_payment",
                                   payload={"direction": "received", "amount": "40", "currency": "PKR", "method": "cash", "invoice_id": invoice_id}))
        assert response.status_code == 200, response.text
        proposal_id = response.json()['proposal']['id']
        for _ in range(2):
            saved = api.post(f"/chat/proposals/{proposal_id}/confirm")
            assert saved.status_code == 200, saved.text
        assert _count(migration_url, "SELECT count(*) FROM payments_received WHERE org_id=%s AND invoice_id=%s", (org_id, invoice_id)) == 1
    finally:
        api.__exit__(None, None, None)


def test_proposal_created_confirm_saves_once_and_second_confirm_changes_nothing() -> None:
    migration_url, api, org_id, _, job, _ = _setup("ChatOnce")
    try:
        response = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type="add_event", payload=EVENT))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "proposal"
        proposal_id = body["proposal"]["id"]
        assert body["proposal"]["status"] == "pending"
        assert body["job"]["job_number"] == job["job_number"]
        events = "SELECT count(*) FROM shipment_events WHERE org_id = %s AND job_id = %s AND source = 'chatbot'"
        assert _count(migration_url, events, (org_id, job["id"])) == 0  # a proposal alone saves nothing

        first = api.post(f"/chat/proposals/{proposal_id}/confirm")
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "confirmed"
        assert _count(migration_url, events, (org_id, job["id"])) == 1
        audit = "SELECT count(*) FROM audit_log WHERE org_id = %s AND entity_type = 'shipment_events'"
        audit_rows = _count(migration_url, audit, (org_id,))
        assert audit_rows >= 1

        second = api.post(f"/chat/proposals/{proposal_id}/confirm")
        assert second.status_code == 200, second.text
        assert _count(migration_url, events, (org_id, job["id"])) == 1
        assert _count(migration_url, audit, (org_id,)) == audit_rows
    finally:
        api.__exit__(None, None, None)


def test_reject_saves_nothing() -> None:
    migration_url, api, org_id, _, job, _ = _setup("ChatReject")
    try:
        body = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type="add_event", payload=EVENT)).json()
        proposal_id = body["proposal"]["id"]
        rejected = api.post(f"/chat/proposals/{proposal_id}/reject", json={"reason": "wrong job"})
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["status"] == "rejected"
        assert _count(migration_url, "SELECT count(*) FROM shipment_events WHERE org_id = %s AND job_id = %s",
                      (org_id, job["id"])) == 0
        assert _count(migration_url, "SELECT count(*) FROM chat_proposals WHERE org_id = %s AND status = 'rejected'",
                      (org_id,)) == 1
    finally:
        api.__exit__(None, None, None)


def test_unknown_action_and_unclear_values_create_nothing() -> None:
    migration_url, api, org_id, _, job, _ = _setup("ChatRefuse")
    count_sql = "SELECT count(*) FROM chat_proposals WHERE org_id = %s"
    try:
        unknown = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type="delete_job", payload={}))
        assert unknown.status_code == 200, unknown.text
        assert unknown.json()["status"] == "refused"

        no_time = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type="add_event",
                                  payload={"event_type": "gate_in", "occurred_at": "2026-10-24"}))
        assert no_time.json()["status"] == "question"

        future = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type="add_event",
                                 payload={"event_type": "gate_in", "occurred_at": "2999-01-01T10:00"}))
        assert future.json()["status"] == "question"

        float_money = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type="add_charge",
                                      payload={"description": "THC", "side": "buy", "amount": 12.5, "currency": "USD"}))
        assert float_money.json()["status"] == "question"

        unknown_job = _say(api, _fake(kind="proposal", job_query="NO-SUCH-JOB-9999", action_type="add_event", payload=EVENT))
        assert unknown_job.json()["status"] == "question"
        assert _count(migration_url, count_sql, (org_id,)) == 0
    finally:
        api.__exit__(None, None, None)


def test_job_is_found_and_open_items_drive_the_question() -> None:
    migration_url, api, org_id, _, job, suffix = _setup("ChatFind")
    legacy = f"L{suffix[:8]}"
    container = f"TEST{int(suffix[:6], 16) % 10000000:07d}"
    with psycopg.connect(migration_url) as connection:
        connection.execute(
            "INSERT INTO job_references (org_id, job_id, reference_type, reference_value) "
            "VALUES (%s, %s, 'legacy_booking_id', %s)", (org_id, job["id"], legacy))
        connection.execute(
            "INSERT INTO containers (org_id, job_id, size_type, container_number) VALUES (%s, %s, '40', %s)",
            (org_id, job["id"], container))
        connection.execute(
            "INSERT INTO reminders (org_id, job_id, rule_code, message, severity, due_at, dedupe_key) "
            "VALUES (%s, %s, 'document_missing', 'Bill of lading is missing.', 'warn', now(), %s)",
            (org_id, job["id"], f"chat-find-{suffix}"))
    try:
        for query in (job["job_number"], legacy, container):
            response = _say(api, _fake(kind="question", job_query=query))
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["job"]["job_number"] == job["job_number"], query
            assert "Bill of lading is missing." in body["reply"]  # asks only for what is open
            assert body["job"]["open_reminders"] == ["Bill of lading is missing."]
    finally:
        api.__exit__(None, None, None)


def test_other_organization_gets_404() -> None:
    migration_url, api, org_id, _, job, _ = _setup("ChatOrgA")
    _, other_api, _, _, _, _ = _setup("ChatOrgB")
    try:
        body = _say(api, _fake(kind="proposal", job_query=job["job_number"], action_type="add_event", payload=EVENT)).json()
        session_id, proposal_id = body["session_id"], body["proposal"]["id"]

        assert _say(other_api, "hello", job_id=job["id"]).status_code == 404
        assert _say(other_api, "hello", session_id=session_id).status_code == 404
        assert other_api.post(f"/chat/proposals/{proposal_id}/confirm").status_code == 404
        # Job numbers are per organization, so both orgs can own the same number. Use a
        # reference that exists only in organization A: B must not find it.
        secret_ref = f"ORG-A-ONLY-{session_id}"
        with psycopg.connect(migration_url) as connection:
            connection.execute(
                "INSERT INTO job_references (org_id, job_id, reference_type, reference_value) "
                "VALUES (%s, %s, 'other', %s)", (org_id, job["id"], secret_ref))
        found = _say(other_api, _fake(kind="proposal", job_query=secret_ref, action_type="add_event", payload=EVENT))
        assert found.json()["status"] == "question"
        assert found.json()["job"] is None
        # and when B uses the shared job number it only ever reaches its own job
        same_number = _say(other_api, _fake(kind="proposal", job_query=job["job_number"], action_type="add_event", payload=EVENT))
        if same_number.json()["status"] == "proposal":
            assert same_number.json()["job"]["id"] != job["id"]
        assert _count(migration_url, "SELECT count(*) FROM shipment_events WHERE org_id = %s", (org_id,)) == 0
    finally:
        api.__exit__(None, None, None)
        other_api.__exit__(None, None, None)


def test_provider_error_and_missing_provider_are_handled(monkeypatch) -> None:
    migration_url, api, org_id, _, job, _ = _setup("ChatError")
    try:
        failed = _say(api, "please FAKE_ERROR", job_id=job["id"])
        assert failed.status_code == 503, failed.text
        assert failed.json()["status"] == "unavailable"
        assert _count(migration_url, "SELECT count(*) FROM chat_proposals WHERE org_id = %s", (org_id,)) == 0

        monkeypatch.setenv("CHAT_PROVIDER", "none")
        off = _say(api, "hello", job_id=job["id"])
        assert off.status_code == 503
        assert off.json()["reply"] == "Chat is not set up."
        assert api.get("/health").status_code == 200  # the rest of the app is unaffected
        assert api.get("/chat/proposals").status_code == 200
    finally:
        api.__exit__(None, None, None)
