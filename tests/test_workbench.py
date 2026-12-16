import json
from pathlib import Path
import re
import tempfile
import unittest

from fastapi.testclient import TestClient

from payout_rehearsal.adapters.engine import EngineError, LocalEngine
from payout_rehearsal.adapters.storage import SQLiteRuns
from payout_rehearsal.application import RunStatus, read_input, run_dataset
from payout_rehearsal.presentation.web import create_app

from test_reference import FIXTURE
from test_transport import BINARY


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = SQLiteRuns(Path(temp.name) / "runs.sqlite3")
        self.engine = LocalEngine(BINARY).__enter__()
        self.addCleanup(self.engine.close)

    def test_browser_run_trace_and_downloads(self):
        client = TestClient(create_app(self.engine, self.store, FIXTURE), base_url="http://127.0.0.1")
        index = client.get("/")
        self.assertIn("Run synthetic scenario", index.text)
        self.assertEqual(client.post("/runs", data={"csrf": "wrong"}).status_code, 403)
        token = re.search(r'name="csrf" value="([^"]+)"', index.text)[1]
        run = client.post("/runs", data={"csrf": token}, follow_redirects=False)
        self.assertEqual(run.status_code, 303)
        url = run.headers["location"]
        page = client.get(url)
        self.assertEqual(page.status_code, 200)
        for value in ("Confirmed discrepancy", "1,200.00 RUB", "Provider switch"):
            self.assertIn(value, page.text)
        self.assertIn("settle-b", client.get(url + "/findings/1").text)
        self.assertEqual(client.get(url + "/findings/0").status_code, 404)
        self.assertIn("late-settlement-demo-v1", client.get("/").text)
        payload = client.get(url + "/report.json").json()["report"]
        self.assertEqual(payload["status"], RunStatus.DISCREPANCY.value)
        self.assertIn("120000,RUB,candidate/intent-001", client.get(url + "/findings.csv").text)
        self.assertEqual(len(self.store.recent()), 1)

    def test_invalid_input_leaves_history_empty(self):
        with self.assertRaises(EngineError):
            run_dataset(self.engine, self.store, '{"spec":{"unknown":true}}')
        self.assertEqual(self.store.recent(), [])

    def test_run_id_is_independent_of_fingerprint(self):
        text = read_input(FIXTURE)
        first = run_dataset(self.engine, self.store, text)
        modified = json.loads(text)
        modified["requestId"] = "another-external-id"
        second = run_dataset(self.engine, self.store, json.dumps(modified))
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(first.report.fingerprint, second.report.fingerprint)
        self.assertEqual(first, self.store.get(first.id))
