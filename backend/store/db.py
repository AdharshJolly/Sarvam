"""SQLite access (ADR-101): plain sqlite3, WAL mode, foreign keys on, no ORM.

Migration strategy for a 24-hour MVP: schema.sql is idempotent (CREATE ... IF NOT EXISTS) and the
database carries PRAGMA user_version. Any schema change bumps SCHEMA_VERSION together with a
change-log row; an unknown version fails loudly instead of guessing.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 6
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class SchemaVersionError(RuntimeError):
    """The database was created by an incompatible schema version."""


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


class ThreadLocalConnection:
    """One SQLite connection per thread, used like a single connection.

    Web requests run in a thread pool; one `sqlite3.Connection` shared between them fails with
    InterfaceError when two statements overlap.
    """

    def __init__(self, db_path: str | Path) -> None:
        self._path = db_path
        self._local = threading.local()
        self._all: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    def _connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._local.conn = connect(self._path)
            with self._lock:
                self._all.append(conn)
        return conn

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection(), name)

    def __enter__(self) -> sqlite3.Connection:
        return self._connection().__enter__()

    def __exit__(self, *exc: Any) -> Any:
        return self._connection().__exit__(*exc)

    def close(self) -> None:
        with self._lock:
            for conn in self._all:
                conn.close()
            self._all.clear()


# (table, column, DDL) for columns added after schema v1; applied to older databases (B-36, B-37).
_LATER_COLUMNS = (
    (
        "users",
        "role",
        "role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin'))",
    ),
    ("users", "disabled", "disabled INTEGER NOT NULL DEFAULT 0"),
    ("users", "quota_usd", "quota_usd REAL"),
    ("runs", "hidden", "hidden INTEGER NOT NULL DEFAULT 0"),
    ("tasks", "alt_query", "alt_query TEXT"),
    ("runs", "research_type", "research_type TEXT NOT NULL DEFAULT 'market'"),
    ("runs", "protocol_json", "protocol_json TEXT"),
    ("passages", "section", "section TEXT"),
    ("claims", "secondhand", "secondhand INTEGER NOT NULL DEFAULT 0"),
    ("claims", "stance", "stance TEXT"),
)


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, column, ddl in _LATER_COLUMNS:
        cols = [c[1] for c in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        if cols and column not in cols:  # empty cols = table absent; schema.sql will create it
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def init_db(db_path: str | Path) -> sqlite3.Connection:
    """Open the database, apply the schema if new, and verify the schema version."""
    conn = connect(db_path)
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, 1, 2, 3, 4, 5, SCHEMA_VERSION):
        conn.close()
        raise SchemaVersionError(
            f"database schema version {version} != expected {SCHEMA_VERSION}; "
            "see docs/decisions/README.md (change log)"
        )
    if version == 1:
        # Migrate runs table to include user_id if needed
        cols = [c[1] for c in conn.execute("PRAGMA table_info(runs)").fetchall()]
        if "user_id" not in cols:
            conn.execute("ALTER TABLE runs ADD COLUMN user_id TEXT REFERENCES users(id)")
    _add_missing_columns(conn)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    conn.commit()
    return conn
