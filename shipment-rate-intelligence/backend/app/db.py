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

    def check(self) -> bool:
        with self.pool.connection() as connection:
            connection.execute("SELECT 1")
        return True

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
