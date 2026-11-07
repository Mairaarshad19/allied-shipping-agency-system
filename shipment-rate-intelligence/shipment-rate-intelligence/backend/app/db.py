from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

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
