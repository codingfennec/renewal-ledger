"""Renewal Ledger API — health, spaces, obligations, parties, contracts, events, evidence."""
import os
from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from analytics import (
    UNFINISHED_STATUSES,
    _date_part,
    completion_stats,
    cost_forecast,
    deadline_density,
    lapse_risk,
)
from auth import (
    check_space,
    current_user,
    require_write,
    router as auth_router,
    scope_space,
)
from crud import router as crud_router
from db import connect, migrate, rollback
from evidence import router as evidence_router
from importer import router as io_router
from notices import TIERS, evaluate
from recurrence import RecurrenceError, upcoming
from rollup import enrich_contracts

def _db_path() -> str:
    """Resolve DB_PATH at startup (not import time) so test classes that swap
    os.environ["DB_PATH"] between runs get their own database. Import-time
    capture made the first-importing test module lock the DB for the whole
    suite (regression: import/export count test failed only in full runs).

    The parent directory is created defensively: the hosting environment leaks
    a relative DB_PATH into child processes, and sqlite refuses to open a file
    whose directory does not exist (regression: staged backend died at startup,
    /api/health probe failed)."""
    path = os.environ.get("DB_PATH") or os.path.join(os.path.dirname(__file__), "ledger.db")
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = connect(_db_path())
    applied = migrate(conn)
    if applied:
        print(f"[renewal-ledger] applied migrations: {applied}")
    _seed_demo_user(conn)
    app.state.conn = conn
    yield
    conn.close()


def _seed_demo_user(conn) -> None:
    """First-run demo account so the ledger is usable out of the box."""
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        return
    from auth import hash_password
    password = os.environ.get("DEMO_PASSWORD", "renewal-demo-2026")
    conn.execute(
        "INSERT INTO users (username, password_hash, role, space_id) VALUES (?, ?, ?, ?)",
        ("owner", hash_password(password), "owner", None),
    )
    conn.commit()
    print("[renewal-ledger] seeded demo login: owner / (DEMO_PASSWORD)")


