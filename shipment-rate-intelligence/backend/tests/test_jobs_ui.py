import os
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session

TEST_SECRET = "test-only-session-secret-that-is-at-least-32-bytes"


def _setup_org(suffix: str | None = None):
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for jobs UI tests")

    suffix = suffix or uuid4().hex
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
                (f"Jobs UI {suffix}", f"jobs-ui-{suffix[:24]}"),
            )
            org_id = cursor.fetchone()[0]
            cursor.execute("SELECT seed_default_org_settings(%s)", (org_id,))
            cursor.execute(
                "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_id, f"UI Client {suffix}"),
            )
            client_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', 'UI Owner', 'owner') RETURNING id",
                (org_id, f"ui-{suffix}@example.test"),
            )
            user_id = cursor.fetchone()[0]

    return migration_url, app_url, org_id, client_id, user_id


def _test_client(app_url, org_id, user_id) -> TestClient:
    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=TEST_SECRET,
        cookie_secure=False,
        cors_origins=(),
    )
    client = TestClient(create_app(settings, Database(settings)))
    client.cookies.set("asa_session", issue_session(user_id, org_id, "owner", TEST_SECRET, 900))
    return client


def _create_job(client: TestClient, client_id, **details):
    response = client.post(
        "/jobs",
        headers={"Idempotency-Key": f"jobs-ui-{uuid4().hex}"},
        json={"client_id": str(client_id), "destination": "Jebel Ali", **details},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_jobs_list_shape_ordering_and_partial_filters() -> None:
    migration_url, app_url, org_id, client_id, user_id = _setup_org()
    with _test_client(app_url, org_id, user_id) as client:
        job = _create_job(
            client,
            client_id,
            destination="Unique Destination Terminal",
            shipper_name="UI Shipper",
            container_count=3,
            container_size="40",
        )
        container_no = f"TEST{int(uuid4().hex[:12], 16) % 10_000_000:07d}"
        container = client.post(
            f"/jobs/{job['id']}/containers",
            headers={"Idempotency-Key": f"container-{uuid4().hex}"},
            json={"size_type": "40", "container_number": container_no},
        )
        assert container.status_code == 201, container.text
        vessel = client.patch(f"/jobs/{job['id']}/vessel", json={"vessel_name": "UI Vessel"})
        assert vessel.status_code == 200, vessel.text

        listing = client.get("/jobs").json()
        assert listing["items"]
        row = next(item for item in listing["items"] if item["id"] == job["id"])
        assert {
            "id", "job_number", "client_name", "shipper_name", "destination",
            "size_summary", "vessel_name", "status_label",
        } <= row.keys()
        assert row["client_name"].startswith("UI Client ")
        assert row["shipper_name"] == "UI Shipper"
        assert row["destination"] == "Unique Destination Terminal"
        assert row["size_summary"] == "3 x 40"
        assert row["vessel_name"] == "UI Vessel"
        assert row["status_label"] == "At port"
        dashboard = client.get("/dashboard")
        assert dashboard.status_code == 200
        assert dashboard.json()["active_jobs_total"] >= 1

        filters = (
            {"container_no": container_no.lower()},
            {"client": "uI cLiEnT"},
            {"destination": "unique destination"},
            {"job_no": job["job_number"][-4:].lower()},
        )
        for filter_params in filters:
            filtered = client.get("/jobs", params=filter_params).json()
            assert [item["id"] for item in filtered["items"]] == [job["id"]], filter_params

        old_query = client.get("/jobs", params={"q": job["job_number"], "status": "at_port"})
        assert old_query.status_code == 200
        assert [item["id"] for item in old_query.json()["items"]] == [job["id"]]

        invalid = client.post(
            "/jobs",
            headers={"Idempotency-Key": f"invalid-{uuid4().hex}"},
            json={"client_id": str(client_id), "destination": "Jebel Ali", "container_count": 1000},
        )
        assert invalid.status_code == 422
        assert "Container count must be between 1 and 999." in invalid.text


def test_create_job_and_reuse_shipper_and_shipping_line() -> None:
    migration_url, app_url, org_id, client_id, user_id = _setup_org()
    with _test_client(app_url, org_id, user_id) as client:
        first = _create_job(
            client,
            client_id,
            shipper_name="Reusable UI Shipper",
            shipping_line_name="Reusable UI Line",
            container_count=2,
            container_size="20",
        )
        second = _create_job(
            client,
            client_id,
            shipper_name="reusable ui shipper",
            shipping_line_name="REUSABLE UI LINE",
        )
        assert first["operational_status"] == "at_port"
        assert second["operational_status"] == "at_port"

    with psycopg.connect(migration_url) as connection:
        party_rows = connection.execute(
            """
            SELECT lower(name) AS name, party_types
            FROM parties
            WHERE org_id = %s AND lower(name) IN ('reusable ui shipper', 'reusable ui line')
            """,
            (org_id,),
        ).fetchall()
        assert len(party_rows) == 2
        parties = {row[0]: set(row[1]) for row in party_rows}
        assert "shipper" in parties["reusable ui shipper"]
        assert "shipping_line" in parties["reusable ui line"]
        links = connection.execute(
            """
            SELECT role, count(*) AS total
            FROM job_parties
            WHERE org_id = %s AND job_id IN (%s, %s)
            GROUP BY role
            """,
            (org_id, first["id"], second["id"]),
        ).fetchall()
        assert {row[0]: row[1] for row in links} == {"shipper": 2, "shipping_line": 2}


def test_status_change_moves_loaded_job_below_and_vessel_updates() -> None:
    migration_url, app_url, org_id, client_id, user_id = _setup_org()
    with _test_client(app_url, org_id, user_id) as client:
        older = _create_job(client, client_id)
        newer = _create_job(client, client_id)
        initial = [item["id"] for item in client.get("/jobs").json()["items"]]
        assert initial.index(newer["id"]) < initial.index(older["id"])

        in_transit = client.patch(f"/jobs/{newer['id']}/status", json={"status": "in_transit"})
        assert in_transit.status_code == 200, in_transit.text
        transit_row = next(
            item for item in client.get("/jobs").json()["items"] if item["id"] == newer["id"]
        )
        assert transit_row["status_label"] == "In transit"

        changed = client.patch(f"/jobs/{newer['id']}/status", json={"status": "loaded"})
        assert changed.status_code == 200, changed.text
        assert changed.json()["operational_status"] == "closed"
        after = [item["id"] for item in client.get("/jobs").json()["items"]]
        assert after.index(older["id"]) < after.index(newer["id"])
        loaded = next(item for item in client.get("/jobs").json()["items"] if item["id"] == newer["id"])
        assert loaded["status_label"] == "Loaded"

        created_vessel = client.patch(
            f"/jobs/{older['id']}/vessel",
            json={"vessel_name": "First Vessel"},
        )
        updated_vessel = client.patch(
            f"/jobs/{older['id']}/vessel",
            json={"vessel_name": "Updated Vessel"},
        )
        assert created_vessel.status_code == updated_vessel.status_code == 200
        assert updated_vessel.json()["vessel_name"] == "Updated Vessel"
        assert client.get("/jobs").json()["items"][0]["vessel_name"] == "Updated Vessel"

        with psycopg.connect(migration_url) as connection:
            assert connection.execute(
                "SELECT count(*) FROM voyages WHERE org_id = %s AND job_id = %s",
                (org_id, older["id"]),
            ).fetchone()[0] == 1


def test_other_organization_sees_no_jobs() -> None:
    _, app_url, org_id, client_id, user_id = _setup_org()
    _, _, other_org_id, _, other_user_id = _setup_org()
    with _test_client(app_url, org_id, user_id) as client:
        _create_job(client, client_id)
        client.cookies.set(
            "asa_session",
            issue_session(other_user_id, other_org_id, "owner", TEST_SECRET, 900),
        )
        response = client.get("/jobs")
        assert response.status_code == 200, response.text
        assert response.json()["items"] == []
        assert response.json()["total"] == 0
