# Design Language — Renewal Ledger

## Domain & tone
Renewal Ledger tracks obligations that expire: licenses, insurance, contracts, permits, memberships. The audience is pragmatic — household managers and small-business operators who fear *lapsed coverage* more than ugly pixels. Tone: **calm, precise, ledger-like**. Never alarming; deadlines read as facts, escalations as nudges. Microcopy favors verbs of custody: "renew", "close with evidence", "defer until".

## Palette (domain-tailored)
Ink-and-vellum base with a "ledger green" accent and amber/red escalation tiers matching T-60/T-30/T-7/overdue bands.

| Token | Hex | Use |
| --- | --- | --- |
| `--paper` | `#F6F3EC` | App background (warm vellum) |
| `--surface` | `#FFFFFF` | Cards, table rows |
| `--ink` | `#1E2A26` | Primary text, headers |
| `--ink-soft` | `#5C6B64` | Secondary text, labels |
| `--ledger` | `#1F6F54` | Primary accent, buttons, links (ledger green) |
| `--ledger-soft` | `#E3EFE9` | Accent tint backgrounds |
| `--tier-60` | `#2E7D46` | T-60 notice band |
| `--tier-30` | `#B08A00` | T-30 notice band (amber) |
| `--tier-7` | `#C25E00` | T-7 notice band (orange) |
| `--overdue` | `#B3261E` | Overdue / blocked (red) |
| `--line` | `#DDD6C8` | Hairline borders, dividers |

Dark surfaces are avoided; the ledger metaphor is light paper with confident green ink.

## Type pairing
- **Display/headers: `Fraunces`** (serif, opsz axis) — bookkeeping gravitas for the wordmark, page titles, obligation names.
- **Body/UI: `Inter`** — dense tables, form controls, badges.
- **Fonts are self-hosted** via `@fontsource` (bundled woff2, imported in `styles.css`) — no external font CDN, so the app renders identically offline and makes zero third-party network requests.
- **Numerals: tabular-figures everywhere** (dates, money, countdowns) — a ledger must align columns.
- Scale: 28/20/16 body; labels 13 uppercase-tracked.

## Layout archetype
**Ledger grid**: fixed top bar (wordmark + space switcher + user menu) over a two-column workspace — left rail = filters/streams (status, tier), main column = dense list/table of obligations with inline countdown badges; detail opens as a right-hand drawer (desktop) or full-screen sheet (mobile). Cards are hairline-bordered, 8px radius, never heavy shadows.

## Responsive rules
- Desktop 1280px+: rail + table + drawer.
- 390px: single column, rail collapses into a filter bar, all touch targets ≥ 44px, zero horizontal overflow.

## Stack conventions
- Backend: FastAPI + plain `sqlite3`, hand-rolled reversible migrations (`backend/migrations/`).
- Frontend: React 18 + Vite, no UI framework — CSS custom properties from this file (`frontend/src/styles.css`).
- Everything binds `0.0.0.0`; SPA proxies `/api` to the backend in dev.

## Escalation ladder palette
Tier colours are semantic, not decorative: `--tier-60` (green, planned), `--tier-30` (amber, approaching), `--tier-7` (orange, act now), `--overdue` (red). Ladder rungs and notice cards use a 4px left border in the tier colour plus a matching outlined badge; counts use tabular figures at display size.

## Obligation timeline
The timeline is the primary workspace: urgency-grouped sections (overdue first) with a colored left rail per tier, and per-card inline editors. Buttons stay ≥44px on mobile; tier headings pair Fraunces with a pill count.

## Quick capture
Capture is a two-tap flow, not a form marathon: a ledger-green "+ Quick capture" button opens a compact dashed panel with a pre-focused title field and a due date (default +30 days); "Add to ledger" saves with defaults — annual recurrence, 30-day calendar lead, no evidence flag. "More options" expands the full ObligationForm (space, cost, owner, notice basis, evidence) as a sibling card, never nested inside the quick panel. Same tokens throughout: dashed `--line` border, `--ledger-soft` fill, 8px radius, 44px controls on mobile.

## Import & export panel
The CSV import panel reuses existing tokens: hairline-bordered mapping grid (auto-fit columns, 44px selects), ghost button for the file picker, ledger-green result badges (import count) vs overdue red (rejected count), and a compact `table.ledger` for per-row errors. Export downloads sit in one wrapping row with a horizon select — no new colors, no new type sizes.

## Analytics
Analytics reuses the escalation palette as a semantic scale: lapse-risk bands map to tier colours (low → `--tier-60`, medium → `--tier-30`, high → `--tier-7`, critical → `--overdue`) on 4px left borders and outlined badges. The density calendar is a 6-across grid of ledger-tinted cells whose fill opacity scales with deadline count (white ink above 55% fill); the cost forecast is CSS bars in `--ledger` with tabular month labels — no chart library, no new colors. Stat tiles reuse `.stat` with a small soft note line.
