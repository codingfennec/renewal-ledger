# Renewal Ledger

Obligation & renewal engine for households and small businesses. Vertical slice: FastAPI + SQLite backend, React/Vite SPA, reversible migrations, health endpoint, demo seed data.

## Features

- **Recurrence engine** — weekly/monthly/quarterly/annual, Nth-weekday, month-end clamping, leap-year and year-rollover-safe date math; live preview on the dashboard.
- **Notice windows & escalation ladder** — calendar or business-day lead-time subtraction (weekends + holidays skipped), T-60/T-30/T-7/overdue tiers, notice board.
- **Lifecycle state machine** — `draft → active → blocked → deferred → completed → superseded`, illegal transitions rejected with a reason, every change appended to an append-only event log (audit trail per obligation).
- **Evidence-backed completion** — obligations flagged `evidence_required` cannot close without a receipt/document/confirmation/photo (422 gate); supersession-safe contract rollup.
- **Auth & permissions** — bcrypt passwords, HMAC session cookie (`SESSION_SECRET` env), roles owner/staff/viewer, per-space data isolation; demo owner seeded.
- **Import/export** — CSV import with column mapping + per-row validation errors; ICS and CSV export.
- **Analytics** — lapse-risk scores, 12-month deadline density, cost forecast per cadence, completion rate + stall age.
- **Data safety** — numbered reversible migrations; re-migrating preserves rows.

## Run
```
./start.sh            # honors $PORT (preview: SPA + /api proxy) and $BACKEND_PORT (API)
python3 smoke_test.py # boots both, asserts health + SPA + preview proxy
```
`start.sh` launches uvicorn on `$BACKEND_PORT` and a dependency-free preview
server on `$PORT` that serves the built SPA (`frontend/dist`) and proxies
`/api` to the backend, retrying briefly while uvicorn starts — so runtime
health probes on `$PORT/api/health` never race startup. The DB path is forced
to an absolute in-app path (`backend/data/ledger.db`) so an inherited relative
`DB_PATH` can never break startup.

## Layout
- `backend/` — FastAPI (`main.py`), SQLite runner (`db.py`), `migrations/*.up.sql|.down.sql`, preview server (`preview_server.py`)
- `frontend/` — React + Vite SPA (built to `dist/`, served by the preview server)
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

## Notice windows & escalation ladder
`backend/notices.py` is a pure module for notice timing:

- `notice_date(due, lead_days, basis, holidays)` — `basis="calendar"` subtracts plain days; `basis="business"` subtracts business days (weekends + holidays skipped). Either way the result is pulled back to the last business day, so a notice window never closes on a day nothing can be done.
- `tier_for(today, due)` — inclusive boundaries: ≤7 days → `T-7`, ≤30 → `T-30`, ≤60 → `T-60`, beyond → `scheduled`, strictly past due → `overdue`.
- `evaluate(...)` — combines both: due, notice date, days to due, business days to due, `notice_open`, tier key/label/action.

Holidays come from the `holidays` table (migration 003, seeded with fixed-date Tunisian public holidays; movable religious dates are managed at runtime via `GET /api/holidays`). `obligations.notice_basis` selects the subtraction mode per obligation.

API: `GET /api/obligations` returns `notice_date`, `tier`, `tier_label`, `tier_action`, `days_to_due`, `business_days_to_due`, `notice_open` per row; `GET /api/notice/ladder` returns per-tier counts; `GET /api/holidays` lists the calendar. Tests: `backend/.venv/bin/python backend/test_notices.py` (33 tests, incl. API field coverage).

## Obligation CRUD & timeline
`POST /api/obligations` creates an obligation (space must exist; recurrence rule is parsed and validated against the engine; `lead_days`, `notice_basis`, and `status` are checked) and appends a `created` row to the append-only `obligation_events` log. `PATCH /api/obligations/{id}` updates any subset of fields and logs `updated` / `status_changed` transitions. Both responses include the computed `notice_date`, tier, and days-to-due enrichment, so the timeline shows correct dates immediately.

