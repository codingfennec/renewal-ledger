"""CSV import + ICS/CSV export for obligations.

Import is column-mapping driven: the client sends a CSV file plus an optional
JSON mapping (canonical field -> CSV column). Every row is validated
independently, valid rows import as ``draft`` (or ``active`` if requested), and
each bad row is reported with row number, field, offending value, and reason —
nothing is silently dropped.

Exports:
- ``GET /api/export/ics?days=90`` — all-day VEVENTs for upcoming due dates.
- ``GET /api/export/csv`` — flat CSV report of every obligation in scope.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from auth import current_user, require_write, scope_space
from recurrence import RecurrenceError, next_occurrence

router = APIRouter(tags=["import-export"])

# Canonical field -> synonyms used for automatic header detection.
FIELD_SYNONYMS = {
    "title": ("title", "name", "obligation", "item", "description"),
    "due_date": ("due date", "due_date", "due", "renewal date", "deadline", "expiry", "expires"),
    "recurrence": ("recurrence", "rule", "frequency", "repeat"),
    "lead_days": ("lead", "lead days", "lead_days", "notice days", "advance notice"),
    "cost": ("cost", "cost_cents", "price", "amount", "fee", "annual cost"),
    "kind": ("kind", "type", "category"),
    "owner": ("owner", "contact", "assigned to", "responsible"),
    "status": ("status", "state"),
    "space_id": ("space", "space id", "space_id", "workspace"),
    "evidence_required": ("evidence required", "evidence_required", "evidence"),
}

CANONICAL_FIELDS = tuple(FIELD_SYNONYMS)


def auto_map(headers: list[str]) -> dict[str, str]:
    """Map canonical fields to CSV headers by normalized synonym matching."""
    norm = {h.strip().lower(): h for h in headers}
    mapping: dict[str, str] = {}
    for field, synonyms in FIELD_SYNONYMS.items():
        for syn in synonyms:
            if syn in norm:
                mapping[field] = norm[syn]
                break
    return mapping


def _parse_cost(raw: str) -> int | str:
    """Parse a cost cell into cents; return an error string when unparseable."""
    text = str(raw).strip().replace("€", "").replace(" ", "")
    if not text:
        return 0
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    try:
        value = float(text)
    except ValueError:
        return f"cost '{raw}' is not a number"
    if value < 0:
        return "cost must not be negative"
    return int(round(value * 100))


def validate_row(row: dict, mapping: dict, default_space_id: int) -> tuple[dict | None, list[dict]]:
    """Validate one CSV row against the mapping. Returns (fields, errors)."""
    errors: list[dict] = []
    out: dict = {}

    def cell(field: str) -> str:
        col = mapping.get(field)
        return str(row.get(col, "")).strip() if col else ""

    title = cell("title")
    if not title:
        errors.append({"field": "title", "value": "", "error": "title is required"})

    due = cell("due_date")
    if not due:
        errors.append({"field": "due_date", "value": "", "error": "due date is required"})
    else:
        try:
            out["due_date"] = date.fromisoformat(due).isoformat()
        except ValueError:
            errors.append({"field": "due_date", "value": due,
                           "error": "due date must be ISO format (YYYY-MM-DD)"})

    recurrence = cell("recurrence")
    if recurrence:
        try:
            next_occurrence(recurrence, date.fromisoformat(out.get("due_date", "2026-01-01")))
            out["recurrence"] = recurrence
        except (RecurrenceError, ValueError):
            errors.append({"field": "recurrence", "value": recurrence,
                           "error": f"invalid recurrence rule '{recurrence}'"})

    lead = cell("lead_days")
    if lead:
        try:
            n = int(lead)
            if n < 0:
                raise ValueError
            out["lead_days"] = n
        except ValueError:
            errors.append({"field": "lead_days", "value": lead,
                           "error": "lead days must be a non-negative integer"})

    cost = cell("cost")
    if cost:
        parsed = _parse_cost(cost)
        if isinstance(parsed, str):
            errors.append({"field": "cost", "value": cost, "error": parsed})
        else:
            out["cost_cents"] = parsed

    for field, key in (("kind", "kind"), ("owner", "owner")):
        value = cell(field)
        if value:
            out[key] = value

    status = cell("status")
    if status:
        if status not in ("draft", "active"):
            errors.append({"field": "status", "value": status,
                           "error": "imported rows must be 'draft' or 'active'"})
        else:
            out["status"] = status

    evidence = cell("evidence_required").lower()
    if evidence:
        if evidence in ("1", "true", "yes"):
            out["evidence_required"] = 1
        elif evidence in ("0", "false", "no"):
            out["evidence_required"] = 0
        else:
            errors.append({"field": "evidence_required", "value": evidence,
                           "error": "evidence_required must be true/false"})

    space_raw = cell("space_id")
    space_id = default_space_id
    if space_raw:
        try:
            space_id = int(space_raw)
        except ValueError:
            errors.append({"field": "space_id", "value": space_raw,
                           "error": "space id must be an integer"})
    out["space_id"] = space_id
    return (None if errors else out), errors


@router.post("/api/import/preview")
async def import_preview(file: UploadFile = File(...), user: dict = Depends(current_user)):
    """Parse the CSV header + first rows so the client can build a mapping UI."""
    text = await file.read()
    reader = csv.DictReader(io.StringIO(text.decode("utf-8-sig")))
    headers = reader.fieldnames or []
    rows = [r for _, r in zip(range(3), reader)]
    return {
        "columns": headers,
        "suggested_mapping": auto_map(list(headers)),
        "sample_rows": rows,
    }


@router.post("/api/import/obligations")
async def import_obligations(file: UploadFile = File(...), mapping_json: str = Form(""),
                             user: dict = Depends(current_user)):
    """Import obligations from a CSV file with per-row validation reporting."""
    from main import app
    require_write(user)
    conn = app.state.conn
    text = await file.read()
    try:
        decoded = text.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=422, detail="file must be UTF-8 encoded CSV")
    reader = csv.DictReader(io.StringIO(decoded))
    if not reader.fieldnames:
        raise HTTPException(status_code=422, detail="CSV has no header row")

    mapping = auto_map(list(reader.fieldnames))
    if mapping_json.strip():
        try:
            user_mapping = json.loads(mapping_json)
        except json.JSONDecodeError:
            raise HTTPException(status_code=422, detail="mapping must be a JSON object")
        if not isinstance(user_mapping, dict):
            raise HTTPException(status_code=422, detail="mapping must be a JSON object")
        valid_cols = set(reader.fieldnames)
        for key, col in user_mapping.items():
            if key not in CANONICAL_FIELDS:
                raise HTTPException(status_code=422, detail=f"unknown field '{key}'")
            if col is not None and col not in valid_cols:
                raise HTTPException(status_code=422, detail=f"unknown column '{col}'")
        mapping = user_mapping

    # Resolve the default space: user's own space, or the first space for owners.
    default_space = scope_space(user, None)
    if default_space is None:
        row = conn.execute("SELECT id FROM spaces ORDER BY id LIMIT 1").fetchone()
        default_space = row["id"] if row else None

    imported, errors = 0, []
    for idx, row in enumerate(reader, start=2):  # row 1 is the header
        fields, row_errors = validate_row(row, mapping, default_space)
        if row_errors:
            for err in row_errors:
                errors.append({"row": idx, **err})
            continue
        from auth import check_space
        try:
            check_space(user, fields["space_id"])
        except HTTPException:
            errors.append({"row": idx, "field": "space_id", "value": str(fields["space_id"]),
                           "error": "no access to this space"})
            continue
        if conn.execute("SELECT 1 FROM spaces WHERE id = ?", (fields["space_id"],)).fetchone() is None:
            errors.append({"row": idx, "field": "space_id", "value": str(fields["space_id"]),
                           "error": "space does not exist"})
            continue
        cur = conn.execute(
            "INSERT INTO obligations (space_id, title, kind, owner, cost_cents, recurrence, "
            "lead_days, evidence_required, notice_basis, status, due_date) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (fields["space_id"], fields.get("title", ""), fields.get("kind", "other"),
             fields.get("owner", ""), fields.get("cost_cents", 0),
             fields.get("recurrence", "annual"), fields.get("lead_days", 30),
             fields.get("evidence_required", 0), "calendar",
             fields.get("status", "draft"), fields["due_date"]),
        )
        from state import append_event
        append_event(conn, cur.lastrowid, "imported", None, fields.get("status", "draft"),
                     user["username"], "Imported via CSV")
        imported += 1
    conn.commit()
    return {"imported": imported, "rejected": len(errors), "errors": errors,
            "mapping": mapping}


# --------------------------------------------------------------------------- exports

def _scoped_rows(conn, user: dict, space_id: int | None) -> list[dict]:
    scope = scope_space(user, space_id)
    if scope is not None:
        rows = conn.execute("SELECT * FROM obligations WHERE space_id = ? ORDER BY due_date",
                            (scope,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM obligations ORDER BY due_date").fetchall()
    return [dict(r) for r in rows]


@router.get("/api/export/ics")
def export_ics(days: int = 90, space_id: int | None = None, user: dict = Depends(current_user)):
    """All-day VEVENTs for every active obligation due within ``days``."""
    if days < 0 or days > 3650:
        raise HTTPException(status_code=422, detail="days must be between 0 and 3650")
    conn = app_conn(user)
    today = date.today()
    horizon = today + timedelta(days=days)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Renewal Ledger//EN",
             "CALSCALE:GREGORIAN"]
    for row in _scoped_rows(conn, user, space_id):
        due = date.fromisoformat(row["due_date"])
        if row["status"] not in ("active", "blocked", "deferred") or due > horizon:
            continue
        lines += [
            "BEGIN:VEVENT",
            f"UID:obligation-{row['id']}@renewal-ledger",
            f"DTSTAMP:{today.strftime('%Y%m%d')}",
            f"DTSTART;VALUE=DATE:{due.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(due + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{row['title']}",
            f"DESCRIPTION:{row['kind']} renewal, lead {row['lead_days']} days, "
            f"notice from {(due - timedelta(days=row['lead_days'])).isoformat()}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    body = "\r\n".join(lines) + "\r\n"
    return Response(content=body, media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="deadlines.ics"'})


@router.get("/api/export/csv")
def export_csv(space_id: int | None = None, user: dict = Depends(current_user)):
    """Flat CSV report of all obligations in the caller's scope."""
    conn = app_conn(user)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "space_id", "title", "kind", "owner", "cost_cents",
                     "recurrence", "lead_days", "notice_basis", "status",
                     "evidence_required", "due_date"])
    for row in _scoped_rows(conn, user, space_id):
        writer.writerow([row["id"], row["space_id"], row["title"], row["kind"], row["owner"],
                         row["cost_cents"], row["recurrence"], row["lead_days"],
                         row["notice_basis"], row["status"], row["evidence_required"],
                         row["due_date"]])
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="obligations.csv"'})


def app_conn(user: dict):
    from main import app
    return app.state.conn