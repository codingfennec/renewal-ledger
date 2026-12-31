"""Analytics tests: forecast math per cadence, density, lapse risk, completion."""
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))

import analytics
from analytics import completion_stats, cost_forecast, deadline_density, lapse_risk
from fastapi.testclient import TestClient
from testutil import sign_in, sign_in_owner

TODAY = date(2026, 1, 15)
WINDOW_END = date(2027, 1, 15)


def ob(recurrence, due, cost, status="active", **extra):
    row = {"id": 1, "title": "T", "recurrence": recurrence, "due_date": due.isoformat(),
           "cost_cents": cost, "status": status, "created_at": due.isoformat()}
    row.update(extra)
    return row


class ForecastMath(unittest.TestCase):
    def test_monthly_cadence_sums_twelve_payments(self):
        rows = [ob("monthly", date(2025, 12, 20), 10000)]
        fc = cost_forecast(rows, TODAY)
        self.assertEqual(len(fc["months"]), 12)
        self.assertEqual(fc["total_cents"], 12 * 10000)
        self.assertTrue(all(m["cents"] == 10000 for m in fc["months"]))

    def test_quarterly_cadence_sums_four_payments(self):
        rows = [ob("quarterly", date(2025, 10, 20), 30000)]
        fc = cost_forecast(rows, TODAY)
        self.assertEqual(fc["total_cents"], 4 * 30000)
        by_month = {m["month"]: m["cents"] for m in fc["months"]}
        self.assertEqual(by_month["2026-01"], 30000)
        self.assertEqual(by_month["2026-04"], 30000)
        self.assertEqual(by_month["2026-07"], 30000)
        self.assertEqual(by_month["2026-10"], 30000)
        self.assertEqual(by_month["2026-02"], 0)

    def test_annual_cadence_sums_one_payment(self):
        rows = [ob("annual", date(2025, 6, 20), 120000)]
        fc = cost_forecast(rows, TODAY)
        self.assertEqual(fc["total_cents"], 120000)
        by_month = {m["month"]: m["cents"] for m in fc["months"]}
        self.assertEqual(by_month["2026-06"], 120000)

    def test_weekly_cadence_fills_every_month(self):
        rows = [ob("weekly", date(2026, 1, 12), 1000)]
        fc = cost_forecast(rows, TODAY)
        # Buckets are the 12 calendar months 2026-01..2026-12; the two
        # occurrences landing in Jan 2027 fall outside the window.
        self.assertEqual(fc["total_cents"], sum(m["cents"] for m in fc["months"]))
        self.assertEqual(fc["total_cents"], 50 * 1000)
        self.assertTrue(all(m["cents"] >= 2000 for m in fc["months"]))

    def test_non_live_statuses_excluded_from_forecast(self):
        rows = [ob("monthly", date(2025, 12, 20), 10000),
                ob("monthly", date(2025, 12, 20), 99999, status="completed")]
        self.assertEqual(cost_forecast(rows, TODAY)["total_cents"], 120000)

    def test_malformed_rule_skipped_not_fatal(self):
        rows = [ob("every-tuesday", date(2026, 1, 10), 5000),
                ob("monthly", date(2025, 12, 20), 1000)]
        self.assertEqual(cost_forecast(rows, TODAY)["total_cents"], 12000)


class Density(unittest.TestCase):
    def test_monthly_obligation_lands_once_per_month(self):
        d = deadline_density([ob("monthly", date(2025, 12, 20), 0)], TODAY)
        self.assertEqual([x["count"] for x in d], [1] * 12)

    def test_two_annual_obligations_cluster(self):
        rows = [ob("annual", date(2026, 3, 1), 0), ob("annual", date(2026, 3, 15), 0)]
        d = {x["month"]: x["count"] for x in deadline_density(rows, TODAY)}
        self.assertEqual(d["2026-03"], 2)
        self.assertEqual(d["2026-04"], 0)


