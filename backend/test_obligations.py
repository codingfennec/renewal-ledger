"""Integration tests for obligation CRUD: create, list, update (+ validation)."""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient

from testutil import sign_in_owner


class ObligationCRUD(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.db_path = tmp.name
        tmp.close()
        os.environ["DB_PATH"] = cls.db_path
        import main
        cls.client = TestClient(main.app)
        cls.client.__enter__()
        sign_in_owner(cls.client)
        cls.today = date.today()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        os.unlink(cls.db_path)

    def test_create_obligation_computes_notice_dates(self):
        due = (self.today + timedelta(days=90)).isoformat()
        res = self.client.post("/api/obligations", json={
            "space_id": 1, "title": "Vehicle inspection", "kind": "business",
            "owner": "Anas", "cost_cents": 15000, "recurrence": "annual",
            "lead_days": 30, "notice_basis": "calendar", "due_date": due,
        })
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual(body["due_date"], due)
        self.assertEqual(body["lead_days"], 30)
        self.assertIn("notice_date", body)
        self.assertIn("tier", body)
        self.assertLess(body["notice_date"], due)
        # append-only event log recorded the creation
        events = self.client.get(f"/api/obligations/{body['id']}/events").json()
        self.assertTrue(any(e["action"] == "created" for e in events))

    def test_list_obligations_sorted_and_enriched(self):
        res = self.client.get("/api/obligations")
        self.assertEqual(res.status_code, 200)
        rows = res.json()
        self.assertTrue(len(rows) >= 5)
        dues = [r["due_date"] for r in rows]
        self.assertEqual(dues, sorted(dues))
        self.assertTrue(all("tier" in r and "notice_date" in r for r in rows))

    def test_list_filter_by_space(self):
        rows = self.client.get("/api/obligations", params={"space_id": 1}).json()
        self.assertTrue(rows)
        self.assertTrue(all(r["space_id"] == 1 for r in rows))

    def test_patch_updates_and_logs_status_change(self):
        created = self.client.post("/api/obligations", json={
            "space_id": 2, "title": "Fire alarm test", "lead_days": 14,
            "recurrence": "quarterly", "due_date": (self.today + timedelta(days=45)).isoformat(),
        }).json()
        res = self.client.patch(f"/api/obligations/{created['id']}", json={"lead_days": 60})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["lead_days"], 60)
        res = self.client.patch(f"/api/obligations/{created['id']}",
                                json={"status": "blocked", "reason": "alarm sensor failed"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "blocked")
        events = self.client.get(f"/api/obligations/{created['id']}/events").json()
        self.assertTrue(any(e["action"] == "status_changed" and e["to_status"] == "blocked"
                           for e in events))

    def test_patch_invalid_fields_rejected(self):
        created = self.client.post("/api/obligations", json={
            "space_id": 1, "title": "Temp item",
            "due_date": (self.today + timedelta(days=10)).isoformat(),
        }).json()
        bad = self.client.patch(f"/api/obligations/{created['id']}", json={"lead_days": -5})
        self.assertEqual(bad.status_code, 422)
        bad2 = self.client.patch(f"/api/obligations/{created['id']}", json={"status": "nonsense"})
        self.assertEqual(bad2.status_code, 422)
        bad3 = self.client.patch(f"/api/obligations/{created['id']}", json={"recurrence": "bogus"})
        self.assertEqual(bad3.status_code, 422)
        missing = self.client.patch("/api/obligations/99999", json={"title": "x"})
        self.assertEqual(missing.status_code, 404)

    def test_create_rejects_unknown_space_and_bad_rule(self):
        res = self.client.post("/api/obligations", json={
            "space_id": 999, "title": "Nope",
            "due_date": (self.today + timedelta(days=5)).isoformat(),
        })
        self.assertEqual(res.status_code, 422)
        res2 = self.client.post("/api/obligations", json={
            "space_id": 1, "title": "Bad rule", "recurrence": "every-tuesday",
            "due_date": (self.today + timedelta(days=5)).isoformat(),
        })
        self.assertEqual(res2.status_code, 422)


if __name__ == "__main__":
    unittest.main()
