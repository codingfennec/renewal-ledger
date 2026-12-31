"""Renewal Ledger API — vertical slice: health, spaces, obligations."""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from db import connect, migrate, rollback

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
    return {
        "status": "ok",
        "service": "renewal-ledger",
        "version": "0.1.0",
        "spaces": spaces,
        "obligations": obligations,
    }


@app.get("/api/spaces")
def list_spaces():
    rows = app.state.conn.execute("SELECT * FROM spaces ORDER BY id").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/obligations")
def list_obligations(space_id: int | None = None):
    conn = app.state.conn
    if space_id is not None:
        rows = conn.execute(
            "SELECT * FROM obligations WHERE space_id = ? ORDER BY due_date", (space_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM obligations ORDER BY due_date").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/obligations/{obligation_id}")
def get_obligation(obligation_id: int):
    row = app.state.conn.execute(
        "SELECT * FROM obligations WHERE id = ?", (obligation_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Obligation not found")
    return dict(row)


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
