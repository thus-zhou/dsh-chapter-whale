import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.fanqie.transport import FixtureTransport  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.model import ModelEvent  # noqa: E402


class RouteModel:
    """Agent turns for scene=general, prose for scene=draft, JSON for skills."""

    def __init__(self, agent_script, draft_text="第一章 正文。" * 80, skill_output=None):
        self.agent_script = list(agent_script)
        self.draft_text = draft_text
        self.skill_output = skill_output or {"edits": []}
        self.calls = []

    def list_models(self):
        return [{"providerId": "fake", "modelId": "fake-1"}]

    def capabilities(self, binding):
        return {"toolMode": "native", "efforts": ["auto", "off", "low", "medium", "high"], "streamUsage": "complete"}

    def stream(self, request, cancel=None):
        self.calls.append(request)
        if request.scene in ("draft",):
            for i in range(0, len(self.draft_text), 200):
                yield ModelEvent("text_delta", text=self.draft_text[i:i + 200])
            yield ModelEvent("usage", usage={"uncachedInput": 1000, "cacheRead": 0, "cacheWrite": 0,
                                             "outputTotal": 2000, "reasoning": 0,
                                             "reasoningIncludedInOutput": True, "source": "reported"})
            yield ModelEvent("final", finish_reason="stop")
            return
        if request.scene in ("revision", "outline", "quality", "style"):
            text = json.dumps(self.skill_output, ensure_ascii=False)
            yield ModelEvent("text_delta", text=text)
            yield ModelEvent("usage", usage={"uncachedInput": 100, "outputTotal": 50,
                                             "reasoning": 0, "reasoningIncludedInOutput": True,
                                             "source": "reported"})
            yield ModelEvent("final", finish_reason="stop")
            return
        step = self.agent_script.pop(0) if self.agent_script else {"text": "完成"}
        if callable(step):
            step = step(request)
        if "text" in step:
            for i in range(0, len(step["text"]), 20):
                yield ModelEvent("text_delta", text=step["text"][i:i + 20])
        for call in step.get("toolCalls", []):
            yield ModelEvent("tool_call_delta", tool_call={
                "id": call.get("id", "c1"), "name": call["name"],
                "arguments": json.dumps(call.get("args", {}), ensure_ascii=False)})
        yield ModelEvent("usage", usage={"uncachedInput": 200, "cacheRead": 0, "cacheWrite": 0,
                                         "outputTotal": 100, "reasoning": 0,
                                         "reasoningIncludedInOutput": True, "source": "reported"})
        yield ModelEvent("final", finish_reason="stop")


class JourneyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = FixedClock()
        self.transport = FixtureTransport({"comments": [
            {"platformCommentId": "c1", "chapterRef": "1", "body": "这章太水了，想弃", "postedUtc": "2026-11-30T12:00:00Z"},
            {"platformCommentId": "c2", "chapterRef": "1", "body": "催更，好看", "postedUtc": "2026-11-30T13:00:00Z"},
        ]}, auto_publish=True)
        self.model = RouteModel([
            {"toolCalls": [{"name": "chapter.draft", "args": {"chapterNumber": 1, "outline": "开篇冲突",
                                                               "targetWords": 800}}]},
            {"toolCalls": [{"name": "chapter.commit", "args": {
                "chapterId": "PLACEHOLDER", "expectedVersionId": None, "text": "PLACEHOLDER"}}]},
            {"text": "初稿已提交。"},
        ])
        self.app = Application(self.tmp.name, clock=self.clock, model=self.model, fanqie=self.transport)
        self.book = self.app.create_book("潮汐之后（测试）")
        self.store = self.app.open_book(self.book["bookId"])
        self.chapter = self.store.add_chapter(number=1, title="第一章", text="")
        self.store.put_resource("outline", "大纲.md", "第1章：主角在码头发现旧信，引出冲突。")
        self.app.facts(self.book["bookId"]).add(subject="林晚", predicate="身份", value="码头修船工",
                                                valid_from_chapter=1, authority="author")
        self.session = self.app.create_session(book_id=self.book["bookId"])
        for tool in ("chapter.draft", "chapter.commit", "memory.add", "quality.check", "jobs.create",
                     "publish.prepare", "publish.submit", "publish.reconcile"):
            self.app.grants.add(subject="author:local", tool_pattern=tool, risk_ceiling=2,
                                scope={"workspaceId": self.app.workspace_id, "bookId": self.book["bookId"],
                                       "rootIds": [str(Path(self.book["root"]))]})

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def _patch_script_placeholders(self):
        text = self.model.draft_text
        for step in self.model.agent_script:
            for call in step.get("toolCalls", []):
                if call["name"] == "chapter.commit":
                    call["args"]["chapterId"] = self.chapter["chapterId"]
                    call["args"]["draftEpoch"] = self.chapter["draftEpoch"]
                    call["args"]["text"] = text

    def test_full_author_journey(self):
        self._patch_script_placeholders()
        result = self.app.submit_turn(self.session["sessionId"], "按大纲写第1章", client_message_id="m1")
        self.assertEqual("completed", result["state"])
        chapter = self.store.chapter(self.chapter["chapterId"])
        self.assertIsNotNone(chapter["currentVersionId"])
        self.assertIn("第一章", self.store.read_chapter(self.chapter["chapterId"]))
        # quality review + cost
        version_id = chapter["currentVersionId"]
        quality = self.app.open_book(self.book["bookId"])
        report = __import__("cw_domain.quality.gates", fromlist=["QualityGate"]).QualityGate(quality).review(version_id)
        self.assertEqual("pass", report["decision"])
        costs = self.app.costs(book_id=self.book["bookId"], group_by="chapter")
        self.assertEqual(1, len(costs["groups"]))
        # job + publication + brief
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai"})
        self.assertTrue(job["jobId"])
        intent = self.app.publication.create_intent(
            book_id=self.book["bookId"], account_id="ac_1", remote_book_id="700001",
            remote_chapter_slot="1", version_id=version_id,
            body_sha256=self.store.version(version_id)["bodySha256"], policy_rev=1, op_id="op_pub",
            author_approved=True)
        submitted = self.app.publication.submit(intent["intentId"])
        self.assertEqual("remote_pending", submitted["state"])
        verified = self.app.publication.reconcile(intent["intentId"])
        self.assertEqual("verified", verified["state"])
        self.app.readers.ingest_comments(self.book["bookId"], self.transport.fixtures["comments"])
        brief = self.app.readers.create_brief(book_id=self.book["bookId"],
                                              window_start="2025-12-31T00:00:00Z",
                                              window_end="2026-01-02T00:00:00Z")
        self.assertTrue(brief["suggestions"])
        adopted = self.app.readers.adopt(brief["suggestions"][0]["suggestionId"], op_id="op_adopt")
        self.assertEqual("adopted", adopted["state"])

    def test_unknown_publish_is_not_resent(self):
        self._patch_script_placeholders()
        self.app.submit_turn(self.session["sessionId"], "写第1章", client_message_id="m2")
        version_id = self.store.chapter(self.chapter["chapterId"])["currentVersionId"]
        from cw_domain.quality.gates import QualityGate
        QualityGate(self.store).review(version_id)
        intent = self.app.publication.create_intent(
            book_id=self.book["bookId"], account_id="ac_1", remote_book_id="700001",
            remote_chapter_slot="2", version_id=version_id,
            body_sha256=self.store.version(version_id)["bodySha256"], policy_rev=1, op_id="op_pub2",
            author_approved=True)
        self.transport.fail_next_submit = "lost_response"
        with self.assertRaises(Exception):
            self.app.publication.submit(intent["intentId"])
        state = self.app.publication.intent(intent["intentId"])
        self.assertEqual("needs_reconciliation", state["state"])
        reconciled = self.app.publication.reconcile(intent["intentId"])
        self.assertEqual("verified", reconciled["state"])
        # a verified slot cannot be published twice
        with self.assertRaises(Exception):
            self.app.publication.create_intent(
                book_id=self.book["bookId"], account_id="ac_1", remote_book_id="700001",
                remote_chapter_slot="2", version_id="ver_other", body_sha256="b" * 64,
                policy_rev=1, op_id="op_pub3")


if __name__ == "__main__":
    unittest.main()
