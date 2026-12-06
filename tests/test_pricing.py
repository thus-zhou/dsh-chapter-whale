import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.models.ledger import UsageLedger  # noqa: E402
from cw_core.models.pricing import PriceBook, Usage, usage_charge  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.errors import RevisionConflict  # noqa: E402


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = WorkspaceDatabase(Path(self.tmp.name) / "workspace.sqlite3")
        self.clock = FixedClock()
        self.prices = PriceBook(self.db, self.clock)
        self.ledger = UsageLedger(self.db, self.clock, self.prices)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _price(self, **overrides):
        rate = {"currency": "CNY", "input": "2", "output": "8", "cacheRead": "0.5", "cacheWrite": "4"}
        rate.update(overrides)
        return self.prices.upsert(
            "compat", "model-a", expected_rev=self.prices._max_rev("compat", "model-a"), rate=rate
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
        price = self.prices.upsert("compat", "m", expected_rev=0, rate={
            "currency": "CNY", "input": "1", "output": "2", "reasoning": "4"})
        usage = Usage(uncached_input=0, cache_read=None, cache_write=None, output_total=100,
                      reasoning=50, reasoning_included_in_output=False)
        charge = usage_charge(usage, price and self.prices.resolve("compat", "m"))
        # 50*2 + 50*4 = 300 -> 0.0003
        self.assertEqual("0.0003", charge["amount"])

    def test_missing_price_is_unknown_not_zero(self):
        attempt = self.ledger.reserve(logical_call_id="lc1", ordinal=1, scope="workspace", scene="draft",
                                      provider_id="nope", model_id="m", config_rev=1,
                                      effort_requested="auto", effort_effective="medium")
        result = self.ledger.settle(attempt["attemptId"], usage=Usage(1, 0, 0, 1))
        self.assertEqual("unknown", result["charge"]["chargeKind"])
        self.assertIsNone(result["charge"]["amount"])

    def test_duplicate_terminal_callback_settles_once(self):
        self._price()
        attempt = self.ledger.reserve(logical_call_id="lc2", ordinal=1, scope="book", scene="draft",
                                      provider_id="compat", model_id="model-a", config_rev=1,
                                      effort_requested="medium", effort_effective="medium", book_id="bk1")
        first = self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))
        second = self.ledger.settle(attempt["attemptId"], usage=Usage(1000, 0, 0, 100))
        self.assertEqual(first["charge"]["amount"], second["charge"]["amount"])
        count = self.db.scalar("SELECT COUNT(*) FROM charge_entries WHERE attempt_id=?", (attempt["attemptId"],))
        self.assertEqual(1, count)

    def test_revision_conflict_on_stale_write(self):
        self._price()
        with self.assertRaises(RevisionConflict):
            self.prices.upsert("compat", "model-a", expected_rev=0, rate={
                "currency": "CNY", "input": "1", "output": "1"})

    def test_bill_import_is_idempotent_and_billed_wins(self):
        self._price()
        attempt = self.ledger.reserve(logical_call_id="lc3", ordinal=1, scope="book", scene="draft",
                                      provider_id="compat", model_id="model-a", config_rev=1,
                                      effort_requested="medium", effort_effective="medium", book_id="bk1")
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

    def test_cost_query_groups_and_counts_unknown(self):
        self._price()
        a = self.ledger.reserve(logical_call_id="lc4", ordinal=1, scope="book", scene="draft",
                                provider_id="compat", model_id="model-a", config_rev=1,
                                effort_requested="medium", effort_effective="medium", book_id="bk1",
                                chapter_id="ch1")
        self.ledger.settle(a["attemptId"], usage=Usage(800, 100, 100, 200, 50, True))
        b = self.ledger.reserve(logical_call_id="lc5", ordinal=1, scope="book", scene="draft",
                                provider_id="compat", model_id="model-a", config_rev=1,
                                effort_requested="medium", effort_effective="medium", book_id="bk1",
                                chapter_id="ch1")
        self.ledger.settle(b["attemptId"], usage=None, status="failed")
        report = self.ledger.costs(book_id="bk1", group_by="chapter")
        self.assertEqual(1, report["unknownCount"])
        self.assertEqual("ch1", report["groups"][0]["group"])
        self.assertEqual("0.00365", report["groups"][0]["byCurrency"]["CNY"]["rated"])


if __name__ == "__main__":
    unittest.main()
