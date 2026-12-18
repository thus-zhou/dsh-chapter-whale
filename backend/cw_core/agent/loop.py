"""Recoverable agent loop: model decides, tools execute, observations feed back."""

from __future__ import annotations

import hashlib
import json
import re
import os
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..errors import Conflict, CwError, Forbidden, Invalid, NeedsReconciliation
from ..ids import new_id
from ..ports.model import Binding, CancelToken, ModelRequest
from ..timeutil import iso_utc
from .context import ContextBuilder
from .registry import ToolContext, ToolRegistry
from .steps import RunStore
from .trace import TraceStore

SYSTEM_PROMPT = """你是码章鲸的作者助理。你只通过工具读取和修改作品，不能声称未执行的操作已经完成。
规则：
1. 先读取必要资料再写作；工具返回错误时调整计划，不要重复相同参数的失败调用。
2. 修改正文、调用外部平台、产生费用、运行命令需要作者授权；缺少授权时停下等待。
3. 不编造作品事实；引用设定时说明来源章节。
4. 完成时用简短中文说明做了什么、改动了哪些资源、还需要作者决定什么。"""

_SOURCE_TAG = re.compile(r"^\s*\[来源：[^\]\n]{0,80}\]\s*")


def _strip_source_tags(text: str) -> str:
    """Drop provenance tags a model copied from its context into its reply."""
    previous = None
    while previous != text:
        previous, text = text, _SOURCE_TAG.sub("", text, count=1)
    return text


@dataclass
class LoopLimits:
    max_rounds: int = 16
    max_calls: int = 32
    no_progress_limit: int = 2
    # Optional per-task guard rails (None = no limit, the default).  Hitting
    # one pauses the task (it can be resumed) instead of failing it.  The
    # author's settings (loop.task_limits) and a run budget
    # {"maxSeconds", "maxModelCalls"} override these.
    max_seconds: Optional[float] = None
    max_model_calls: Optional[int] = None


