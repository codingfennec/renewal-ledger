"""Renewal Ledger — pure recurrence engine.

Computes the next occurrence(s) of a recurring obligation from a rule string.
All arithmetic uses calendar ``datetime.date`` objects only (no datetimes, no
timezones), which makes the module inherently DST-safe: a date has no
wall-clock offset, so a spring-forward/fall-back transition can never shift a
due date.

Rule grammar (colon-separated):
    weekly                    every 7 days
    monthly                    same day next month, clamped to month length
    quarterly                  same day next quarter (3 months)
    annual                     same day next year (Feb 29 -> Feb 28 clamp)
    month-end:monthly          last day of the next month
    month-end:quarterly        last day of the quarter's final month
    month-end:annual           Dec 31
    monthly:3rd:monday         3rd Monday of every month
    quarterly:2nd:friday       2nd Friday of the last month of each quarter
    annual:1st:tuesday         first Tuesday of next year (e.g. some jurisdictions)

Day-of-month rules (monthly/quarterly/annual) clamp to the target month's
length, so Jan 31 -> Feb 28 (29 in leap years), and annual year rollover
handles Dec 31 -> Dec 31 and Feb 29 -> Feb 28 correctly.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
ORDINALS = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "last": -1}
INTERVAL_MONTHS = {"weekly": 0, "monthly": 1, "quarterly": 3, "annual": 12}


class RecurrenceError(ValueError):
    """Raised for malformed rule strings or unsupported rules."""


def _clamp(day: int, year: int, month: int) -> date:
    """Build a date, clamping the day to the month's length (Feb 29 -> Feb 28)."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _add_months(d: date, months: int) -> date:
    """Add whole calendar months, clamping the day; DST-safe (date-only math)."""
    total = d.month - 1 + months
    year = d.year + total // 12
    month = total % 12 + 1
    return _clamp(d.day, year, month)


def _nth_weekday(year: int, month: int, weekday: int, nth: int):
    """nth (1-based, negative = from end) <weekday> of the given month, or None."""
    if nth > 0:
        # First <weekday> of the month, then step by weeks.
        first = date(year, month, 1)
        day = first + timedelta(days=(weekday - first.weekday()) % 7)
        day += timedelta(days=7 * (nth - 1))
        return day if day.month == month else None
    # nth < 0: count backwards from the last day of the month.
    last = date(year, month, calendar.monthrange(year, month)[1])
    day = last - timedelta(days=(last.weekday() - weekday) % 7)
    day += timedelta(days=7 * (nth + 1))
    return day if day.month == month else None


def _quarter_of(month: int) -> int:
    return (month - 1) // 3


def next_occurrence(rule: str, from_date: date) -> date:
    """Return the first occurrence strictly after ``from_date``."""
    parts = rule.strip().lower().split(":")
    head = parts[0]

    if head == "weekly":
        return from_date + timedelta(days=7)

    if head == "month-end":
        base = parts[1] if len(parts) > 1 else "monthly"
        if base not in INTERVAL_MONTHS or INTERVAL_MONTHS[base] == 0:
            raise RecurrenceError("month-end requires monthly/quarterly/annual")
        if base == "monthly":
            year, month = from_date.year, from_date.month
            candidate = date(year, month, calendar.monthrange(year, month)[1])
            if candidate > from_date:
                return candidate
            return _add_months(candidate, 1)
        if base == "quarterly":
            year = from_date.year
            quarter = _quarter_of(from_date.month)
            while True:
                candidate = date(year, 3 * quarter + 3, calendar.monthrange(year, 3 * quarter + 3)[1])
                if candidate > from_date:
                    return candidate
                quarter += 1
                if quarter == 4:
                    quarter, year = 0, year + 1
        # annual: Dec 31, current year if still in the future.
        candidate = date(from_date.year, 12, 31)
        return candidate if candidate > from_date else date(from_date.year + 1, 12, 31)

    if head in INTERVAL_MONTHS:
        months = INTERVAL_MONTHS[head]
        if len(parts) == 1:
            return _add_months(from_date, months)
        if len(parts) != 3:
            raise RecurrenceError(f"expected <{head}:Nth:weekday>, got '{rule}'")
        if parts[1] not in ORDINALS:
            raise RecurrenceError(f"unknown ordinal '{parts[1]}' in '{rule}'")
        if parts[2] not in WEEKDAYS:
            raise RecurrenceError(f"unknown weekday '{parts[2]}' in '{rule}'")
        weekday, nth = WEEKDAYS[parts[2]], ORDINALS[parts[1]]
        if head == "monthly":
            year, month = from_date.year, from_date.month
            while True:
                candidate = _nth_weekday(year, month, weekday, nth)
                if candidate is not None and candidate > from_date:
                    return candidate
                month += 1
                if month == 13:
                    month, year = 1, year + 1
        if head == "quarterly":
            # Anchor to the final month of the quarter containing from_date,
            # advancing quarter by quarter until the occurrence is in the future.
            quarter = _quarter_of(from_date.month)
            year = from_date.year
            while True:
                candidate = _nth_weekday(year, 3 * quarter + 3, weekday, nth)
                if candidate is not None and candidate > from_date:
                    return candidate
                quarter += 1
                if quarter == 4:
                    quarter, year = 0, year + 1
        # annual: scan forward year by year (Jan 1 rule).
        year = from_date.year + 1
        while True:
            candidate = _nth_weekday(year, 1, weekday, nth)
            if candidate is not None:
                return candidate
            year += 1

    raise RecurrenceError(f"unknown recurrence rule '{rule}'")


def upcoming(rule: str, from_date: date, count: int = 5) -> list[str]:
    """Return ``count`` ISO dates strictly after ``from_date``.

    Plain interval rules keep the original anchor day (Jan 31 -> Feb 28 ->
    Mar 31 -> Apr 30) rather than chaining clamped dates; Nth-weekday rules
    chain from the previous occurrence.
    """
    if count < 1:
        raise RecurrenceError("count must be >= 1")
    parts = rule.strip().lower().split(":")
    head = parts[0]
    if head in ("weekly", "monthly", "quarterly", "annual") and len(parts) == 1:
        step = {"weekly": 7, "monthly": 1, "quarterly": 3, "annual": 12}[head]
        if head == "weekly":
            return [(from_date + timedelta(days=7 * i)).isoformat() for i in range(1, count + 1)]
        dates = []
        for i in range(1, count + 1):
            total = from_date.month - 1 + step * i
            year = from_date.year + total // 12
            month = total % 12 + 1
            dates.append(_clamp(from_date.day, year, month).isoformat())
        return dates
    dates = []
    cursor = from_date
    for _ in range(count):
        cursor = next_occurrence(rule, cursor)
        dates.append(cursor.isoformat())
    return dates


def next_after(rule: str, from_date: date, count: int = 5) -> list[str]:
    """Backwards-compatible alias used by the API."""
    return upcoming(rule, from_date, count)