"""0.8.6: the author can watch the agent think (live trace + stored trace)."""

import asyncio
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "webnovel-writer" / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_adapters.os_tools.fs import register_fs_tools  # noqa: E402
from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.agent.loop import AgentLoop  # noqa: E402
from cw_core.agent.registry import ToolRegistry  # noqa: E402
from cw_core.agent.steps import RunStore  # noqa: E402
from cw_core.agent.trace import RunTrace, scrub, tool_label  # noqa: E402
from cw_core.policy.approvals import ApprovalService  # noqa: E402
from cw_core.policy.engine import PolicyEngine  # noqa: E402
from cw_core.policy.grants import GrantStore  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.model import ModelEvent  # noqa: E402
from cw_core.sessions.journal import SessionJournal  # noqa: E402


class StreamingFake(FakeModel):
    """Emits live previews first, like GatewayModelPort with a streaming provider."""

    def __init__(self, script, previews, observe=None):
        super().__init__(script)
        self.previews = previews
        self.observe = observe

    def stream(self, request, cancel=None):
        for item in self.previews.pop(0) if self.previews else []:
            yield item
            if self.observe:
                self.observe()
        yield from super().stream(request, cancel)


class TraceUnitTests(unittest.TestCase):
    def test_labels_and_fallback(self):
        self.assertEqual("读取第 37 章", tool_label("novel.read_chapter", {"chapter": 37}))
        self.assertEqual("交给执笔助手写 2 章", tool_label("novel.write_chapters", {"count": 2}))
        self.assertEqual("x.unknown", tool_label("x.unknown", {}))
        self.assertEqual("查天气", tool_label("x.weather", {}, "查天气（示例），更多"))

    def test_scrub_masks_credentials(self):
        text = scrub("key is sk-abcdefghijklmnop and Bearer abcdefghijk, api_key=hunter2secret ok")
        self.assertNotIn("sk-abcdefghijklmnop", text)
        self.assertNotIn("abcdefghijk,", text)
        self.assertNotIn("hunter2secret", text)
        self.assertIn("ok", text)

    def test_reset_drops_partial_preview_and_final_is_not_duplicated(self):
        now = [100.0]
        trace = RunTrace(now=lambda: now[0])
        trace.begin_think()
        trace.reasoning_preview("先想A")
        trace.preview_reset()
        trace.reasoning_preview("重新想B")
        now[0] += 2.5
        trace.reasoning_final("重新想B")
        trace.end_think()
        view = trace.stored()
        self.assertEqual("重新想B", view["reasoning"]["text"])
        self.assertEqual(2500, view["thinkingMs"])
        self.assertEqual(2, view["thoughtSeconds"])
        self.assertEqual("completed", view["steps"][0]["status"])

    def test_no_reasoning_means_null(self):
        trace = RunTrace()
        trace.begin_think()
        trace.end_think()
        self.assertIsNone(trace.live()["reasoning"])


class LoopTraceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book_dir = Path(self.tmp.name) / "book"
        self.book_dir.mkdir()
        (self.book_dir / "a.txt").write_text("hello", encoding="utf-8")
        self.db = WorkspaceDatabase(Path(self.tmp.name) / "ws" / "workspace.sqlite3")
        self.clock = FixedClock()
        self.journal = SessionJournal(self.db, "ws_1", self.clock)
        self.store = RunStore(self.db, self.clock)
        self.policy = PolicyEngine(GrantStore(self.db, self.clock), ApprovalService(self.db, self.clock), self.clock)
        self.tools = ToolRegistry()
        register_fs_tools(self.tools)
        self.session = self.journal.create_session(book_id="bk_1")
        self.scope = {"workspaceId": "ws_1", "bookId": "bk_1", "rootIds": [str(self.book_dir)]}

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_live_trace_during_run_and_stored_on_message(self):
        seen = []
        loop = None

        def observe():
            seen.append(loop.traces.live(run_id))

        model = StreamingFake(
            [{"toolCalls": [{"name": "fs.read", "args": {"path": str(self.book_dir / "a.txt")}}],
              "reasoning": "先读文件"},
             {"text": "读完了。", "reasoning": "可以回答了"}],
            [[ModelEvent("reasoning_preview", text="先读"), ModelEvent("reasoning_preview", text="文件")],
             [ModelEvent("reasoning_preview", text="可以回答了")]],
            observe=observe,
        )
        loop = AgentLoop(model=model, tools=self.tools, policy=self.policy, journal=self.journal,
                         store=self.store, clock=self.clock, services={})
        started = loop.start_run(session_id=self.session["sessionId"], book_id="bk_1",
                                 subject="author:local", text="读一下", client_message_id="c1")
        run_id = started["run"]["runId"]
        result = loop.execute(run_id, user_text="读一下", scope=self.scope)
        self.assertEqual("completed", result["run"]["state"])
        self.assertTrue(seen[0]["reasoning"]["streaming"])
        self.assertEqual("先读", seen[0]["reasoning"]["text"])
        # Finished: no live trace, stored trace attached to the reply.
        self.assertIsNone(loop.traces.live(run_id))
        stored = loop.traces.for_run(run_id)
        self.assertFalse(stored["reasoning"]["streaming"])
        self.assertIn("先读文件", stored["reasoning"]["text"])
        self.assertIn("可以回答了", stored["reasoning"]["text"])
        self.assertEqual(1, stored["reasoning"]["text"].count("先读文件"))
        kinds = [(s["kind"], s["status"]) for s in stored["steps"]]
        self.assertEqual([("think", "completed"), ("tool", "completed"), ("think", "completed"),
                          ("answer", "completed")], kinds)
        self.assertEqual("读取文件", stored["steps"][1]["label"])
        reply = [m for m in self.journal.messages(self.session["sessionId"]) if m["role"] == "assistant"][-1]
        attached = loop.traces.for_messages([reply["messageId"]])
        self.assertIn(reply["messageId"], attached)
        self.assertIn("thoughtSeconds", attached[reply["messageId"]])
        # The model context still gets exactly the final reasoning, not previews.
        second = model.requests[1].messages
        turn = next(m for m in second if m.get("tool_calls"))
        self.assertEqual("先读文件", turn["reasoning_content"])

    def test_failed_tool_step_is_marked_failed(self):
        model = FakeModel([{"toolCalls": [{"name": "fs.read", "args": {"path": str(self.book_dir / "nope.txt")}}]},
                           {"text": "没找到文件。"}])
        loop = AgentLoop(model=model, tools=self.tools, policy=self.policy, journal=self.journal,
                         store=self.store, clock=self.clock, services={})
        started = loop.start_run(session_id=self.session["sessionId"], book_id="bk_1",
                                 subject="author:local", text="读", client_message_id="c2")
        loop.execute(started["run"]["runId"], user_text="读", scope=self.scope)
        steps = loop.traces.for_run(started["run"]["runId"])["steps"]
        tool = next(s for s in steps if s["kind"] == "tool")
        self.assertEqual("failed", tool["status"])
        self.assertTrue(tool.get("detail"))


