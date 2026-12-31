"""Renewal Ledger — notice windows and escalation ladder.

Pure date math (``datetime.date`` only, so it is DST-safe by construction).

Two concepts live here:

1. **Notice windows** — every obligation has a lead time (``lead_days``). The
   notice date is the last day on which the renewal notice can still be acted
   on:

   - ``basis="calendar"`` — plain calendar subtraction (``due - lead_days``),
     then pulled back to the previous business day if the result lands on a
     weekend or holiday, so the window never closes on a day nothing can be done.
   - ``basis="business"`` — subtract ``lead_days`` *business* days (weekends and
     holidays skipped), which is what most contracts actually mean.

2. **Escalation ladder** — days remaining to the due date map onto tiers:
   ``overdue``, ``T-7``, ``T-30``, ``T-60``, ``scheduled`` (more than 60 days).
   Boundaries are inclusive: exactly 60 days left is ``T-60``, exactly 30 is
   ``T-30``, exactly 7 is ``T-7``, and a due date strictly before today is
   ``overdue``.

Business-day math takes a set of holiday ``date``s (from the ``holidays``
table) plus the usual Saturday/Sunday weekend rule.
"""
from __future__ import annotations

from datetime import date, timedelta

WEEKEND = {5, 6}  # Saturday, Sunday

# Escalation ladder, ordered from most to least urgent. `within` is the inclusive
# upper bound on days-to-due; `None` means "anything beyond the tighter tiers".
TIERS = (
    {"key": "overdue", "label": "Overdue", "within": None, "action": "Escalate to owner today"},
    {"key": "T-7", "label": "T-7", "within": 7, "action": "Send reminder, confirm counterparty"},
    {"key": "T-30", "label": "T-30", "within": 30, "action": "Open renewal, request quote"},
    {"key": "T-60", "label": "T-60", "within": 60, "action": "Plan renewal, check budget"},
    {"key": "scheduled", "label": "Scheduled", "within": None, "action": "Monitor only"},
)

TIER_BY_KEY = {t["key"]: t for t in TIERS}
BASIS_OPTIONS = ("calendar", "business")


class NoticeError(ValueError):
    """Raised for invalid notice inputs (bad basis, negative lead time)."""


def is_business_day(day: date, holidays: set | frozenset = frozenset()) -> bool:
    """Weekday that is not a listed holiday."""
    return day.weekday() not in WEEKEND and day not in holidays


def next_business_day(day: date, holidays: set | frozenset = frozenset()) -> date:
    """First business day on or after ``day``."""
    cursor = day
    while not is_business_day(cursor, holidays):
        cursor += timedelta(days=1)
    return cursor


def prev_business_day(day: date, holidays: set | frozenset = frozenset()) -> date:
    """Last business day on or before ``day``."""
    cursor = day
    while not is_business_day(cursor, holidays):
        cursor -= timedelta(days=1)
    return cursor


def add_business_days(day: date, count: int, holidays: set | frozenset = frozenset()) -> date:
    """Move ``count`` business days forward (negative counts move back)."""
    if count == 0:
        return day
    step = 1 if count > 0 else -1
    cursor, remaining = day, abs(count)
    while remaining:
        cursor += timedelta(days=step)
        if is_business_day(cursor, holidays):
            remaining -= 1
    return cursor


def business_days_between(start: date, end: date, holidays: set | frozenset = frozenset()) -> int:
    """Business days in ``(start, end]`` — negative when ``end`` precedes ``start``."""
    if start == end:
        return 0
    if end > start:
        return _count(start, end, holidays)
    return -_count(end, start, holidays)


def _count(start: date, end: date, holidays) -> int:
    """Business days strictly after ``start`` and on/before ``end`` (``end`` > ``start``)."""
    total = 0
    cursor = start
    while True:
        cursor += timedelta(days=1)
        if cursor > end:
            return total
        if is_business_day(cursor, holidays):
            total += 1


def notice_date(due: date, lead_days: int, basis: str = "calendar",
                holidays: set | frozenset = frozenset()) -> date:
    """Last actionable day of the notice window for ``due``."""
    if lead_days < 0:
        raise NoticeError("lead_days must be >= 0")
    if basis not in BASIS_OPTIONS:
        raise NoticeError(f"basis must be one of {BASIS_OPTIONS}, got '{basis}'")
    if lead_days == 0:
        return prev_business_day(due, holidays) if basis == "business" else due
    if basis == "business":
        return add_business_days(prev_business_day(due, holidays), -lead_days, holidays)
    return prev_business_day(due - timedelta(days=lead_days), holidays)


def days_to_due(today: date, due: date) -> int:
    return (due - today).days


def tier_for(today: date, due: date) -> dict:
    """Escalation tier for ``due`` as seen from ``today`` (inclusive bounds)."""
    remaining = days_to_due(today, due)
    if remaining < 0:
        return TIER_BY_KEY["overdue"]
    for tier in TIERS[1:]:
        if tier["within"] is not None and remaining <= tier["within"]:
            return tier
    return TIER_BY_KEY["scheduled"]


def evaluate(due: date, lead_days: int, basis: str = "calendar",
             holidays: set | frozenset = frozenset(), today: date | None = None) -> dict:
    """Full notice-window + ladder picture for one obligation."""
    today = today or date.today()
    remaining = days_to_due(today, due)
    notice = notice_date(due, lead_days, basis, holidays)
    return {
        "due_date": due.isoformat(),
        "notice_date": notice.isoformat(),
        "lead_days": lead_days,
        "basis": basis,
        "days_to_due": remaining,
        "business_days_to_due": business_days_between(today, due, holidays),
        "days_to_notice": days_to_due(today, notice),
        "notice_open": remaining >= 0 and today >= notice,
        "tier": tier_for(today, due)["key"],
        "tier_label": tier_for(today, due)["label"],
        "tier_action": tier_for(today, due)["action"],
        "overdue": remaining < 0,
    }
