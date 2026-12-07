import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.models.metered import MeteredModel, TOOL_SCOPE  # noqa: E402
from cw_core.models.pricing import Usage  # noqa: E402
from cw_core.ports.model import Binding, ModelEvent, ModelRequest  # noqa: E402


class NoUsageModel:
    provider_id = "fake"
    model_id = "fake-1"

    def stream(self, request, cancel=None):
        yield ModelEvent("text_delta", text="completed without usage")
        yield ModelEvent("final", finish_reason="stop")


class RuntimeWave2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, model=None):
        application = Application(self.tmp.name, model=model)
        self.addCleanup(application.close)
        return application

    def test_model_request_and_ledger_share_one_logical_call_id(self):
        model = FakeModel([{"text": "done"}])
        app = self.app(model)
        book = app.create_book("book")
        session = app.create_session(book_id=book["bookId"])
        result = app.submit_turn(session["sessionId"], "write", client_message_id="turn-stable-id")
        self.assertEqual("completed", result["state"])
        attempt = app.db.one("SELECT logical_call_id FROM model_attempts WHERE run_id=?", (result["runId"],))
        self.assertIsNotNone(attempt)
        self.assertTrue(attempt["logical_call_id"])
        self.assertEqual(attempt["logical_call_id"], model.requests[0].logical_call_id)

    def test_tool_model_success_without_usage_is_unknown_not_transport_failure(self):
        app = self.app()
        metered = MeteredModel(NoUsageModel(), app.ledger)
        marker = TOOL_SCOPE.set({"runId": "", "stepId": "call-no-usage", "bookId": None})
        try:
            events = list(metered.stream(ModelRequest(binding=Binding("fake", "fake-1"),
                                                      messages=[{"role": "user", "content": "ping"}])))
        finally:
            TOOL_SCOPE.reset(marker)
        self.assertEqual("completed without usage", "".join(event.text for event in events))
        attempt_id = app.db.scalar("SELECT attempt_id FROM model_attempts WHERE step_id='call-no-usage'")
        self.assertIsNotNone(attempt_id)
        attempt = app.ledger.attempt(attempt_id)
        self.assertEqual("unknown_charge", attempt["status"])
        self.assertEqual("unknown", attempt["charge"]["chargeKind"])

    def test_run_recovery_releases_never_dispatched_model_reservation(self):
        app = self.app(FakeModel([{"text": "unused"}]))
        book = app.create_book("book")
        session = app.create_session(book_id=book["bookId"])
        started = app.loop.start_run(
            session_id=session["sessionId"], book_id=book["bookId"], subject="author:local",
            text="recover", client_message_id="turn-recover-attempt",
        )
        run_id = started["run"]["runId"]
        app.store.transition(run_id, "running")
        attempt = app.ledger.reserve(
            logical_call_id="lc-recovery", ordinal=1, scope="book", scene="general",
            provider_id="fake", model_id="fake-1", config_rev=0,
            effort_requested="medium", effort_effective="medium", run_id=run_id,
            step_id="step-recovery", book_id=book["bookId"],
        )
        recovered = app.loop.recover(run_id)
        self.assertEqual("cancelled", app.ledger.attempt(attempt["attemptId"])["status"])
        self.assertIn("modelAttempts", recovered)
        reservation = app.db.one("SELECT state FROM budget_reservations WHERE attempt_id=?",
                                 (attempt["attemptId"],))
        self.assertEqual("released", reservation["state"])

    def test_cost_totals_cover_all_filtered_attempts_not_only_the_page(self):
        app = self.app()
        app.prices.upsert("compat", "model-a", expected_rev=0,
                          rate={"currency": "CNY", "input": "1", "output": "1"})
        for index in range(2):
            attempt = app.ledger.reserve(
                logical_call_id=f"lc-cost-{index}", ordinal=1, scope="book", scene="draft",
                provider_id="compat", model_id="model-a", config_rev=1,
                effort_requested="medium", effort_effective="medium", run_id="",
                step_id=f"step-{index}", book_id="bk-cost",
            )
            app.ledger.dispatch(attempt["attemptId"])
            app.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 1000, 0, True))
        report = app.ledger.costs(book_id="bk-cost", group_by="book", limit=1)
        self.assertTrue(report["truncated"])
        self.assertTrue(report["totalsComplete"])
        self.assertEqual(2, report["totals"][0]["byCurrency"]["CNY"]["count"])
        self.assertEqual(1, report["groups"][0]["byCurrency"]["CNY"]["count"])


if __name__ == "__main__":
    unittest.main()
