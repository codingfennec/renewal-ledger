"""Renewal Ledger API — health, spaces, obligations, parties, contracts, events, evidence."""
import os
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from crud import router as crud_router
from db import connect, migrate, rollback
from evidence import router as evidence_router
from notices import TIERS, evaluate
from recurrence import RecurrenceError, upcoming
from rollup import enrich_contracts

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "ledger.db"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = connect(DB_PATH)
    applied = migrate(conn)
    if applied:
        print(f"[renewal-ledger] applied migrations: {applied}")
    app.state.conn = conn
    yield
    conn.close()


app = FastAPI(title="Renewal Ledger API", version="0.1.0", lifespan=lifespan)
app.include_router(crud_router)
app.include_router(evidence_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    conn = app.state.conn
    spaces = conn.execute("SELECT COUNT(*) FROM spaces").fetchone()[0]
    obligations = conn.execute("SELECT COUNT(*) FROM obligations").fetchone()[0]
    parties = conn.execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    contracts = conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0]
    return {
        "status": "ok",
        "service": "renewal-ledger",
        "version": "0.1.0",
        "spaces": spaces,
        "obligations": obligations,
        "parties": parties,
        "contracts": contracts,
    }


@app.get("/api/spaces")
def list_spaces():
    rows = app.state.conn.execute("SELECT * FROM spaces ORDER BY id").fetchall()
    return [dict(r) for r in rows]


class RecurrenceRequest(BaseModel):
    rule: str
    from_date: str  # ISO date
    count: int = 5


@app.post("/api/recurrence/next")
def recurrence_next(req: RecurrenceRequest):
    try:
        start = date.fromisoformat(req.from_date)
    except ValueError:
        raise HTTPException(status_code=422, detail="from_date must be an ISO date (YYYY-MM-DD)")
    try:
        dates = upcoming(req.rule, start, req.count)
    except RecurrenceError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"rule": req.rule, "from_date": start.isoformat(), "dates": dates}


def _holiday_set(conn) -> set[date]:
    rows = conn.execute("SELECT day FROM holidays").fetchall()
    return {date.fromisoformat(r["day"]) for r in rows}


def _with_notice(row: dict, holidays: set, today: date) -> dict:
    """Attach the computed notice window + escalation tier to an obligation row."""
    from state import next_statuses
    out = dict(row)
    due = date.fromisoformat(out["due_date"])
    info = evaluate(due, out["lead_days"], out.get("notice_basis", "calendar"), holidays, today)
    out.update(info)
    out["next_statuses"] = next_statuses(out["status"])
    return out


@app.get("/api/obligations")
def list_obligations(space_id: int | None = None):
    conn = app.state.conn
    holidays = _holiday_set(conn)
    today = date.today()
    if space_id is not None:
        rows = conn.execute(
            "SELECT * FROM obligations WHERE space_id = ? ORDER BY due_date", (space_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM obligations ORDER BY due_date").fetchall()
    return [_with_notice(r, holidays, today) for r in rows]


@app.get("/api/parties")
def list_parties(space_id: int | None = None):
    conn = app.state.conn
    if space_id is not None:
        rows = conn.execute("SELECT * FROM parties WHERE space_id = ? ORDER BY name", (space_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM parties ORDER BY name").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/contracts")
def list_contracts(space_id: int | None = None):
    conn = app.state.conn
    if space_id is not None:
        rows = conn.execute("SELECT * FROM contracts WHERE space_id = ? ORDER BY id", (space_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM contracts ORDER BY id").fetchall()
    return enrich_contracts(conn, rows)


@app.get("/api/obligations/{obligation_id}/events")
def list_events(obligation_id: int):
    rows = app.state.conn.execute(
        "SELECT * FROM obligation_events WHERE obligation_id = ? ORDER BY id", (obligation_id,)
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/obligations/{obligation_id}/evidence")
def list_evidence(obligation_id: int):
    rows = app.state.conn.execute(
        "SELECT * FROM evidence WHERE obligation_id = ? ORDER BY id", (obligation_id,)
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/obligations/{obligation_id}")
def get_obligation(obligation_id: int):
    row = app.state.conn.execute(
        "SELECT * FROM obligations WHERE id = ?", (obligation_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Obligation not found")
    return _with_notice(row, _holiday_set(app.state.conn), date.today())


@app.get("/api/holidays")
def list_holidays():
    rows = app.state.conn.execute("SELECT * FROM holidays ORDER BY day").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/notice/ladder")
def notice_ladder(space_id: int | None = None):
    """Escalation ladder summary: how many obligations sit in each tier."""
    conn = app.state.conn
    holidays = _holiday_set(conn)
    today = date.today()
    rows = conn.execute("SELECT * FROM obligations").fetchall()
    counts = {t["key"]: 0 for t in TIERS}
    for r in rows:
        if space_id is not None and r["space_id"] != space_id:
            continue
        counts[_with_notice(r, holidays, today)["tier"]] += 1
    return {
        "today": today.isoformat(),
        "tiers": [
            {"key": t["key"], "label": t["label"], "action": t["action"], "count": counts[t["key"]]}
            for t in TIERS
        ],
    }


@app.post("/api/admin/migrate", status_code=200)
def run_migration():
    conn = connect(DB_PATH)
    try:
        return {"applied": migrate(conn)}
    finally:
        conn.close()


@app.post("/api/admin/rollback", status_code=200)
def run_rollback():
    conn = connect(DB_PATH)
    try:
        return {"rolled_back": rollback(conn)}
    finally:
        conn.close()
