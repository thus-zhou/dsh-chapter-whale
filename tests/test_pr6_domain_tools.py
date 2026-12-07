import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

from cw_adapters.fanqie.transport import FixtureTransport
from cw_app.bootstrap import Application
from cw_core.agent.registry import ToolContext
from cw_core.errors import Conflict, Forbidden, IdempotencyConflict, Invalid, RevisionConflict
from cw_core.models.metered import TOOL_SCOPE
from cw_core.ports.clock import FixedClock
from cw_core.ports.host import HostPolicy
from cw_domain.books.store import BookStore, MIGRATIONS
from cw_domain.quality.gates import QualityGate
from tests.test_journey import RouteModel


class PingModel(RouteModel):
    report_usage = True

    def stream(self, request, cancel=None):
        for event in super().stream(request, cancel):
            if event.type != "usage" or self.report_usage:
                yield event


class DomainToolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clock = FixedClock()
        self.model = PingModel([])
        self.transport = FixtureTransport()
        self.app = Application(tmp.name, clock=self.clock, model=self.model, fanqie=self.transport,
                               host_policy=HostPolicy(maxRisk=3, allowedRoots=(tmp.name,)))
        self.addCleanup(self.app.close)
        self.book = self.app.create_book("Test")["bookId"]
        self.store = self.app.open_book(self.book)
        self.ctx = ToolContext(self.app.workspace_id, self.book, "session", "run",
                               {"workspaceId": self.app.workspace_id, "bookId": self.book},
                               self.clock, services=self.app.services, op_id="tool-op")

    def call(self, name, args, ctx=None):
        self.app.tools.validate_args(name, args)
        return self.app.tools.get(name)(args, ctx or self.ctx)

    def test_epoch_is_independent_of_current_version(self):
        ch = self.store.add_chapter(number=1, title="one", text="original")
        with self.assertRaises(RevisionConflict):
            self.call("chapter.commit", {"chapterId": ch["chapterId"], "expectedVersionId": ch["currentVersionId"],
                                         "draftEpoch": ch["draftEpoch"] - 1, "text": "stale"})
        self.assertEqual(ch, self.store.chapter(ch["chapterId"]))

    def test_existing_v1_chapter_migrates_without_losing_data(self):
        root = self.app.root / "legacy"
        data = root / ".chapterwhale"
        data.mkdir(parents=True)
        conn = sqlite3.connect(data / "book.sqlite3")
        try:
            conn.executescript(MIGRATIONS[1])
            conn.execute("INSERT INTO chapters VALUES ('ch', 1, 'legacy', NULL, 0, '2026-01-01')")
            conn.execute("PRAGMA user_version=1")
            conn.commit()
        finally:
            conn.close()
        store = BookStore(root, self.clock)
        self.addCleanup(store.close)
        chapter = store.chapter("ch")
        self.assertEqual(("legacy", 0), (chapter["title"], chapter["draftEpoch"]))
        store.commit("ch", draft_epoch=0, expected_version_id=None, text="new", op_id="one")
        self.assertEqual(1, store.chapter("ch")["draftEpoch"])

    def test_outline_receipt_replay_conflict_and_concurrent_cas(self):
        args = {"content": "one", "expectedRevision": 0}
        first = self.call("outline.commit", args)
        barrier = Barrier(2)

        def update(value):
            barrier.wait(timeout=5)
            try:
                return self.call("outline.commit", {"content": value, "expectedRevision": 1},
                                 replace(self.ctx, op_id=value))["revision"]
            except RevisionConflict:
                return "stale"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual([2, "stale"], pool.map(update, ["two", "three"]))
        self.assertEqual(first, self.call("outline.commit", args))
        with self.assertRaises(IdempotencyConflict):
            self.call("outline.commit", {**args, "content": "other"})
        with self.assertRaises(Invalid):
            self.call("outline.commit", {"content": "blind"})
        self.assertEqual(2, self.store.resources("outline")[0]["revision"])

    def test_publish_absence_requires_platform_evidence(self):
        ch = self.store.add_chapter(number=1, title="one", text="word " * 200)
        version = ch["currentVersionId"]
        QualityGate(self.store).review(version)
        intent = self.app.publication.create_intent(book_id=self.book, account_id="a", remote_book_id="b",
                    remote_chapter_slot="1", version_id=version, body_sha256=self.store.version(version)["bodySha256"],
                    policy_rev=1, op_id="publish", author_approved=True)
        args = {"intentId": intent["intentId"]}
        for proof in ({}, {"platformAbsentProof": True}):
            self.assertEqual("needs_reconciliation", self.call("publish.reconcile", {**args, **proof})["state"])
        self.transport.remote_state["a|b|1"] = {"state": "absent"}
        self.assertEqual("needs_reconciliation", self.call("publish.reconcile", args)["state"])
        self.assertEqual("rejected", self.call("publish.reconcile", {**args, "platformAbsentProof": True})["state"])
        self.assertEqual([], self.transport.submissions)

    def test_ping_usage_and_unknown_are_attributed_to_the_right_book(self):
        other = self.app.create_book("Other")["bookId"]
        args = {"providerId": "fake", "modelId": "fake-1"}
        for book, reported in [(self.book, True), (other, False)]:
            with self.subTest(book=book):
                self.model.report_usage = reported
                token = TOOL_SCOPE.set({"bookId": book})
                try:
                    result = self.call("model.test", args, replace(self.ctx, book_id=book, scope={"bookId": book}))
                finally:
                    TOOL_SCOPE.reset(token)
                self.assertEqual(reported, result["usageKnown"])
                request = self.model.calls[-1]
                attempt = self.app.ledger.attempt(request.attempt_id)
                self.assertEqual(request.logical_call_id, attempt["logicalCallId"])
                self.assertEqual(book, attempt["bookId"])
                self.assertEqual("success" if reported else "unknown_charge", attempt["status"])
                self.assertEqual(reported, attempt["usage"] is not None)
        with self.assertRaises(Invalid):
            self.call("model.test", {**args, "modelId": "unavailable"})
        self.assertEqual(2, len(self.model.calls))
        costs = self.call("cost.query", {"groupBy": "book"})
        self.assertNotIn("pendingAttribution", costs)
        self.assertEqual([self.book], [g["group"] for g in costs["groups"]])
        with self.assertRaises(Forbidden):
            self.call("cost.query", {"bookId": other})
        with self.assertRaises(Forbidden):
            self.call("cost.query", {}, replace(self.ctx, scope={}, book_id=None))

    def test_price_and_config_require_single_use_author_decisions(self):
        scope = {**self.ctx.scope, "providerIds": ["fake"]}
        for name, args in [("price.upsert", {"providerId": "fake", "modelId": "fake-1", "input": "0", "output": "0"}),
                           ("config.propose", {"diff": {"scene": "draft"}})]:
            with self.subTest(tool=name):
                self.app.tools.validate_args(name, args)
                spec = self.app.tools.get(name).spec
                self.assertEqual(3, spec.risk)
                self.app.grants.add(subject="author:local", tool_pattern=name, risk_ceiling=3, scope=scope)
                def decide():
                    return self.app.policy.decide(subject="author:local", tool=spec, scope=scope,
                                                  constraints={"argsDigest": "call", "args": args})
                pending = decide()
                self.assertEqual("ask", pending.outcome)
                aid = pending.approval["approvalId"]
                with self.assertRaises(Conflict):
                    self.app.decide_approval(aid, decision="allow", scope_choice="book", author_channel=True)
                self.app.decide_approval(aid, decision="allow", scope_choice="once", author_channel=True)
                self.assertEqual("allow", decide().outcome)
                self.assertEqual("ask", decide().outcome)

    def test_memory_add_is_extracted_only(self):
        args = {"subject": "Alice", "predicate": "works", "value": "here", "validFromChapter": 1}
        for role in ("confirmed", "author"):
            with self.assertRaises(Invalid):
                self.call("memory.add", {**args, "authority": role})
        self.assertEqual("extracted", self.call("memory.add", args)["authority"])
