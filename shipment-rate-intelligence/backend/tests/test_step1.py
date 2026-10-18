from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app


class FakeConnection:
    def execute(self, query: str, params: tuple[str, ...] = ()) -> "FakeConnection":
        self.query = query
        self.params = params
        return self

    def fetchall(self) -> list[dict[str, object]]:
        return []


class FakeTransaction:
    def __enter__(self) -> FakeConnection:
        return FakeConnection()

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        return None


class FakeDatabase:
    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def check(self) -> bool:
        return True

    def transaction(self):
        return FakeTransaction()


def test_health_works() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        jwt_secret="test-secret",
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    app = create_app(settings, FakeDatabase())
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_jobs_without_tenant_context_are_empty() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql://unused",
        jwt_secret="test-secret",
        cookie_secure=False,
        cors_origins=("http://localhost:5173",),
    )
    app = create_app(settings, FakeDatabase())
    with TestClient(app) as client:
        response = client.get("/jobs")
    assert response.status_code == 200
    assert response.json() == {"jobs": []}
