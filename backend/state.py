"""Obligation lifecycle state machine.

Legal lifecycle: draft -> active -> blocked -> deferred (expiring) ->
completed -> superseded. Blocked and deferred also allow re-activation,
and anything unfinished may be superseded by a replacement obligation.

Illegal transitions are rejected with HTTP 409 and a human-readable reason.
Every transition (legal only) is appended to the append-only
``obligation_events`` log with actor, reason and timestamp.
"""
from __future__ import annotations

STATUSES = ("draft", "active", "blocked", "deferred", "completed", "superseded")

LEGAL_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"active", "superseded"},
    "active": {"blocked", "deferred", "completed", "superseded"},
    "blocked": {"active", "deferred", "superseded"},
    "deferred": {"active", "completed", "superseded"},
    "completed": {"superseded"},
    "superseded": set(),
}

STATUS_LABELS = {
    "draft": "draft",
    "active": "active",
    "blocked": "blocked",
    "deferred": "deferred (expiring)",
    "completed": "completed",
    "superseded": "superseded",
}


def is_legal(from_status: str, to_status: str) -> bool:
    return to_status in LEGAL_TRANSITIONS.get(from_status, set())


def next_statuses(status: str) -> list[str]:
    """Statuses reachable from ``status``, in lifecycle order."""
    return [s for s in STATUSES if s in LEGAL_TRANSITIONS.get(status, set())]


def transition_error(from_status: str, to_status: str) -> str | None:
    """Return the rejection reason for an illegal transition, else None."""
    if from_status not in STATUSES:
        return f"unknown source status '{from_status}'"
    if to_status not in STATUSES:
        return f"unknown target status '{to_status}'"
    if from_status == to_status:
        return None  # no-op, nothing changes
    if not is_legal(from_status, to_status):
        allowed = ", ".join(sorted(LEGAL_TRANSITIONS[from_status])) or "none (terminal state)"
        return (
            f"Illegal transition {STATUS_LABELS[from_status]} → {STATUS_LABELS[to_status]}; "
            f"allowed from {STATUS_LABELS[from_status]}: {allowed}"
        )
    return None


def append_event(conn, obligation_id: int, action: str, from_status, to_status: str,
                 actor: str, reason: str) -> None:
    """Append one row to the append-only event log (caller commits)."""
    conn.execute(
        "INSERT INTO obligation_events (obligation_id, action, from_status, to_status, actor, reason) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (obligation_id, action, from_status, to_status, actor, reason),
    )