import os
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session

TEST_SECRET = "test-only-session-secret-that-is-at-least-32-bytes"


def test_job_reference_container_voyage_event_and_charge_writes() -> None:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for write endpoint tests")
    suffix = uuid4().hex
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Write API {suffix}", f"write-api-{suffix[:24]}"),
            )
            org_id = cursor.fetchone()[0]
            cursor.execute("SELECT seed_default_org_settings(%s)", (org_id,))
            cursor.execute("SELECT seed_default_charge_types(%s)", (org_id,))
            cursor.execute("SELECT seed_default_event_types(%s)", (org_id,))
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_id, f"Write Client {suffix}"),
            )
            client_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', 'Write Owner', 'owner') RETURNING id",
                (org_id, f"write-{suffix}@example.test"),
            )
            user_id = cursor.fetchone()[0]

    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    database = Database(settings)
    with TestClient(create_app(settings, database)) as client:
        client.cookies.set("asa_session", issue_session(user_id, org_id, "owner", TEST_SECRET, 900))
        created = client.post(
            "/jobs",
            headers={"Idempotency-Key": f"job-create-{suffix}"},
            json={
                "client_id": str(client_id),
                "mode": "sea",
                "direction": "import",
                "origin": "Karachi",
                "destination": "Jebel Ali",
                "pol": "KHI",
                "pod": "JEA",
                "legacy_booking_id": "551",
                "reason": "Step 4a test",
            },
        )
        assert created.status_code == 201, created.text
        job = created.json()
        replay = client.post(
            "/jobs",
            headers={"Idempotency-Key": f"job-create-{suffix}"},
            json={
                "client_id": str(client_id),
                "mode": "sea",
                "direction": "import",
                "origin": "Karachi",
                "destination": "Jebel Ali",
                "pol": "KHI",
                "pod": "JEA",
                "legacy_booking_id": "551",
                "reason": "Step 4a test",
            },
        )
        assert replay.status_code == 201
        assert replay.json()["id"] == job["id"]

        updated = client.patch(
            f"/jobs/{job['id']}",
            json={"version": 1, "operational_status": "booked", "notes": "Updated note", "reason": "status change"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["version"] == 2
        stale = client.patch(
            f"/jobs/{job['id']}",
            json={"version": 1, "origin": "Shanghai"},
        )
        assert stale.status_code == 409

        reference = client.post(
            f"/jobs/{job['id']}/references",
            headers={"Idempotency-Key": f"reference-{suffix}"},
            json={"reference_type": "bl_number", "reference_value": f"BL-{suffix[:8]}"},
        )
        assert reference.status_code == 201, reference.text

        container = client.post(
            f"/jobs/{job['id']}/containers",
            headers={"Idempotency-Key": f"container-{suffix}"},
            json={"size_type": "20"},
        )
        assert container.status_code == 201, container.text
        container_id = container.json()["id"]
        set_number = client.patch(
            f"/containers/{container_id}",
            json={"container_number": f"ABCD{int(suffix[:12], 16) % 10_000_000:07d}"},
        )
        assert set_number.status_code == 200, set_number.text

        voyage = client.post(
            f"/jobs/{job['id']}/voyages",
            headers={"Idempotency-Key": f"voyage-{suffix}"},
            json={
                "vessel_name": "Test Vessel",
                "voyage_number": "TV-1",
                "pol": "KHI",
                "pod": "JEA",
                "etd": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
                "eta": datetime(2026, 1, 5, tzinfo=timezone.utc).isoformat(),
            },
        )
        assert voyage.status_code == 201, voyage.text

        event = client.post(
            f"/jobs/{job['id']}/events",
            headers={"Idempotency-Key": f"event-{suffix}"},
            json={
                "event_type": "booking_confirmed",
                "occurred_at": datetime(2020, 1, 1, tzinfo=timezone.utc).isoformat(),
                "container_id": container_id,
                "voyage_id": voyage.json()["id"],
            },
        )
        assert event.status_code == 201, event.text
        corrected = client.post(
            f"/events/{event.json()['id']}/correct",
            headers={"Idempotency-Key": f"correction-{suffix}"},
            json={
                "event_type": "booking_confirmed",
                "occurred_at": datetime(2020, 1, 2, tzinfo=timezone.utc).isoformat(),
                "notes": "Corrected timestamp",
            },
        )
        assert corrected.status_code == 201, corrected.text
        assert corrected.json()["corrects_event_id"] == event.json()["id"]

        charge = client.post(
            f"/jobs/{job['id']}/charges",
            headers={"Idempotency-Key": f"charge-{suffix}"},
            json={
                "charge_code": "OCEAN_FREIGHT",
                "side": "sell",
                "quantity": "1",
                "unit_amount": "100.00",
                "currency": "PKR",
                "status": "confirmed",
            },
        )
        assert charge.status_code == 201, charge.text
        assert charge.json()["amount"] == "100.00"
        assert charge.json()["amount_base"] == "100.00"

        changed_charge = client.patch(
            f"/charges/{charge.json()['id']}",
            json={"version": 1, "unit_amount": "120.00", "reason": "rate adjustment"},
        )
        assert changed_charge.status_code == 200, changed_charge.text
        assert changed_charge.json()["amount"] == "120.00"
        voided = client.post(f"/charges/{charge.json()['id']}/void", json={"reason": "duplicate"})
        assert voided.status_code == 200, voided.text

        exchange_rate = client.post(
            "/exchange-rates",
            headers={"Idempotency-Key": f"exchange-rate-{suffix}"},
            json={
                "base": "PKR",
                "quote": "USD",
                "rate": "280.00000000",
                "reason": "manual test quote",
            },
        )
        assert exchange_rate.status_code == 201, exchange_rate.text
        usd_charge = client.post(
            f"/jobs/{job['id']}/charges",
            headers={"Idempotency-Key": f"usd-charge-{suffix}"},
            json={
                "charge_code": "OCEAN_FREIGHT",
                "side": "buy",
                "quantity": "1",
                "unit_amount": "10.00",
                "currency": "USD",
                "status": "confirmed",
            },
        )
        assert usd_charge.status_code == 201, usd_charge.text
        locked = client.post(
            f"/charges/{usd_charge.json()['id']}/lock-rate",
            json={"reason": "lock test FX"},
        )
        assert locked.status_code == 200, locked.text
        assert locked.json()["exchange_rate_to_base"] == "280.00000000"
        assert locked.json()["amount_base"] == "2800.00"

    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM audit_log WHERE org_id = %s AND reason = 'status change' "
                "AND entity_type = 'jobs' AND entity_id = %s",
                (org_id, job["id"]),
            )
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT count(*) FROM audit_log WHERE org_id = %s AND reason = 'manual test quote' "
                "AND entity_type = 'exchange_rates'",
                (org_id,),
            )
            assert cursor.fetchone()[0] == 1
