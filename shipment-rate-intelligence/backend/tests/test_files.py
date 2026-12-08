import hashlib
import os
import re
import secrets
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.sessions import issue_session


@pytest.fixture
def document_api(monkeypatch, tmp_path):
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    app_url = os.getenv("DATABASE_URL")
    if not migration_url or not app_url:
        raise RuntimeError("DATABASE_URL and DATABASE_MIGRATION_URL are required for file endpoint tests")

    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv("DOCUMENT_ALLOWED_TYPES", "pdf,png,jpg")
    monkeypatch.setenv("DOCUMENT_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))

    org_id, user_id, client_id, suffix = _create_identity(migration_url)
    test_secret = secrets.token_urlsafe(48)
    settings = Settings(
        app_env="test",
        database_url=app_url,
        session_secret=test_secret,
        cookie_secure=False,
        cors_origins=(),
    )
    with TestClient(create_app(settings, Database(settings))) as api:
        api.cookies.set(
            "asa_session",
            issue_session(user_id, org_id, "owner", test_secret, 900),
        )
        job_id, document_id = _create_document(api, client_id, suffix)
        yield {
            "api": api,
            "app_url": app_url,
            "migration_url": migration_url,
            "org_id": org_id,
            "user_id": user_id,
            "client_id": client_id,
            "job_id": job_id,
            "document_id": document_id,
            "storage_dir": tmp_path,
        }


def _create_identity(migration_url: str):
    suffix = uuid4().hex
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (name, slug, base_currency) "
                "VALUES (%s, %s, 'PKR') RETURNING id",
                (f"File Upload {suffix}", f"file-upload-{suffix[:24]}"),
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
                "INSERT INTO parties (org_id, name, party_types) "
                "VALUES (%s, %s, ARRAY['client']) RETURNING id",
                (org_id, f"File Upload Client {suffix}"),
            )
            client_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO users (org_id, email, password_hash, full_name, role) "
                "VALUES (%s, %s, 'not-used', %s, 'owner') RETURNING id",
                (org_id, f"file-upload-{suffix}@example.test", "File Upload Owner"),
            )
            user_id = cursor.fetchone()[0]
    return org_id, user_id, client_id, suffix


def _create_document(api: TestClient, client_id, suffix: str):
    job = api.post(
        "/jobs",
        headers={"Idempotency-Key": f"file-job-{suffix}"},
        json={
            "client_id": str(client_id),
            "direction": "import",
            "mode": "sea",
            "origin": "Karachi",
            "destination": "Jebel Ali",
        },
    )
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    document = api.post(
        f"/jobs/{job_id}/documents",
        headers={"Idempotency-Key": f"file-document-{suffix}"},
        json={"document_code": "other", "title": "Test upload"},
    )
    assert document.status_code == 201, document.text
    return job_id, document.json()["id"]


def _file_url(context, document_id: str | None = None) -> str:
    target_document = document_id or context["document_id"]
    return f"/jobs/{context['job_id']}/documents/{target_document}/file"


