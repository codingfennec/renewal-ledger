"""Reversible SQLite migration runner.

Migrations live in backend/migrations/ as numbered files:
    NNN_name.up.sql / NNN_name.down.sql
Applied in order, tracked in schema_migrations. Fully reversible.
"""
import sqlite3
import threading
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class LockedConnection(sqlite3.Connection):
    """sqlite3 connection with all statement execution AND row fetching serialized.

    FastAPI runs sync endpoints concurrently on anyio worker threads; sharing
    one connection without a lock corrupts in-flight statements (regression:
    intermittent 500 on /api/obligations, "fromisoformat: argument must be str").
    Fetching outside the lock let a concurrent execute reset an in-flight
    cursor (regression: intermittent None from fetchone under test_concurrency),
    so cursor reads are locked as well.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._lock = threading.Lock()

    def execute(self, sql, *args, **kwargs):
        with self._lock:
            cursor = super().execute(sql, *args, **kwargs)
        return _LockedCursor(cursor, self._lock)

    def executescript(self, script):
        with self._lock:
            return super().executescript(script)


class _LockedCursor:
    """Cursor wrapper whose fetch methods hold the connection lock."""

    def __init__(self, cursor, lock):
        self._cursor = cursor
        self._lock = lock

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def fetchone(self):
        with self._lock:
            return self._cursor.fetchone()

    def fetchall(self):
        with self._lock:
            return self._cursor.fetchall()

    def __iter__(self):
        with self._lock:
            yield from self._cursor


def migrate(conn: sqlite3.Connection) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
        " applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
    done = []
    for up in sorted(MIGRATIONS_DIR.glob("*.up.sql")):
        version = int(up.name.split("_", 1)[0])
        if version in applied:
            continue
        name = up.name[:-7]  # stem, e.g. "002_domain"
        with open(up) as f:
            conn.executescript(f.read())
        conn.execute(
            "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
            (version, name),
        )
        done.append(up.name)
    conn.commit()
    return done


def rollback(conn: sqlite3.Connection) -> list[str]:
    """Undo the most recent migration, if any."""
    row = conn.execute(
        "SELECT version, name FROM schema_migrations ORDER BY version DESC LIMIT 1"
    ).fetchone()
    if not row:
        return []
    version, name = row
    down = MIGRATIONS_DIR / f"{name}.down.sql"
    with open(down) as f:
        conn.executescript(f.read())
    conn.execute("DELETE FROM schema_migrations WHERE version = ?", (version,))
    conn.commit()
    return [down.name]


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False, factory=LockedConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn
