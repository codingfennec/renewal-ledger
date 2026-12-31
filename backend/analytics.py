"""Renewal Ledger — analytics: lapse risk, density calendar, cost forecast, completion.

Pure date/cost math (``datetime.date`` only, DST-safe by construction) plus one
authenticated API route, ``GET /api/analytics/overview``, that bundles all four
views for the dashboard in a single payload.

1. **Lapse risk** — a 0–100 score per unfinished obligation. Urgency (days to
   due) dominates; blocked/deferred statuses and missing required evidence add
   points. Bands: critical ≥75, high ≥50, medium ≥25, low below.
2. **Density calendar** — how many deadlines land in each of the next 12
   calendar months, projected through the recurrence engine.
3. **Cost forecast** — recurring ``cost_cents`` summed per month over the next
   12 calendar months (monthly → ~12 hits, quarterly → 4, annual → 1, weekly →
   ~52). Only active-lifecycle obligations (active/blocked/deferred) count.
4. **Completion** — completion rate plus per-obligation stall age (days since
   the last logged event, falling back to creation date).
"""
from __future__ import annotations

import calendar
from collections import Counter
from datetime import date

from recurrence import RecurrenceError, next_occurrence

FORECAST_MONTHS = 12
# Statuses that still consume budget / can lapse. Drafts are not committed yet.
LIVE_STATUSES = ("active", "blocked", "deferred")
UNFINISHED_STATUSES = ("draft", "active", "blocked", "deferred")
# (band, inclusive lower bound on score), most severe first.
RISK_BANDS = (("critical", 75), ("high", 50), ("medium", 25), ("low", 0))
# Cap on chained occurrences per obligation (weekly over 12 months = 52).
PROJECT_LIMIT = 400


def _plus_months(d: date, months: int) -> date:
    """Add calendar months with day clamping (Jan 31 + 1 → Feb 28/29)."""
    total = d.month - 1 + months
    year, month = d.year + total // 12, total % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def month_keys(start: date, count: int = FORECAST_MONTHS) -> list[str]:
    """``count`` "YYYY-MM" keys starting at ``start``'s month."""
    keys, y, m = [], start.year, start.month
    for _ in range(count):
        keys.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return keys


def project_occurrences(rule: str, anchor: date, today: date, window_end: date) -> list[date]:
    """Occurrence dates of ``rule`` within [today, window_end], anchor included if ≥ today."""
    dates: list[date] = []
    if anchor >= today:
        dates.append(anchor)
    cursor = anchor
    for _ in range(PROJECT_LIMIT):
        cursor = next_occurrence(rule, cursor)
        if cursor > window_end:
            break
        dates.append(cursor)
    return [d for d in dates if d <= window_end]


def _live_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["status"] in LIVE_STATUSES]


def cost_forecast(rows: list[dict], today: date, months: int = FORECAST_MONTHS) -> dict:
    """Per-month recurring cost totals over the next ``months`` calendar months."""
    buckets = {k: 0 for k in month_keys(today, months)}
    window_end = _plus_months(today, months)
    for ob in _live_rows(rows):
        try:
            occs = project_occurrences(
                ob["recurrence"], date.fromisoformat(ob["due_date"]), today, window_end
            )
        except RecurrenceError:
            continue  # malformed rule: skip rather than poison the forecast
        for d in occs:
            key = f"{d.year:04d}-{d.month:02d}"
            if key in buckets:
                buckets[key] += ob["cost_cents"]
    return {
        "months": [{"month": k, "cents": v} for k, v in sorted(buckets.items())],
        "total_cents": sum(buckets.values()),
    }


def deadline_density(rows: list[dict], today: date, months: int = FORECAST_MONTHS) -> list[dict]:
    """Deadline counts per month bucket for the density calendar."""
    counts = {k: 0 for k in month_keys(today, months)}
    window_end = _plus_months(today, months)
    for ob in _live_rows(rows):
        try:
            occs = project_occurrences(
                ob["recurrence"], date.fromisoformat(ob["due_date"]), today, window_end
            )
        except RecurrenceError:
            continue
        for d in occs:
            key = f"{d.year:04d}-{d.month:02d}"
            if key in counts:
                counts[key] += 1
    return [{"month": k, "count": v} for k, v in sorted(counts.items())]


def lapse_risk(row: dict, today: date, evidence_missing: bool = False) -> dict:
    """0–100 lapse-risk score for one obligation, with contributing factors."""
    due = date.fromisoformat(row["due_date"])
    days = (due - today).days
    score, factors = 0, []
    if days < 0:
        score += 65
        factors.append(f"overdue by {abs(days)} day(s)")
    elif days <= 7:
        score += 40
        factors.append("due within a week")
    elif days <= 30:
        score += 28
        factors.append("due within 30 days")
    elif days <= 60:
        score += 14
        factors.append("due within 60 days")
    status = row["status"]
    if status == "blocked":
        score += 20
        factors.append("blocked")
    elif status == "deferred":
        score += 10
        factors.append("deferred (expiring)")
    if evidence_missing:
        score += 15
        factors.append("evidence required but none attached")
    score = min(score, 100)
    band = next(name for name, floor in RISK_BANDS if score >= floor)
    return {
        "obligation_id": row["id"],
        "title": row["title"],
        "due_date": row["due_date"],
        "status": status,
        "cost_cents": row["cost_cents"],
        "score": score,
        "band": band,
        "factors": factors,
        "days_remaining": days,
    }


def completion_stats(rows: list[dict], last_activity: dict[int, date] | None = None,
                     today: date | None = None) -> dict:
    """Completion rate + stall age for unfinished obligations."""
    total = len(rows)
    completed = sum(1 for r in rows if r["status"] == "completed")
    by_status = dict(Counter(r["status"] for r in rows))
    rate = round(completed / total * 100, 1) if total else 0.0
    stalled = []
    if last_activity and today is not None:
        for r in rows:
            if r["status"] not in UNFINISHED_STATUSES:
                continue
            last = last_activity.get(r["id"])
            stall = (today - last).days if last else 0
            stalled.append({"obligation_id": r["id"], "title": r["title"],
                            "status": r["status"], "stall_days": stall})
        stalled.sort(key=lambda s: s["stall_days"], reverse=True)
    return {
        "total": total,
        "completed": completed,
        "rate_pct": rate,
        "by_status": by_status,
        "stalled": stalled,
        "max_stall_days": stalled[0]["stall_days"] if stalled else 0,
    }


def _date_part(value: str | None) -> date | None:
    """ISO date from a timestamp string (``created_at``/event rows), or None."""
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None