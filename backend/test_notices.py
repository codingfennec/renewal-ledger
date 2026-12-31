"""Unit tests for notice windows, business-day math, and the escalation ladder."""
import os
import tempfile
import unittest
from datetime import date

from fastapi.testclient import TestClient

from testutil import sign_in_owner

from notices import (
    TIERS,
    NoticeError,
    add_business_days,
    business_days_between,
    evaluate,
    is_business_day,
    next_business_day,
    notice_date,
    prev_business_day,
    tier_for,
)

# March 2026: 16=Mon … 18=Wed, 19=Thu (holiday), 20=Fri (holiday),
# 21=Sat, 22=Sun, 23=Mon, 25=Wed.
HOLIDAYS = {date(2026, 3, 19), date(2026, 3, 20)}


class BusinessDayMath(unittest.TestCase):
    def test_weekend_is_not_a_business_day(self):
        self.assertFalse(is_business_day(date(2026, 3, 21), HOLIDAYS))
        self.assertTrue(is_business_day(date(2026, 3, 23), HOLIDAYS))

    def test_holiday_is_not_a_business_day(self):
        self.assertFalse(is_business_day(date(2026, 3, 19), HOLIDAYS))

    def test_next_business_day_skips_weekend_and_holidays(self):
        self.assertEqual(next_business_day(date(2026, 3, 21), HOLIDAYS), date(2026, 3, 23))

    def test_prev_business_day_skips_weekend_and_holidays(self):
        self.assertEqual(prev_business_day(date(2026, 3, 21), HOLIDAYS), date(2026, 3, 18))

    def test_add_business_days_forward(self):
        self.assertEqual(add_business_days(date(2026, 3, 18), 1, HOLIDAYS), date(2026, 3, 23))

    def test_add_business_days_backward(self):
        self.assertEqual(add_business_days(date(2026, 3, 23), -1, HOLIDAYS), date(2026, 3, 18))

    def test_business_days_between_counts_workdays(self):
        self.assertEqual(business_days_between(date(2026, 3, 16), date(2026, 3, 23), HOLIDAYS), 3)

    def test_business_days_between_is_signed(self):
        self.assertEqual(business_days_between(date(2026, 3, 23), date(2026, 3, 16), HOLIDAYS), -3)

    def test_business_days_between_same_day_is_zero(self):
        self.assertEqual(business_days_between(date(2026, 3, 16), date(2026, 3, 16), HOLIDAYS), 0)


class CalendarNoticeDates(unittest.TestCase):
    def test_plain_weekday_subtraction(self):
        self.assertEqual(notice_date(date(2026, 3, 25), 7), date(2026, 3, 18))

    def test_result_lands_on_business_day(self):
        self.assertEqual(notice_date(date(2026, 3, 23), 7), date(2026, 3, 16))

    def test_saturday_result_pulls_back_past_holidays(self):
        # Mon 23rd - 2 days = Sat 21st -> Fri 20th + Thu 19th are holidays -> Wed 18th.
        self.assertEqual(
            notice_date(date(2026, 3, 23), 2, holidays=HOLIDAYS), date(2026, 3, 18)
        )

    def test_lead_zero_is_due_date(self):
        self.assertEqual(notice_date(date(2026, 3, 18), 0), date(2026, 3, 18))

    def test_negative_lead_rejected(self):
        with self.assertRaises(NoticeError):
            notice_date(date(2026, 3, 18), -1)

    def test_unknown_basis_rejected(self):
        with self.assertRaises(NoticeError):
            notice_date(date(2026, 3, 18), 5, basis="working")


class BusinessNoticeDates(unittest.TestCase):
    def test_business_lead_skips_weekend_and_holidays(self):
        # Mon 23rd, 3 business days back: Sat/Fri/Thu skipped (holiday+weekend),
        # then Wed 18th, Tue 17th, Mon 16th.
        self.assertEqual(
            notice_date(date(2026, 3, 23), 3, basis="business", holidays=HOLIDAYS),
            date(2026, 3, 16),
        )

    def test_business_lead_one_before_due(self):
        self.assertEqual(
            notice_date(date(2026, 3, 18), 1, basis="business", holidays=HOLIDAYS),
            date(2026, 3, 17),
        )

    def test_business_lead_zero_returns_due(self):
        self.assertEqual(
            notice_date(date(2026, 3, 18), 0, basis="business", holidays=HOLIDAYS),
            date(2026, 3, 18),
        )

    def test_business_lead_from_weekend_due(self):
        # Sat 21st due rolls back to Wed 18th, then one business day -> Tue 17th.
        self.assertEqual(
            notice_date(date(2026, 3, 21), 1, basis="business", holidays=HOLIDAYS),
            date(2026, 3, 17),
        )


