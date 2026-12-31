"""Evidence-backed completion.

Evidence types: receipt, document, confirmation, photo. Obligations flagged
``evidence_required`` cannot be closed (transition to ``completed``) unless at
least one evidence row exists; the API rejects such closures with 422 and a
reason, so self-report-only closure is impossible for those obligations.
Adding evidence is append-only and recorded in the event log.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import check_space, current_user, require_write
from state import append_event

EVIDENCE_KINDS = ("receipt", "document", "confirmation", "photo")

router = APIRouter(prefix="/api/obligations")


class EvidenceIn(BaseModel):
    kind: str = "receipt"
    label: str
    stored_path: str = ""
    notes: str = ""
    added_by: str = ""


def evidence_count(conn, obligation_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM evidence WHERE obligation_id = ?", (obligation_id,)
    ).fetchone()
    return int(row[0])


def enforce_evidence_gate(conn, existing: dict, target_status: str) -> None:
    """Reject a closure to ``completed`` when evidence is required but absent."""
    if target_status != "completed":
        return
    if not existing.get("evidence_required"):
        return
    if evidence_count(conn, existing["id"]) > 0:
        return
    raise HTTPException(
        status_code=422,
        detail=(
            f"'{existing['title']}' requires evidence to close "
            f"(receipt, document, confirmation or photo); none attached yet"
        ),
    )


@router.post("/{obligation_id}/evidence", status_code=201)
def add_evidence(obligation_id: int, body: EvidenceIn, user: dict = Depends(current_user)):
    from main import app  # resolved lazily; router is mounted on the same app
    conn = app.state.conn
    require_write(user)
    row = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Obligation not found")
    check_space(user, row["space_id"])
    kind = str(body.kind).strip()
    if kind not in EVIDENCE_KINDS:
        raise HTTPException(status_code=422, detail=f"evidence kind must be one of {EVIDENCE_KINDS}")
    label = str(body.label).strip()
    if not label:
        raise HTTPException(status_code=422, detail="evidence label must not be empty")
    added_by = str(body.added_by).strip() or user["username"]
    cur = conn.execute(
        "INSERT INTO evidence (obligation_id, kind, label, stored_path, notes, added_by) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (obligation_id, kind, label, str(body.stored_path), str(body.notes), added_by),
    )
    conn.commit()
    append_event(conn, obligation_id, "evidence_added", row["status"], row["status"],
                 actor=added_by,
                 reason=f"Attached {kind}: {label}")
    conn.commit()
    return conn.execute("SELECT * FROM evidence WHERE id = ?", (cur.lastrowid,)).fetchone()