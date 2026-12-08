from backend.app.config import Settings
from backend.app.main import create_app


def test_required_routes_are_registered() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql://localhost/test",
        session_secret="test-only-session-secret-that-is-at-least-32-bytes",
        cookie_secure=False,
        cors_origins=(),
    )
    paths = create_app(settings).openapi()["paths"]

    assert "/health" in paths
    assert "/jobs" in paths
    assert "/home" in paths
    assert "/accounts/summary" in paths
    assert any(path.startswith("/reports") for path in paths)
    assert "/chat/proposals" in paths
    assert "/invoices/{invoice_id}/pdf" in paths
    assert "/jobs/{job_id}/documents/{document_id}/file" in paths
