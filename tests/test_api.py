import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

try:
    from fastapi.testclient import TestClient
except ImportError:  # pragma: no cover
    TestClient = None

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402


@unittest.skipIf(TestClient is None, "fastapi is not installed in this interpreter")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Application(self.tmp.name, clock=FixedClock(), model=FakeModel([{"text": "好的，已记录。"}]))
        from cw_adapters.api.server import create_app

        self.client = TestClient(create_app(self.app, author_token="tok_test"))
        self.client.headers.update({"Authorization": "Bearer tok_test"})
        book = self.client.post("/api/v1/books", json={"title": "测试书"}).json()
        self.book_id = book["bookId"]
        session = self.client.post("/api/v1/sessions", json={"bookId": self.book_id}).json()
        self.session_id = session["sessionId"]

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def test_capabilities_and_books(self):
        caps = self.client.get("/api/v1/capabilities").json()
        self.assertEqual(1, caps["contractMajor"])
        books = self.client.get("/api/v1/books").json()["books"]
        self.assertEqual("测试书", books[0]["title"])

    def test_turn_is_idempotent(self):
        body = {"clientMessageId": "m1", "text": "你好"}
        first = self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json=body)
        self.assertEqual(202, first.status_code)
        second = self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json=body).json()
        self.assertTrue(second.get("deduped"))
        snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
        self.assertEqual(1, len([m for m in snapshot["messages"] if m["role"] == "user"]))

    def test_approval_requires_author_channel(self):
        response = self.client.post("/api/v1/approvals/unknown/decision",
                                    json={"decision": "allow", "nonce": "x"},
                                    headers={"Authorization": "Bearer wrong"})
        self.assertEqual(403, response.status_code)

    def test_every_route_requires_author_token(self):
        anonymous = TestClient(self.client.app)
        self.assertEqual(403, anonymous.get("/api/v1/books").status_code)
        self.assertEqual(403, anonymous.post("/api/v1/books", json={"title": "x"}).status_code)
        self.assertEqual(403, anonymous.get("/api/v1/costs").status_code)
        self.assertEqual(403, anonymous.get(f"/api/v1/sessions/{self.session_id}/snapshot").status_code)
        self.assertEqual(200, anonymous.get("/api/v1/capabilities").status_code)
        self.assertEqual("tok_test", anonymous.get("/api/v1/auth/session").json()["token"])

    def test_host_header_must_be_loopback(self):
        response = self.client.get("/api/v1/books", headers={"Host": "attacker.example"})
        self.assertEqual(403, response.status_code)

    def test_price_upsert_and_costs(self):
        saved = self.client.put("/api/v1/providers/compat/prices", json={
            "modelId": "model-a", "expectedRev": 0, "currency": "CNY", "input": "2", "output": "8"}).json()
        self.assertEqual(1, saved["rev"])
        costs = self.client.get("/api/v1/costs", params={"bookId": self.book_id}).json()
        self.assertEqual("day", costs["groupBy"])

    def test_events_after_turn(self):
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                         json={"clientMessageId": "m2", "text": "写一句"})
        events = self.app.events(self.session_id, 0)
        types = [event["type"] for event in events]
        self.assertIn("run.completed", types)


if __name__ == "__main__":
    unittest.main()
