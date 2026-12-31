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

## Schema (migration 002_domain)
- `spaces` — isolation unit (household or business). 001.
- `parties` — people/companies/institutions a space deals with (002).
- `contracts` — agreements with a counterparty party, cost + renewal anchor date (002).
- `obligations` — renewable duties: space, title, kind, recurrence, lead_days, evidence_required, status, due_date, contract_id, superseded_by_id, period_start/end (001 + 002).
- `obligation_events` — append-only log of every state change (action, from/to status, actor, reason, timestamp) (002).
- `evidence` — receipts/documents/confirmations/photos backing a closure (002).

Migrations are numbered and reversible: `POST /api/admin/rollback` undoes the latest one; re-migrating preserves existing rows (seeds are idempotent). Test: `backend/.venv/bin/python backend/migration_test.py`.

## Recurrence engine
`backend/recurrence.py` is a pure module: `next_occurrence(rule, from_date)` and `upcoming(rule, from_date, count)` support `weekly`, `monthly`, `quarterly`, `annual`, `month-end:{monthly|quarterly|annual}`, and Nth-weekday forms like `monthly:3rd:monday`. Day-of-month rules clamp to month length (Jan 31 → Feb 28/29), leap-year Feb 29 rolls to Feb 28, and all math is date-only (DST-safe). Exposed via `POST /api/recurrence/next` and previewed on the dashboard. Tests: `backend/.venv/bin/python backend/test_recurrence.py` (27 tests).
