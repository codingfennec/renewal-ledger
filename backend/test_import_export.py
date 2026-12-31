"""Tests for CSV import (per-row validation) and ICS/CSV export."""
import csv as _csv
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient

from testutil import sign_in, sign_in_owner


class ImportExport(unittest.TestCase):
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

    @staticmethod
    def make_csv(rows):
        header = ["title", "due date", "recurrence", "lead days", "cost", "status"]
        buf = io.StringIO()
        buf.write(",".join(header) + "\n")
        for row in rows:
            buf.write(",".join(str(row.get(h, "")) for h in header) + "\n")
        return io.BytesIO(buf.getvalue().encode())

    def test_import_50_rows_with_3_bad_reports_errors_imports_47(self):
        rows = [{"title": f"Policy {i}", "due date": f"2026-03-{(i % 28) + 1:02d}",
                 "recurrence": "annual", "lead days": 30, "cost": 100}
                for i in range(50)]
        rows[4] = {**rows[4], "title": ""}                      # bad: no title
        rows[19] = {**rows[19], "due date": "not-a-date"}       # bad: bad date
        rows[33] = {**rows[33], "recurrence": "every-tuesday"}  # bad: bad rule
        res = self.client.post("/api/import/obligations",
                               files={"file": ("batch.csv", self.make_csv(rows), "text/csv")})
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["imported"], 47)
        self.assertEqual(data["rejected"], 3)
        self.assertEqual(sorted(e["row"] for e in data["errors"]), [6, 21, 35])
        listed = self.client.get("/api/obligations").json()
        self.assertEqual(len(listed), 5 + 47)

    def test_import_mapping_override(self):
        buf = io.StringIO()
        buf.write("Name,Deadline,Frequency,Notice\nWater bill,2026-05-01,monthly,14\n")
        mapping = {"title": "Name", "due_date": "Deadline", "recurrence": "Frequency",
                   "lead_days": "Notice"}
        res = self.client.post(
            "/api/import/obligations",
            files={"file": ("custom.csv", io.BytesIO(buf.getvalue().encode()), "text/csv")},
            data={"mapping_json": json.dumps(mapping)})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["imported"], 1)

    def test_import_preview(self):
        res = self.client.post("/api/import/preview",
                               files={"file": ("p.csv", self.make_csv([{"title": "T"}]),
                                               "text/csv")})
        self.assertEqual(res.status_code, 200)
        self.assertIn("title", res.json()["suggested_mapping"].values())

    def test_import_viewer_rejected(self):
        sign_in(self.client, username="viewer-io", role="viewer")
        try:
            res = self.client.post("/api/import/obligations",
                                   files={"file": ("x.csv", self.make_csv(
                                       [{"title": "T", "due date": "2026-01-01"}]), "text/csv")})
            self.assertEqual(res.status_code, 403)
        finally:
            sign_in_owner(self.client)

    def test_export_ics_parses_with_correct_dtstart_dtend(self):
        res = self.client.get("/api/export/ics", params={"days": 3650})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.headers["content-type"].startswith("text/calendar"))
        text = res.text
        self.assertTrue(text.startswith("BEGIN:VCALENDAR"))
        self.assertIn("VERSION:2.0", text)
        self.assertGreaterEqual(text.count("BEGIN:VEVENT"), 5)
        for block in text.split("BEGIN:VEVENT")[1:]:
            lines = block.splitlines()
            start = next(l for l in lines if l.startswith("DTSTART;VALUE=DATE:")).partition(":")[2]
            end = next(l for l in lines if l.startswith("DTEND;VALUE=DATE:")).partition(":")[2]
            s = date.fromisoformat(f"{start[:4]}-{start[4:6]}-{start[6:]}")
            e = date.fromisoformat(f"{end[:4]}-{end[4:6]}-{end[6:]}")
            self.assertEqual(e, s + timedelta(days=1))

    def test_export_ics_respects_horizon(self):
        self.assertNotIn("BEGIN:VEVENT",
                         self.client.get("/api/export/ics", params={"days": 0}).text)
        self.assertIn("BEGIN:VEVENT",
                      self.client.get("/api/export/ics", params={"days": 3650}).text)

    def test_export_csv_contains_all_obligations(self):
        res = self.client.get("/api/export/csv")
        self.assertEqual(res.status_code, 200)
        parsed = list(_csv.reader(io.StringIO(res.text)))
        self.assertEqual(parsed[0][:3], ["id", "space_id", "title"])
        self.assertGreaterEqual(len(parsed), 6)
        self.assertIn("Car insurance renewal", {r[2] for r in parsed[1:]})

    def test_export_csv_respects_space_scope(self):
        sign_in(self.client, username="staff-io", role="staff", space_id=2)
        try:
            res = self.client.get("/api/export/csv")
            rows = list(_csv.reader(io.StringIO(res.text)))[1:]
            self.assertTrue(rows)
            self.assertTrue(all(r[1] == "2" for r in rows))
        finally:
            sign_in_owner(self.client)


if __name__ == "__main__":
    unittest.main()