class AgentLoop:
    def __init__(
        self,
        *,
        model,
        tools: ToolRegistry,
        policy,
        journal,
        store: RunStore,
        clock,
        limits: LoopLimits | None = None,
        ledger=None,
        router: Optional[Callable[[str], Tuple[Binding, str, str]]] = None,
        default_binding: Binding | None = None,
        services: Optional[Dict[str, Any]] = None,
        system_prompt: Optional[str] = None,
    ) -> None:
        self.system_prompt = system_prompt or SYSTEM_PROMPT
        self.model = model
        self.tools = tools
        self.policy = policy
        self.journal = journal
        self.store = store
        self.clock = clock
        self.limits = limits or LoopLimits()
        self.ledger = ledger
        self.router = router
        self.default_binding = default_binding or Binding("fake", "fake-1")
        self.services = services or {}
        self.current_fence: Dict[str, int] = {}
        self.cancel_tokens: Dict[str, CancelToken] = {}
        # What the author watches while a run works: live reasoning + steps.
        self.traces = TraceStore(store.db)

    # -- public API -------------------------------------------------------
    def start_run(
        self,
        *,
        session_id: str,
        book_id: Optional[str],
        subject: str,
        text: str,
        client_message_id: Optional[str] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
        purpose: str = "turn",
        run_mode: str = "interactive",
        budget: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        digest = self.journal.digest({"text": text, "attachments": attachments or []})
        existing = None
        if client_message_id:
            existing = self.journal.dedupe_turn(session_id, client_message_id, digest)
        if existing:
            return {"deduped": True, "message": existing["message"], "response": existing["response"]}
        run = self.store.create_run(session_id=session_id, book_id=book_id, subject=subject,
                                    purpose=purpose, budget=budget, run_mode=run_mode)
        try:
            message = self.journal.add_message(
                session_id, role="user", text=text, client_message_id=client_message_id,
                attachments=attachments or [], status="accepted",
                request_digest=digest,
            )
        except Exception:
            # A concurrent retry won the UNIQUE(session_id, client_message_id)
            # insert.  Drop the run we just created and return the winner's
            # stored response instead of surfacing a raw IntegrityError.
            with self.store.db.tx():
                self.store.db.execute("DELETE FROM runs WHERE run_id=?", (run["runId"],))
            existing = self.journal.dedupe_turn(session_id, client_message_id, digest) if client_message_id else None
            if existing:
                return {"deduped": True, "message": existing["message"], "response": existing["response"]}
            raise
        self.journal.append(
            "run.queued",
            {"runId": run["runId"], "messageId": message["messageId"], "text": text},
            session_id=session_id, book_id=book_id,
        )
        response = {
            "runId": run["runId"],
            "messageId": message["messageId"],
            "sessionRev": self.journal.session(session_id)["revision"],
        }
        if client_message_id:
            self._store_turn_response(session_id, client_message_id, response)
        return {"deduped": False, "run": run, "message": message, "response": response}

    def _store_turn_response(self, session_id: str, client_message_id: str, response: Dict[str, Any]) -> None:
        with self.store.db.tx():
            self.store.db.execute(
                "UPDATE messages SET response_json=?, status='completed'"
                " WHERE session_id=? AND client_message_id=?",
                (json.dumps(response, ensure_ascii=False), session_id, client_message_id),
            )

    def cancel(self, run_id: str) -> bool:
        """Interrupt the live model/tool wait after RunControls persists cancellation."""
        token = self.cancel_tokens.get(run_id)
        if token is None:
            return False
        token.cancel()
        return True

    def execute(
        self,
        run_id: str,
        *,
        user_text: str,
        scope: Dict[str, Any],
        run_mode: str = "interactive",
        approved_calls: Optional[set[str]] = None,
        owner: Optional[str] = None,
    ) -> Dict[str, Any]:
        # A constant owner made acquire_lease re-entrant for every caller, so two
        # concurrent executes both won the same run.  Each execution gets its own
        # identity; a process restart simply leaves the old lease to expire.
        owner = owner or f"worker:{os.getpid()}:{uuid.uuid4().hex}"
        run = self.store.run(run_id)
        if run["state"] in ("completed", "failed", "cancelled"):
            return {"run": run, "events": []}
        try:
            fence = self.store.acquire_lease(run_id, owner)
        except Conflict as exc:
            return {"run": run, "events": [], "blocked": exc.message}
        self.current_fence[run_id] = fence
        cancel = CancelToken()
        self.cancel_tokens[run_id] = cancel
        self.store.transition(run_id, "running")
        trace = self.traces.open(run_id)
        trace_message: Dict[str, Optional[str]] = {"id": None}
        self.journal.append("run.started", {"runId": run_id}, session_id=run["sessionId"], book_id=run["bookId"])
        history = ContextBuilder(self.journal, books=self.services.get("book_store")).build(run["sessionId"], book_id=run["bookId"])
        if history and history[-1]["role"] == "user" and history[-1]["content"].strip() == user_text.strip():
            history = history[:-1]
        focus: List[Dict[str, Any]] = []
        try:
            label = str(self.journal.session(run["sessionId"]).get("label") or "")
        except Exception:  # noqa: BLE001 - a missing label only drops the hint
            label = ""
        if label.startswith("project:") and label != "project:home":
            focus.append({"role": "system", "content":
                          f"[会话上下文] 这是作品 projectId={label[len('project:'):]} 的主对话；"
                          "作者没有指明其他作品时，所有操作都针对这本书。"})
        planning = str(run.get("purpose") or "") == "plan"
        if planning:
            focus.append({"role": "system", "content": "[计划模式] 作者要先看计划再决定。这一轮只能查看信息，"
                          "不要执行任何修改。最后用编号列表写出你打算怎么做（每步做什么、会动哪些内容、"
                          "大概花多久），并说明哪些步骤需要作者确认。"})
        extra = getattr(self, "author_instructions", None)
        try:
            standing = str(extra() or "").strip() if callable(extra) else ""
        except Exception:  # noqa: BLE001 - preferences must never break a turn
            standing = ""
        if standing:
            focus.append({"role": "system", "content": "[作者的长期要求] 下面是作者在设置里写给你的要求，"
                          "与安全规则冲突时以安全规则为准：\n" + standing[:4000]})
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
            *focus,
            *history,
            {"role": "user", "content": user_text},
        ]
        # Resuming (after a pause, an approval or a crash): the model context is
        # rebuilt from the conversation, which does not hold this run's tool
        # results.  Without this note the model redid finished steps.
        done_note = self._finished_calls_note(run_id)
        if done_note:
            messages.append({"role": "system", "content": done_note})
        calls_used = 0
        no_progress = 0
        last_signature: Optional[str] = None
        rounds = 0
        started_at = time.monotonic()
        budget = run.get("budget") or {}
        author_limits: Dict[str, Any] = {}
        limits_source = getattr(self, "task_limits", None)
        try:
            author_limits = dict(limits_source() or {}) if callable(limits_source) else {}
        except Exception:  # noqa: BLE001 - settings must never break a turn
            author_limits = {}
        max_seconds = budget.get("maxSeconds") or author_limits.get("maxSeconds") or self.limits.max_seconds
        max_model_calls = budget.get("maxModelCalls") or author_limits.get("maxModelCalls") or self.limits.max_model_calls
        # Limits count from this execution, so "继续" gives a fresh allowance.
        steps_before = self._model_steps(run_id)
        try:
            while rounds < self.limits.max_rounds:
                current = self.store.run(run_id)
                if current["state"] in ("cancelled",):
                    return self._finish(run_id, "cancelled", "已取消", messages, fence)
                if current["state"] == "paused":
                    return {"run": current, "events": [], "paused": True}
                limit_note = None
                if max_seconds and time.monotonic() - started_at > float(max_seconds):
                    limit_note = f"这个任务已经连续跑了 {int(float(max_seconds) // 60)} 分钟，到了你设的上限"
                elif max_model_calls and self._model_steps(run_id) - steps_before >= int(max_model_calls):
                    limit_note = f"这个任务已经调用了 {max_model_calls} 次模型，到了你设的上限"
                if limit_note:
                    paused = self.store.transition(run_id, "paused")
                    note = self.journal.add_message(current["sessionId"], role="assistant",
                                                    text=f"{limit_note}，先暂停在这里，做完的部分都保留着。点“继续”我就接着做。")
                    trace_message["id"] = note.get("messageId")
                    self.journal.append("run.paused", {"runId": run_id, "reason": "limit"},
                                        session_id=current["sessionId"], book_id=current["bookId"])
                    return {"run": paused, "events": [], "paused": True, "limit": True}
                if current["amendment"] and not current["amendment"].get("consumed"):
                    if current["amendment"].get("kind") == "answer":
                        content = f"作者回答了你刚才的提问：{current['amendment']['text']}。按这个回答继续。"
                    else:
                        content = f"作者改令：{current['amendment']['text']}。旧计划尚未执行的步骤作废。"
                    messages.append({"role": "user", "content": content})
                    with self.store.db.tx():
                        self.store.db.execute(
                            "UPDATE runs SET amendment_json=? WHERE run_id=?",
                            (json.dumps({**current["amendment"], "consumed": True}, ensure_ascii=False), run_id),
                        )
                    self.journal.append("run.amended", {"runId": run_id, "text": current["amendment"]["text"]},
                                        session_id=current["sessionId"], book_id=current["bookId"])

                # 1) execute persisted planned calls (after approval or recovery)
                planned = [c for c in self.store.calls(run_id) if c["status"] in ("planned", "dispatching")]
                for call in planned:
                    if calls_used >= self.limits.max_calls:
                        break
                    plan_rev = self.store.run(run_id)["planRev"]
                    if call["planRev"] < plan_rev:
                        self.store.mark_error(call["callId"], {"code": "superseded", "message": "amended plan"})
                        self.journal.append("tool.superseded", {"runId": run_id, "callId": call["callId"]},
                                            session_id=current["sessionId"], book_id=current["bookId"])
                        continue
                    outcome = self._execute_call(run_id, call, scope, run_mode, fence,
                                                 approved=(approved_calls or set()))
                    self._trace_tool_end(trace, call["callId"], outcome)
                    calls_used += 1
                    if outcome == "awaiting":
                        state = self.store.run(run_id)
                        return {"run": state, "events": [], "awaiting": True}
                    if outcome not in ("cancelled", "unknown"):
                        resumed = self.store.call(call["callId"])
                        messages.append({"role": "system", "content": self._call_line(resumed, prefix="[刚恢复执行] ")})
                    if outcome == "cancelled":
                        self.store.transition(run_id, "cancelled")
                        return self._finish(run_id, "cancelled", "已取消", messages, fence)
                    if outcome == "unknown":
                        state = self.store.transition(run_id, "needs_reconciliation")
                        return {"run": state, "events": [], "needsReconciliation": True}

                # 2) model step
                rounds += 1
                step_id = self.store.add_step(run_id, ordinal=self.store.next_ordinal(run_id), kind="model",
                                              plan_rev=self.store.run(run_id)["planRev"])
                scene_candidate = str(run.get("purpose") or "general")
                from ..models.routing import SCENE_DEFAULTS
                binding, effort, scene = self._route(
                    scene_candidate if scene_candidate in SCENE_DEFAULTS else "general")
                config_service = self.services.get("config_service")
                config_rev = int(config_service.snapshot().get("revision", 0)) if config_service else 0
                attempt_id = None
                logical_call_id = new_id("lc")
                if self.ledger is not None:
                    try:
                        attempt = self.ledger.reserve(
                            logical_call_id=logical_call_id, ordinal=1, scope="book" if run["bookId"] else "workspace",
                            scene=scene, provider_id=binding.provider_id, model_id=binding.model_id,
                            config_rev=config_rev, effort_requested=effort,
                            effort_effective=self._effective_effort(binding, effort),
                            run_id=run_id, step_id=step_id, book_id=run["bookId"],
                        )
                    except CwError as exc:
                        self.journal.append("run.error", {"runId": run_id, "error": exc.to_dict()},
                                            session_id=current["sessionId"], book_id=current["bookId"])
                        self.store.transition(run_id, "failed")
                        raise
                    attempt_id = attempt["attemptId"]
                    self.ledger.dispatch(attempt_id)
                request = ModelRequest(
                    binding=binding, messages=messages,
                    tools=self.tools.model_tools(max_risk=0) if planning else self.tools.model_tools(), effort=effort,
                    book_id=run["bookId"], scene=scene, logical_call_id=logical_call_id,
                    attempt_id=attempt_id or "", config_rev=config_rev,
                )
                text_parts: List[str] = []
                reasoning_parts: List[str] = []
                tool_calls: List[Dict[str, Any]] = []
                usage = None
                final_reason = None
                error = None
                trace.begin_think("思考" if rounds == 1 else "想下一步")
                try:
                    for event in self.model.stream(request, cancel):
                        if event.type == "reasoning_preview":
                            trace.reasoning_preview(event.text)
                        elif event.type == "preview_reset":
                            trace.preview_reset()
                        elif event.type == "text_preview":
                            pass  # the reply is shown once it is complete
                        elif event.type == "text_delta":
                            text_parts.append(event.text)
                            if event.text:
                                self.journal.append("text.delta", {"runId": run_id, "text": event.text},
                                                    session_id=current["sessionId"], book_id=current["bookId"],
                                                    durable=False)
                        elif event.type == "reasoning_delta":
                            reasoning_parts.append(event.text or "")
                        elif event.type == "tool_call_delta" and event.tool_call:
                            tool_calls.append(event.tool_call)
                        elif event.type == "usage":
                            usage = event.usage
                        elif event.type == "final":
                            final_reason = event.finish_reason
                        elif event.type == "error":
                            error = event.error
                except Exception as exc:  # noqa: BLE001 - provider/stream failure must settle the run
                    error = f"{type(exc).__name__}: {exc}"
                trace.reasoning_final("".join(reasoning_parts))
                trace.end_think(failed=bool(error), detail="模型调用失败" if error else "")
                if self.ledger is not None and attempt_id:
                    from ..models.pricing import Usage

                    parts = None
                    if usage:
                        parts = Usage(
                            uncached_input=usage.get("uncachedInput"),
                            cache_read=usage.get("cacheRead"),
                            cache_write=usage.get("cacheWrite"),
                            output_total=usage.get("outputTotal"),
                            reasoning=usage.get("reasoning"),
                            reasoning_included_in_output=usage.get("reasoningIncludedInOutput"),
                            source=usage.get("source", "reported"),
                        )
                    try:
                        status = "unknown_charge" if parts is None else ("failed" if error else "success")
                        self.ledger.settle(attempt_id, usage=parts, status=status,
                                           error=error)
                    except Exception as exc:  # noqa: BLE001 - bad provider usage must not wedge the run
                        error = f"usage settlement failed: {type(exc).__name__}: {exc}"
                        try:
                            self.ledger.settle(attempt_id, usage=None, status="failed", error=error)
                        except Exception:
                            pass
                self.store.finish_step(step_id, "failed" if error else "succeeded",
                                       {"text": "".join(text_parts), "toolCalls": len(tool_calls)})
                if error:
                    self.journal.append("run.error", {"runId": run_id, "error": error},
                                        session_id=current["sessionId"], book_id=current["bookId"])
                    self.store.transition(run_id, "failed")
                    return self._finish(run_id, "failed", f"模型调用失败：{error}", messages, fence)

                assistant_text = _strip_source_tags("".join(text_parts))
                if assistant_text:
                    reply = self.journal.add_message(current["sessionId"], role="assistant", text=assistant_text)
                    trace_message["id"] = reply.get("messageId")
                    if not tool_calls:
                        trace.answer()
                    if not tool_calls:
                        messages.append({"role": "assistant", "content": assistant_text})
                if not tool_calls:
                    current = self.store.run(run_id)
                    if current["state"] == "cancelled":
                        return self._finish(run_id, "cancelled", "已取消", messages, fence)
                    if current["state"] == "paused":
                        return {"run": current, "events": [], "paused": True}
                    self.store.transition(run_id, "completed", final_text=assistant_text)
                    self.journal.append("run.completed", {"runId": run_id, "text": assistant_text},
                                        session_id=current["sessionId"], book_id=current["bookId"])
                    return self._finish(run_id, "completed", assistant_text, messages, fence)

                # 3) persist calls, then execute allowed ones
                plan_rev = self.store.run(run_id)["planRev"]
                call_ids: List[str] = []
                assistant_tool_calls: List[Dict[str, Any]] = []
                deferred_errors: List[Dict[str, Any]] = []
                for raw in tool_calls:
                    raw_id = raw.get("id") or new_id("cal")
                    raw_name = raw.get("name") or raw.get("toolId") or ""
                    try:
                        tool_id = self.tools.resolve_model_name(raw_name)
                    except Invalid as exc:
                        assistant_tool_calls.append({
                            "id": raw_id, "type": "function",
                            "function": {"name": raw_name or "unknown",
                                         "arguments": json.dumps(raw.get("arguments") or {}, ensure_ascii=False)},
                        })
                        deferred_errors.append({"role": "tool", "tool_call_id": raw_id,
                                                "content": json.dumps({"error": str(exc)}, ensure_ascii=False)})
                        continue
                    tool = self.tools.get(tool_id)
                    if planning and tool.spec.risk > 0:
                        assistant_tool_calls.append({
                            "id": raw_id, "type": "function",
                            "function": {"name": raw_name,
                                         "arguments": json.dumps(raw.get("arguments") or {}, ensure_ascii=False)},
                        })
                        deferred_errors.append({"role": "tool", "tool_call_id": raw_id, "content": json.dumps(
                            {"error": "计划模式只能查看，不能执行修改；把这一步写进计划里"}, ensure_ascii=False)})
                        continue
                    args = raw.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args or "{}")
                        except json.JSONDecodeError:
                            args = None
                    if not isinstance(args, dict):
                        self.journal.append("tool.invalid_args", {"runId": run_id, "toolId": tool_id},
                                            session_id=current["sessionId"], book_id=current["bookId"])
                        assistant_tool_calls.append({
                            "id": raw_id, "type": "function",
                            "function": {"name": tool_id.replace(".", "__"),
                                         "arguments": json.dumps(raw.get("arguments") or {}, ensure_ascii=False)},
                        })
                        deferred_errors.append({"role": "tool", "tool_call_id": raw_id,
                                                "content": json.dumps({"error": "arguments must be a JSON object"},
                                                                      ensure_ascii=False)})
                        continue
                    signature = json.dumps({"tool": tool_id, "args": args}, sort_keys=True, ensure_ascii=False)
                    if signature == last_signature:
                        no_progress += 1
                    else:
                        no_progress = 0
                        last_signature = signature
                    if no_progress >= self.limits.no_progress_limit:
                        self.store.transition(run_id, "completed")
                        self.journal.append("run.stalled", {"runId": run_id},
                                            session_id=current["sessionId"], book_id=current["bookId"])
                        return self._finish(run_id, "completed",
                                            "连续两次相同调用没有进展，已停下等待作者确认。", messages, fence)
                    if len(call_ids) + calls_used >= self.limits.max_calls:
                        break
                    step = self.store.add_step(run_id, ordinal=self.store.next_ordinal(run_id), kind="tool",
                                               plan_rev=plan_rev, payload={"toolId": tool_id})
                    record = self.store.add_call(run_id, step_id=step, tool_id=tool_id,
                                                 tool_version=tool.spec.version, op_id=new_id("op"),
                                                 args=args, plan_rev=plan_rev)
                    call_ids.append(record["callId"])
                    assistant_tool_calls.append({
                        "id": record["callId"], "type": "function",
                        "function": {"name": tool_id.replace(".", "__"),
                                     "arguments": json.dumps(args, ensure_ascii=False)},
                    })

                # The provider needs the assistant tool_calls turn before any
                # role:"tool" message.  Omitting it made every real multi-step
                # conversation fail with HTTP 400; FakeModel hid the defect.
                if assistant_tool_calls:
                    turn = {"role": "assistant", "content": assistant_text, "tool_calls": assistant_tool_calls}
                    # Thinking models reject the next call (HTTP 400) unless the
                    # reasoning of a tool-call turn comes back with it.
                    # DeepSeek wants the field even when this turn produced no
                    # reasoning tokens; the provider adapter drops an empty one
                    # for vendors that do not know the field.
                    turn["reasoning_content"] = "".join(reasoning_parts)
                    messages.append(turn)
                messages.extend(deferred_errors)

                for call_id in call_ids:
                    call = self.store.call(call_id)
                    outcome = self._execute_call(run_id, call, scope, run_mode, fence,
                                                 approved=(approved_calls or set()))
                    self._trace_tool_end(trace, call_id, outcome)
                    calls_used += 1
                    if outcome == "awaiting":
                        return {"run": self.store.run(run_id), "events": [], "awaiting": True}
                    if outcome == "cancelled":
                        self.store.transition(run_id, "cancelled")
                        return self._finish(run_id, "cancelled", "已取消", messages, fence)
                    if outcome == "unknown":
                        state = self.store.transition(run_id, "needs_reconciliation")
                        return {"run": state, "events": [], "needsReconciliation": True}
                    updated = self.store.call(call_id)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json.dumps(
                            updated["result"] if updated["status"] == "succeeded" else (updated["error"] or {}),
                            ensure_ascii=False,
                        )[:20000],
                    })
            self.store.transition(run_id, "completed")
            return self._finish(run_id, "completed", "达到本轮决策上限，已保存当前进度。", messages, fence)
        finally:
            self.traces.close(run_id, trace_message["id"], iso_utc(self.clock.now()))
            self.store.release_lease(run_id, owner)
            self.current_fence.pop(run_id, None)
            self.cancel_tokens.pop(run_id, None)

    def _effective_effort(self, binding: Binding, effort: str) -> str:
        """The level that really runs on this model (e.g. medium on DeepSeek is high)."""
        resolver = getattr(self, "effort_resolver", None)
        if not callable(resolver):
            return effort
        try:
            return str(resolver(binding, effort) or effort)
        except Exception:  # noqa: BLE001 - a ledger label must never block a call
            return effort

    def _trace_tool_end(self, trace, call_id: str, outcome: str) -> None:
        try:
            call = self.store.call(call_id)
        except Exception:  # noqa: BLE001 - a trace must never break a run
            call = {}
        status = call.get("status")
        if status == "succeeded":
            trace.end_tool(call_id, "completed")
        elif outcome in ("awaiting",):
            return
        else:
            error = call.get("error") or {}
            detail = error.get("message") if isinstance(error, dict) else ""
            trace.end_tool(call_id, "failed", "已取消" if outcome == "cancelled" else
                           "结果待核对" if outcome == "unknown" else str(detail or "没有成功"))

    def _model_steps(self, run_id: str) -> int:
        try:
            return int(self.store.db.scalar("SELECT COUNT(*) FROM steps WHERE run_id=? AND kind='model'", (run_id,)) or 0)
        except Exception:  # noqa: BLE001
            return 0

    @staticmethod
    def _call_line(call: Dict[str, Any], prefix: str = "") -> str:
        ok = call["status"] == "succeeded"
        body = call["result"] if ok else (call["error"] or {})
        text = json.dumps(body, ensure_ascii=False)
        if len(text) > 1500:
            text = text[:1500] + "…"
        return f"{prefix}{call['toolId']} {'成功' if ok else '失败'}：{text}"

    def _finished_calls_note(self, run_id: str) -> str:
        try:
            calls = [c for c in self.store.calls(run_id) if c["status"] in ("succeeded", "failed")]
        except Exception:  # noqa: BLE001 - a note must never block a run
            return ""
        if not calls:
            return ""
        lines = [self._call_line(c) for c in calls[-12:]]
        return ("[本任务已完成的步骤] 这个任务之前已经执行过下面这些操作（暂停、确认或中断后继续），"
                "不要重复执行，接着往下做：\n" + "\n".join(lines))[:8000]

    def _route(self, scene: str) -> Tuple[Binding, str, str]:
        if self.router is not None:
            return self.router(scene)
        return self.default_binding, "medium", scene

    def _execute_call(self, run_id: str, call: Dict[str, Any], scope: Dict[str, Any],
                      run_mode: str, fence: int, approved: set[str]) -> str:
        tool = self.tools.get(call["toolId"])
        spec = tool.spec
        if self.store.run(run_id)["state"] == "cancelled":
            self.store.mark_error(call["callId"], {"code": "cancelled", "message": "run was cancelled"})
            return "cancelled"
        # Authorization scope must never come from model output.  The old code
        # copied spec.scope_fields out of call["args"], which let a prompt turn
        # rootIds/bookId/domainIds into a grant for any path or book.  Build the
        # scope only from the server-side run/session record.
        allowed_scope_keys = ("workspaceId", "workspacePath", "bookId", "rootIds", "domainIds")
        call_scope = {key: scope[key] for key in allowed_scope_keys if key in scope}
        policy_scope = {"workspaceId": scope.get("workspaceId", "")}
        for key in ("bookId", "rootIds", "domainIds"):
            if key in call_scope:
                policy_scope[key] = call_scope[key]
        # Target bindings such as publish account/remote book or a model
        # provider are declared by the tool contract.  They must be part of the
        # policy scope so an approval that shows "account A" cannot later be
        # reused for account B.  Filesystem roots remain server-only above.
        for key in spec.scope_fields:
            if key in policy_scope:
                continue
            value = call["args"].get(key)
            if value is None and key.endswith("Ids"):
                singular = call["args"].get(key[:-3])
                if singular is not None:
                    value = [singular]
            if value is not None:
                policy_scope[key] = value
        try:
            self.tools.validate_args(spec.id, call["args"])
        except Invalid as exc:
            self.store.mark_error(call["callId"], exc.to_dict(), fence=fence)
            self.journal.append("tool.invalid_args",
                                {"runId": run_id, "callId": call["callId"], "toolId": spec.id,
                                 "error": exc.to_dict()},
                                session_id=self.store.run(run_id)["sessionId"],
                                book_id=self.store.run(run_id)["bookId"])
            return "error"
        args_json = json.dumps(call["args"], ensure_ascii=False, sort_keys=True)
        constraints = {"bytes": len(args_json), "args": call["args"],
                       "argsDigest": hashlib.sha256(args_json.encode("utf-8")).hexdigest()}
        decision = self.policy.decide(subject=self.store.run(run_id)["subject"], tool=spec,
                                      scope=policy_scope, constraints=constraints,
                                      run_mode=run_mode, run_id=run_id)
        run = self.store.run(run_id)
        if decision.outcome == "ask" and call["callId"] not in approved:
            step = self.store.add_step(run_id, ordinal=self.store.next_ordinal(run_id), kind="approval",
                status="waiting", plan_rev=run["planRev"], payload={"callId": call["callId"], "toolId": spec.id})
            self.store.transition(run_id, "awaiting_approval")
            self.journal.append("approval.required",
                                {"runId": run_id, "callId": call["callId"], "toolId": spec.id,
                                 "approval": decision.approval},
                                session_id=run["sessionId"], book_id=run["bookId"])
            return "awaiting"
        if decision.outcome == "deny":
            self.store.mark_error(call["callId"], {"code": "forbidden", "message": decision.reason})
            self.journal.append("tool.denied", {"runId": run_id, "callId": call["callId"],
                                                "reason": decision.reason},
                                session_id=run["sessionId"], book_id=run["bookId"])
            return "denied"
        if tool.spec.idempotency == "pure" and call["status"] == "dispatching":
            self.store.reset_for_replay(call["callId"])
        self.store.assert_fence(run_id, fence)
        self.store.mark_dispatching(call["callId"])
        self.journal.append("tool.call", {"runId": run_id, "callId": call["callId"], "toolId": spec.id,
                                          "args": call["args"]},
                            session_id=run["sessionId"], book_id=run["bookId"])
        try:
            self.traces.open(run_id).begin_tool(call["callId"], spec.id, call["args"],
                                                getattr(spec, "description", "") or "")
        except Exception:  # noqa: BLE001 - a trace must never break a run
            pass
        ctx = ToolContext(workspace_id=run.get("workspaceId") or "", book_id=run["bookId"],
                          session_id=run["sessionId"], run_id=run_id, scope=call_scope,
                          clock=self.clock, services=self.services,
                          cancel=self.cancel_tokens.get(run_id),
                          call_id=call["callId"], op_id=call["opId"])
        from ..models.metered import TOOL_SCOPE

        scope_token = TOOL_SCOPE.set({"runId": run_id, "stepId": call["callId"],
                                      "bookId": run["bookId"]})
        try:
            result = tool(call["args"], ctx)
            TOOL_SCOPE.reset(scope_token)
        except CwError as exc:
            TOOL_SCOPE.reset(scope_token)
            if tool.spec.idempotency == "reconcile_required" and call["dispatchStarted"]:
                self.store.mark_unknown(call["callId"], {"code": "needs_reconciliation", "message": exc.message}, fence=fence)
                return "unknown"
            self.store.mark_error(call["callId"], exc.to_dict(), fence=fence)
            self.journal.append("tool.error", {"runId": run_id, "callId": call["callId"], "error": exc.to_dict()},
                                session_id=run["sessionId"], book_id=run["bookId"])
            return "error"
        except Exception as exc:  # noqa: BLE001 - a bad tool argument must not wedge the run
            TOOL_SCOPE.reset(scope_token)
            error = {"code": "invalid", "message": f"{type(exc).__name__}: {exc}"}
            if tool.spec.idempotency == "reconcile_required" and call["dispatchStarted"]:
                self.store.mark_unknown(call["callId"], {"code": "needs_reconciliation", "message": error["message"]}, fence=fence)
                return "unknown"
            self.store.mark_error(call["callId"], error, fence=fence)
            self.journal.append("tool.error", {"runId": run_id, "callId": call["callId"], "error": error},
                                session_id=run["sessionId"], book_id=run["bookId"])
            return "error"
        self.store.mark_result(call["callId"], result, fence=fence)
        self.journal.append("tool.result", {"runId": run_id, "callId": call["callId"], "toolId": spec.id},
                            session_id=run["sessionId"], book_id=run["bookId"])
        return "done"

    def _finish(self, run_id: str, state: str, text: str, messages: List[Dict[str, Any]], fence: int) -> Dict[str, Any]:
        return {"run": self.store.run(run_id), "finalText": text, "events": []}

    def recover(self, run_id: str) -> Dict[str, Any]:
        """Inspect an interrupted run and decide play / reconcile / wait."""
        run = self.store.run(run_id)
        actions = []
        model_attempts = []
        if self.ledger is not None:
            model_attempts = self.ledger.recover_interrupted(run_id=run_id)
        for call in self.store.calls(run_id):
            if call["status"] == "dispatching":
                tool = self.tools.get(call["toolId"])
                if tool.spec.idempotency == "pure":
                    self.store.reset_for_replay(call["callId"])
                    actions.append({"callId": call["callId"], "action": "replay"})
                elif tool.spec.idempotency == "operation_key":
                    self.store.mark_unknown(call["callId"], {"code": "needs_reconciliation",
                                                             "message": "operation may have applied"})
                    actions.append({"callId": call["callId"], "action": "reconcile"})
                else:
                    self.store.mark_unknown(call["callId"], {"code": "needs_reconciliation",
                                                             "message": "external effect unknown"})
                    actions.append({"callId": call["callId"], "action": "reconcile"})
        if self.store.run(run_id)["state"] == "running":
            self.store.transition(run_id, "queued")
        return {"run": self.store.run(run_id), "actions": actions,
                "modelAttempts": [{"attemptId": item["attemptId"], "status": item["status"]}
                                  for item in model_attempts]}