The dashboard timeline groups obligations by urgency tier (overdue → T-7 → T-30 → T-60 → scheduled). Each card shows due date, notice deadline, lead policy, and cost; an inline editor adjusts due date, lead time, and status. New obligations start from a **quick-capture** panel — one tap opens it, the title field is pre-focused, and "Add to ledger" saves with sensible defaults (annual recurrence, 30-day calendar lead): capture completes in two taps. "More options" expands the full form (space, cost, owner, evidence flag, notice basis) for deliberate entry. Tests: `backend/.venv/bin/python backend/test_obligations.py` (6 integration tests).

## CSV import & ICS/CSV export
`backend/importer.py` (named to avoid shadowing the stdlib `io` module) handles bulk data movement:

- **Import** — `POST /api/import/preview` parses a CSV header and suggests a column mapping via synonym matching (title/name, due date/deadline/expiry, recurrence/frequency, lead/notice days, cost/price…). `POST /api/import/obligations` accepts the file plus an optional `mapping_json` override; every row is validated independently (title, ISO due date, recurrence rule, non-negative lead, numeric cost, draft/active status, evidence flag, space access) and bad rows are reported with row number, field, value and reason — valid rows import, nothing is silently dropped. Write roles only (viewer → 403). The dashboard panel walks file → preview → mapping grid → import result with a per-row error table.
- **ICS export** — `GET /api/export/ics?days=N` emits all-day `VEVENT`s for active/blocked/deferred obligations due within the horizon: `DTSTART` on the due date, `DTEND` the next day.
- **CSV export** — `GET /api/export/csv` returns a flat report of every obligation in the caller's space scope.

Tests: `backend/.venv/bin/python backend/test_import_export.py` (8 tests incl. the acceptance case: a 50-row CSV with 3 bad rows imports 47 and reports exactly those 3; ICS DTSTART/DTEND parse check).

## Evidence-backed completion & supersession-safe rollup
Obligations can be flagged `evidence_required`. Closing one (status → `completed`) without at least one evidence row is rejected with **422** and a reason — self-report-only closure is impossible. Evidence kinds: `receipt`, `document`, `confirmation`, `photo`. `POST /api/obligations/{id}/evidence` attaches evidence (append-only, logged as `evidence_added` in the event log); `GET /api/obligations/{id}/evidence` lists it. Timeline cards show an evidence badge and an inline attach form.

Parent rollup is supersession-safe: `GET /api/contracts` returns a `rollup` field (`completed` / `in_progress` / `no-children`) computed only from **non-superseded** children — a child with status `superseded` or a `superseded_by_id` pointer is ignored, so a parent whose only unfinished child was superseded still rolls up to `completed`. Regression tests: `backend/.venv/bin/python backend/test_evidence_rollup.py` (6 tests covering both the 422 gate and the rollup bug class).

## Lifecycle state machine & audit trail

Status changes follow `draft → active → blocked → deferred (expiring) → completed → superseded` (blocked/deferred may re-activate; anything unfinished may be superseded). Illegal transitions return **409** with a reason listing the allowed targets; every transition requires a non-empty reason and is appended to the append-only `obligation_events` log with actor, reason and timestamp (`GET /api/obligations/{id}/events`). Timeline cards expose an "Audit trail" panel showing the full event history. Tests: `backend/.venv/bin/python backend/test_state_machine.py` (12 tests: all legal transitions, three illegal ones, reason requirement, log assertions).

