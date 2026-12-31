# Changelog

- run #41: DESIGN.md + runnable vertical slice
- run #42: domain schema — parties, contracts, obligation_events, evidence; obligations extended with contract/supersession/period columns; idempotent seed fixtures; migration up/down + preservation test; parties/contracts/events/evidence API routes; schema documented in README
- run #42: Domain schema + reversible migrations
- run #43: Recurrence engine — pure module (`backend/recurrence.py`) computing weekly/monthly/quarterly/annual, Nth-weekday, and month-end occurrences with month-length clamping (Jan 31 → Feb 28/29), leap-year Feb 29, year rollover, and DST-safe date-only arithmetic; 27 unit tests; `POST /api/recurrence/next` route + dashboard recurrence preview card
- run #43: Recurrence engine
- run #44: Notice windows + escalation ladder — business-day math with a holiday table, calendar/business lead-time subtraction, T-60/T-30/T-7/overdue tiers, `notice_basis` column + `holidays` table (migration 003, reversible), notice fields on the obligations API, ladder + notice board UI, 33 unit/API tests
- run #44: Concurrency fix — shared SQLite connection is now lock-serialized (`db.LockedConnection`); regression test `test_concurrency.py` hammers the API from 8 threads. Fixes intermittent 500s when FastAPI worker threads queried concurrently.
- run #45: Notice windows + escalation ladder
- run #46: Obligation CRUD + timeline UI — `POST/PATCH /api/obligations` with validation (space exists, recurrence parses, lead/basis/status sane) and append-only `obligation_events` logging; urgency-grouped timeline with create form and inline edit (due/lead/status); 6 integration tests; migration test extended to cover 003 rollback/re-apply
- run #46: Obligation CRUD + timeline UI
- run #47: Obligation CRUD + timeline UI
- run #50: State machine + append-only event log
- run #51: Evidence-backed completion + supersession-safe rollup — `POST /api/obligations/{id}/evidence` (receipt/document/confirmation/photo, event-logged); closing an `evidence_required` obligation without evidence returns 422; contracts API gains a `rollup` field that ignores superseded children (regression tests for the rollup bug class); timeline evidence badges + attach form; 6 new tests (88 total)
- run #51: Evidence-backed completion + supersession-safe rollup
- run #52: State machine + audit trail UI — lifecycle transitions already enforced (409 w/ reason, append-only event log, 12 tests); new per-obligation collapsible `EventLog` panel on timeline cards surfaces the audit trail (action, from→to, actor, reason, timestamp); docs aligned
- run #53: Auth — bcrypt-hashed passwords (no plaintext), HMAC-signed session cookie with `SESSION_SECRET` read from env (server refuses to boot without it), roles owner/staff/viewer, per-space isolation enforced on every route, login/signup gate UI + user badge + viewer read-only mode, demo seed owner, 12 auth tests (100 total)
- run #53: Auth, hashed passwords, roles, env secrets
- run #54: Auth, hashed passwords, roles, env secrets
