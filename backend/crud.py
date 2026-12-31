"""Obligation CRUD routes — POST /api/obligations and PATCH /api/obligations/{id}.

Validation lives here (space exists, recurrence rule parses, lead time and
notice basis are sane); every mutation appends to the append-only
``obligation_events`` log. GET routes with their notice/tier enrichment stay in
``main.py``.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import check_space, current_user, require_write
from notices import BASIS_OPTIONS, evaluate
from recurrence import RecurrenceError, next_occurrence
from evidence import enforce_evidence_gate
from state import LEGAL_TRANSITIONS, STATUSES, append_event, next_statuses, transition_error

router = APIRouter(prefix="/api/obligations")


class ObligationIn(BaseModel):
    space_id: int
    title: str
    kind: str = "other"
    owner: str = ""
    cost_cents: int = 0
    recurrence: str = "annual"
    lead_days: int = 30
    evidence_required: bool = False
    notice_basis: str = "calendar"
    status: str = "active"
    due_date: str
    contract_id: int | None = None


class ObligationPatch(BaseModel):
    title: str | None = None
    kind: str | None = None
    owner: str | None = None
    cost_cents: int | None = None
    recurrence: str | None = None
    lead_days: int | None = None
    evidence_required: bool | None = None
    notice_basis: str | None = None
    status: str | None = None
    due_date: str | None = None
    contract_id: int | None = None
    actor: str = "api"
    reason: str = ""
    superseded_by_id: int | None = None


def _validate_fields(data: dict, existing: dict | None) -> dict:
    """Coerce + validate a (possibly partial) field set. Raises HTTPException."""
    out: dict = {}
    if "title" in data:
        title = str(data["title"]).strip()
        if not title:
            raise HTTPException(status_code=422, detail="title must not be empty")
        out["title"] = title
    if "space_id" in data:
        out["space_id"] = int(data["space_id"])
    for field in ("kind", "owner"):
        if field in data:
            out[field] = str(data[field])
    if "notice_basis" in data:
        basis = str(data["notice_basis"])
        if basis not in BASIS_OPTIONS:
            raise HTTPException(status_code=422, detail=f"notice_basis must be one of {BASIS_OPTIONS}")
        out["notice_basis"] = basis
    if "status" in data:
        status = str(data["status"])
        if status not in STATUSES:
            raise HTTPException(status_code=422, detail=f"status must be one of {STATUSES}")
        out["status"] = status
    if "cost_cents" in data:
        cost = int(data["cost_cents"])
        if cost < 0:
            raise HTTPException(status_code=422, detail="cost_cents must be >= 0")
        out["cost_cents"] = cost
    if "lead_days" in data:
        lead = int(data["lead_days"])
        if lead < 0:
            raise HTTPException(status_code=422, detail="lead_days must be >= 0")
        out["lead_days"] = lead
    if "evidence_required" in data:
        out["evidence_required"] = int(bool(data["evidence_required"]))
    if "contract_id" in data:
        out["contract_id"] = data["contract_id"]
    if "due_date" in data:
        try:
            out["due_date"] = date.fromisoformat(str(data["due_date"])).isoformat()
        except ValueError:
            raise HTTPException(status_code=422, detail="due_date must be an ISO date (YYYY-MM-DD)")
    if "recurrence" in data:
        rule = str(data["recurrence"])
        anchor = date.fromisoformat(out.get("due_date") or (existing or {}).get("due_date", "2026-01-01"))
        try:
            next_occurrence(rule, anchor)
        except (RecurrenceError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"invalid recurrence rule: {exc}")
        out["recurrence"] = rule
    if "contract_id" in data:
        cid = data["contract_id"]
        if cid is not None and int(cid) > 0:
            out["contract_id"] = int(cid)
    return out


def _enrich(conn, row) -> dict:
    out = dict(row)
    holidays = {date.fromisoformat(r["day"]) for r in conn.execute("SELECT day FROM holidays")}
    out.update(evaluate(date.fromisoformat(out["due_date"]), out["lead_days"],
                        out["notice_basis"], holidays, date.today()))
    out["next_statuses"] = next_statuses(out["status"])
    return out


def _log(conn, obligation_id: int, action: str, from_status, to_status: str,
          actor: str = "api", reason: str = "") -> None:
    append_event(conn, obligation_id, action, from_status, to_status, actor, reason)
    conn.commit()


def _validate_status_change(existing: dict, data: dict, body) -> None:
    """Enforce the lifecycle state machine; raise 409 on illegal transitions."""
    if "status" not in data or data["status"] == existing["status"]:
        return
    reason = transition_error(existing["status"], data["status"])
    if reason:
        raise HTTPException(status_code=409, detail=reason)
    if not str(body.reason).strip():
        raise HTTPException(
            status_code=422,
            detail="a non-empty reason is required for status transitions",
        )


@router.post("", status_code=201)
def create_obligation(body: ObligationIn, user: dict = Depends(current_user)):
    from main import app  # resolved lazily; router is mounted on the same app
    conn = app.state.conn
    require_write(user)
    check_space(user, body.space_id)
    if conn.execute("SELECT 1 FROM spaces WHERE id = ?", (body.space_id,)).fetchone() is None:
        raise HTTPException(status_code=422, detail=f"space {body.space_id} does not exist")
    if body.status not in ("draft", "active"):
        raise HTTPException(
            status_code=422,
            detail="new obligations must start as 'draft' or 'active'",
        )
    data = _validate_fields(body.model_dump(), None)
    cur = conn.execute(
        "INSERT INTO obligations (space_id, title, kind, owner, cost_cents, recurrence, "
        "lead_days, evidence_required, notice_basis, status, due_date, contract_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (data["space_id"], data["title"], data["kind"], data["owner"], data["cost_cents"],
         data["recurrence"], data["lead_days"], data["evidence_required"],
         data["notice_basis"], data["status"], data["due_date"], data.get("contract_id")),
    )
    conn.commit()
    obligation_id = cur.lastrowid
    _log(conn, obligation_id, "created", None, data["status"],
         actor=user["username"], reason="Created via API")
    row = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    return _enrich(conn, row)


@router.patch("/{obligation_id}")
def patch_obligation(obligation_id: int, body: ObligationPatch,
                     user: dict = Depends(current_user)):
    from main import app
    conn = app.state.conn
    require_write(user)
    row = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Obligation not found")
    check_space(user, row["space_id"])
    existing = dict(row)
    data = _validate_fields(body.model_dump(exclude_none=True), existing)
    if body.superseded_by_id is not None:
        data["superseded_by_id"] = int(body.superseded_by_id)
    _validate_status_change(existing, data, body)
    enforce_evidence_gate(conn, existing, data.get("status", existing["status"]))
    if not data:
        raise HTTPException(status_code=422, detail="No valid fields to update")
    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(f"UPDATE obligations SET {sets} WHERE id = ?", (*data.values(), obligation_id))
    conn.commit()
    if "status" in data and data["status"] != existing["status"]:
        action = "superseded" if data["status"] == "superseded" else "status_changed"
        _log(conn, obligation_id, action, existing["status"], data["status"],
             actor=user["username"], reason=str(body.reason).strip())
    else:
        _log(conn, obligation_id, "updated", existing["status"], existing["status"],
             actor=user["username"],
             reason=str(body.reason).strip() or "Updated via API")
    row = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    return _enrich(conn, row)
