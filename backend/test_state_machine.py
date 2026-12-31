"""Tests for the obligation lifecycle state machine.

Covers every legal transition in LEGAL_TRANSITIONS, three illegal transitions
(409 with a reason), the missing-reason rejection (422), and that each
transition is appended to obligation_events with actor, reason and timestamp.
"""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient

from testutil import sign_in_owner

from state import LEGAL_TRANSITIONS, is_legal, next_statuses, transition_error

TODAY = date.today()


class StateMachine(unittest.TestCase):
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

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        os.unlink(cls.db_path)

    def _create(self, status="active", title=None):
        res = self.client.post("/api/obligations", json={
            "space_id": 1,
            "title": title or f"Policy {status} {TODAY.isoformat()}",
            "status": status if status in ("draft", "active") else "active",
            "recurrence": "annual",
            "lead_days": 30,
            "due_date": (TODAY + timedelta(days=60)).isoformat(),
        })
        assert res.status_code == 201, res.text
        if status not in ("draft", "active"):
            # reach the start state via a legal transition from active
            res = self._transition(res.json()["id"], status, actor="seed", reason=f"start at {status}")
            assert res.status_code == 200, res.text
        return res.json()

    def _transition(self, obligation_id, to_status, actor="owner", reason=None):
        body = {"status": to_status, "actor": actor}
        if reason is not None:
            body["reason"] = reason
        return self.client.patch(f"/api/obligations/{obligation_id}", json=body)

    # ---- pure engine ----

    def test_graph_matches_lifecycle(self):
        expected = {
            "draft": {"active", "superseded"},
            "active": {"blocked", "deferred", "completed", "superseded"},
            "blocked": {"active", "deferred", "superseded"},
            "deferred": {"active", "completed", "superseded"},
            "completed": {"superseded"},
            "superseded": set(),
        }
        self.assertEqual(LEGAL_TRANSITIONS, expected)

    def test_next_statuses_in_lifecycle_order(self):
        self.assertEqual(next_statuses("active"), ["blocked", "deferred", "completed", "superseded"])
        self.assertEqual(next_statuses("superseded"), [])

    def test_same_status_is_noop_not_illegal(self):
        self.assertIsNone(transition_error("active", "active"))

    # ---- all legal transitions end-to-end ----

    def test_all_legal_transitions_accepted_and_logged(self):
        for from_status, targets in LEGAL_TRANSITIONS.items():
            for to_status in sorted(targets):
                obl = self._create(status=from_status, title=f"Legal {from_status}->{to_status}")
                res = self._transition(obl["id"], to_status,
                                       actor="yasmine", reason=f"Moving to {to_status}")
                self.assertEqual(res.status_code, 200, f"{from_status}->{to_status}: {res.text}")
                body = res.json()
                self.assertEqual(body["status"], to_status)
                self.assertEqual(body["next_statuses"], next_statuses(to_status))
                events = self.client.get(f"/api/obligations/{obl['id']}/events").json()
                last = events[-1]
                self.assertEqual(last["from_status"], from_status)
                self.assertEqual(last["to_status"], to_status)
                self.assertEqual(last["actor"], "owner")  # authenticated identity, not body.actor
                self.assertEqual(last["reason"], f"Moving to {to_status}")
                self.assertTrue(last["created_at"], "event must carry a timestamp")

    def test_full_lifecycle_walk_draft_to_superseded(self):
        obl = self._create(status="draft")
        for to_status in ("active", "blocked", "deferred", "completed", "superseded"):
            res = self._transition(obl["id"], to_status, actor="staff", reason="next step")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["status"], to_status)
        self.assertEqual(res.json()["next_statuses"], [])

    # ---- illegal transitions -> 409 ----

    def test_illegal_transitions_rejected_with_409(self):
        obl = self._create(status="draft")
        res = self._transition(obl["id"], "completed", reason="skip ahead")
        self.assertEqual(res.status_code, 409)
        self.assertIn("Illegal transition", res.json()["detail"])
        # state untouched, no extra event row
        self.assertEqual(self.client.get(f"/api/obligations/{obl['id']}").json()["status"], "draft")
        events = self.client.get(f"/api/obligations/{obl['id']}/events").json()
        self.assertEqual(len([e for e in events if e["to_status"] == "completed"]), 0)

    def test_illegal_completed_to_active_rejected(self):
        obl = self._create(status="completed")
        res = self._transition(obl["id"], "active", reason="reopen")
        self.assertEqual(res.status_code, 409)
        self.assertIn("completed", res.json()["detail"])

    def test_illegal_superseded_to_draft_rejected(self):
        obl = self._create(status="superseded")
        res = self._transition(obl["id"], "draft", reason="revive")
        self.assertEqual(res.status_code, 409)
        self.assertIn("superseded", res.json()["detail"])

    # ---- audit requirements ----

    def test_transition_requires_non_empty_reason(self):
        obl = self._create(status="active")
        res = self._transition(obl["id"], "blocked", reason="   ")
        self.assertEqual(res.status_code, 422)
        self.assertIn("reason", res.json()["detail"])
        self.assertEqual(self.client.get(f"/api/obligations/{obl['id']}").json()["status"], "active")

    def test_non_status_update_logged_without_reason_requirement(self):
        obl = self._create(status="active")
        res = self.client.patch(f"/api/obligations/{obl['id']}", json={"lead_days": 14})
        self.assertEqual(res.status_code, 200)
        events = self.client.get(f"/api/obligations/{obl['id']}/events").json()
        self.assertEqual(events[-1]["action"], "updated")
        self.assertEqual(events[-1]["from_status"], events[-1]["to_status"])

    def test_new_obligation_must_start_draft_or_active(self):
        res = self.client.post("/api/obligations", json={
            "space_id": 1, "title": "Born completed", "status": "completed",
            "due_date": TODAY.isoformat(),
        })
        self.assertEqual(res.status_code, 422)

    def test_illegal_transition_helper_functions(self):
        self.assertFalse(is_legal("draft", "completed"))
        self.assertTrue(is_legal("deferred", "active"))
        self.assertIsNotNone(transition_error("draft", "completed"))
        self.assertIsNone(transition_error("draft", "active"))


if __name__ == "__main__":
    unittest.main()