## Auth & permissions
Passwords are bcrypt-hashed (migration 004 adds `users`; nothing is stored in plaintext). Sessions are HMAC-SHA256-signed cookies whose secret comes from the `SESSION_SECRET` env var — the server refuses to start without it (`start.sh` generates and persists one if unset). Roles: **owner** (all spaces, full rights, owns migrations), **staff** (mutate + read within their space), **viewer** (read-only within their space). Per-space isolation is enforced on every route: staff/viewer are scoped to their own `space_id` on GETs and get **403** on cross-space mutations; unauthenticated requests get **401**, wrong passwords **401**, viewer mutations **403**. The SPA shows a login/signup gate, a user badge with sign-out, and hides mutation controls for viewers. A demo owner (`owner`, password from `DEMO_PASSWORD`, default `renewal-demo-2026`) is seeded on first run. Tests: `backend/.venv/bin/python backend/test_auth.py` (12 tests: hashing, 401 paths, tampered cookies, all three roles, space isolation, duplicate/short-input rejection).

## Analytics
`backend/analytics.py` is a pure module computing four views, served as one payload via `GET /api/analytics/overview` (space-scoped like every data route):

- **Lapse risk** — 0–100 score per unfinished obligation: urgency (overdue +65, ≤7d +40, ≤30d +28, ≤60d +14), status (blocked +20, deferred +10), missing required evidence +15, capped at 100; bands critical ≥75 / high ≥50 / medium ≥25 / low.
- **Density calendar** — deadline counts per month for the next 12 calendar months, projected through the recurrence engine.
- **Cost forecast** — recurring `cost_cents` summed per month over the same 12 months (monthly ≈12 hits, quarterly 4, annual 1, weekly ~50); only active/blocked/deferred obligations count, malformed rules are skipped.
- **Completion** — completion rate (`completed / total`) plus stall age per unfinished obligation (days since the last logged event, falling back to creation date).

The dashboard Analytics card shows stat tiles, a sortable risk list with score bars, a 6-across density grid (3-across on mobile), and CSS-bar forecast columns. Tests: `backend/.venv/bin/python backend/test_analytics.py` (21 tests: per-cadence forecast totals, density counts, risk bands, completion/stall math, API shape + space isolation).

## API reference

All data routes require a session cookie (401 without one; viewer → 403 on mutations). Demo login: `owner` / `renewal-demo-2026` (override with `DEMO_PASSWORD`).

| Endpoint | Method | Role | Purpose |
| --- | --- | --- | --- |
| `/api/health` | GET | public | DB + migration status |
| `/api/auth/signup` | POST | public | Create account (bcrypt hash) |
| `/api/auth/login` / `/api/auth/logout` | POST | public | Session cookie issue/revoke |
| `/api/auth/me` | GET | any | Current user + role |
| `/api/spaces` | GET | any | Spaces visible to caller |
| `/api/obligations` | GET / POST | read / write | List (with notice enrichment) / create (logged `created`) |
| `/api/obligations/{id}` | GET / PATCH | read / write | Detail / update fields or status transition (reason required; 409 on illegal) |
| `/api/obligations/{id}/events` | GET | read | Append-only audit trail |
| `/api/obligations/{id}/evidence` | GET / POST | read / write | Attach/list receipts, documents, confirmations, photos |
| `/api/parties`, `/api/contracts` | GET | read | Counterparties / agreements with `rollup` field |
| `/api/recurrence/next` | POST | read | Preview next occurrence of a rule |
| `/api/notice/ladder` | GET | read | Per-tier counts + notice board |
| `/api/holidays` | GET | read | Holiday calendar |
| `/api/analytics/overview` | GET | read | Risk scores, density, forecast, completion |
| `/api/import/preview`, `/api/import/obligations` | POST | write | CSV mapping preview / import with per-row errors |
| `/api/export/ics?days=N`, `/api/export/csv` | GET | read | Calendar + report downloads |
| `/api/admin/migrate`, `/api/admin/rollback` | POST | owner | Apply/undo latest migration |

## Tests & verification

```
backend/.venv/bin/python -m pytest backend/ -q   # 133 tests
backend/.venv/bin/python backend/migration_test.py
python3 smoke_test.py                            # boots both servers, checks health + SPA + preview proxy
```
