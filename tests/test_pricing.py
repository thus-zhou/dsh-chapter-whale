import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.agent.loop import AgentLoop  # noqa: E402
from cw_core.agent.registry import ToolRegistry  # noqa: E402
from cw_core.agent.steps import RunStore  # noqa: E402
from cw_core.errors import BudgetExceeded, Invalid, RevisionConflict  # noqa: E402
from cw_core.models.ledger import UsageLedger  # noqa: E402
from cw_core.models.metered import MeteredModel, TOOL_SCOPE  # noqa: E402
from cw_core.models.pricing import PriceBook, Usage, usage_charge  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.model import Binding, ModelRequest  # noqa: E402
from cw_core.sessions.journal import SessionJournal  # noqa: E402


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "workspace.sqlite3"
        self.db = WorkspaceDatabase(self.path)
        self.clock = FixedClock()
        self.prices = PriceBook(self.db, self.clock)
        self.ledger = UsageLedger(self.db, self.clock, self.prices)
        self.runs = RunStore(self.db, self.clock)

    def tearDown(self):
        self.db.close()

    def _price(self, **overrides):
        rate = {"currency": "CNY", "input": "2", "output": "8", "cacheRead": "0.5", "cacheWrite": "4"}
        rate.update(overrides)
        return self.prices.upsert(
            "compat", "model-a", expected_rev=self.prices._max_rev("compat", "model-a"), rate=rate
        )

    def _attempt(self, *, run_id="", book_id="bk1", provider="compat", model="model-a", chapter_id="ch1"):
        return self.ledger.reserve(
            logical_call_id=f"lc-{self.db.scalar('SELECT COUNT(*) FROM model_attempts')}",
            ordinal=1, scope="book", scene="draft", provider_id=provider, model_id=model,
            config_rev=1, effort_requested="medium", effort_effective="medium",
            run_id=run_id, book_id=book_id, chapter_id=chapter_id,
        )

    def test_first_price_without_history_and_exact_math(self):
        saved = self._price()
        self.assertEqual(1, saved["rev"])
        price = self.prices.resolve("compat", "model-a")
        usage = Usage(uncached_input=800, cache_read=100, cache_write=100, output_total=200,
                      reasoning=50, reasoning_included_in_output=True)
        charge = usage_charge(usage, price)
        self.assertEqual("rated", charge["chargeKind"])
        self.assertEqual("0.00365", charge["amount"])
        self.assertEqual("CNY", charge["currency"])

    def test_separate_reasoning_bucket(self):
        self.prices.upsert("compat", "m", expected_rev=0, rate={
            "currency": "CNY", "input": "1", "output": "2", "reasoning": "4"})
        usage = Usage(uncached_input=0, cache_read=None, cache_write=None, output_total=100,
                      reasoning=50, reasoning_included_in_output=False)
        charge = usage_charge(usage, self.prices.resolve("compat", "m"))
        # 50*2 + 50*4 = 300 -> 0.0003
        self.assertEqual("0.0003", charge["amount"])

    def test_unknown_reasoning_inclusion_rates_output_instead_of_discarding_it(self):
        self.prices.upsert("compat", "m", expected_rev=0, rate={
            "currency": "CNY", "input": "2", "output": "8", "cacheRead": "0.5"})
        usage = Usage(800, 200, None, 100, 40, None)
        charge = usage_charge(usage, self.prices.resolve("compat", "m"))
        self.assertEqual("rated", charge["chargeKind"])
        self.assertEqual("0.0025", charge["amount"])

    def test_usage_rejects_negative_non_integer_and_contradictory_counts(self):
        price = self.prices.upsert("compat", "m", expected_rev=0, rate={
            "currency": "CNY", "input": "1", "output": "2", "reasoning": "4"})
        resolved = self.prices.resolve("compat", "m")
        for usage in (
            Usage(1, 0, 0, 100, -5, False),
            Usage(1, 0, 0, 100, 200, True),
            Usage(1.5, 0, 0, 100, 0, True),
            Usage(1, 0, 0, -1, 0, True),
        ):
            with self.assertRaises(Invalid):
                usage_charge(usage, resolved)
        self.assertEqual("1", str(price["rev"]))

    def test_missing_price_is_unknown_not_zero(self):
        attempt = self._attempt(provider="nope", model="m")
        result = self.ledger.settle(attempt["attemptId"], usage=Usage(1, 0, 0, 1))
        self.assertEqual("unknown", result["charge"]["chargeKind"])
        self.assertIsNone(result["charge"]["amount"])

    def test_duplicate_terminal_callback_settles_once(self):
        self._price()
        attempt = self._attempt()
        first = self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))
        second = self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))
        self.assertEqual(first["charge"]["amount"], second["charge"]["amount"])
        count = self.db.scalar("SELECT COUNT(*) FROM charge_entries WHERE attempt_id=?", (attempt["attemptId"],))
        self.assertEqual(1, count)

    def test_concurrent_settle_appends_one_charge(self):
        self._price()
        attempt = self._attempt()
        barrier = threading.Barrier(2)

        def run():
            barrier.wait()
            self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        count = self.db.scalar("SELECT COUNT(*) FROM charge_entries WHERE attempt_id=?",
                               (attempt["attemptId"],))
        self.assertEqual(1, count)

    def test_settle_uses_reserved_price_id_not_a_later_re_resolve(self):
        self.prices.upsert("compat", "m", expected_rev=0, rate={
            "currency": "CNY", "input": "1", "output": "1",
            "effectiveFromUtc": "2025-01-01T00:00:00Z"})
        attempt = self._attempt(model="m")
        reserved = self.db.one("SELECT price_id, started_utc FROM model_attempts WHERE attempt_id=?",
                               (attempt["attemptId"],))
        # A correction that becomes effective exactly at the attempt start would
        # win a time-based resolve; settlement must stay on the reserved row.
        self.prices.upsert("compat", "m", expected_rev=1, rate={
            "currency": "CNY", "input": "100", "output": "100",
            "effectiveFromUtc": reserved["started_utc"]})
        result = self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))
        self.assertEqual("rated", result["charge"]["chargeKind"])
        self.assertEqual("0.0011", result["charge"]["amount"])
        self.assertEqual(reserved["price_id"], result["charges"][0]["priceId"])
        self.assertFalse(result["priceWindowValid"])

    def test_revision_conflict_on_stale_write(self):
        self._price()
        with self.assertRaises(RevisionConflict):
            self.prices.upsert("compat", "model-a", expected_rev=0, rate={
                "currency": "CNY", "input": "1", "output": "1"})

    def test_price_rejects_non_finite_huge_and_over_precise_rates(self):
        for bad in ("Infinity", "-Infinity", "NaN", "1e999999", "0.1234567890123"):
            with self.assertRaises(Invalid, msg=bad):
                self.prices.upsert("compat", "bad", expected_rev=0, rate={
                    "currency": "CNY", "input": bad, "output": "1"})
        self.assertEqual(0, self.db.scalar("SELECT COUNT(*) FROM price_versions"))

    def test_price_rejects_unparsable_and_non_increasing_effective_from(self):
        self.prices.upsert("compat", "m", expected_rev=0, rate={
            "currency": "CNY", "input": "1", "output": "1",
            "effectiveFromUtc": "2025-01-01T00:00:00Z"})
        with self.assertRaises(Invalid):
            self.prices.upsert("compat", "m", expected_rev=1, rate={
                "currency": "CNY", "input": "1", "output": "1", "effectiveFromUtc": "zzz"})
        with self.assertRaises(Invalid):
            self.prices.upsert("compat", "m", expected_rev=1, rate={
                "currency": "CNY", "input": "1", "output": "1",
                "effectiveFromUtc": "2024-12-31T00:00:00Z"})
        self.assertEqual(1, self.db.scalar("SELECT COUNT(*) FROM price_versions"))

    def test_close_leaves_future_version_untouched_and_records_a_revision(self):
        self.prices.upsert("compat", "m", expected_rev=0, rate={
            "currency": "CNY", "input": "1", "output": "1",
            "effectiveFromUtc": "2025-01-01T00:00:00Z"})
        self.prices.upsert("compat", "m", expected_rev=1, rate={
            "currency": "CNY", "input": "3", "output": "3",
            "effectiveFromUtc": "2027-01-01T00:00:00Z"})
        closed = self.prices.close("compat", "m", expected_rev=2)
        self.assertEqual(3, closed["rev"])
        rows = self.db.query("SELECT * FROM price_versions ORDER BY effective_from_utc")
        self.assertEqual("2026-01-01T00:00:00.000000Z", rows[0]["effective_to_utc"])
        self.assertIsNone(rows[1]["effective_to_utc"])
        self.assertIsNone(self.prices.resolve("compat", "m"))
        future = self.prices.resolve("compat", "m", "2027-06-01T00:00:00Z")
        self.assertIsNotNone(future)
        self.assertEqual("3", future.input)

    def test_concurrent_price_upserts_do_not_create_duplicate_revisions(self):
        other = WorkspaceDatabase(self.path)
        self.addCleanup(other.close)
        barrier = threading.Barrier(2)
        results = {}

        def writer(name, db):
            book = PriceBook(db, self.clock)
            barrier.wait()
            try:
                results[name] = book.upsert("compat", "race", expected_rev=0, rate={
                    "currency": "CNY", "input": "1", "output": "1",
                    "effectiveFromUtc": f"2025-0{1 if name == 'a' else 2}-01T00:00:00Z"})
            except RevisionConflict as exc:
                results[name] = exc

        threads = [threading.Thread(target=writer, args=(name, db))
                   for name, db in (("a", self.db), ("b", other))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(1, sum(isinstance(value, RevisionConflict) for value in results.values()))
        self.assertEqual(1, self.db.scalar("SELECT COUNT(*) FROM price_versions WHERE provider_id='compat'"
                                           " AND model_id='race' AND rev=1"))

    def test_bill_import_is_idempotent_and_billed_wins(self):
        self._price()
        attempt = self._attempt()
        self.ledger.settle(attempt["attemptId"], usage=Usage(800, 100, 100, 200, 50, True),
                           provider_request_id="req1")
        rows = [{"providerId": "compat", "invoiceId": "inv1", "lineId": "l1", "amount": "0.00350",
                 "currency": "CNY", "attemptId": attempt["attemptId"]}]
        first = self.ledger.import_bill(rows, preview=False)
        second = self.ledger.import_bill(rows, preview=False)
        self.assertEqual(1, first["inserted"])
        self.assertEqual(1, second["duplicates"])
        latest = self.ledger.attempt(attempt["attemptId"])["charge"]
        self.assertEqual("billed", latest["chargeKind"])
        self.assertEqual("0.00350", latest["amount"])

    def test_bill_preview_counts_duplicates_within_the_same_batch(self):
        rows = [
            {"providerId": "compat", "invoiceId": "i", "lineId": "l", "amount": "1.00", "currency": "CNY"},
            {"providerId": "compat", "invoiceId": "i", "lineId": "l", "amount": "1.00", "currency": "CNY"},
        ]
        preview = self.ledger.import_bill(rows, preview=True)
        commit = self.ledger.import_bill(rows, preview=False)
        self.assertEqual((1, 1), (preview["inserted"], preview["duplicates"]))
        self.assertEqual((1, 1), (commit["inserted"], commit["duplicates"]))

    def test_bill_import_rejects_bad_amounts_and_cross_provider_matches(self):
        self._price()
        attempt = self._attempt()
        for bad in ("not-a-number", "Infinity", "NaN"):
            with self.assertRaises(Invalid, msg=bad):
                self.ledger.import_bill([{
                    "providerId": "compat", "invoiceId": "i", "lineId": f"l-{bad}",
                    "amount": bad, "currency": "CNY", "attemptId": attempt["attemptId"],
                }], preview=False)
        with self.assertRaises(Invalid):
            self.ledger.import_bill([{
                "providerId": "other", "invoiceId": "i", "lineId": "l2",
                "amount": "1.00", "currency": "CNY", "attemptId": attempt["attemptId"],
            }], preview=False)
        with self.assertRaises(Invalid):
            self.ledger.import_bill([{
                "providerId": "compat", "invoiceId": "i", "lineId": "l3",
                "amount": "1.00", "currency": "USD", "attemptId": attempt["attemptId"],
            }], preview=False)
        missing = self.ledger.import_bill([{
            "providerId": "compat", "invoiceId": "i", "lineId": "l4",
            "amount": "1.00", "currency": "CNY", "attemptId": "at_missing",
        }], preview=False)
        self.assertEqual(1, missing["unmatched"])
        self.assertEqual(1, self.db.scalar("SELECT COUNT(*) FROM bill_lines WHERE matching_attempt_id IS NULL"))
        report = self.ledger.costs(book_id="bk1")
        self.assertEqual(1, report["pendingAttribution"]["count"])

    def test_costs_keep_gross_and_refund_separate(self):
        self._price()
        attempt = self._attempt()
        self.ledger.settle(attempt["attemptId"], usage=Usage(800, 100, 100, 200, 50, True))
        self.ledger.import_bill([{
            "providerId": "compat", "invoiceId": "i", "lineId": "l1", "amount": "1.00",
            "currency": "CNY", "attemptId": attempt["attemptId"],
        }], preview=False)
        self.ledger.import_bill([{
            "providerId": "compat", "invoiceId": "i", "lineId": "l2", "amount": "-1.00",
            "currency": "CNY", "attemptId": attempt["attemptId"], "refundOfLineId": "l1",
        }], preview=False)
        entries = self.ledger.attempt(attempt["attemptId"])["charges"]
        self.assertEqual(["rated", "billed", "billed"], [entry["chargeKind"] for entry in entries])
        self.assertEqual("refund", entries[-1]["adjustment"])
        report = self.ledger.costs(book_id="bk1", group_by="book")
        money = report["groups"][0]["byCurrency"]["CNY"]
        self.assertEqual("0.00", money["billed"])
        self.assertEqual("1.00", money["billedGross"])
        self.assertEqual("1.00", money["refund"])
        self.assertEqual("0.00365", money["rated"])

    def test_costs_cursor_pages_through_all_attempts(self):
        self._price()
        for _ in range(25):
            attempt = self._attempt()
            self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))
        cursor = None
        pages = 0
        total = 0
        while True:
            report = self.ledger.costs(book_id="bk1", group_by="book", limit=10, cursor=cursor)
            pages += 1
            for group in report["groups"]:
                total += group["byCurrency"]["CNY"]["count"]
            cursor = report["nextCursor"]
            if cursor is None:
                break
        self.assertEqual(3, pages)
        self.assertEqual(25, total)

    def test_budget_blocks_reservation_before_any_attempt(self):
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                   budget={"maxCny": "0", "maxCalls": 0})
        with self.assertRaises(BudgetExceeded):
            self._attempt(run_id=run["runId"])
        self.assertEqual(0, self.db.scalar("SELECT COUNT(*) FROM model_attempts"))
        self.assertEqual(0, self.db.scalar("SELECT COUNT(*) FROM budget_reservations"))

    def test_budget_call_limit_and_enforce_helper(self):
        self._price()
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                   budget={"maxCalls": 1, "maxCny": "200"})
        first = self._attempt(run_id=run["runId"])
        self.assertIsNotNone(first["attemptId"])
        with self.assertRaises(BudgetExceeded):
            self._attempt(run_id=run["runId"])
        fresh = self.runs.create_run(session_id="s2", book_id="bk1", subject="author:local")
        with self.assertRaises(BudgetExceeded):
            self.ledger.enforce_budget(fresh["runId"], {"maxCny": "0.5"}, {"amount": "0.6", "currency": "CNY"})
        self.assertTrue(self.ledger.enforce_budget(fresh["runId"], {"maxCny": "0.5"},
                                                   {"amount": "0.4", "currency": "CNY"})["ok"])

    def test_budget_rejects_invalid_values_and_wrong_currency(self):
        bad_run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                       budget={"maxCny": "-1"})
        with self.assertRaises(Invalid):
            self._attempt(run_id=bad_run["runId"])
        bad_calls = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                         budget={"maxCalls": 1.5})
        with self.assertRaises(Invalid):
            self._attempt(run_id=bad_calls["runId"])
        self.prices.upsert("usd-provider", "usd-model", expected_rev=0, rate={
            "currency": "USD", "input": "1", "output": "1"})
        usd_run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                       budget={"maxCny": "10"})
        with self.assertRaises(BudgetExceeded) as caught:
            self._attempt(run_id=usd_run["runId"], provider="usd-provider", model="usd-model")
        self.assertEqual("currency_mismatch", caught.exception.details["reason"])

    def test_daily_budget_cap_is_enforced(self):
        self._price()
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                   budget={"dailyCny": "0"})
        with self.assertRaises(BudgetExceeded) as caught:
            self._attempt(run_id=run["runId"])
        self.assertEqual("dailyCny", caught.exception.details["limit"])

    def test_module_level_enforce_budget_helper_delegates(self):
        from cw_core.models.budget import enforce_budget

        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local")
        self.assertTrue(enforce_budget(run["runId"], {"maxCny": "1"}, {"amount": "0.5",
                                                                       "currency": "CNY"},
                                       ledger=self.ledger)["ok"])

    def test_agent_loop_stops_before_the_model_when_budget_is_zero(self):
        journal = SessionJournal(self.db, "ws-1", self.clock)
        session = journal.create_session(book_id="bk1")
        model = FakeModel([{"text": "should not run"}])
        loop = AgentLoop(model=model, tools=ToolRegistry(), policy=None, journal=journal,
                         store=self.runs, clock=self.clock, ledger=self.ledger,
                         default_binding=Binding("compat", "model-a"))
        started = loop.start_run(session_id=session["sessionId"], book_id="bk1", subject="author:local",
                                 text="zero budget", client_message_id="cm-zero",
                                 budget={"maxCny": "0", "maxCalls": 0})
        with self.assertRaises(BudgetExceeded):
            loop.execute(started["run"]["runId"], user_text="zero budget",
                         scope={"workspaceId": "ws-1", "bookId": "bk1"})
        self.assertEqual([], model.requests)
        self.assertEqual(0, self.db.scalar("SELECT COUNT(*) FROM model_attempts"))
        self.assertEqual(0, self.db.scalar("SELECT COUNT(*) FROM charge_entries"))

    def test_settle_updates_budget_reservation_to_actual_amount(self):
        self._price()
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                   budget={"maxCny": "200"})
        attempt = self._attempt(run_id=run["runId"])
        self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))
        row = self.db.one("SELECT * FROM budget_reservations WHERE attempt_id=?", (attempt["attemptId"],))
        self.assertEqual("settled", row["state"])
        self.assertEqual("0.0028", row["amount"])
        status = self.ledger.budget.status(run_id=run["runId"])
        self.assertEqual("0.0028", status["byCurrency"]["CNY"]["settled"])

    def test_metered_model_charges_a_nested_tool_call(self):
        self._price()
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                   budget={"maxCny": "200"})
        metered = MeteredModel(FakeModel([{"text": "嵌套草稿"}]), self.ledger)
        token = TOOL_SCOPE.set({"runId": run["runId"], "stepId": "stp_nested", "bookId": "bk1"})
        try:
            events = list(metered.stream(ModelRequest(
                binding=Binding("compat", "model-a"), messages=[{"role": "user", "content": "写"}],
            )))
        finally:
            TOOL_SCOPE.reset(token)
        self.assertTrue(any(event.type == "usage" for event in events))
        attempts = self.db.query(
            "SELECT * FROM model_attempts WHERE run_id=? AND step_id='stp_nested'", (run["runId"],)
        )
        self.assertEqual(1, len(attempts))
        self.assertEqual("success", attempts[0]["status"])

    def test_unknown_failure_holds_the_reservation_conservatively(self):
        self._price()
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local",
                                   budget={"maxCny": "200"})
        attempt = self._attempt(run_id=run["runId"])
        self.ledger.settle(attempt["attemptId"], usage=None, status="failed")
        row = self.db.one("SELECT * FROM budget_reservations WHERE attempt_id=?", (attempt["attemptId"],))
        self.assertEqual("unknown", row["state"])
        self.assertGreaterEqual(float(row["amount"]), 1.0)

    def test_late_duplicate_failure_does_not_hide_a_billed_charge(self):
        self._price()
        attempt = self._attempt()
        self.ledger.settle(attempt["attemptId"], usage=None, status="failed")
        self.ledger.import_bill([{
            "providerId": "compat", "invoiceId": "i", "lineId": "l1", "amount": "0.50",
            "currency": "CNY", "attemptId": attempt["attemptId"],
        }], preview=False)
        before = len(self.ledger.attempt(attempt["attemptId"])["charges"])
        self.ledger.settle(attempt["attemptId"], usage=None, status="failed")
        after = self.ledger.attempt(attempt["attemptId"])
        self.assertEqual(before, len(after["charges"]))
        report = self.ledger.costs(book_id="bk1", group_by="book")
        self.assertEqual(0, report["unknownCount"])
        self.assertEqual("0.50", report["groups"][0]["byCurrency"]["CNY"]["billed"])

    def test_recovery_releases_reserved_but_never_dispatched_attempts(self):
        self._price()
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local")
        self.db.execute("UPDATE runs SET state='running' WHERE run_id=?", (run["runId"],))
        attempt = self._attempt(run_id=run["runId"])
        recovered = self.ledger.recover_interrupted(run_id=run["runId"])
        self.assertEqual(1, len(recovered))
        current = self.ledger.attempt(attempt["attemptId"])
        self.assertEqual("cancelled", current["status"])
        self.assertIsNone(current["charge"])
        reservation = self.db.one("SELECT state FROM budget_reservations WHERE attempt_id=?",
                                  (attempt["attemptId"],))
        self.assertEqual("released", reservation["state"])

    def test_interrupted_attempt_recovery_records_unknown_charge(self):
        self._price()
        run = self.runs.create_run(session_id="s1", book_id="bk1", subject="author:local")
        self.db.execute("UPDATE runs SET state='running' WHERE run_id=?", (run["runId"],))
        attempt = self._attempt(run_id=run["runId"])
        self.ledger.dispatch(attempt["attemptId"])
        recovered = self.ledger.recover_interrupted(run_id=run["runId"])
        self.assertEqual(1, len(recovered))
        current = self.ledger.attempt(attempt["attemptId"])
        self.assertEqual("unknown_charge", current["status"])
        self.assertEqual("unknown", current["charge"]["chargeKind"])
        self.assertEqual("needs_reconciliation",
                         self.db.scalar("SELECT state FROM runs WHERE run_id=?", (run["runId"],)))

    def test_cost_query_groups_and_counts_unknown(self):
        self._price()
        a = self._attempt()
        self.ledger.settle(a["attemptId"], usage=Usage(800, 100, 100, 200, 50, True))
        b = self._attempt()
        self.ledger.settle(b["attemptId"], usage=None, status="failed")
        report = self.ledger.costs(book_id="bk1", group_by="chapter")
        self.assertEqual(1, report["unknownCount"])
        self.assertEqual("ch1", report["groups"][0]["group"])
        self.assertEqual("0.00365", report["groups"][0]["byCurrency"]["CNY"]["rated"])


if __name__ == "__main__":
    unittest.main()
