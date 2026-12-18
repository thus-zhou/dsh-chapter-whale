"""Engine tools: the agent drives the proven writing engine over its loopback API."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from datetime import datetime, timezone

from cw_adapters.models.fake import FakeModel
from cw_adapters.novel_engine import (
    KERNEL_BOOK_TOOLS, EngineClient, autopilot_allows, register_novel_engine_tools,
)
from cw_app.bootstrap import Application
from cw_core.agent.registry import ToolContext, ToolRegistry
from cw_core.errors import CapabilityUnavailable, Conflict, Invalid
from cw_core.policy.engine import ToolSpec



def _workspace(case):
    """A temp dir removed after every other cleanup, so open SQLite files are closed first on Windows."""
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    return tmp.name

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
        self.ai = {}

    def __call__(self, request, timeout=None):
        method = request.get_method()
        path = request.full_url.split("127.0.0.1:1", 1)[1]
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        self.calls.append((method, path, body, dict(request.header_items())))
        if path == "/api/projects" and method == "GET":
            return self._json(self.books)
        if path == "/api/ai/providers" and method == "GET":
            return self._json(self.ai)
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
        method, path, body, headers = [c for c in self.engine.calls if c[0] == "POST"][0]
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
                # A fresh install: the migrated placeholder default has no key.
                return _Response(json.dumps({"providers": [{"id": "legacy", "base_url": "https://api.openai.com/v1",
                                                            "has_key": False, "enabled": True}],
                                             "default_binding": {"provider_id": "legacy", "model_id": ""}}).encode())
            if path == "/api/ai/providers" and method == "POST":
                return _Response(json.dumps({"id": "prov1"}).encode())
            if path == "/api/ai/bindings" and method == "PUT":
                return _Response(b"{}")
            if path.endswith("/models"):
                raise urllib.error.HTTPError(request.full_url, 400, "bad", {},
                                             io.BytesIO(json.dumps({"detail": "无法连接"}).encode()))
            if path == "/api/ai/providers/prov1" and method == "PUT":
                return _Response(b"{}")
            raise AssertionError(path)

        tools = register_novel_engine_tools(ToolRegistry(), EngineClient("http://127.0.0.1:1", opener=engine))
        result = tools.configure_provider("deepseek", "sk-abcdefgh12345")
        self.assertEqual(result["models"], ["deepseek-flash", "deepseek-v4-pro"])
        # The writing engine must be able to use the new key right away.
        self.assertTrue(result["adoptedAsDefault"])
        bound = [c for c in calls if c[1] == "/api/ai/bindings"][0][2]
        self.assertEqual(bound["default_binding"], {"provider_id": "prov1", "model_id": "deepseek-flash", "fallbacks": []})
        created = [c for c in calls if c[0] == "POST" and c[1] == "/api/ai/providers"][0][2]
        self.assertEqual(created["base_url"], "https://api.deepseek.com/v1")
        # Official list prices are filled in, so a daily cap counts real money
        # instead of a conservative ¥1 per unpriced call.
        priced = [c[2] for c in calls if c[0] == "PUT" and c[1] == "/api/ai/providers/prov1" and "pricing" in (c[2] or {})]
        self.assertEqual("1.20", priced[0]["pricing"]["deepseek-flash"]["output"])
        self.assertEqual("USD", priced[0]["pricing"]["deepseek-flash"]["currency"])
        with self.assertRaises(Invalid):
            tools.configure_provider("nope", "sk-abcdefgh12345")
        with self.assertRaises(Invalid):
            tools.configure_provider("deepseek", "short")
        self.assertIn("high", model_efforts("deepseek-flash", "https://api.deepseek.com/v1"))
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
        root = _workspace(self)
        app = Application(root, model=FakeModel([{"text": "ok"}]), auto_allow=autopilot_allows)
        self.addCleanup(app.close)  # runs before the directory is removed (cleanups are LIFO)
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

        root = _workspace(self)
        app = Application(root, model=Catalog([{"text": "ok"}]))
        self.addCleanup(app.close)
        settings = app.agent_settings()
        self.assertEqual(settings["current"]["modelId"], "author-default")
        self.assertIn("high", settings["efforts"])
        updated = app.update_agent_settings(provider_id="ds", model_id="deepseek-v4.1-flash", effort="high")
        self.assertEqual(updated["current"], {"providerId": "ds", "modelId": "deepseek-v4.1-flash",
                                              "effort": "high", "effectiveEffort": "high"})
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


class FailoverTests(unittest.TestCase):
    def test_backup_model_answers_when_the_main_one_fails(self):
        from cw_core.ports.model import Binding, ModelRequest
        from manager.agent_v1 import GatewayModelPort

        seen = []

        class Gateway:
            config = {"providers": {"ds": {"models": ["deepseek-flash"]}, "km": {"models": ["kimi-k3"]}},
                      "default_binding": {"provider_id": "ds", "model_id": "deepseek-flash",
                                          "fallbacks": [{"provider_id": "km", "model_id": "kimi-k3"}]}}

            def invoke_sync(self, role, messages, **kwargs):
                seen.append(kwargs.get("override_binding"))
                if len(seen) == 1:
                    raise RuntimeError("AI API returned HTTP 503")
                return {"content": "备选答了", "tool_calls": [], "usage": None}

        port = GatewayModelPort(lambda: Gateway())
        request = ModelRequest(binding=Binding("dsh-gateway", "author-default"),
                               messages=[{"role": "user", "content": "hi"}], logical_call_id="lc1")
        events = list(port.stream(request))
        self.assertEqual(events[0].text, "备选答了")
        self.assertEqual(seen, [None, {"provider_id": "km", "model_id": "kimi-k3"}])

        class Broken(Gateway):
            def invoke_sync(self, role, messages, **kwargs):
                raise RuntimeError("down")

        events = list(GatewayModelPort(lambda: Broken()).stream(request))
        self.assertEqual(events[-1].type, "error")
        self.assertIn("备选模型也失败", events[-1].error)


class ReasoningEchoTests(unittest.TestCase):
    def test_deepseek_gets_empty_reasoning_and_others_do_not(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "webnovel-writer" / "backend"))
        from services.ai_service import AIService

        messages = [{"role": "user", "content": "hi"},
                    {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}], "reasoning_content": ""},
                    {"role": "assistant", "content": "x", "reasoning_content": "想过了"}]
        deepseek = AIService("https://api.deepseek.com/v1", "k", "deepseek-flash")._reasoning_echo(messages)
        self.assertEqual("", deepseek[1]["reasoning_content"])
        other = AIService("https://api.openai.com/v1", "k", "gpt")._reasoning_echo(messages)
        self.assertNotIn("reasoning_content", other[1])
        self.assertEqual("想过了", other[2]["reasoning_content"])


class ThinkingHeadroomTests(unittest.TestCase):
    def test_thinking_calls_get_room_for_reasoning(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "webnovel-writer" / "backend"))
        from services.ai_service import AIService

        grow = AIService._with_thinking_headroom
        self.assertEqual(6000 + 16384, grow(6000, {"thinking": {"type": "enabled"}, "reasoning_effort": "high"}))
        self.assertEqual(6000, grow(6000, {"thinking": {"type": "disabled"}}))
        self.assertEqual(6000, grow(6000, {}))
        self.assertEqual(6000, grow(6000, {"reasoning_effort": "none"}))
        self.assertEqual(65536, grow(60000, {"reasoning_effort": "max"}))
        self.assertEqual(2000 + 8192, grow(2000, {"enable_thinking": True, "thinking_budget": 2048}))
        self.assertEqual(2000 + 4096, grow(2000, {"reasoning": {"effort": "low"}}))


class BriefFieldTests(unittest.TestCase):
    def test_aliases_map_to_real_fields_and_unknown_fields_list_the_valid_ones(self):
        from cw_adapters.novel_engine import NovelEngineTools

        class Client:
            def __init__(self):
                self.saved = None

            def get(self, path):
                return {"brief": {"premise": "旧"}, "revision": 3}

            def put(self, path, body):
                self.saved = body
                return {"revision": 4}

        client = Client()
        tools = NovelEngineTools(client)
        out = tools.write_settings({"projectId": "p", "brief": {"protagonist": "林舟", "tone": "冷峻"}}, None)
        self.assertEqual(["characters", "style"], out["fields"])
        self.assertEqual({"premise": "旧", "characters": "林舟", "style": "冷峻"}, client.saved["brief"])
        with self.assertRaises(Exception) as caught:
            tools.write_settings({"projectId": "p", "brief": {"mood": "x"}}, None)
        self.assertIn("characters", str(caught.exception))


class ThinkingLevelTests(unittest.TestCase):
    def test_levels_follow_what_each_provider_really_accepts(self):
        from integration import reasoning
        from cw_adapters.novel_engine import closest_effort, model_efforts

        ds = "https://api.deepseek.com/v1"
        self.assertEqual(model_efforts("deepseek-v4.1-flash", ds), ["auto", "off", "low", "high", "max"])
        self.assertEqual(reasoning.native_options("deepseek-v4.1-flash", ds, "off"),
                         {"thinking": {"type": "disabled"}})
        # DeepSeek has no "medium": the nearest real level is sent, never a silent ignore.
        self.assertEqual(reasoning.native_options("deepseek-v4.1-flash", ds, "medium"),
                         {"thinking": {"type": "enabled"}, "reasoning_effort": "high"})
        qwen = reasoning.native_options("qwen3.8-plus", "https://dashscope.aliyuncs.com/compatible-mode/v1", "low")
        self.assertEqual(qwen, {"enable_thinking": True, "thinking_budget": 2048})
        self.assertEqual(model_efforts("kimi-k3.1-pro", "https://api.moonshot.cn/v1"), ["auto", "low", "high", "max"])
        self.assertEqual(reasoning.native_options("doubao-seed-2.0-pro", "https://ark.cn-beijing.volces.com/api/v3",
                                                  "off"), {"reasoning_effort": "minimal"})
        self.assertEqual(reasoning.native_options("minimax-m4", "https://api.minimax.io/v1", "xhigh"),
                         {"reasoning_effort": "xhigh"})
        self.assertEqual(reasoning.native_options("gpt-5.2", "https://api.openai.com/v1", "max"),
                         {"reasoning_effort": "xhigh"})
        self.assertEqual(reasoning.native_options("deepseek/deepseek-v4-pro", "https://openrouter.ai/api/v1", "off"),
                         {"reasoning": {"enabled": False}})
        self.assertEqual(model_efforts("llama-3-70b", ""), ["auto"])
        self.assertEqual(reasoning.native_options("llama-3-70b", "", "high"), {})
        self.assertEqual(closest_effort("medium", ["auto", "off", "low", "high", "max"]), "high")
        self.assertEqual(closest_effort("off", ["auto", "low", "high", "max"]), "low")
        self.assertEqual(closest_effort("max", ["auto", "low", "medium", "high"]), "high")
        self.assertEqual(closest_effort("minimal", ["auto", "low", "high", "max"]), "low")
        self.assertEqual(reasoning.native_options("gpt-6.2-sol", "https://api.openai.com/v1", "max"),
                         {"reasoning_effort": "xhigh"})
        self.assertEqual(reasoning.native_options("gpt-6.2-sol", "https://api.openai.com/v1", "minimal"),
                         {"reasoning_effort": "minimal"})
        from cw_adapters.novel_engine import effort_map
        self.assertEqual(effort_map(["auto", "off", "low", "high", "max"]),
                         {"off": "off", "minimal": "off", "low": "low", "medium": "high", "high": "high",
                          "xhigh": "high", "max": "max"})
        self.assertEqual(effort_map(["auto"]), {})

    def test_provider_error_message_is_kept_but_masked(self):
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "webnovel-writer" / "backend"))
        from services.ai_service import AIHTTPError

        error = AIHTTPError(400, None, "The reasoning_content in the thinking mode must be passed back. key sk-abcdef1234567890")
        self.assertIn("reasoning_content", str(error))
        self.assertNotIn("abcdef1234567890", str(error))
        self.assertEqual(AIHTTPError(400).detail, "")

    def test_writer_request_carries_the_native_fields(self):
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "webnovel-writer" / "backend"))
        from services.ai_service import AIService

        client = AIService(base_url="https://api.deepseek.com/v1", model="deepseek-v4.1-flash", api_key="sk-x")
        self.assertEqual(client._reasoning_options("low"), {"thinking": {"type": "enabled"}, "reasoning_effort": "low"})
        client = AIService(base_url="https://dashscope.aliyuncs.com/compatible-mode/v1", model="qwen3.8-plus",
                           api_key="sk-x")
        self.assertEqual(client._reasoning_options("off"), {"enable_thinking": False})


class SubAgentEngine:
    """Answers /api/ai/providers and /api/ai/bindings like the manager."""

    def __init__(self, multi=False):
        self.puts = []
        self.state = {
            "providers": [{"id": "ds", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1",
                           "protocol": "openai_compatible", "models": ["deepseek-v4.1-flash"]},
                          {"id": "qw", "name": "通义千问", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                           "protocol": "openai_compatible", "models": ["qwen3.8-plus"]}],
            "default_binding": {"provider_id": "ds", "model_id": "deepseek-v4.1-flash", "reasoning_effort": "high"},
            "roles": {}, "multi_model": multi, "polish_mode": "key", "review_policy": "strict"}

    def __call__(self, request, timeout=None):
        method = request.get_method()
        path = request.full_url.split("127.0.0.1:1", 1)[1]
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        if path == "/api/ai/providers" and method == "GET":
            return _Response(json.dumps(self.state).encode())
        if path == "/api/ai/bindings" and method == "PUT":
            self.puts.append(body)
            for role, value in body.get("roles", {}).items():
                self.state["roles"][role] = value
            for key in ("multi_model", "polish_mode", "review_policy"):
                if key in body:
                    self.state[key] = body[key]
            return _Response(json.dumps(self.state).encode())
        raise AssertionError(f"unexpected {method} {path}")


class SubAgentTests(unittest.TestCase):
    def tools(self, engine):
        return register_novel_engine_tools(ToolRegistry(), EngineClient("http://127.0.0.1:1", opener=engine))

    def test_every_role_starts_by_following_the_default(self):
        agents = self.tools(SubAgentEngine()).sub_agents()["subAgents"]
        self.assertEqual([a["id"] for a in agents], ["planner", "writer", "polisher", "reviewer", "arbiter"])
        writer = agents[1]
        self.assertEqual(writer["mode"], "inherit")
        self.assertEqual(writer["modelName"], "deepseek-v4.1-flash")
        self.assertEqual(writer["efforts"], ["auto", "off", "low", "high", "max"])
        self.assertEqual(writer["effort"], "high")
        self.assertEqual(agents[2]["option"]["value"], "key")

    def test_custom_model_for_one_role_keeps_the_others_on_the_default(self):
        engine = SubAgentEngine()
        agents = self.tools(engine).update_sub_agent("writer", mode="custom", provider_id="qw",
                                                     model_id="qwen3.8-plus", effort="medium")["subAgents"]
        put = engine.puts[-1]
        self.assertTrue(put["multi_model"])
        self.assertEqual(put["roles"]["B"], {"provider_id": "qw", "model_id": "qwen3.8-plus",
                                             "reasoning_effort": "medium"})
        # the other roles keep the thinking level they had before routing was switched on
        self.assertEqual(put["roles"]["A"], {"reasoning_effort": "high"})
        by_id = {a["id"]: a for a in agents}
        self.assertEqual(by_id["writer"]["mode"], "custom")
        self.assertEqual(by_id["writer"]["efforts"], ["auto", "off", "minimal", "low", "medium", "high", "xhigh", "max"])
        self.assertEqual(by_id["planner"]["mode"], "inherit")

    def test_back_to_inherit_effort_only_and_role_option(self):
        engine = SubAgentEngine(multi=True)
        engine.state["roles"]["D"] = {"provider_id": "qw", "model_id": "qwen3.8-plus", "reasoning_effort": "low"}
        tools = self.tools(engine)
        agents = tools.update_sub_agent("reviewer", effort="max", option="e_decides")["subAgents"]
        self.assertEqual(engine.puts[-1]["roles"]["D"], {"provider_id": "qw", "model_id": "qwen3.8-plus",
                                                         "reasoning_effort": "max"})
        self.assertEqual(engine.puts[-1]["review_policy"], "e_decides")
        self.assertEqual({a["id"]: a for a in agents}["reviewer"]["option"]["value"], "e_decides")
        tools.update_sub_agent("reviewer", mode="inherit")
        self.assertEqual(engine.puts[-1]["roles"]["D"], {"reasoning_effort": "max"})
        with self.assertRaises(Invalid):
            tools.update_sub_agent("ghost", effort="low")
        with self.assertRaises(Invalid):
            tools.update_sub_agent("writer", mode="custom", provider_id="nope", model_id="x")
        with self.assertRaises(Invalid):
            tools.update_sub_agent("polisher", option="strict")

    def test_settings_api_lists_and_updates_sub_agents(self):
        from fastapi.testclient import TestClient
        from cw_adapters.api.server import create_app

        root = _workspace(self)
        app = Application(root, model=FakeModel([{"text": "ok"}]))
        self.addCleanup(app.close)
        engine = SubAgentEngine()
        app.engine = self.tools(engine)
        settings = app.agent_settings()
        self.assertEqual(len(settings["subAgents"]), 5)
        self.assertEqual([o["id"] for o in settings["effortOptions"]],
                         ["auto", "off", "minimal", "low", "medium", "high", "xhigh", "max"])
        self.assertIn("effectiveEffort", settings["current"])
        api = TestClient(create_app(app, author_token="tok"), base_url="http://127.0.0.1")
        denied = api.put("/api/v1/settings/sub-agents/writer", json={"effort": "low"})
        self.assertEqual(denied.status_code, 403)
        ok = api.put("/api/v1/settings/sub-agents/writer", json={"effort": "low"},
                     headers={"Authorization": "Bearer tok"})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual({a["id"]: a for a in ok.json()["subAgents"]}["writer"]["effort"], "low")


class FollowDshTests(unittest.TestCase):
    def test_follow_dsh_uses_the_default_model_even_when_the_writer_is_rerouted(self):
        from cw_core.ports.model import Binding, ModelRequest
        from manager.agent_v1 import GatewayModelPort

        seen = {}

        class Gateway:
            config = {"providers": {"ds": {"name": "DeepSeek", "models": ["deepseek-v4.1-flash"],
                                           "base_url": "https://api.deepseek.com/v1"},
                                    "qw": {"name": "Qwen", "models": ["qwen3.8-plus"]}},
                      "multi_model": True,
                      "default_binding": {"provider_id": "ds", "model_id": "deepseek-v4.1-flash"},
                      "roles": {"B": {"provider_id": "qw", "model_id": "qwen3.8-plus"}}}

            def invoke_sync(self, role, messages, **kwargs):
                seen.update(kwargs)
                return {"content": "好", "tool_calls": [], "usage": None}

        port = GatewayModelPort(lambda: Gateway())
        follow = port.list_models()[0]
        self.assertEqual(follow["efforts"], ["auto", "off", "low", "high", "max"])
        list(port.stream(ModelRequest(binding=Binding("dsh-gateway", "author-default"),
                                      messages=[{"role": "user", "content": "hi"}], logical_call_id="lc")))
        self.assertEqual(seen["override_binding"], {"provider_id": "ds", "model_id": "deepseek-v4.1-flash"})


class PreferenceTests(unittest.TestCase):
    def test_settings_page_preferences_shape_policy_and_prompt(self):
        from cw_core.policy.engine import ToolSpec

        root = _workspace(self)
        app = Application(root, model=FakeModel([{"text": "ok"}]), auto_allow=autopilot_allows)
        self.addCleanup(app.close)
        self.assertEqual(app.agent_settings()["preferences"]["autonomy"], "auto")
        write = ToolSpec(id="novel.write_chapters", version="1", risk=2, effect="x")
        web = ToolSpec(id="web.search", version="1", risk=1, effect="x")
        scope = {"workspaceId": "w"}
        self.assertEqual(app.policy.decide(subject="author:local", tool=write, scope=scope).outcome, "allow")
        app.update_preferences({"autonomy": "ask", "webAccess": False, "customInstructions": "每章结尾留钩子"})
        self.assertNotEqual(app.policy.decide(subject="author:local", tool=write, scope=scope).outcome, "allow")
        self.assertEqual(app.policy.decide(subject="author:local", tool=web, scope=scope).outcome, "deny")
        self.assertEqual(app.loop.author_instructions(), "每章结尾留钩子")
        with self.assertRaises(Invalid):
            app.update_preferences({"confirmPublish": False})
        with self.assertRaises(Invalid):
            app.update_preferences({"ghost": 1})
        # a fresh Application on the same workspace reads the saved preferences
        self.assertEqual(app.preferences()["webAccess"], False)


    def test_command_tools_are_off_by_default_and_follow_both_switches(self):
        from cw_core.policy.engine import ToolSpec

        root = _workspace(self)
        app = Application(root, model=FakeModel([{"text": "ok"}]), auto_allow=autopilot_allows)
        self.addCleanup(app.close)
        app.policy.host_policy = None  # the test host caps risk at 2; a real DSH host allows R3 asks
        scope = {"workspaceId": "w"}
        shell = ToolSpec(id="os.shell", version="1", risk=3, effect="process")
        script = ToolSpec(id="os.run_script", version="1", risk=3, effect="process")
        write = ToolSpec(id="fs.write", version="1", risk=1, effect="write_local")
        prefs = app.agent_settings()["preferences"]
        self.assertIs(prefs["commandAccess"], False)
        self.assertIs(prefs["budgetAsked"], False)
        for tool in (shell, script):
            decision = app.policy.decide(subject="author:local", tool=tool, scope=scope)
            self.assertEqual(decision.outcome, "deny")
            self.assertIn("允许运行电脑命令和脚本", decision.reason)
        self.assertEqual(app.policy.decide(subject="author:local", tool=write, scope=scope).outcome, "allow")
        app.update_preferences({"commandAccess": True})
        # Turned on, a command still needs the author's one-off approval.
        self.assertEqual(app.policy.decide(subject="author:local", tool=shell, scope=scope).outcome, "ask")
        # The files switch also stops commands, which the old "shell." prefix check missed.
        app.update_preferences({"computerAccess": False})
        self.assertEqual(app.policy.decide(subject="author:local", tool=shell, scope=scope).outcome, "deny")
        self.assertEqual(app.policy.decide(subject="author:local", tool=write, scope=scope).outcome, "deny")
        with self.assertRaises(Invalid):
            app.update_preferences({"commandAccess": "yes"})
        app.update_preferences({"budgetAsked": True})
        self.assertIs(app.preferences()["budgetAsked"], True)

    def test_setting_a_spend_cap_answers_the_first_use_prompt(self):
        root = _workspace(self)
        app = Application(root, model=FakeModel([{"text": "ok"}]), auto_allow=autopilot_allows)
        self.addCleanup(app.close)
        caps = []

        class Engine:
            def set_daily_budget(self, value): caps.append(value)
            def daily_budget(self): return caps[-1] if caps else None

        app.engine = Engine()
        view = app.preferences_view()
        self.assertIs(view["budgetAsked"], False)
        self.assertIsNone(view["dailyBudgetCny"])
        view = app.update_preferences({"dailyBudgetCny": "20"})
        self.assertEqual((view["dailyBudgetCny"], view["budgetAsked"]), ("20", True))

class WritingDepthTests(unittest.TestCase):
    def test_workflow_not_effort_sets_scene_outlines_and_review_rounds(self):
        engine = FakeEngine()
        # A high thinking level alone no longer changes the writing pipeline.
        engine.ai = {"multi_model": True, "roles": {"B": {"reasoning_effort": "xhigh"}}}
        tools = register_novel_engine_tools(ToolRegistry(), EngineClient("http://127.0.0.1:1", opener=engine))
        tools.write_chapters({"projectId": "p1", "count": 1}, _ctx())
        body = [c for c in engine.calls if c[1] == "/api/projects/p1/generate"][-1][2]
        self.assertEqual((body["scenes"], body["max_revisions"]), (1, 1))  # auto: one chapter → standard
        tools.write_chapters({"projectId": "p1", "count": 8}, _ctx("op-key-111111"))
        body = [c for c in engine.calls if c[1] == "/api/projects/p1/generate"][-1][2]
        self.assertEqual((body["scenes"], body["max_revisions"]), (1, 1))  # auto: a batch stays standard
        tools.workflow_setting = lambda: "full"
        tools.write_chapters({"projectId": "p1", "count": 1}, _ctx("op-key-222222"))
        body = [c for c in engine.calls if c[1] == "/api/projects/p1/generate"][-1][2]
        self.assertEqual((body["scenes"], body["max_revisions"]), (2, 2))
        tools.write_chapters({"projectId": "p1", "count": 1, "workflow": "direct", "maxRevisions": 1},
                             _ctx("op-key-333333"))
        body = [c for c in engine.calls if c[1] == "/api/projects/p1/generate"][-1][2]
        self.assertEqual((body["scenes"], body["max_revisions"]), (0, 1))


class BatchCostEstimateTests(unittest.TestCase):
    def test_estimate_uses_recent_chapter_average(self):
        from cw_adapters.novel_engine import estimate_batch_cost
        report = {"chapters": [{"key": ["/b", 0], "cost_cny": "9"},
                               {"key": ["/b", 1], "cost_cny": "1.0"},
                               {"key": ["/b", 2], "cost_cny": "3.0"},
                               {"key": ["/b", 3], "cost_cny": "0"}]}
        self.assertEqual({"perChapterCny": 2.0, "totalCny": 10.0, "basisChapters": 2},
                         estimate_batch_cost(report, 5))
        self.assertIsNone(estimate_batch_cost({"chapters": []}, 5))
        self.assertIsNone(estimate_batch_cost(None, 5))


class ChapterHistoryTests(unittest.TestCase):
    def test_versions_diff_and_restore(self):
        calls = []

        def engine(request, timeout=None):
            method = request.get_method()
            path = request.full_url.split("127.0.0.1:1", 1)[1]
            body = json.loads(request.data.decode("utf-8")) if request.data else None
            calls.append((method, path, body))
            if path == "/api/projects/p1/chapters/3/versions":
                return _Response(json.dumps({"current_version_uid": "ver_0002_bbbbbbbb", "versions": [
                    {"version_id": "ver_0002_bbbbbbbb", "current": True, "secret": "x"},
                    {"version_id": "ver_0001_aaaaaaaa", "current": False}]}).encode())
            if path == "/api/projects/p1/chapters/3/versions/ver_0001_aaaaaaaa":
                return _Response(json.dumps({"body": "第一行\n旧的第二行"}, ensure_ascii=False).encode())
            if path == "/api/projects/p1/chapters/3" and method == "GET":
                return _Response(json.dumps({"content": "第一行\n新的第二行\n第三行"}, ensure_ascii=False).encode())
            if path == "/api/projects/p1/chapters/3/restore":
                return _Response(json.dumps({"ok": True}).encode())
            raise AssertionError(path)

        tools = register_novel_engine_tools(ToolRegistry(), EngineClient("http://127.0.0.1:1", opener=engine))
        listing = tools.chapter_versions({"projectId": "p1", "chapter": 3})
        self.assertEqual(listing["current"], "ver_0002_bbbbbbbb")
        self.assertNotIn("secret", listing["versions"][0])
        diff = tools.chapter_diff({"projectId": "p1", "chapter": 3, "from": "ver_0001_aaaaaaaa"})
        self.assertEqual((diff["added"], diff["removed"]), (2, 1))
        self.assertIn("+新的第二行", diff["diff"])
        tools.restore_chapter({"projectId": "p1", "chapter": 3, "versionId": "ver_0001_aaaaaaaa"}, _ctx())
        self.assertEqual(calls[-1][2]["version_id"], "ver_0001_aaaaaaaa")
        with self.assertRaises(Invalid):
            tools.chapter_diff({"projectId": "p1", "chapter": 3})


class DailyCapTests(unittest.TestCase):
    def test_daily_cap_counts_every_book(self):
        from integration import costs, resource_policy

        root = _workspace(self)
        db = str(Path(root) / "costs.sqlite3")
        policy = resource_policy.limits({"resource_policy": {"daily_cost_cny": "1"}})
        costs.reserve_request(db, str(Path(root) / "a"), 1, "B", tokens=10, cost_cny="0.6", limits=policy)
        with self.assertRaises(costs.BudgetExceeded) as caught:
            costs.reserve_request(db, str(Path(root) / "b"), 1, "B", tokens=10, cost_cny="0.6", limits=policy)
        self.assertIn("今天", str(caught.exception))


class PlanModeTests(unittest.TestCase):
    def test_plan_turn_reads_only_then_approval_runs_it(self):
        root = _workspace(self)
        model = FakeModel([{"text": "1. 先读大纲\n2. 写第一章"}, {"text": "好的，开始执行"}])
        app = Application(root, model=model, auto_allow=autopilot_allows)
        self.addCleanup(app.close)
        session = app.create_session(label="project:p1")
        app.submit_turn(session["sessionId"], "帮我规划接下来三章", client_message_id="c-plan-1", mode="plan")
        snap = app.snapshot(session["sessionId"])
        self.assertEqual(snap["plan"]["status"], "pending")
        self.assertIn("写第一章", snap["plan"]["text"])
        with self.assertRaises(Invalid):
            app.decide_plan(snap["plan"]["planId"], decision="edit", text="")
        result = app.decide_plan(snap["plan"]["planId"], decision="approve", client_message_id="c-plan-2")
        self.assertEqual(result["decision"], "approve")
        app._turn_executor.shutdown(wait=True)
        self.assertIsNone(app.snapshot(session["sessionId"])["plan"])
        with self.assertRaises(Conflict):
            app.decide_plan(snap["plan"]["planId"], decision="approve")


if __name__ == "__main__":
    unittest.main()
