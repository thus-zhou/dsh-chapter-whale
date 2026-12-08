"""Engine tools: the agent drives the proven writing engine over its loopback API."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone

from cw_adapters.models.fake import FakeModel
from cw_adapters.novel_engine import (
    KERNEL_BOOK_TOOLS, EngineClient, autopilot_allows, register_novel_engine_tools,
)
from cw_app.bootstrap import Application
from cw_core.agent.registry import ToolContext, ToolRegistry
from cw_core.errors import CapabilityUnavailable, Conflict, Invalid
from cw_core.policy.engine import ToolSpec


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeEngine:
    """Records requests and answers like the manager API."""

    def __init__(self):
        self.calls = []
        self.op_polls = 0
        self.books = [{"id": "p1", "title": "青石城", "path": "/w/books/青石城", "chapters": 2, "words": 7000}]

    def __call__(self, request, timeout=None):
        method = request.get_method()
        path = request.full_url.split("127.0.0.1:1", 1)[1]
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        self.calls.append((method, path, body, dict(request.header_items())))
        if path == "/api/projects" and method == "GET":
            return self._json(self.books)
        if path == "/api/projects/create":
            return self._json({"id": "p2", "title": body["title"]})
        if path == "/api/projects/p1/generate":
            return self._json({"id": "op1", "status": "queued"})
        if path == "/api/operations/op1":
            self.op_polls += 1
            status = "success" if self.op_polls >= 2 else "running"
            return self._json({"id": "op1", "status": status, "log_tail": "写完第3章"})
        if path == "/api/projects/p1/outline" and method == "GET":
            return self._json({"content": "# 卷一", "revision": "r1", "editable": True, "files": ["卷一.md"]})
        if path == "/api/projects/p1/outline" and method == "PUT":
            if body.get("revision") != "r1":
                raise urllib.error.HTTPError(request.full_url, 409, "conflict", {},
                                             io.BytesIO(json.dumps({"detail": "大纲已更新"}).encode()))
            return self._json({"revision": "r2"})
        if path == "/api/jobs" and method == "POST":
            return self._json({"id": "job1", **body})
        if path == "/api/projects/p1/chapters/9":
            raise urllib.error.HTTPError(request.full_url, 404, "nf", {},
                                         io.BytesIO(json.dumps({"detail": "章节不存在"}).encode()))
        raise AssertionError(f"unexpected {method} {path}")

    @staticmethod
    def _json(payload):
        return _Response(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def _ctx(op_id="op-key-123456"):
    class Clock:
        def now(self):
            return datetime.now(timezone.utc)

    return ToolContext(workspace_id="w", book_id=None, session_id="s", run_id="r", scope={},
                       clock=Clock(), op_id=op_id)


class NovelEngineToolTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.registry = ToolRegistry()
        self.tools = register_novel_engine_tools(
            self.registry, EngineClient("http://127.0.0.1:1", opener=self.engine),
            poll_seconds=0, sleep=lambda _s: None)

    def call(self, tool_id, args, ctx=None):
        return self.registry.get(tool_id)(args, ctx or _ctx())

    def test_lists_the_authors_real_library(self):
        books = self.call("novel.list_books", {})["books"]
        self.assertEqual(books[0]["id"], "p1")
        self.assertNotIn("path", books[0])

    def test_writes_send_the_manager_marker_and_wait_for_the_operation(self):
        result = self.call("novel.write_chapters", {"projectId": "p1", "count": 2, "wordCount": 3000,
                                                    "wait": True})
        method, path, body, headers = self.engine.calls[0]
        self.assertEqual((method, path), ("POST", "/api/projects/p1/generate"))
        self.assertEqual(headers.get("X-novel-helper"), "1")
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["word_count"], 3000)
        self.assertTrue(body["operation_key"])
        self.assertEqual(result["operation"]["status"], "success")

    def test_work_is_dispatched_to_a_background_task_by_default(self):
        result = self.call("novel.write_chapters", {"projectId": "p1"})
        self.assertEqual(result["task"]["id"], "op1")
        self.assertEqual(self.engine.op_polls, 0)

    def test_outline_write_uses_the_current_revision(self):
        self.assertEqual(self.call("novel.write_outline", {"projectId": "p1", "content": "# 新卷"})["revision"], "r2")

    def test_engine_errors_map_to_typed_errors(self):
        with self.assertRaises(Exception) as caught:
            self.call("novel.read_chapter", {"projectId": "p1", "chapter": 9})
        self.assertIn("章节不存在", str(caught.exception))

    def test_project_id_is_validated(self):
        with self.assertRaises(Invalid):
            self.call("novel.read_outline", {"projectId": "../etc"})

    def test_daily_schedule_is_draft_only_and_publishing_one_needs_r3(self):
        job = self.call("novel.schedule_daily", {"projectId": "p1", "dailyTimes": ["09:00"]})["job"]
        self.assertEqual(job["publication_mode"], "draft_only")
        self.assertEqual(job["project"], "/w/books/青石城")
        self.assertEqual(self.registry.get("novel.schedule_daily_publish").spec.risk, 3)
        self.assertEqual(self.registry.get("novel.publish").spec.risk, 3)

    def test_unreachable_engine_is_capability_unavailable(self):
        def broken(*_a, **_k):
            raise urllib.error.URLError("refused")

        client = EngineClient("http://127.0.0.1:1", opener=broken)
        with self.assertRaises(CapabilityUnavailable):
            client.get("/api/projects")


class ProviderPresetTests(unittest.TestCase):
    def test_a_key_alone_configures_a_preset_and_seeds_models_when_discovery_fails(self):
        from cw_adapters.novel_engine import model_efforts

        calls = []

        def engine(request, timeout=None):
            method = request.get_method()
            path = request.full_url.split("127.0.0.1:1", 1)[1]
            body = json.loads(request.data.decode("utf-8")) if request.data else None
            calls.append((method, path, body))
            if path == "/api/ai/providers" and method == "GET":
                return _Response(json.dumps({"providers": []}).encode())
            if path == "/api/ai/providers" and method == "POST":
                return _Response(json.dumps({"id": "prov1"}).encode())
            if path.endswith("/models"):
                raise urllib.error.HTTPError(request.full_url, 400, "bad", {},
                                             io.BytesIO(json.dumps({"detail": "无法连接"}).encode()))
            if path == "/api/ai/providers/prov1" and method == "PUT":
                return _Response(b"{}")
            raise AssertionError(path)

        tools = register_novel_engine_tools(ToolRegistry(), EngineClient("http://127.0.0.1:1", opener=engine))
        result = tools.configure_provider("deepseek", "sk-abcdefgh12345")
        self.assertEqual(result["models"], ["deepseek-flash", "deepseek-v4-pro"])
        created = [c for c in calls if c[0] == "POST" and c[1] == "/api/ai/providers"][0][2]
        self.assertEqual(created["base_url"], "https://api.deepseek.com/v1")
        with self.assertRaises(Invalid):
            tools.configure_provider("nope", "sk-abcdefgh12345")
        with self.assertRaises(Invalid):
            tools.configure_provider("deepseek", "short")
        self.assertIn("high", model_efforts("deepseek-flash"))
        self.assertEqual(model_efforts("moonshot-v1-32k"), ["auto"])


class AutopilotTests(unittest.TestCase):
    def spec(self, tool_id, risk):
        return ToolSpec(id=tool_id, version="1", risk=risk, effect="x")

    def test_routine_tools_run_without_asking_but_r3_never_does(self):
        self.assertTrue(autopilot_allows(self.spec("novel.write_chapters", 2)))
        self.assertTrue(autopilot_allows(self.spec("web.search", 2)))
        self.assertFalse(autopilot_allows(self.spec("novel.publish", 3)))
        self.assertFalse(autopilot_allows(self.spec("os.shell", 3)))
        self.assertFalse(autopilot_allows(self.spec("price.upsert", 3)))

    def test_application_policy_uses_the_rule_and_hides_the_empty_kernel_library(self):
        with tempfile.TemporaryDirectory() as root:
            app = Application(root, model=FakeModel([{"text": "ok"}]), auto_allow=autopilot_allows)
            self.addCleanup(app.close)  # Windows cannot delete an open SQLite file
            register_novel_engine_tools(app.tools, EngineClient("http://127.0.0.1:1", opener=FakeEngine()))
            for tool_id in KERNEL_BOOK_TOOLS:
                self.assertFalse(app.tools.has(tool_id), tool_id)
            spec = app.tools.get("novel.create_book").spec
            decision = app.policy.decide(subject="author:local", tool=spec, scope={"workspaceId": "w"})
            self.assertEqual(decision.outcome, "allow")
            self.assertEqual(decision.matched_rule, "autopilot")


class AgentSettingsTests(unittest.TestCase):
    def test_model_and_effort_round_trip(self):
        class Catalog(FakeModel):
            provider_id = "dsh-gateway"
            model_id = "author-default"

            def list_models(self):
                return [{"providerId": "dsh-gateway", "modelId": "author-default", "default": True},
                        {"providerId": "ds", "modelId": "deepseek-v4.1-flash"}]

        with tempfile.TemporaryDirectory() as root:
            app = Application(root, model=Catalog([{"text": "ok"}]))
            self.addCleanup(app.close)
            settings = app.agent_settings()
            self.assertEqual(settings["current"]["modelId"], "author-default")
            self.assertIn("high", settings["efforts"])
            updated = app.update_agent_settings(provider_id="ds", model_id="deepseek-v4.1-flash", effort="high")
            self.assertEqual(updated["current"], {"providerId": "ds", "modelId": "deepseek-v4.1-flash",
                                                  "effort": "high"})
            with self.assertRaises(Invalid):
                app.update_agent_settings(provider_id="nope", model_id="x")


class GatewayPortTests(unittest.TestCase):
    def test_each_call_reads_current_settings_and_honours_a_chosen_provider(self):
        from cw_core.ports.model import Binding, ModelRequest
        from manager.agent_v1 import GatewayModelPort

        made = []

        class Gateway:
            def __init__(self):
                self.config = {"providers": {"ds": {"name": "DeepSeek", "models": ["deepseek-v4.1-flash"]}},
                               "default_binding": {"provider_id": "ds", "model_id": "deepseek-v4.1-flash"}}
                self.kwargs = None
                made.append(self)

            def invoke_sync(self, role, messages, **kwargs):
                self.kwargs = kwargs
                return {"content": "好", "tool_calls": [], "usage": None}

        port = GatewayModelPort(lambda: Gateway())
        ids = [(m["providerId"], m["modelId"]) for m in port.list_models()]
        self.assertIn(("ds", "deepseek-v4.1-flash"), ids)
        for binding, expect_override in ((Binding("dsh-gateway", "author-default"), False),
                                         (Binding("ds", "deepseek-v4.1-flash"), True)):
            request = ModelRequest(binding=binding, messages=[{"role": "user", "content": "hi"}],
                                   logical_call_id="lc1", effort="high")
            events = list(port.stream(request))
            self.assertEqual(events[0].text, "好")
            self.assertEqual("override_binding" in made[-1].kwargs, expect_override)
            self.assertEqual(made[-1].kwargs["effort"], "high")
        self.assertGreaterEqual(len(made), 3)


if __name__ == "__main__":
    unittest.main()
