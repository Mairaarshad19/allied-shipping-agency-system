from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from uuid import UUID
import hashlib

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        self.pool = ConnectionPool(
            conninfo=settings.database_url,
            kwargs={"row_factory": dict_row},
            open=False,
        )

    def open(self) -> None:
        self.pool.open(wait=True)

    def close(self) -> None:
        self.pool.close()

    def session_revoked(self, jti: str) -> bool:
        with self.pool.connection() as connection:
            return connection.execute("SELECT auth_session_revoked(%s) AS revoked", (jti,)).fetchone()["revoked"]

    def revoke_session(self, jti: str, expires_at: int) -> None:
        with self.pool.connection() as connection:
            connection.execute("SELECT auth_revoke_session(%s,%s)", (jti, expires_at))

    def active_user(self, org_id: UUID, user_id: UUID):
        with self.transaction(org_id=org_id, user_id=user_id) as connection:
            return connection.execute("SELECT role FROM users WHERE org_id=%s AND id=%s AND is_active", (org_id, user_id)).fetchone()

    def login_attempt(self, email: str, ip: str, record: bool = False, clear: bool = False) -> int:
        keys = [hashlib.sha256((prefix + value).encode()).hexdigest() for prefix, value in (("email:", email), ("ip:", ip))]
        with self.pool.connection() as connection:
            if clear:
                connection.execute("SELECT auth_clear_attempt(%s)", (keys[0],))
                return 0
            waits = [connection.execute("SELECT auth_attempt(%s,%s,%s) AS wait", (key, record, limit)).fetchone()["wait"]
                     for key, limit in zip(keys, (5, 20))]
            return max(waits)

    def find_user_for_auth(self, email: str) -> dict[str, Any] | None:
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT * FROM auth_find_user(%s)",
                (email,),
            ).fetchone()

    def record_successful_login(self, org_id: UUID, user_id: UUID) -> None:
        with self.transaction(org_id=org_id, user_id=user_id, change_reason="User login") as connection:
            connection.execute(
                "UPDATE users SET last_login_at = now(), failed_login_count = 0, locked_until = NULL "
                "WHERE org_id = %s AND id = %s",
                (org_id, user_id),
            )

    @contextmanager
    def transaction(
        self,
        org_id: UUID | None = None,
        user_id: UUID | None = None,
        change_reason: str | None = None,
        request_id: str | None = None,
    ) -> Generator[Connection[Any], None, None]:
        with self.pool.connection() as connection:
            with connection.transaction():
                connection.execute(
                    "SELECT set_config('app.org_id', %s, true)",
                    (str(org_id) if org_id else "",),
                )
                connection.execute(
                    "SELECT set_config('app.user_id', %s, true)",
                    (str(user_id) if user_id else "",),
                )
                connection.execute(
                    "SELECT set_config('app.change_reason', %s, true)",
                    (change_reason or "",),
                )
                connection.execute(
                    "SELECT set_config('app.request_id', %s, true)",
                    (request_id or "",),
                )
                yield connection
