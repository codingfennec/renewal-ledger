"""Unit tests for the pure recurrence engine (>= 15 required)."""
import unittest
from datetime import date

from recurrence import RecurrenceError, next_occurrence, upcoming


class IntervalRules(unittest.TestCase):
    def test_weekly_plus_7_days(self):
        self.assertEqual(next_occurrence("weekly", date(2026, 12, 25)), date(2027, 1, 1))

    def test_monthly_same_day(self):
        self.assertEqual(next_occurrence("monthly", date(2026, 3, 15)), date(2026, 4, 15))

    def test_quarterly_3_months(self):
        self.assertEqual(next_occurrence("quarterly", date(2026, 2, 10)), date(2026, 5, 10))

    def test_annual_one_year(self):
        self.assertEqual(next_occurrence("annual", date(2026, 6, 1)), date(2027, 6, 1))


class MonthEndClamping(unittest.TestCase):
    def test_jan_31_to_feb_28(self):
        self.assertEqual(next_occurrence("monthly", date(2026, 1, 31)), date(2026, 2, 28))

    def test_jan_31_to_feb_29_leap(self):
        self.assertEqual(next_occurrence("monthly", date(2028, 1, 31)), date(2028, 2, 29))

    def test_month_end_monthly_is_last_day(self):
        self.assertEqual(next_occurrence("month-end:monthly", date(2026, 4, 10)), date(2026, 4, 30))

    def test_month_end_annual_is_dec_31(self):
        self.assertEqual(next_occurrence("month-end:annual", date(2026, 6, 1)), date(2026, 12, 31))

    def test_month_end_quarterly_is_quarter_end(self):
        self.assertEqual(next_occurrence("month-end:quarterly", date(2026, 1, 5)), date(2026, 3, 31))


class LeapYear(unittest.TestCase):
    def test_annual_feb29_to_feb28_non_leap(self):
        self.assertEqual(next_occurrence("annual", date(2024, 2, 29)), date(2025, 2, 28))

    def test_annual_feb28_stays_feb28(self):
        self.assertEqual(next_occurrence("annual", date(2025, 2, 28)), date(2026, 2, 28))

    def test_monthly_from_feb29_leap(self):
        self.assertEqual(next_occurrence("monthly", date(2024, 2, 29)), date(2024, 3, 29))


class YearRollover(unittest.TestCase):
    def test_monthly_december_rolls_to_january(self):
        self.assertEqual(next_occurrence("monthly", date(2026, 12, 15)), date(2027, 1, 15))

    def test_annual_dec31_stays_dec31(self):
        self.assertEqual(next_occurrence("annual", date(2026, 12, 31)), date(2027, 12, 31))

    def test_weekly_across_year_boundary(self):
        self.assertEqual(next_occurrence("weekly", date(2026, 12, 28)), date(2027, 1, 4))


class NthWeekday(unittest.TestCase):
    def test_monthly_third_monday(self):
        self.assertEqual(next_occurrence("monthly:3rd:monday", date(2026, 1, 10)), date(2026, 1, 19))

    def test_monthly_fifth_saturday_skips_months_without_one(self):
        # Jun & Jul 2026 have only 4 Saturdays; the 5th Saturday is Aug 29.
        self.assertEqual(
            next_occurrence("monthly:5th:saturday", date(2026, 6, 1)), date(2026, 8, 29)
        )

    def test_quarterly_second_friday_of_quarter_end(self):
        # Q1 2026 ends in March; 2nd Friday of March 2026 is March 13.
        self.assertEqual(next_occurrence("quarterly:2nd:friday", date(2026, 1, 1)), date(2026, 3, 13))

    def test_annual_first_tuesday(self):
        self.assertEqual(next_occurrence("annual:1st:tuesday", date(2026, 6, 1)), date(2027, 1, 5))

    def test_monthly_last_sunday(self):
        self.assertEqual(next_occurrence("monthly:last:sunday", date(2026, 1, 1)), date(2026, 1, 25))


class DstSafety(unittest.TestCase):
    def test_weekly_across_us_spring_forward(self):
        # US DST 2026-03-08: date-only math must not shift by an hour or a day.
        self.assertEqual(next_occurrence("weekly", date(2026, 3, 5)), date(2026, 3, 12))

    def test_monthly_across_eu_summer_time(self):
        # EU DST 2026-03-29: monthly anchor day unchanged.
        self.assertEqual(next_occurrence("monthly", date(2026, 3, 29)), date(2026, 4, 29))


class SequenceAndErrors(unittest.TestCase):
    def test_upcoming_returns_iso_sequence(self):
        self.assertEqual(
            upcoming("monthly", date(2026, 1, 31), 3),
            ["2026-02-28", "2026-03-31", "2026-04-30"],
        )

    def test_unknown_rule_rejected(self):
        with self.assertRaises(RecurrenceError):
            next_occurrence("fortnightly", date(2026, 1, 1))

    def test_bad_ordinal_rejected(self):
        with self.assertRaises(RecurrenceError):
            next_occurrence("monthly:9th:monday", date(2026, 1, 1))

    def test_bad_weekday_rejected(self):
        with self.assertRaises(RecurrenceError):
            next_occurrence("monthly:1st:funday", date(2026, 1, 1))

    def test_zero_count_rejected(self):
        with self.assertRaises(RecurrenceError):
            upcoming("weekly", date(2026, 1, 1), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)