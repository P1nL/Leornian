from collections.abc import Iterator
from contextlib import contextmanager
from threading import get_ident

import psycopg
from psycopg.rows import dict_row


class Database:
    def __init__(self, url: str):
        self.url = url
        self._serial = None

    @contextmanager
    def batch(self):
        """Share a connection, never a transaction, across one serial work unit."""
        with psycopg.connect(
            self.url, row_factory=dict_row, connect_timeout=5, autocommit=True,
        ) as connection:
            scoped = Database(self.url)
            scoped._serial = (get_ident(), connection)
            yield scoped

    @contextmanager
    def _transaction(self) -> Iterator[psycopg.Connection]:
        # Heartbeats and nested transactions need an independent connection.
        serial = self._serial
        if serial and serial[0] == get_ident() and not serial[1].closed:
            connection = serial[1]
            self._serial = None
            try:
                with connection.transaction():
                    yield connection
            finally:
                self._serial = serial
            return
        with psycopg.connect(self.url, row_factory=dict_row, connect_timeout=5) as connection:
            yield connection

    @contextmanager
    def transaction(self, *, snapshot: bool = False) -> Iterator[psycopg.Connection]:
        with self._transaction() as connection:
            if snapshot:
                connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            yield connection

    def ready(self) -> bool:
        with self.transaction() as connection:
            return connection.execute(
                "SELECT count(*) = 12 AS ok FROM platform.schema_migrations "
                "WHERE version BETWEEN '0101' AND '0109' OR version BETWEEN '0112' AND '0114'"
            ).fetchone()["ok"]
