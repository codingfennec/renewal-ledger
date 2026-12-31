"""Auth tests: hashed passwords, 401 on wrong password, role permissions,
per-space isolation. Covers owner / staff / viewer."""
import os
import sys
import tempfile
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient

from testutil import sign_in, sign_in_owner

PASSWORD = "ledger-test-pass"


class Auth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.db_path = tmp.name
        tmp.close()
        os.environ["DB_PATH"] = cls.db_path
        import main
        cls.ctx = TestClient(main.app)
        cls.client = cls.ctx.__enter__()
        cls.today = __import__("datetime").date.today()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)
        os.unlink(cls.db_path)

    def _obligation_body(self, space_id=1, title="Insurance renewal"):
        due = (self.today + timedelta(days=60)).isoformat()
        return {"space_id": space_id, "title": title, "recurrence": "annual",
                "lead_days": 30, "due_date": due, "status": "active"}

    def test_signup_stores_bcrypt_hash_not_plaintext(self):
        res = self.client.post("/api/auth/signup", json={
            "username": "hashuser", "password": PASSWORD, "role": "staff", "space_id": 1,
        })
        self.assertEqual(res.status_code, 201, res.text)
        conn = self.client.app.state.conn
        row = conn.execute("SELECT password_hash FROM users WHERE username = 'hashuser'").fetchone()
        self.assertIsNotNone(row)
        self.assertNotIn(PASSWORD, row["password_hash"])
        self.assertTrue(row["password_hash"].startswith("$2"))  # bcrypt marker

    def test_login_success_and_me(self):
        sign_in(self.client, username="manager", password=PASSWORD, role="staff", space_id=1)
        me = self.client.get("/api/auth/me").json()["user"]
        self.assertEqual(me["username"], "manager")
        self.assertEqual(me["role"], "staff")
        self.assertEqual(me["space_id"], 1)

    def test_wrong_password_returns_401(self):
        self.client.post("/api/auth/signup", json={
            "username": "analyst", "password": PASSWORD, "role": "viewer", "space_id": 1,
        })
        res = self.client.post("/api/auth/login", json={
            "username": "analyst", "password": "totally-wrong",
        })
        self.assertEqual(res.status_code, 401)

    def test_unknown_user_returns_401(self):
        res = self.client.post("/api/auth/login", json={
            "username": "ghost", "password": PASSWORD,
        })
        self.assertEqual(res.status_code, 401)

    def test_unauthenticated_requests_rejected_with_401(self):
        anon = TestClient(self.client.app)
        self.assertEqual(anon.get("/api/obligations").status_code, 401)
        me = anon.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertIsNone(me.json()["user"])
        self.assertEqual(anon.post("/api/obligations", json=self._obligation_body()).status_code, 401)

    def test_tampered_session_cookie_rejected(self):
        anon = TestClient(self.client.app)
        anon.cookies.set("ledger_session", "bogus.payload")
        self.assertEqual(anon.get("/api/auth/me").json()["user"], None)
        self.assertEqual(anon.get("/api/obligations").status_code, 401)

    def test_viewer_can_read_own_space(self):
        sign_in_owner(self.client)
        created = self.client.post("/api/obligations", json=self._obligation_body())
        self.assertEqual(created.status_code, 201, created.text)
        sign_in(self.client, username="viewer1", password=PASSWORD, role="viewer", space_id=1)
        rows = self.client.get("/api/obligations").json()
        self.assertIn(created.json()["id"], [r["id"] for r in rows])

    def test_viewer_cannot_mutate(self):
        sign_in_owner(self.client)
        created = self.client.post("/api/obligations", json=self._obligation_body())
        self.assertEqual(created.status_code, 201, created.text)
        oid = created.json()["id"]
        sign_in(self.client, username="viewer1", password=PASSWORD, role="viewer", space_id=1)
        self.assertEqual(
            self.client.patch(f"/api/obligations/{oid}", json={"lead_days": 7}).status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/obligations/{oid}/evidence",
                             json={"kind": "receipt", "label": "receipt"}).status_code, 403)
        self.assertEqual(self.client.get("/api/auth/me").json()["user"]["role"], "viewer")

    def test_staff_mutates_own_space_only(self):
        sign_in(self.client, username="staff1", password=PASSWORD, role="staff", space_id=1)
        res = self.client.post("/api/obligations", json=self._obligation_body(title="Staff item"))
        self.assertEqual(res.status_code, 201, res.text)
        oid = res.json()["id"]
        self.assertEqual(
            self.client.patch(f"/api/obligations/{oid}", json={"lead_days": 14}).status_code, 200)
        # cross-space: space 2 obligation is invisible and not mutable
        sign_in_owner(self.client)
        other = self.client.post("/api/obligations", json=self._obligation_body(
            space_id=2, title="Other space item"))
        self.assertEqual(other.status_code, 201, other.text)
        self.client.post("/api/auth/login", json={"username": "staff1", "password": PASSWORD})
        rows = self.client.get("/api/obligations").json()
        self.assertTrue(all(r["space_id"] == 1 for r in rows))
        self.assertNotIn(other.json()["id"], [r["id"] for r in rows])
        self.assertEqual(
            self.client.patch(f"/api/obligations/{other.json()['id']}",
                              json={"lead_days": 1}).status_code, 403)
        self.assertEqual(
            self.client.get(f"/api/obligations/{other.json()['id']}").status_code, 403)

    def test_owner_sees_all_spaces(self):
        sign_in_owner(self.client)
        for space in (1, 2):
            res = self.client.post("/api/obligations", json=self._obligation_body(space_id=space))
            self.assertEqual(res.status_code, 201, res.text)
        rows = self.client.get("/api/obligations").json()
        spaces = {r["space_id"] for r in rows}
        self.assertIn(1, spaces)
        self.assertIn(2, spaces)

    def test_duplicate_username_rejected(self):
        sign_in(self.client, username="dupuser", password=PASSWORD, role="staff", space_id=1)
        res = self.client.post("/api/auth/signup", json={
            "username": "dupuser", "password": PASSWORD, "role": "staff", "space_id": 1,
        })
        self.assertEqual(res.status_code, 409)

    def test_short_password_rejected(self):
        res = self.client.post("/api/auth/signup", json={
            "username": "shortpw", "password": "abc", "role": "staff", "space_id": 1,
        })
        self.assertEqual(res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
