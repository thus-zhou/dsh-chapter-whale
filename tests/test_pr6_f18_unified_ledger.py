import json
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.errors import BudgetExceeded  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.model import Binding, ModelRequest  # noqa: E402
from integration import costs as legacy_costs  # noqa: E402
from integration.model_gateway import ModelGateway  # noqa: E402
from manager.agent_v1 import GatewayModelPort  # noqa: E402


class UnifiedLedgerF18Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def app(self, model=None, clock=None):
        app = Application(Path(self.tmp.name) / "ws", model=model, clock=clock)
        self.addCleanup(app.close)
        return app

    def test_count_only_with_and_without_monetary_cap(self):
        clock = FixedClock()
        app = self.app(FakeModel([{"text": "ok"}]), clock=clock)
        book = app.create_book("b")
        session = app.create_session(book_id=book["bookId"])

        # Pure call-count cap: countOnly=True reserves 0 amount and enforces maxCalls.
        count_run = app.loop.start_run(
            session_id=session["sessionId"],
            book_id=book["bookId"],
            subject="author:local",
            text="count only",
            budget={"maxCalls": 1, "countOnly": True, "group": "grp-count"},
        )["run"]["runId"]
        first = app.ledger.reserve(
            logical_call_id="lc_count_1",
            ordinal=1,
            scope="book",
            scene="general",
            provider_id="p1",
            model_id="m1",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
            run_id=count_run,
            book_id=book["bookId"],
        )
        self.assertEqual("0", first["budget"]["amount"])
        with self.assertRaises(BudgetExceeded):
            app.ledger.reserve(
                logical_call_id="lc_count_2",
                ordinal=1,
                scope="book",
                scene="general",
                provider_id="p1",
                model_id="m1",
                config_rev=1,
                effort_requested="auto",
                effort_effective="auto",
                run_id=count_run,
                book_id=book["bookId"],
            )

        # Monetary cap + countOnly: conservatively reserves unknownReserveCny.
        cap_run = app.loop.start_run(
            session_id=session["sessionId"],
            book_id=book["bookId"],
            subject="author:local",
            text="cap",
            budget={"maxCny": "1.50", "unknownReserveCny": "1.00", "countOnly": True, "group": "grp-cap"},
        )["run"]["runId"]
        second = app.ledger.reserve(
            logical_call_id="lc_cap_1",
            ordinal=1,
            scope="book",
            scene="general",
            provider_id="p1",
            model_id="m1",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
            run_id=cap_run,
            book_id=book["bookId"],
        )
        self.assertEqual("1.00", second["budget"]["amount"])
        with self.assertRaises(BudgetExceeded):
            app.ledger.reserve(
                logical_call_id="lc_cap_2",
                ordinal=1,
                scope="book",
                scene="general",
                provider_id="p1",
                model_id="m1",
                config_rev=1,
                effort_requested="auto",
                effort_effective="auto",
                run_id=cap_run,
                book_id=book["bookId"],
            )

    def test_stale_reservation_recovery_and_periodic_sweep(self):
        clock = FixedClock()
        app = self.app(FakeModel([{"text": "ok"}]), clock=clock)
        book = app.create_book("b")
        session = app.create_session(book_id=book["bookId"])
        run_id = app.loop.start_run(
            session_id=session["sessionId"],
            book_id=book["bookId"],
            subject="author:local",
            text="stale",
        )["run"]["runId"]
        with app.db.tx():
            app.db.execute("UPDATE runs SET state='running' WHERE run_id=?", (run_id,))

        reserved_at = app.ledger.reserve(
            logical_call_id="lc_stale_res",
            ordinal=1,
            scope="book",
            scene="general",
            provider_id="p1",
            model_id="m1",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
            run_id=run_id,
            book_id=book["bookId"],
        )
        dispatched_at = app.ledger.reserve(
            logical_call_id="lc_stale_disp",
            ordinal=1,
            scope="book",
            scene="general",
            provider_id="p1",
            model_id="m1",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
            run_id=run_id,
            book_id=book["bookId"],
        )
        app.ledger.dispatch(dispatched_at["attemptId"])

        # Not stale yet (under 120m): no rows recovered.
        clock.advance(30 * 60)
        self.assertEqual({"released": 0, "unknown_charge": 0}, app.ledger.recover_stale_reservations())

        # Advance past 120m and trigger periodic _maybe_recover via next reserve().
        clock.advance(100 * 60)
        fresh = app.ledger.reserve(
            logical_call_id="lc_fresh",
            ordinal=1,
            scope="book",
            scene="general",
            provider_id="p1",
            model_id="m1",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
            run_id=run_id,
            book_id=book["bookId"],
        )
        self.assertIsNotNone(fresh["attemptId"])
        self.assertEqual("cancelled", app.ledger.attempt(reserved_at["attemptId"])["status"])
        self.assertEqual(
            "stale_reserved",
            app.db.scalar("SELECT release_reason FROM budget_reservations WHERE attempt_id=?", (reserved_at["attemptId"],)),
        )
        self.assertEqual("unknown_charge", app.ledger.attempt(dispatched_at["attemptId"])["status"])
        self.assertEqual("needs_reconciliation", app.store.run(run_id)["state"])

    def test_ttl_expired_unknown_stays_unreconciled_until_bill_import(self):
        clock = FixedClock()
        app = self.app(FakeModel([{"text": "ok"}]), clock=clock)
        book = app.create_book("b")
        session = app.create_session(book_id=book["bookId"])
        run_id = app.loop.start_run(
            session_id=session["sessionId"],
            book_id=book["bookId"],
            subject="author:local",
            text="ttl",
            budget={"maxCny": "1.00", "reserveCny": "1.00", "group": "grp-ttl"},
        )["run"]["runId"]

        first = app.ledger.reserve(
            logical_call_id="lc_ttl_1",
            ordinal=1,
            scope="book",
            scene="general",
            provider_id="prov-ttl",
            model_id="m1",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
            run_id=run_id,
            book_id=book["bookId"],
        )
        app.ledger.dispatch(first["attemptId"])
        app.ledger.settle(first["attemptId"], usage=None, status="unknown_charge")

        # Advance 16 minutes so TTL expires on next reserve().
        clock.advance(16 * 60)
        second = app.ledger.reserve(
            logical_call_id="lc_ttl_2",
            ordinal=1,
            scope="book",
            scene="general",
            provider_id="prov-ttl",
            model_id="m1",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
            run_id=run_id,
            book_id=book["bookId"],
        )
        self.assertIsNotNone(second["attemptId"])
        row = app.db.one("SELECT state, release_reason FROM budget_reservations WHERE attempt_id=?", (first["attemptId"],))
        self.assertEqual("released", row["state"])
        self.assertEqual("unknown_ttl_expired", row["release_reason"])

        status = app.ledger.budget.status(group="grp-ttl")
        self.assertEqual(1, status["unreconciledUnknown"]["count"])
        self.assertEqual(1, status["unreconciledUnknown"]["expiredUnknownCount"])
        report = app.ledger.costs()
        self.assertEqual(1, report["unreconciledUnknown"]["expiredUnknownCount"])

        # Importing the provider bill clears the unreconciled flag.
        imported = app.ledger.import_bill(
            [
                {
                    "providerId": "prov-ttl",
                    "invoiceId": "inv-1",
                    "lineId": "line-1",
                    "attemptId": first["attemptId"],
                    "amount": "0.42",
                    "currency": "CNY",
                }
            ],
            preview=False,
        )
        self.assertEqual(1, imported["inserted"])
        row_after = app.db.one("SELECT state, release_reason FROM budget_reservations WHERE attempt_id=?", (first["attemptId"],))
        self.assertEqual("settled", row_after["state"])
        self.assertIsNone(row_after["release_reason"])
        self.assertEqual(0, app.ledger.budget.status(group="grp-ttl")["unreconciledUnknown"]["count"])

    def test_import_legacy_costs_is_idempotent_and_reconciles(self):
        app = self.app(FakeModel([{"text": "ok"}]))
        legacy_db = Path(self.tmp.name) / "legacy_costs.db"
        conn = legacy_costs.connection(legacy_db)
        try:
            events = [
                {
                    "id": "ev_rep",
                    "created_at": "2026-12-01T01:00:00+00:00",
                    "project": "/books/demo",
                    "chapter": 1,
                    "stage": "draft",
                    "model": "deepseek-chat",
                    "status": "success",
                    "metering": "reported",
                    "input_tokens": 100,
                    "output_tokens": 50,
                    "cached_tokens": 10,
                    "price": {"currency": "CNY", "input": "1", "output": "2"},
                    "cost": "0.1234",
                    "cost_cny": "0.1234",
                    "operation": "op-1",
                    "provider_id": "prov-legacy",
                },
                {
                    "id": "ev_est",
                    "created_at": "2026-12-01T02:00:00+00:00",
                    "project": "/books/demo",
                    "chapter": 2,
                    "stage": "polish",
                    "model": "gpt-4o",
                    "status": "success",
                    "metering": "estimated",
                    "input_tokens": 200,
                    "output_tokens": 80,
                    "price": {"currency": "USD", "input": "1", "output": "2"},
                    "cost": "0.0500",
                    "cost_cny": "0.3500",
                    "operation": "op-2",
                    "provider_id": "prov-usd",
                },
                {
                    "id": "ev_unk",
                    "created_at": "2026-12-01T03:00:00+00:00",
                    "project": "/books/demo",
                    "chapter": 3,
                    "stage": "review",
                    "model": "unknown-model",
                    "status": "interrupted",
                    "metering": "unknown",
                    "operation": "op-3",
                    "base_url": "https://example.invalid/v1",
                },
            ]
            for ev in events:
                conn.execute(
                    "INSERT INTO usage_events VALUES (?,?,?,?,?,?,?)",
                    (ev["id"], ev["created_at"], ev["project"], ev["chapter"], ev["stage"], ev["model"], json.dumps(ev)),
                )
            budgets = [
                ("rb1", "2026-12-01T01:00:00+00:00", "/books/demo", 1, "draft", "2026-12-01", "reserved", 10, "1.00", 0, "op-1"),
                ("rb2", "2026-12-01T01:05:00+00:00", "/books/demo", 1, "draft", "2026-12-01", "settled", 150, "0.1234", 0, "op-1"),
                ("rb3", "2026-12-01T01:10:00+00:00", "/books/demo", 2, "polish", "2026-12-01", "unknown_charge", 0, "1.00", 1, "op-2"),
                ("rb4", "2026-12-01T01:15:00+00:00", "/books/demo", 3, "review", "2026-12-01", "released", 0, "0", 0, "op-3"),
            ]
            for b in budgets:
                conn.execute("INSERT INTO request_budget VALUES (?,?,?,?,?,?,?,?,?,?,?)", b)
            conn.commit()
        finally:
            conn.close()

        first = app.ledger.import_legacy_costs(legacy_db, book_map={"/books/demo": "bk_demo"})
        self.assertTrue(first["reconciled"])
        self.assertEqual(3, first["importedEvents"])
        self.assertEqual(0, first["skippedDuplicates"])
        self.assertEqual(4, first["importedBudgets"])
        self.assertEqual({"CNY": "0.1234", "USD": "0.05"}, first["importedCostByCurrency"])
        self.assertEqual({"reserved": 1, "settled": 1, "unknown": 1, "released": 1}, first["importedBudgetStates"])

        second = app.ledger.import_legacy_costs(legacy_db, book_map={"/books/demo": "bk_demo"})
        self.assertTrue(second["reconciled"])
        self.assertEqual(0, second["importedEvents"])
        self.assertEqual(3, second["skippedDuplicates"])
        self.assertEqual(0, second["importedBudgets"])
        self.assertEqual(4, second["skippedBudgetDuplicates"])

    def test_gateway_path_has_single_reservation_owner(self):
        app = self.app(FakeModel([{"text": "ok"}]))
        legacy_db = Path(self.tmp.name) / "legacy_gateway.db"
        conn = legacy_costs.connection(legacy_db)
        conn.close()

        class FakeAIService:
            model = "fake-chat"
            retry_count = 0

            async def chat(self, messages, **kwargs):
                # Exercise normal Attempt lifecycle as AIService does.
                attempt = legacy_costs.Attempt("https://api.example.com/v1", self.model, {"messages": messages})
                attempt.observe({"usage": {"prompt_tokens": 12, "completion_tokens": 8}})
                attempt.completed = True
                attempt.finish()
                self.last_usage = {"prompt_tokens": 12, "completion_tokens": 8}
                return "hello from gateway"

        config = {
            "providers": {
                "p1": {
                    "id": "p1",
                    "name": "P1",
                    "protocol": "openai",
                    "base_url": "https://api.example.com/v1",
                    "pricing": {"fake-chat": {"input": "1", "output": "2", "currency": "CNY"}},
                }
            },
            "default_binding": {"provider_id": "p1", "model_id": "fake-chat"},
            "resource_limits": {"requests_per_day": 10, "project_cost_cny": 50},
        }
        gateway = ModelGateway(
            project=str(Path(self.tmp.name) / "proj"),
            config=config,
            service_factory=lambda role, cfg: FakeAIService(),
            db_path=legacy_db,
        )
        port = GatewayModelPort(gateway)
        app.prices.upsert(
            "p1",
            "fake-chat",
            expected_rev=0,
            rate={"currency": "CNY", "input": "1", "output": "2"},
        )
        attempt = app.ledger.reserve(
            logical_call_id="lc_gw_1",
            ordinal=1,
            scope="workspace",
            scene="general",
            provider_id="p1",
            model_id="fake-chat",
            config_rev=1,
            effort_requested="auto",
            effort_effective="auto",
        )
        app.ledger.dispatch(attempt["attemptId"])
        req = ModelRequest(
            binding=Binding("p1", "fake-chat"),
            messages=[{"role": "user", "content": "hi"}],
            logical_call_id="lc_gw_1",
            attempt_id=attempt["attemptId"],
            config_rev=1,
            scene="general",
        )
        events = list(port.stream(req))
        usage_event = next((e for e in events if e.type == "usage"), None)
        self.assertIsNotNone(usage_event)
        app.ledger.settle(attempt["attemptId"], usage=None if usage_event is None else legacy_usage(usage_event.usage))

        # UsageLedger has 1 settled attempt & reservation; legacy costs.db has 0 rows.
        self.assertEqual("settled", app.db.scalar("SELECT state FROM budget_reservations WHERE attempt_id=?", (attempt["attemptId"],)))
        lconn = legacy_costs.connection(legacy_db)
        try:
            self.assertEqual(0, lconn.execute("SELECT COUNT(*) FROM request_budget").fetchone()[0])
            self.assertEqual(0, lconn.execute("SELECT COUNT(*) FROM usage_events").fetchone()[0])
        finally:
            lconn.close()

    def test_costs_sql_totals_matches_full_aggregation_at_scale(self):
        from cw_core.models.pricing import Usage

        clock = FixedClock()
        app = self.app(FakeModel([{"text": "ok"}]), clock=clock)
        app.prices.upsert("p1", "m1", expected_rev=0, rate={"currency": "CNY", "input": "1", "output": "2"})
        app.prices.upsert("p2", "m2", expected_rev=0, rate={"currency": "USD", "input": "2", "output": "4"})

        # Create 600 attempts across scenes, currencies, refunds, and unknowns.
        for i in range(600):
            if i % 5 == 0:
                provider_id, model_id = "p2", "m2"
                usage = Usage(uncached_input=1000, cache_read=0, cache_write=0, output_total=500)
            elif i % 7 == 0:
                provider_id, model_id = "p1", "m1"
                usage = None
            else:
                provider_id, model_id = "p1", "m1"
                usage = Usage(uncached_input=2000, cache_read=0, cache_write=0, output_total=1000)
            att = app.ledger.reserve(
                logical_call_id=f"lc_scale_{i}",
                ordinal=1,
                scope="workspace",
                scene="draft" if i % 2 == 0 else "polish",
                provider_id=provider_id,
                model_id=model_id,
                config_rev=1,
                effort_requested="auto",
                effort_effective="auto",
            )
            app.ledger.dispatch(att["attemptId"])
            app.ledger.settle(
                att["attemptId"],
                usage=usage,
                status="success" if usage is not None else "unknown_charge",
            )
            if i % 15 == 0 and usage is not None:
                cur = "USD" if provider_id == "p2" else "CNY"
                app.ledger.import_bill(
                    [
                        {
                            "providerId": provider_id,
                            "invoiceId": f"inv-{i}",
                            "lineId": "l1",
                            "attemptId": att["attemptId"],
                            "amount": "0.50",
                            "currency": cur,
                        },
                        {
                            "providerId": provider_id,
                            "invoiceId": f"inv-{i}",
                            "lineId": "l2",
                            "attemptId": att["attemptId"],
                            "amount": "-0.10",
                            "currency": cur,
                            "refundOfLineId": "l1",
                        },
                    ],
                    preview=False,
                )

        paged = app.ledger.costs(group_by="scene", limit=50)
        self.assertTrue(paged["truncated"])
        self.assertTrue(paged["totalsComplete"])
        full = app.ledger.costs(group_by="scene", limit=1000)
        self.assertFalse(full["truncated"])
        self.assertEqual(full["totals"], paged["totals"])
        self.assertEqual(full["unknownCount"], paged["unknownCount"])


def legacy_usage(payload):
    from cw_core.models.metered import _usage

    return _usage(payload)


if __name__ == "__main__":
    unittest.main()