class LapseRisk(unittest.TestCase):
    def test_overdue_scores_high(self):
        r = lapse_risk(ob("annual", date(2026, 1, 1), 0), TODAY)
        self.assertEqual(r["score"], 65)
        self.assertEqual(r["band"], "high")
        self.assertEqual(r["days_remaining"], -14)

    def test_due_this_week_is_medium(self):
        self.assertEqual(lapse_risk(ob("annual", date(2026, 1, 20), 0), TODAY)["band"], "medium")

    def test_long_runway_is_low(self):
        r = lapse_risk(ob("annual", date(2026, 6, 1), 0), TODAY)
        self.assertEqual(r["score"], 0)
        self.assertEqual(r["band"], "low")

    def test_blocked_adds_points(self):
        base = lapse_risk(ob("annual", date(2026, 3, 15), 0), TODAY)  # 14 pts
        blocked = lapse_risk(ob("annual", date(2026, 3, 15), 0, status="blocked"), TODAY)
        self.assertEqual(blocked["score"], base["score"] + 20)
        self.assertIn("blocked", blocked["factors"])

    def test_missing_evidence_can_push_overdue_to_critical(self):
        r = lapse_risk(ob("annual", date(2026, 1, 1), 0), TODAY, evidence_missing=True)
        self.assertEqual(r["score"], 80)
        self.assertEqual(r["band"], "critical")

    def test_score_capped_at_100(self):
        r = lapse_risk(ob("annual", date(2025, 1, 1), 0, status="blocked"), TODAY,
                       evidence_missing=True)
        self.assertEqual(r["score"], 100)


class Completion(unittest.TestCase):
    def test_completion_rate(self):
        rows = [ob("annual", TODAY, 0, status=s) for s in
                ("active", "active", "completed", "completed", "superseded")]
        stats = completion_stats(rows)
        self.assertEqual(stats["total"], 5)
        self.assertEqual(stats["completed"], 2)
        self.assertEqual(stats["rate_pct"], 40.0)

    def test_stall_age_from_last_activity(self):
        rows = [ob("annual", TODAY, 0), ob("annual", TODAY, 0, status="completed")]
        stats = completion_stats(rows, last_activity={1: date(2026, 1, 1)}, today=TODAY)
        self.assertEqual(len(stats["stalled"]), 1)  # completed excluded
        self.assertEqual(stats["stalled"][0]["stall_days"], 14)
        self.assertEqual(stats["max_stall_days"], 14)

    def test_empty_ledger_is_zero_not_crash(self):
        stats = completion_stats([])
        self.assertEqual(stats["rate_pct"], 0.0)
        self.assertEqual(stats["max_stall_days"], 0)


class AnalyticsAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.db_path = tmp.name
        tmp.close()
        os.environ["DB_PATH"] = cls.db_path
        import main
        cls.main = main
        cls.client = TestClient(main.app)
        cls.client.__enter__()
        sign_in_owner(cls.client)

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_overview_shape_and_space_scope(self):
        res = self.client.get("/api/analytics/overview")
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        for key in ("today", "risk", "density", "forecast", "completion"):
            self.assertIn(key, data)
        self.assertEqual(len(data["density"]), 12)
        self.assertEqual(len(data["forecast"]["months"]), 12)
        self.assertGreater(data["forecast"]["total_cents"], 0)  # seeded obligations cost money
        self.assertEqual(data["completion"]["total"], 5)

    def test_staff_sees_only_own_space(self):
        sign_in(self.client, username="staff-biz", password="staff-pass-1",
                role="staff", space_id=2)
        data = self.client.get("/api/analytics/overview").json()
        titles = {r["title"] for r in data["risk"]}
        self.assertTrue(titles)
        self.assertTrue(titles <= {"Domain SSL certificate", "Company registration renewal"})

    def test_completed_obligation_leaves_risk_and_lifts_rate(self):
        res = self.client.patch("/api/obligations/3",
                                json={"status": "completed", "reason": "paid early",
                                      "actor": "owner"})
        self.assertEqual(res.status_code, 200, res.text)
        data = self.client.get("/api/analytics/overview").json()
        self.assertNotIn(3, [r["obligation_id"] for r in data["risk"]])
        self.assertEqual(data["completion"]["completed"], 1)
        self.assertEqual(data["completion"]["rate_pct"], 20.0)

    def test_overview_requires_auth(self):
        import main
        anon = TestClient(main.app)
        res = anon.get("/api/analytics/overview")
        self.assertEqual(res.status_code, 401)


if __name__ == "__main__":
    unittest.main()