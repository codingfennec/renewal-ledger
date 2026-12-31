# AGENTS.md — Renewal Ledger workspace

## Stack
- Backend: Python FastAPI (`backend/main.py`), plain `sqlite3` via `backend/db.py`. Venv at `backend/.venv`.
- Frontend: React 18 + Vite (`frontend/`), CSS custom properties in `frontend/src/styles.css` per `DESIGN.md`.
- Migrations: numbered `backend/migrations/NNN_name.{up,down}.sql`, reversible, tracked in `schema_migrations`.
- `start.sh` binds both servers to `0.0.0.0`; `$PORT` = preview server (stdlib, serves built SPA + proxies `/api` with startup retry), `$BACKEND_PORT` = uvicorn API (default 8200). DB path is forced absolute (`backend/data/ledger.db`) so an inherited relative `DB_PATH` can't break startup.

## Module map
| Path | Purpose |
| --- | --- |
| `backend/main.py` | Routes: /api/health, /api/spaces, /api/obligations, /api/parties, /api/contracts, /api/recurrence/next, /api/notice/ladder, /api/holidays, admin migrate/rollback; all data routes auth-gated |
| `backend/auth.py` | bcrypt hashing, HMAC session cookie (SESSION_SECRET env), signup/login/logout/me, roles owner/staff/viewer, per-space isolation helpers |
| `backend/testutil.py` | Test helpers: SESSION_SECRET bootstrap, sign_in / sign_in_owner |
| `backend/test_auth.py` | 12 auth tests: hashing, 401 paths, tampered cookies, all three roles, space isolation |
| `backend/crud.py` | POST/PATCH /api/obligations: validation (space, recurrence, lead, basis, status), append-only event log, evidence gate on closure |
| `backend/state.py` | Lifecycle state machine: legal transitions + append-only event log |
| `backend/evidence.py` | Evidence kinds (receipt/document/confirmation/photo), POST /evidence, 422 gate on evidence_required closure |
| `backend/rollup.py` | Supersession-safe parent rollup: superseded children ignored, contract rollup enrichment |
| `backend/test_obligations.py` | 6 integration tests: create/list/patch + validation rejections |
| `backend/test_state_machine.py` | Lifecycle transition tests (legal/illegal, event log) |
| `backend/test_evidence_rollup.py` | 6 tests: evidence-gated closure 422 + supersession-safe rollup regression |
| `backend/db.py` | Connection (lock-serialized for concurrent threads) + migration runner (up/rollback) |
| `backend/preview_server.py` | Stdlib single-port preview: serves `frontend/dist` (SPA fallback) + proxies `/api` to uvicorn, retrying 2.5s so immediate health probes never race startup |
| `backend/test_preview.py` | 4 regressions: proxy forwards JSON/cookies, slow-backend retry, static fallback + 503 while build pending, leaked relative DB_PATH |
| `backend/test_concurrency.py` | Regression: 8-thread parallel API requests must all return 200 |
| `backend/recurrence.py` | Pure recurrence engine: weekly/monthly/quarterly/annual, Nth-weekday, month-end clamping, leap-year & year-rollover, DST-safe date math |
| `backend/notices.py` | Notice windows + escalation ladder: business-day math, holiday table, tier boundaries (T-60/T-30/T-7/overdue) |
| `backend/test_notices.py` | 33 unit + API tests for notices/ladder |
| `backend/test_recurrence.py` | 27 unit tests for the recurrence engine |
| `backend/migrations/` | 001_init, 002_domain, 003_notice_windows (holidays + obligations.notice_basis), 004_auth (users) |
| `backend/migration_test.py` | up/down/re-migrate preservation test |
| `backend/importer.py` | CSV import (`/api/import/preview`, `/api/import/obligations`: column mapping + per-row errors) + ICS/CSV export (`/api/export/ics`, `/api/export/csv`); named `importer` to avoid shadowing stdlib `io` |
| `backend/test_import_export.py` | 8 tests: 50-row/3-bad import, mapping override, viewer 403, ICS DTSTART/DTEND, horizon, CSV scope |
| `backend/analytics.py` | Pure analytics: lapse-risk scoring, 12-month density, per-cadence cost forecast, completion rate + stall age |
| `backend/test_analytics.py` | 21 tests: forecast totals per cadence, density counts, risk bands, completion/stall, API shape + space isolation |
| `frontend/src/App.jsx` | Dashboard shell: auth gate wrapper, health panel, ladder + notice sections, recurrence preview |
| `frontend/src/Analytics.jsx` | Analytics card: stat tiles, sortable lapse-risk list with score bars, density grid, forecast bars |
| `frontend/src/AuthGate.jsx` | Login/signup gate, session bootstrap (/api/auth/me), user badge + sign-out |
| `frontend/src/NoticeBoard.jsx` | Escalation ladder rungs |
| `frontend/src/Timeline.jsx` | Urgency-grouped timeline: cards, inline edit (due/lead/status), evidence + audit panels |
| `frontend/src/QuickCapture.jsx` | Two-tap capture panel (title + due date, sensible defaults) + full ObligationForm behind "More options" |
| `frontend/src/EventLog.jsx` | Collapsible per-obligation audit trail (append-only events) |
| `frontend/src/ImportExport.jsx` | CSV import (file → preview → mapping grid → per-row error table) + ICS/CSV export downloads |
| `frontend/src/styles.css` | Style entry — `@import`s partials in cascade order: `styles/tokens.css` (palette/type), `styles/base.css` (shell, cards, controls, focus rings), `styles/timeline.css` (ladder, notices, timeline, quick capture, evidence, audit), `styles/panels.css` (auth, import/export, analytics), `styles/mobile.css` (44px touch overrides) |
| `smoke_test.py` | Boots both servers via start.sh (leaks a bad relative DB_PATH on purpose), asserts health JSON + SPA + preview proxy + auth gate |

## Conventions
- Design language lives in `DESIGN.md` — keep palette/type/layout consistent.
- New features: add migration (with down), route in `main.py`, component in `frontend/src/`, keep files ~200–350 lines.
- Every bug found during CHECK gets a regression test.
- Run `bash smoke_test.py` and `frontend` build before declaring done; mobile 390px must have zero horizontal overflow, ≥44px touch targets.
