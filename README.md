# Renewal Ledger

Obligation & renewal engine for households and small businesses. Vertical slice: FastAPI + SQLite backend, React/Vite SPA, reversible migrations, health endpoint, demo seed data.

## Run
```
./start.sh            # honors $PORT (SPA) and $BACKEND_PORT (API)
python3 smoke_test.py # boots both, asserts health + SPA + proxy
```

## Layout
- `backend/` — FastAPI (`main.py`), SQLite runner (`db.py`), `migrations/*.up.sql|.down.sql`
- `frontend/` — React + Vite SPA (proxies `/api` to backend)
- `DESIGN.md` — palette, type pairing, layout archetype, tone
- `AGENTS.md` — conventions for future milestones
