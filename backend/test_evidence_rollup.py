"""Evidence-backed completion + supersession-safe parent rollup.

Covers the micro-goal acceptance criteria:
- Closing an evidence_required obligation without evidence returns 422.
- Attaching evidence (receipt/document/confirmation/photo) unblocks closure.
- A parent contract with a superseded child still rolls up to completed
  (regression test for the documented rollup bug class).
"""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient

from testutil import sign_in_owner


class EvidenceAndRollup(unittest.TestCase):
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

    def _create(self, **kw):
        body = {
            "space_id": 1,
            "title": "Water meter seal renewal",
            "recurrence": "annual",
            "lead_days": 30,
            "due_date": (self.today + timedelta(days=60)).isoformat(),
            **kw,
        }
        res = self.client.post("/api/obligations", json=body)
        self.assertEqual(res.status_code, 201)
        return res.json()

    # --- evidence-gated closure -------------------------------------------

    def test_close_without_required_evidence_returns_422(self):
        o = self._create(evidence_required=True)
        res = self.client.patch(f"/api/obligations/{o['id']}",
                                json={"status": "completed", "reason": "Seal replaced"})
        self.assertEqual(res.status_code, 422)
        self.assertIn("evidence", res.json()["detail"].lower())
        # status unchanged — closure did not happen
        after = self.client.get(f"/api/obligations/{o['id']}").json()
        self.assertEqual(after["status"], "active")

    def test_close_with_evidence_succeeds_and_is_logged(self):
        o = self._create(evidence_required=True)
        for kind in ("receipt", "document", "confirmation", "photo"):
            res = self.client.post(f"/api/obligations/{o['id']}/evidence",
                                   json={"kind": kind, "label": f"Proof {kind}"})
            self.assertEqual(res.status_code, 201)
            self.assertEqual(res.json()["kind"], kind)
        res = self.client.patch(f"/api/obligations/{o['id']}",
                                json={"status": "completed", "reason": "Seal replaced"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "completed")
        events = self.client.get(f"/api/obligations/{o['id']}/events").json()
        self.assertTrue(any(e["action"] == "evidence_added" for e in events))
        self.assertTrue(any(e["to_status"] == "completed" for e in events))

    def test_invalid_evidence_kind_rejected(self):
        o = self._create(evidence_required=True)
        res = self.client.post(f"/api/obligations/{o['id']}/evidence",
                               json={"kind": "self-report", "label": "I said so"})
        self.assertEqual(res.status_code, 422)
        # a non-required obligation still closes freely (no evidence needed)
        plain = self._create(title="Garden hose check", evidence_required=False)
        res2 = self.client.patch(f"/api/obligations/{plain['id']}",
                                 json={"status": "completed", "reason": "Hose replaced"})
        self.assertEqual(res2.status_code, 200)

    # --- supersession-safe rollup ------------------------------------------

    def _add_contract(self, title):
        conn = self.client.app.state.conn
        cur = conn.execute(
            "INSERT INTO contracts (space_id, title, status) VALUES (1, ?, 'active')",
            (title,),
        )
        conn.commit()
        return cur.lastrowid

    def test_parent_with_superseded_child_still_rolls_up_to_completed(self):
        """Regression: superseded in_progress children must not block rollup.

        Bug class: a naive rollup counted a superseded child (status
        'superseded' or carrying a superseded_by_id pointer) as still
        unfinished, so a parent whose only unfinished child had been
        superseded never reached 'completed'.
        """
        cid = self._add_contract("Boiler service contract")
        a = self._create(title="Boiler service visit", contract_id=cid)
        b = self._create(title="Boiler descaling (superseded)", contract_id=cid)
        repl = self._create(title="Boiler descaling (replacement)", contract_id=cid)
        self.client.patch(f"/api/obligations/{b['id']}", json={
            "status": "superseded", "reason": "Replaced by a full-service plan",
            "superseded_by_id": repl["id"],
        })
        self.client.patch(f"/api/obligations/{a['id']}",
                          json={"status": "completed", "reason": "Visit done"})
        self.client.patch(f"/api/obligations/{repl['id']}",
                          json={"status": "completed", "reason": "Full service done"})
        contracts = {c["id"]: c for c in self.client.get("/api/contracts", params={"space_id": 1}).json()}
        rollup = contracts[cid]["rollup"]
        self.assertEqual(rollup, "completed")
        self.assertEqual(contracts[cid]["children"], 2)  # superseded child ignored

    def test_parent_with_live_unfinished_child_stays_in_progress(self):
        cid = self._add_contract("Fire suppression contract")
        a = self._create(title="Fire extinguisher refill", contract_id=cid)
        b = self._create(title="Sprinkler test", contract_id=cid)
        self.client.patch(f"/api/obligations/{a['id']}",
                          json={"status": "completed", "reason": "Refilled"})
        contracts = {c["id"]: c for c in self.client.get("/api/contracts").json()}
        self.assertEqual(contracts[cid]["rollup"], "in_progress")
        self.assertEqual(contracts[cid]["children"], 2)

    def test_pointer_only_supersession_also_ignored(self):
        """A child marked superseded via pointer but left non-superseded
        in status must also be ignored by the rollup."""
        cid = self._add_contract("Lift maintenance contract")
        a = self._create(title="Lift quarterly inspection", contract_id=cid)
        b = self._create(title="Lift cable check", contract_id=cid)
        conn = self.client.app.state.conn
        conn.execute("UPDATE obligations SET superseded_by_id = ? WHERE id = ?", (a["id"], b["id"]))
        conn.commit()
        self.client.patch(f"/api/obligations/{a['id']}",
                          json={"status": "completed", "reason": "Inspection done"})
        contracts = {c["id"]: c for c in self.client.get("/api/contracts").json()}
        self.assertEqual(contracts[cid]["rollup"], "completed")
        self.assertEqual(contracts[cid]["children"], 1)


if __name__ == "__main__":
    unittest.main()