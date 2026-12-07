import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.api.server import create_app  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.ports.model import ModelEvent  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


class BlockingModel:
    provider_id = "blocking"
    model_id = "blocking-1"
    model_catalog = [{"providerId": "blocking", "modelId": "blocking-1"}]

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def stream(self, request, cancel=None):
        self.calls += 1
        self.started.set()
        deadline = time.monotonic() + 5
        while not self.release.is_set() and time.monotonic() < deadline:
            if cancel is not None and cancel.cancelled:
                yield ModelEvent("final", finish_reason="cancelled")
                return
            time.sleep(0.01)
        yield ModelEvent("text_delta", text="completed asynchronously")
        yield ModelEvent("usage", usage={"uncachedInput": 1, "cacheRead": 0, "cacheWrite": 0,
                                         "outputTotal": 1, "reasoning": 0,
                                         "reasoningIncludedInOutput": True, "source": "reported"})
        yield ModelEvent("final", finish_reason="stop")


class AsyncApiTests(unittest.TestCase):
    def test_turn_returns_202_while_model_is_blocked_and_dedupes_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = BlockingModel()
            app = Application(tmp, model=model)
            self.addCleanup(app.close)
            book = app.create_book("book")
            session = app.create_session(book_id=book["bookId"])
            api = create_app(app, author_token="author-token")
            payload = {"clientMessageId": "same-turn", "text": "write", "scene": "draft"}
            with TestClient(api) as client:
                started = time.monotonic()
                response = client.post(f"/api/v1/sessions/{session['sessionId']}/turns", json=payload,
                                       headers={"Host": "localhost", "Authorization": "Bearer author-token"})
                elapsed = time.monotonic() - started
                self.assertEqual(202, response.status_code, response.text)
                self.assertLess(elapsed, 1.0)
                accepted = response.json()
                self.assertEqual("queued", accepted["state"])
                self.assertTrue(model.started.wait(2))
                retry = client.post(f"/api/v1/sessions/{session['sessionId']}/turns", json=payload,
                                    headers={"Host": "localhost", "Authorization": "Bearer author-token"})
                self.assertTrue(retry.json()["deduped"])
                self.assertEqual(accepted["runId"], retry.json()["runId"])
                self.assertEqual(1, app.db.scalar("SELECT COUNT(*) FROM runs WHERE session_id=?",
                                                  (session["sessionId"],)))
                model.release.set()
                deadline = time.monotonic() + 5
                while app.store.run(accepted["runId"])["state"] != "completed" and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertEqual("completed", app.store.run(accepted["runId"])["state"])
                message = app.db.one("SELECT response_json FROM messages WHERE session_id=? AND client_message_id='same-turn'",
                                     (session["sessionId"],))
                self.assertIn('"state": "completed"', message["response_json"])
                self.assertEqual(1, model.calls)


if __name__ == "__main__":
    unittest.main()