class _FakeContent:
    def __init__(self, chunks):
        self.chunks = chunks

    async def iter_any(self):
        for chunk in self.chunks:
            yield chunk


class _FakeResponse:
    def __init__(self, chunks):
        self.content = _FakeContent(chunks)


class ToolStreamParserTests(unittest.TestCase):
    def _service(self):
        from services.ai_service import AIService

        return AIService.__new__(AIService)

    def test_assembles_reasoning_text_tool_calls_and_usage(self):
        frames = [
            ": working\n\n",
            'data: {"choices":[{"delta":{"reasoning_content":"想一"}}]}\n\n',
            'data: {"choices":[{"delta":{"reasoning_content":"想二"}}]}\n\ndata: {"choices":[{"delta":{"content":"好"}}]}\n',
            '\ndata: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"fs__read","arguments":"{\\"pa"}}]}}]}\n\n',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"th\\":1}"}}]},"finish_reason":"tool_calls"}]}\n\n',
            'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":7}}\n\ndata: [DONE]\n\n',
        ]
        got = []
        data = asyncio.run(self._service()._read_tool_stream(
            _FakeResponse([f.encode("utf-8") for f in frames]), lambda k, t: got.append((k, t))))
        message = data["choices"][0]["message"]
        self.assertEqual("想一想二", message["reasoning_content"])
        self.assertEqual("好", message["content"])
        self.assertEqual('{"path":1}', message["tool_calls"][0]["function"]["arguments"])
        self.assertEqual("fs__read", message["tool_calls"][0]["function"]["name"])
        self.assertEqual("tool_calls", data["choices"][0]["finish_reason"])
        self.assertEqual(7, data["usage"]["completion_tokens"])
        self.assertEqual([("reasoning", "想一"), ("reasoning", "想二"), ("text", "好")], got)

    def test_cut_stream_is_an_error(self):
        frames = [b'data: {"choices":[{"delta":{"content":"half"}}]}\n\n']
        with self.assertRaises(ConnectionError):
            asyncio.run(self._service()._read_tool_stream(_FakeResponse(frames), None))

    def test_error_frame_raises_http_error(self):
        from services.ai_service import AIHTTPError

        frames = [b'data: {"error":{"message":"bad","status":401,"code":"DSH_MODEL_FAILED"}}\n\ndata: [DONE]\n\n']
        with self.assertRaises(AIHTTPError) as caught:
            asyncio.run(self._service()._read_tool_stream(_FakeResponse(frames), None))
        self.assertEqual(401, caught.exception.http_status)


class LiveCallTests(unittest.TestCase):
    def test_previews_then_result_in_order(self):
        from manager.agent_v1 import _live_call
        from services.ai_service import MODEL_DELTA_SINK

        def call():
            sink = MODEL_DELTA_SINK.get()
            sink("reasoning", "a")
            sink("reset", "")
            sink("reasoning", "b")
            sink("text", "c")
            return {"content": "c"}

        out = list(_live_call(call))
        kinds = [v.type if k == "preview" else k for k, v in out]
        self.assertEqual(["reasoning_preview", "preview_reset", "reasoning_preview", "text_preview", "result"], kinds)
        self.assertIsNone(MODEL_DELTA_SINK.get())

    def test_errors_propagate(self):
        from manager.agent_v1 import _live_call

        def call():
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            list(_live_call(call))


if __name__ == "__main__":
    unittest.main()


class EffectiveEffortLedgerTests(unittest.TestCase):
    def test_loop_records_the_level_that_runs(self):
        from cw_core.ports.model import Binding

        loop = AgentLoop.__new__(AgentLoop)
        self.assertEqual("medium", loop._effective_effort(Binding("p", "m"), "medium"))
        loop.effort_resolver = lambda binding, effort: "high"
        self.assertEqual("high", loop._effective_effort(Binding("p", "m"), "medium"))
        loop.effort_resolver = lambda binding, effort: 1 / 0
        self.assertEqual("medium", loop._effective_effort(Binding("p", "m"), "medium"))


class AskVersusDoPromptTests(unittest.TestCase):
    def test_engine_prompt_keeps_questions_from_starting_paid_jobs(self):
        from cw_adapters.novel_engine import ENGINE_SYSTEM_PROMPT

        self.assertIn("分清「问」和「办」", ENGINE_SYSTEM_PROMPT)
        self.assertIn("不要自行派发", ENGINE_SYSTEM_PROMPT)
