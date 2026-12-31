#!/usr/bin/env python3
"""Migration acceptance test for the domain schema.

Verifies: migrations run up and down cleanly on a fresh DB, and
re-migrating preserves existing rows.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import connect, migrate, rollback


def main() -> int:
    path = tempfile.mktemp(suffix=".db", dir="/tmp/opencode")
    conn = connect(path)
    try:
        # 1. Fresh DB: apply all migrations.
        applied = migrate(conn)
        assert applied == [
            "001_init.up.sql", "002_domain.up.sql", "003_notice_windows.up.sql", "004_auth.up.sql",
        ], applied

        # Seed fixtures landed.
        parties = conn.execute("SELECT COUNT(*) FROM parties").fetchone()[0]
        contracts = conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0]
        assert parties >= 4 and contracts >= 4, (parties, contracts)
        linked = conn.execute(
            "SELECT COUNT(*) FROM obligations WHERE contract_id IS NOT NULL"
        ).fetchone()[0]
        assert linked >= 4, linked
        assert conn.execute(
            "SELECT COUNT(*) FROM obligation_events"
        ).fetchone()[0] >= 2
        assert conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] >= 2

        # 2. User data inserted before rollback must survive re-migration.
        conn.execute(
            "INSERT INTO obligations (space_id, title, kind, owner, cost_cents, recurrence, "
            "lead_days, evidence_required, status, due_date) "
            "VALUES (1, 'Water tank cleaning', 'maintenance', 'Anas', 8000, 'quarterly', 7, 0, 'active', '2026-06-01')"
        )
        conn.commit()
        before = conn.execute("SELECT COUNT(*) FROM obligations").fetchone()[0]

        # 3. Roll back 004, 003 then 002 cleanly.
        rolled = rollback(conn)
        assert rolled == ["004_auth.down.sql"], rolled
        assert "users" not in {
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        rolled = rollback(conn)
        assert rolled == ["003_notice_windows.down.sql"], rolled
        assert "notice_basis" not in {r[1] for r in conn.execute("PRAGMA table_info(obligations)")}
        rolled = rollback(conn)
        assert rolled == ["002_domain.down.sql"], rolled
        tables = {
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
                "('parties','contracts','obligation_events','evidence')"
            )
        }
        assert not tables, tables
        cols = {r[1] for r in conn.execute("PRAGMA table_info(obligations)")}
        assert "contract_id" not in cols, cols
        after_rollback = conn.execute("SELECT COUNT(*) FROM obligations").fetchone()[0]
        assert after_rollback == before, (after_rollback, before)

        # 4. Re-migrate: 002 + 003 + 004 reapplied, rows preserved.
        applied = migrate(conn)
        assert applied == [
            "002_domain.up.sql", "003_notice_windows.up.sql", "004_auth.up.sql",
        ], applied
        after = conn.execute("SELECT COUNT(*) FROM obligations").fetchone()[0]
        assert after == before, (after, before)
        row = conn.execute(
            "SELECT title, due_date FROM obligations WHERE title = 'Water tank cleaning'"
        ).fetchone()
        assert row["title"] == "Water tank cleaning", dict(row)

        # 5. Roll back everything.
        assert rollback(conn) == ["004_auth.down.sql"]
        assert rollback(conn) == ["003_notice_windows.down.sql"]
        assert rollback(conn) == ["002_domain.down.sql"]
        assert rollback(conn) == ["001_init.down.sql"]
        assert rollback(conn) == []

        print("MIGRATION TEST OK: up/down clean, re-migrate preserves rows")
        return 0
    finally:
        conn.close()
        os.unlink(path)


if __name__ == "__main__":
    sys.exit(main())
