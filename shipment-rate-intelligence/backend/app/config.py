import os
from dataclasses import dataclass


SESSION_SECRET_PLACEHOLDER = "replace-with-32-random-bytes"


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    session_secret: str
    cookie_secure: bool
    cors_origins: tuple[str, ...]
    session_ttl_seconds: int = 900

    def __post_init__(self) -> None:
        if not self.session_secret or self.session_secret == SESSION_SECRET_PLACEHOLDER:
            raise RuntimeError("SESSION_SECRET must be set to a random secret")
        if len(self.session_secret.encode("utf-8")) < 32:
            raise RuntimeError("SESSION_SECRET must contain at least 32 bytes")
        if self.session_ttl_seconds <= 0:
            raise RuntimeError("SESSION_TTL_SECONDS must be positive")


def load_settings() -> Settings:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is required")
    session_secret = os.getenv("SESSION_SECRET")
    if not session_secret:
        raise RuntimeError("SESSION_SECRET is required")
    origins = tuple(
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    )
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        database_url=database_url,
        session_secret=session_secret,
        cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        cors_origins=origins,
        session_ttl_seconds=int(os.getenv("SESSION_TTL_SECONDS", "43200")),
    )