app = FastAPI(title="Renewal Ledger API", version="0.2.0", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(crud_router)
app.include_router(evidence_router)
app.include_router(io_router)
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
    """Space names are public metadata (needed by the signup form); data stays isolated."""
    rows = app.state.conn.execute("SELECT * FROM spaces ORDER BY id").fetchall()
    return [dict(r) for r in rows]


class RecurrenceRequest(BaseModel):
    rule: str
    from_date: str  # ISO date
    count: int = 5


@app.post("/api/recurrence/next")
def recurrence_next(req: RecurrenceRequest, user: dict = Depends(current_user)):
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
def list_obligations(space_id: int | None = None, user: dict = Depends(current_user)):
    conn = app.state.conn
    holidays = _holiday_set(conn)
    today = date.today()
    scope = scope_space(user, space_id)
    if scope is not None:
        rows = conn.execute(
            "SELECT * FROM obligations WHERE space_id = ? ORDER BY due_date", (scope,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM obligations ORDER BY due_date").fetchall()
    return [_with_notice(r, holidays, today) for r in rows]


@app.get("/api/parties")
def list_parties(space_id: int | None = None, user: dict = Depends(current_user)):
    conn = app.state.conn
    scope = scope_space(user, space_id)
    if scope is not None:
        rows = conn.execute("SELECT * FROM parties WHERE space_id = ? ORDER BY name", (scope,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM parties ORDER BY name").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/contracts")
def list_contracts(space_id: int | None = None, user: dict = Depends(current_user)):
    conn = app.state.conn
    scope = scope_space(user, space_id)
    if scope is not None:
        rows = conn.execute("SELECT * FROM contracts WHERE space_id = ? ORDER BY id", (scope,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM contracts ORDER BY id").fetchall()
    return enrich_contracts(conn, rows)


def _obligation_in_space(conn, obligation_id: int, user: dict) -> dict:
    """Fetch one obligation, enforcing per-space isolation."""
    row = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Obligation not found")
    check_space(user, row["space_id"])
    return dict(row)


@app.get("/api/obligations/{obligation_id}/events")
def list_events(obligation_id: int, user: dict = Depends(current_user)):
    _obligation_in_space(app.state.conn, obligation_id, user)
    rows = app.state.conn.execute(
        "SELECT * FROM obligation_events WHERE obligation_id = ? ORDER BY id", (obligation_id,)
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/obligations/{obligation_id}/evidence")
def list_evidence(obligation_id: int, user: dict = Depends(current_user)):
    _obligation_in_space(app.state.conn, obligation_id, user)
    rows = app.state.conn.execute(
        "SELECT * FROM evidence WHERE obligation_id = ? ORDER BY id", (obligation_id,)
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/obligations/{obligation_id}")
def get_obligation(obligation_id: int, user: dict = Depends(current_user)):
    row = _obligation_in_space(app.state.conn, obligation_id, user)
    return _with_notice(row, _holiday_set(app.state.conn), date.today())


@app.get("/api/holidays")
def list_holidays(user: dict = Depends(current_user)):
    rows = app.state.conn.execute("SELECT * FROM holidays ORDER BY day").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/notice/ladder")
def notice_ladder(space_id: int | None = None, user: dict = Depends(current_user)):
    """Escalation ladder summary: how many obligations sit in each tier."""
    conn = app.state.conn
    holidays = _holiday_set(conn)
    today = date.today()
    scope = scope_space(user, space_id)
    rows = conn.execute("SELECT * FROM obligations").fetchall()
    counts = {t["key"]: 0 for t in TIERS}
    for r in rows:
        if scope is not None and r["space_id"] != scope:
            continue
        counts[_with_notice(r, holidays, today)["tier"]] += 1
    return {
        "today": today.isoformat(),
        "tiers": [
            {"key": t["key"], "label": t["label"], "action": t["action"], "count": counts[t["key"]]}
            for t in TIERS
        ],
    }


@app.get("/api/analytics/overview")
def analytics_overview(space_id: int | None = None, user: dict = Depends(current_user)):
    """All analytics in one payload: lapse risk, density, forecast, completion."""
    conn = app.state.conn
    today = date.today()
    scope = scope_space(user, space_id)
    if scope is not None:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM obligations WHERE space_id = ?", (scope,)).fetchall()]
    else:
        rows = [dict(r) for r in conn.execute("SELECT * FROM obligations").fetchall()]

    evidence_counts = {
        r["obligation_id"]: r["n"]
        for r in conn.execute(
            "SELECT obligation_id, COUNT(*) AS n FROM evidence GROUP BY obligation_id"
        ).fetchall()
    }
    last_event = {
        r["obligation_id"]: r["last"]
        for r in conn.execute(
            "SELECT obligation_id, MAX(created_at) AS last FROM obligation_events "
            "GROUP BY obligation_id"
        ).fetchall()
    }
    last_activity = {}
    for r in rows:
        created = _date_part(r["created_at"])
        last = _date_part(last_event.get(r["id"]))
        last_activity[r["id"]] = max(d for d in (created, last) if d) if (created or last) else None

    unfinished = [r for r in rows if r["status"] in UNFINISHED_STATUSES]
    risk = sorted(
        (
            lapse_risk(
                r, today,
                evidence_missing=bool(r["evidence_required"]) and not evidence_counts.get(r["id"]),
            )
            for r in unfinished
        ),
        key=lambda x: x["score"],
        reverse=True,
    )
    return {
        "today": today.isoformat(),
        "risk": risk,
        "density": deadline_density(rows, today),
        "forecast": cost_forecast(rows, today),
        "completion": completion_stats(rows, last_activity, today),
    }


@app.post("/api/admin/migrate", status_code=200)
def run_migration(user: dict = Depends(current_user)):
    if user["role"] != "owner":
        raise HTTPException(status_code=403, detail="only owners can run migrations")
    conn = connect(_db_path())
    try:
        return {"applied": migrate(conn)}
    finally:
        conn.close()


@app.post("/api/admin/rollback", status_code=200)
def run_rollback(user: dict = Depends(current_user)):
    if user["role"] != "owner":
        raise HTTPException(status_code=403, detail="only owners can roll back migrations")
    conn = connect(_db_path())
    try:
        return {"rolled_back": rollback(conn)}
    finally:
        conn.close()
