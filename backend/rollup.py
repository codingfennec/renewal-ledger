"""Parent contract rollup — supersession-safe.

Rollup bug class (regression-guarded here): a parent contract whose only
unfinished child had been superseded never rolled up to completed, because the
naive rollup counted the superseded child as still in progress. Superseded
obligations are historical records replaced by a successor (``superseded``
status or a ``superseded_by_id`` pointer), so the rollup ignores them
entirely: only children that are live and unfinished keep a parent at
``in_progress``.
"""
from __future__ import annotations

ROLLUP_COMPLETED = "completed"
ROLLUP_IN_PROGRESS = "in_progress"
ROLLUP_NO_CHILDREN = "no-children"

_LIVE_CHILDREN_SQL = (
    "SELECT status FROM obligations WHERE contract_id = ? "
    "AND status != 'superseded' AND superseded_by_id IS NULL"
)


def rollup_children(conn, contract_id: int) -> dict:
    """Compute a parent contract's rollup from its non-superseded children."""
    rows = conn.execute(_LIVE_CHILDREN_SQL, (contract_id,)).fetchall()
    statuses = [r["status"] for r in rows]
    total = len(statuses)
    completed = sum(1 for s in statuses if s == "completed")
    if total == 0:
        rollup = ROLLUP_NO_CHILDREN
    elif completed == total:
        rollup = ROLLUP_COMPLETED
    else:
        rollup = ROLLUP_IN_PROGRESS
    return {
        "rollup": rollup,
        "children": total,
        "children_completed": completed,
    }


def enrich_contracts(conn, contracts: list[dict]) -> list[dict]:
    """Attach rollup info to each contract row."""
    out = []
    for row in contracts:
        enriched = dict(row)
        enriched.update(rollup_children(conn, row["id"]))
        out.append(enriched)
    return out