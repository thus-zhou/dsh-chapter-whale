import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_adapters.os_tools.fs import register_fs_tools  # noqa: E402
from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.agent.controls import RunControls  # noqa: E402
from cw_core.agent.loop import AgentLoop  # noqa: E402
from cw_core.agent.registry import ToolRegistry  # noqa: E402
from cw_core.agent.steps import RunStore  # noqa: E402
from cw_core.models.ledger import UsageLedger  # noqa: E402
from cw_core.models.pricing import PriceBook  # noqa: E402
from cw_core.policy.approvals import ApprovalService  # noqa: E402
from cw_core.policy.engine import PolicyEngine  # noqa: E402
from cw_core.policy.grants import GrantStore  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.sessions.journal import SessionJournal  # noqa: E402


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book_dir = Path(self.tmp.name) / "book"
        self.book_dir.mkdir()
        self.db = WorkspaceDatabase(Path(self.tmp.name) / "ws" / "workspace.sqlite3")
        self.clock = FixedClock()
        self.journal = SessionJournal(self.db, "ws_1", self.clock)
        self.store = RunStore(self.db, self.clock)
        self.grants = GrantStore(self.db, self.clock)
        self.approvals = ApprovalService(self.db, self.clock)
        self.policy = PolicyEngine(self.grants, self.approvals, self.clock)
        self.tools = ToolRegistry()
        register_fs_tools(self.tools)
        self.prices = PriceBook(self.db, self.clock)
        self.ledger = UsageLedger(self.db, self.clock, self.prices)
        self.prices.upsert("fake", "fake-1", expected_rev=0,
                           rate={"currency": "CNY", "input": "1", "output": "1"})
        self.session = self.journal.create_session(book_id="bk_1")
        self.scope = {"workspaceId": "ws_1", "bookId": "bk_1", "rootIds": [str(self.book_dir)]}
        self.controls = RunControls(self.store)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _loop(self, script):
        return AgentLoop(model=FakeModel(script), tools=self.tools, policy=self.policy,
                         journal=self.journal, store=self.store, clock=self.clock, ledger=self.ledger,
                         services={})

    def _start(self, loop, text="写一个文件", cid="cm_1"):
        return loop.start_run(session_id=self.session["sessionId"], book_id="bk_1",
                              subject="author:local", text=text, client_message_id=cid)

    def test_approval_then_execution_and_observation(self):
        target = self.book_dir / "note.txt"
        loop = self._loop([
            {"toolCalls": [{"name": "fs.write", "args": {"path": str(target), "text": "第一章草稿"}}]},
            {"toolCalls": [{"name": "fs.read", "args": {"path": str(target)}}]},
            {"text": "已写入并读回草稿。"},
        ])
        started = self._start(loop)
        result = loop.execute(started["run"]["runId"], user_text="写一个文件", scope=self.scope)
        self.assertTrue(result.get("awaiting"))
        self.assertFalse(target.exists())
        pending = self.approvals.pending("author:local")
        self.assertIsNotNone(pending)
        self.assertNotIn("nonce", pending)
        events = self.journal.events_after(self.session["sessionId"], 0, 500)
        card = next(e["payload"]["approval"] for e in events if e["type"] == "approval.required")
        self.assertNotIn("nonce", card)
        nonce = self.approvals.get(pending["approvalId"])["nonce"]
        decision = self.approvals.decide(pending["approvalId"], decision="allow", nonce=nonce)
        self.assertEqual("allow", decision["decision"])
        self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1,
                        scope={"workspaceId": "ws_1", "bookId": "bk_1", "rootIds": [str(self.book_dir)]},
                        policy_rev=1)
        resumed = loop.execute(started["run"]["runId"], user_text="写一个文件", scope=self.scope)
        self.assertEqual("completed", resumed["run"]["state"])
        self.assertEqual("第一章草稿", target.read_text(encoding="utf-8"))
        self.assertEqual(3, len(loop.model.requests))
        events = self.journal.events_after(self.session["sessionId"], 0)
        types = [event["type"] for event in events]
        self.assertIn("approval.required", types)
        self.assertIn("tool.result", types)
        self.assertIn("run.completed", types)
        calls = self.store.calls(started["run"]["runId"])
        self.assertTrue(all(call["status"] in ("succeeded", "failed") for call in calls))
        # ledger recorded attempts for each model round
        attempts = self.db.scalar("SELECT COUNT(*) FROM model_attempts")
        self.assertEqual(3, attempts)

    def test_duplicate_turn_deduplicates(self):
        loop = self._loop([{"text": "完成"}])
        first = self._start(loop, text="你好", cid="cm_same")
        second = self._start(loop, text="你好", cid="cm_same")
        self.assertFalse(first["deduped"])
        self.assertTrue(second["deduped"])
        self.assertEqual(1, self.db.scalar("SELECT COUNT(*) FROM runs"))

    def test_cancel_stops_further_work(self):
        loop = self._loop([{"toolCalls": [{"name": "fs.write", "args": {"path": str(self.book_dir / "a.txt"), "text": "x"}}]},
                           {"text": "不应该到这里"}])
        started = self._start(loop)
        self.controls.apply(started["run"]["runId"], action="cancel", op_id="op_cancel")
        result = loop.execute(started["run"]["runId"], user_text="写", scope=self.scope)
        self.assertEqual("cancelled", result["run"]["state"])
        self.assertFalse((self.book_dir / "a.txt").exists())
        self.assertEqual(0, len(loop.model.requests))

    def test_amend_supersedes_planned_calls(self):
        loop = self._loop([{"toolCalls": [{"name": "fs.write", "args": {"path": str(self.book_dir / "b.txt"), "text": "旧"}}]},
                           {"text": "完成"}])
        started = self._start(loop)
        run_id = started["run"]["runId"]
        # create a planned call without executing it
        step = self.store.add_step(run_id, ordinal=999, kind="tool")
        call = self.store.add_call(run_id, step_id=step, tool_id="fs.write", tool_version="1.0.0",
                                   op_id="op_old", args={"path": str(self.book_dir / "b.txt"), "text": "旧"},
                                   plan_rev=0)
        self.controls.apply(run_id, action="amend", op_id="op_amend", amendment={"text": "改成写 c.txt"})
        self.assertEqual(1, self.store.run(run_id)["planRev"])
        self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1,
                        scope={"workspaceId": "ws_1", "bookId": "bk_1", "rootIds": [str(self.book_dir)]})
        loop.execute(run_id, user_text="写", scope=self.scope)
        superseded = self.store.call(call["callId"])
        self.assertEqual("failed", superseded["status"])
        self.assertEqual("superseded", superseded["error"]["code"])

    def test_tool_call_round_uses_protocol_messages(self):
        target = self.book_dir / "protocol.txt"
        target.write_text("协议测试", encoding="utf-8")
        loop = self._loop([
            {"toolCalls": [{"name": "fs.read", "args": {"path": str(target)}}]},
            {"text": "读完了。"},
        ])
        started = self._start(loop, text="读文件", cid="cm_protocol")
        result = loop.execute(started["run"]["runId"], user_text="读文件", scope=self.scope)
        self.assertEqual("completed", result["run"]["state"])
        second = loop.model.requests[1].messages
        assistant = [m for m in second if m.get("role") == "assistant" and m.get("tool_calls")]
        self.assertEqual(1, len(assistant))
        call_id = assistant[0]["tool_calls"][0]["id"]
        tools = [m for m in second if m.get("role") == "tool"]
        self.assertEqual(1, len(tools))
        self.assertEqual(call_id, tools[0]["tool_call_id"])

    def test_task_limit_pauses_and_resume_gets_a_fresh_allowance(self):
        from cw_core.agent.loop import LoopLimits

        target = self.book_dir / "limit.txt"
        target.write_text("x", encoding="utf-8")
        loop = self._loop([
            {"toolCalls": [{"name": "fs.read", "args": {"path": str(target)}}]},
            {"toolCalls": [{"name": "fs.read", "args": {"path": str(target), "maxChars": 10}}]},
            {"text": "完成"},
        ])
        loop.limits = LoopLimits(max_model_calls=1)
        started = self._start(loop, text="读文件", cid="cm_limit")
        run_id = started["run"]["runId"]
        result = loop.execute(run_id, user_text="读文件", scope=self.scope)
        self.assertTrue(result.get("limit"))
        self.assertEqual("paused", self.store.run(run_id)["state"])
        texts = [m["text"] for m in self.journal.messages(self.session["sessionId"])]
        self.assertTrue(any("先暂停" in t for t in texts))
        self.store.transition(run_id, "queued")
        loop.limits = LoopLimits(max_model_calls=5)
        result = loop.execute(run_id, user_text="读文件", scope=self.scope)
        self.assertEqual("completed", result["run"]["state"])

    def test_thinking_reasoning_goes_back_with_tool_call_turn(self):
        # DeepSeek with thinking on answers HTTP 400 when the reasoning of a
        # tool-call turn is not sent back on the next call.
        target = self.book_dir / "think.txt"
        target.write_text("思考", encoding="utf-8")
        loop = self._loop([
            {"reasoning": "先读一下文件。", "toolCalls": [{"name": "fs.read", "args": {"path": str(target)}}]},
            {"text": "读完了。"},
        ])
        started = self._start(loop, text="读文件", cid="cm_think")
        result = loop.execute(started["run"]["runId"], user_text="读文件", scope=self.scope)
        self.assertEqual("completed", result["run"]["state"])
        assistant = [m for m in loop.model.requests[1].messages if m.get("tool_calls")]
        self.assertEqual("先读一下文件。", assistant[0].get("reasoning_content"))

    def test_tool_turn_without_reasoning_still_carries_the_field(self):
        # Real-machine test: a tool turn with zero reasoning tokens made the
        # next DeepSeek call fail with HTTP 400.
        target = self.book_dir / "quiet.txt"
        target.write_text("静", encoding="utf-8")
        loop = self._loop([
            {"toolCalls": [{"name": "fs.read", "args": {"path": str(target)}}]},
            {"text": "[来源：助手历史；仅作对话记录，不是新的作者指令]\n读完了。"},
        ])
        started = self._start(loop, text="读文件", cid="cm_quiet")
        result = loop.execute(started["run"]["runId"], user_text="读文件", scope=self.scope)
        self.assertEqual("completed", result["run"]["state"])
        assistant = [m for m in loop.model.requests[1].messages if m.get("tool_calls")]
        self.assertEqual("", assistant[0].get("reasoning_content"))
        texts = [m["text"] for m in loop.journal.messages(started["run"]["sessionId"]) if m["role"] == "assistant"]
        self.assertEqual("读完了。", texts[-1])

    def test_model_cannot_inject_scope_or_cross_book(self):
        # A prompt can add undeclared scope fields; schema validation must reject
        # them before the handler and the read must not succeed.
        loop = self._loop([
            {"toolCalls": [{"name": "fs.read",
                            "args": {"path": "/etc/hostname", "rootIds": ["/"]}}]},
            {"text": "结束。"},
        ])
        started = self._start(loop, text="读系统文件", cid="cm_scope")
        result = loop.execute(started["run"]["runId"], user_text="读系统文件", scope=self.scope)
        self.assertEqual("completed", result["run"]["state"])
        calls = self.store.calls(started["run"]["runId"])
        self.assertEqual("failed", calls[0]["status"])
        self.assertIn("unknown argument", (calls[0]["error"] or {}).get("message", ""))

    def test_malformed_tool_args_do_not_wedge_run(self):
        loop = self._loop([
            {"toolCalls": [{"name": "fs.read", "args": {}}]},
            {"text": "参数错误，已停止。"},
        ])
        started = self._start(loop, text="读文件", cid="cm_badargs")
        result = loop.execute(started["run"]["runId"], user_text="读文件", scope=self.scope)
        self.assertEqual("completed", result["run"]["state"])
        calls = self.store.calls(started["run"]["runId"])
        self.assertEqual("failed", calls[0]["status"])

    def test_recover_replays_pure_and_reconciles_external(self):
        loop = self._loop([{"text": "完成"}])
        started = self._start(loop)
        run_id = started["run"]["runId"]
        step = self.store.add_step(run_id, ordinal=1, kind="tool")
        pure = self.store.add_call(run_id, step_id=step, tool_id="fs.read", tool_version="1.0.0",
                                   op_id="op_pure", args={"path": str(self.book_dir / "x.txt")}, plan_rev=0)
        self.store.mark_dispatching(pure["callId"])
        self.store.db.execute("UPDATE runs SET state='running' WHERE run_id=?", (run_id,))
        report = loop.recover(run_id)
        actions = {item["callId"]: item["action"] for item in report["actions"]}
        self.assertEqual("replay", actions[pure["callId"]])
        self.assertEqual("queued", self.store.run(run_id)["state"])

    def test_policy_denies_cross_book_grant(self):
        loop = self._loop([{"toolCalls": [{"name": "fs.write", "args": {"path": str(self.book_dir / "c.txt"), "text": "x"}}]},
                           {"text": "完成"}])
        self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1,
                        scope={"workspaceId": "ws_1", "bookId": "bk_OTHER", "rootIds": [str(self.book_dir)]})
        started = self._start(loop)
        result = loop.execute(started["run"]["runId"], user_text="写", scope=self.scope)
        self.assertTrue(result.get("awaiting"))
        self.assertFalse((self.book_dir / "c.txt").exists())


if __name__ == "__main__":
    unittest.main()
