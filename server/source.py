"""Run bounded queries in a read-only transaction on the configured BI source."""
import json
import sqlite3
import time
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


def now():
    return datetime.now(timezone.utc).isoformat()


class Source:
    def __init__(self, url):
        self.engine = create_engine(url, poolclass=NullPool)
        if self.engine.dialect.name not in {'sqlite', 'postgresql'}:
            raise ValueError('Use SQLite or PostgreSQL for SOURCE_DATABASE_URL')

    def snapshot(self, queries):
        datasets = {}
        size = 0
        with self.engine.begin() as conn:
            if self.engine.dialect.name == 'sqlite':
                raw = conn.connection.driver_connection
                deadline = time.monotonic() + 30
                raw.execute('PRAGMA query_only=ON')
                raw.execute('PRAGMA trusted_schema=OFF')
                raw.execute('BEGIN')
                raw.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4_000_000)
                raw.set_progress_handler(lambda: int(time.monotonic() > deadline), 5000)
                raw.set_authorizer(lambda op, a, b, *_: sqlite3.SQLITE_OK if op in ALLOWED and
                                   not (op == sqlite3.SQLITE_FUNCTION and b == 'load_extension') else sqlite3.SQLITE_DENY)
            else:
                conn.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                conn.exec_driver_sql("SET LOCAL statement_timeout = '15s'")
            try:
                for name, query in queries.items():
                    result = conn.exec_driver_sql(query, execution_options={'no_parameters': True, 'stream_results': self.engine.dialect.name == 'postgresql'})
                    keys = list(result.keys())
                    if len(set(keys)) != len(keys):
                        raise ValueError(f'{name}: column names must be unique')
                    rows = []
                    for row in result.mappings():
                        # Normalize dates and Decimal values into JSON strings.
                        encoded = json.dumps(dict(row), default=str, allow_nan=False)
                        size += len(encoded) + 2
                        if len(rows) >= 10000 or size > 4_000_000:
                            raise ValueError(f'{name}: aggregate the query (10k rows/query, 4 MB/snapshot)')
                        rows.append(json.loads(encoded))
                    datasets[name] = rows
            finally:
                if self.engine.dialect.name == 'sqlite':
                    raw.set_authorizer(None)
        return {'refreshed_at': now(), 'datasets': datasets}
