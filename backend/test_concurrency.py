"""Regression test: concurrent API requests must not corrupt the shared DB connection.

Bug: FastAPI runs sync endpoints on multiple anyio worker threads sharing one
sqlite3 connection; unsynchronized concurrent access intermittently returned
500 ("fromisoformat: argument must be str") on /api/obligations.
"""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from testutil import sign_in_owner


class ConcurrentRequests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        os.environ["DB_PATH"] = self.tmp.name
        import importlib

        import db
        import main

        importlib.reload(db)
        importlib.reload(main)
        self.ctx = TestClient(main.app)
        self.client = self.ctx.__enter__()
        sign_in_owner(self.client)

    def tearDown(self):
        self.ctx.__exit__(None, None, None)
        os.unlink(self.tmp.name)

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_parallel_obligation_requests_all_succeed(self):
        urls = ["/api/obligations", "/api/notice/ladder", "/api/health", "/api/spaces"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda u: self.client.get(u).status_code, urls * 10))
        self.assertTrue(all(code == 200 for code in results), results)


if __name__ == "__main__":
    unittest.main()