class TierBoundaries(unittest.TestCase):
    def test_exactly_60_days_is_T60(self):
        self.assertEqual(tier_for(date(2026, 3, 1), date(2026, 4, 30))["key"], "T-60")

    def test_61_days_is_scheduled(self):
        self.assertEqual(tier_for(date(2026, 3, 1), date(2026, 5, 1))["key"], "scheduled")

    def test_exactly_30_days_is_T30(self):
        self.assertEqual(tier_for(date(2026, 3, 1), date(2026, 3, 31))["key"], "T-30")

    def test_31_days_is_T60(self):
        self.assertEqual(tier_for(date(2026, 3, 1), date(2026, 4, 1))["key"], "T-60")

    def test_exactly_7_days_is_T7(self):
        self.assertEqual(tier_for(date(2026, 3, 1), date(2026, 3, 8))["key"], "T-7")

    def test_8_days_is_T30(self):
        self.assertEqual(tier_for(date(2026, 3, 1), date(2026, 3, 9))["key"], "T-30")

    def test_due_today_is_T7(self):
        self.assertEqual(tier_for(date(2026, 3, 1), date(2026, 3, 1))["key"], "T-7")

    def test_yesterday_is_overdue(self):
        self.assertEqual(tier_for(date(2026, 3, 2), date(2026, 3, 1))["key"], "overdue")

    def test_tiers_are_ordered_most_urgent_first(self):
        self.assertEqual(
            [t["key"] for t in TIERS], ["overdue", "T-7", "T-30", "T-60", "scheduled"]
        )


class Evaluate(unittest.TestCase):
    def test_overdue_flag_and_negative_days(self):
        out = evaluate(date(2026, 3, 1), 10, today=date(2026, 3, 5))
        self.assertTrue(out["overdue"])
        self.assertEqual(out["days_to_due"], -4)
        self.assertEqual(out["tier"], "overdue")

    def test_notice_open_inside_window(self):
        out = evaluate(date(2026, 3, 25), 10, today=date(2026, 3, 18))
        self.assertTrue(out["notice_open"])
        self.assertEqual(out["tier"], "T-7")

    def test_notice_closed_before_window(self):
        out = evaluate(date(2026, 3, 25), 30, today=date(2026, 1, 5))
        self.assertFalse(out["notice_open"])
        self.assertEqual(out["tier"], "scheduled")

    def test_business_days_to_due_reported(self):
        out = evaluate(
            date(2026, 3, 23), 5, basis="business", holidays=HOLIDAYS, today=date(2026, 3, 16)
        )
        self.assertEqual(out["business_days_to_due"], 3)


class ApiNoticeFields(unittest.TestCase):
    """The obligations API must expose computed notice_date and tier."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.tmp.close()
        os.environ["DB_PATH"] = cls.tmp.name
        import main

        cls.client = TestClient(main.app)
        cls.client.__enter__()
        sign_in_owner(cls.client)

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        os.unlink(cls.tmp.name)

    def test_obligations_include_notice_fields(self):
        rows = self.client.get("/api/obligations").json()
        self.assertTrue(rows)
        for row in rows:
            for field in ("notice_date", "tier", "days_to_due", "tier_action", "notice_basis"):
                self.assertIn(field, row)

    def test_notice_date_precedes_due(self):
        for row in self.client.get("/api/obligations").json():
            if row["lead_days"] > 0:
                self.assertLess(row["notice_date"], row["due_date"])

    def test_ladder_counts_match_obligations(self):
        ladder = self.client.get("/api/notice/ladder").json()
        total = sum(t["count"] for t in ladder["tiers"])
        self.assertEqual(total, len(self.client.get("/api/obligations").json()))

    def test_holidays_endpoint(self):
        rows = self.client.get("/api/holidays").json()
        self.assertTrue(rows)
        self.assertTrue(all(len(r["day"]) == 10 for r in rows))


if __name__ == "__main__":
    unittest.main()