def test_upload_download_preserves_bytes_and_writes_audit(document_api):
    content = b"%PDF-1.7\nfile fixture\n"
    response = document_api["api"].post(
        _file_url(document_api),
        files={"file": ("manifest.pdf", content, "text/plain")},
    )

    assert response.status_code == 201, response.text
    version = response.json()
    assert version["filename"] == "manifest.pdf"
    assert version["mime"] == "application/pdf"
    assert version["size_bytes"] == len(content)
    assert version["sha256"] == hashlib.sha256(content).hexdigest()
    stored_files = list(document_api["storage_dir"].iterdir())
    assert len(stored_files) == 1
    assert re.fullmatch(r"[0-9a-f]{32}\.bin", stored_files[0].name)
    assert stored_files[0].read_bytes() == content

    downloaded = document_api["api"].get(_file_url(document_api))
    assert downloaded.status_code == 200
    assert downloaded.content == content
    assert downloaded.headers["content-type"] == "application/octet-stream"

    with psycopg.connect(document_api["migration_url"]) as connection:
        audit = connection.execute(
            """
            SELECT actor_user_id, before_data, after_data, reason
            FROM audit_log
            WHERE entity_type = 'document_versions' AND entity_id = %s
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (version["id"],),
        ).fetchone()
    assert audit is not None
    assert audit[0] == document_api["user_id"]
    assert audit[1] is None
    assert audit[2]["filename"] == "manifest.pdf"
    assert audit[2]["sha256"]
    assert audit[3] == "Uploaded document file"


def test_replacement_preserves_previous_file_version(document_api):
    first_content = b"%PDF-1.7\nfirst version\n"
    second_content = b"%PDF-1.7\nreplacement version\n"
    url = _file_url(document_api)
    first = document_api["api"].post(url, files={"file": ("manifest.pdf", first_content)})
    second = document_api["api"].post(url, files={"file": ("manifest.pdf", second_content)})

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert second.json()["version_no"] == first.json()["version_no"] + 1
    stored_files = list(document_api["storage_dir"].iterdir())
    assert len(stored_files) == 2
    assert {path.read_bytes() for path in stored_files} == {first_content, second_content}
    downloaded = document_api["api"].get(url)
    assert downloaded.status_code == 200
    assert downloaded.content == second_content


def test_upload_rejects_disallowed_type(document_api):
    response = document_api["api"].post(
        _file_url(document_api),
        files={"file": ("notes.txt", b"plain text", "application/pdf")},
    )

    assert response.status_code == 415
    assert "Unsupported file type" in response.json()["detail"]


def test_upload_rejects_file_over_configured_size(document_api, monkeypatch):
    monkeypatch.setenv("DOCUMENT_MAX_UPLOAD_BYTES", "8")
    response = document_api["api"].post(
        _file_url(document_api),
        files={"file": ("large.pdf", b"%PDF-1234", "application/pdf")},
    )

    assert response.status_code == 413
    assert "upload limit" in response.json()["detail"]


def test_upload_rejects_fake_pdf_extension(document_api):
    response = document_api["api"].post(
        _file_url(document_api),
        files={"file": ("fake.pdf", b"plain text, not a PDF", "application/pdf")},
    )

    assert response.status_code == 415
    assert "do not match" in response.json()["detail"]


def test_upload_rejects_signature_mismatch_with_extension(document_api):
    png_content = b"\x89PNG\r\n\x1a\nnot a complete PNG"
    response = document_api["api"].post(
        _file_url(document_api),
        files={"file": ("image.pdf", png_content, "application/pdf")},
    )

    assert response.status_code == 415
    assert "do not match" in response.json()["detail"]


def test_path_traversal_filename_is_sanitized_for_download(document_api):
    response = document_api["api"].post(
        _file_url(document_api),
        files={"file": ("../../unsafe name.pdf", b"%PDF-1.7\nsafe\n", "application/pdf")},
    )
    assert response.status_code == 201, response.text

    downloaded = document_api["api"].get(_file_url(document_api))

    assert downloaded.status_code == 200
    assert "../" not in downloaded.headers["content-disposition"]
    assert "..%2F" not in downloaded.headers["content-disposition"]
    assert "unsafe_name.pdf" in downloaded.headers["content-disposition"]


def test_other_organization_document_is_not_visible(document_api):
    other_org, other_user, other_client, suffix = _create_identity(document_api["migration_url"])
    test_secret = secrets.token_urlsafe(48)
    settings = Settings(
        app_env="test",
        database_url=document_api["app_url"],
        session_secret=test_secret,
        cookie_secure=False,
        cors_origins=(),
    )
    with TestClient(create_app(settings, Database(settings))) as other_api:
        other_api.cookies.set(
            "asa_session",
            issue_session(other_user, other_org, "owner", test_secret, 900),
        )
        other_job_id, other_document_id = _create_document(other_api, other_client, suffix)

    url = f"/jobs/{other_job_id}/documents/{other_document_id}/file"

    upload = document_api["api"].post(url, files={"file": ("file.pdf", b"%PDF-1.7\n", "application/pdf")})
    download = document_api["api"].get(url)

    assert upload.status_code == 404
    assert download.status_code == 404


def test_unknown_document_is_not_visible(document_api):
    url = _file_url(document_api, str(uuid4()))
    upload = document_api["api"].post(url, files={"file": ("file.pdf", b"%PDF-1.7\n", "application/pdf")})
    download = document_api["api"].get(url)

    assert upload.status_code == 404
    assert download.status_code == 404


def test_empty_file_is_rejected(document_api):
    response = document_api["api"].post(
        _file_url(document_api),
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )

    assert response.status_code == 400
    assert "empty" in response.json()["detail"]


def test_file_endpoint_requires_login(document_api):
    document_api["api"].cookies.clear()

    url = _file_url(document_api)
    upload = document_api["api"].post(url, files={"file": ("file.pdf", b"%PDF-1.7\n", "application/pdf")})
    download = document_api["api"].get(url)

    assert upload.status_code == 401
    assert download.status_code == 401
