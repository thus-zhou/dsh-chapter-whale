"""Live "thinking" trace of an agent run, for the author to watch and expand later.

The loop feeds a ``RunTrace`` while it works: reasoning fragments as the
provider streams them, one ``think`` step per model call, one step per tool
call, and an ``answer`` step for the reply.  The workbench polls the current
run's trace from the snapshot; when an execution stops (finished, waiting for
an approval, paused) the trace is stored and attached to the run's last
assistant message so "已思考 18 秒" can be expanded afterwards.

Nothing here carries prompts, paths or arguments: labels are short Chinese
descriptions of the action, and reasoning text is model output that has had
anything credential-like masked.
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

LIVE_TAIL = 4000
STORED_CHARS = 20000
MAX_STEPS = 200

_SECRET = re.compile(
    r"(?i)\b(?:sk|rk|pk|ak)-[A-Za-z0-9_\-]{8,}"
    r"|\bbearer\s+[A-Za-z0-9._\-]{8,}"
    r"|\b(?:api[_-]?key|token|secret|password|passwd|authorization)\s*[:=]\s*\S{6,}"
    r"|\b[A-Za-z0-9_\-]{40,}\b"
)


def scrub(text: str) -> str:
    """Mask anything that looks like a credential in model output."""
    return _SECRET.sub("***", text or "")


def _chapter(args: Dict[str, Any]) -> str:
    value = args.get("chapter")
    return f"第 {value} 章" if isinstance(value, int) and not isinstance(value, bool) else "一章"


def _count(args: Dict[str, Any], unit: str = "章") -> str:
    value = args.get("count")
    return f" {value} {unit}" if isinstance(value, int) and not isinstance(value, bool) and value > 0 else ""


_LABELS: Dict[str, Callable[[Dict[str, Any]], str]] = {
    "novel.list_books": lambda a: "查看作品列表",
    "novel.book_status": lambda a: "查看作品进度",
    "novel.read_chapter": lambda a: f"读取{_chapter(a)}",
    "novel.read_outline": lambda a: "读取大纲",
    "novel.read_settings": lambda a: "读取创作约定",
    "novel.write_outline": lambda a: "改写大纲",
    "novel.write_settings": lambda a: "更新创作约定",
    "novel.chapter_versions": lambda a: f"查看{_chapter(a)}的历史版本",
    "novel.chapter_diff": lambda a: f"对比{_chapter(a)}的两个版本",
    "novel.restore_chapter": lambda a: f"恢复{_chapter(a)}的旧版本",
    "novel.create_book": lambda a: "新建作品",
    "novel.plan_chapters": lambda a: f"交给规划助手排后面{_count(a) or '几'}章的细纲",
    "novel.write_chapters": lambda a: f"交给执笔助手写{_count(a) or '新的章节'}",
    "novel.review_chapter": lambda a: f"交给审稿助手审{_chapter(a)}",
    "novel.polish_chapter": lambda a: f"交给润色助手润{_chapter(a)}",
    "novel.operation_status": lambda a: "查看后台任务进度",
    "novel.abandon_batch": lambda a: "放弃一批没写完的章节",
    "novel.list_accounts": lambda a: "查看番茄账号",
    "novel.fanqie_login": lambda a: "登录番茄账号",
    "novel.publish_preview": lambda a: "预览发布内容",
    "novel.publish": lambda a: "发布到番茄",
    "novel.schedule_daily": lambda a: "设置日更计划",
    "novel.schedule_daily_publish": lambda a: "设置每日自动发布",
    "book.list_chapters": lambda a: "查看章节目录",
    "chapter.read": lambda a: f"读取{_chapter(a)}",
    "chapter.create": lambda a: "新建章节",
    "chapter.draft": lambda a: "写草稿",
    "chapter.commit": lambda a: "保存章节",
    "memory.search": lambda a: "查找设定记忆",
    "memory.add": lambda a: "记下设定",
    "model.list": lambda a: "查看可用模型",
    "model.test": lambda a: "测试模型连接",
    "web.search": lambda a: "上网搜索",
    "web.fetch": lambda a: "打开网页",
    "fs.list": lambda a: "查看文件夹",
    "fs.read": lambda a: "读取文件",
    "fs.stat": lambda a: "查看文件信息",
    "fs.write": lambda a: "写入文件",
    "fs.mkdir": lambda a: "新建文件夹",
    "fs.copy": lambda a: "复制文件",
    "fs.move": lambda a: "移动文件",
    "fs.trash": lambda a: "把文件移到回收区",
    "os.shell": lambda a: "运行命令",
    "os.run_script": lambda a: "运行脚本",
    "agent.ask_author": lambda a: "向你提问",
    "config.propose": lambda a: "提出设置修改",
    "cost.query": lambda a: "查看花费",
    "price.upsert": lambda a: "更新模型价格",
    "doc.export": lambda a: "导出文档",
    "doc.import": lambda a: "导入文档",
    "publish.prepare": lambda a: "准备发布",
    "publish.submit": lambda a: "提交发布",
    "publish.reconcile": lambda a: "核对发布结果",
}

# Tools that hand work to one of the engine's sub-agents (A–E).
DISPATCH_TOOLS = frozenset({"novel.plan_chapters", "novel.write_chapters", "novel.review_chapter",
                            "novel.polish_chapter"})


def tool_label(tool_id: str, args: Optional[Dict[str, Any]] = None, description: str = "") -> str:
    maker = _LABELS.get(tool_id)
    if maker is not None:
        try:
            return maker(args if isinstance(args, dict) else {})
        except Exception:  # noqa: BLE001 - a label must never break a run
            pass
    short = (description or "").split("（")[0].split("，")[0].strip()
    return short[:24] if short else tool_id


def _iso_ms(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + f".{int(epoch * 1000) % 1000:03d}Z"


class RunTrace:
    """Mutable trace of one run; all methods are thread-safe."""

    def __init__(self, data: Optional[Dict[str, Any]] = None, *, now: Callable[[], float] = time.time) -> None:
        self._now = now
        self._lock = threading.Lock()
        data = data or {}
        reasoning = data.get("reasoning") or {}
        self._text = str(reasoning.get("text") or "")
        self._chars = int(reasoning.get("chars") or len(self._text))
        self._thinking_ms = int(data.get("thinkingMs") or 0)
        self._steps: List[Dict[str, Any]] = [dict(s) for s in data.get("steps") or [] if isinstance(s, dict)]
        self._seq = len(self._steps)
        self._think_started: Optional[float] = None
        self._think_step: Optional[Dict[str, Any]] = None
        self._preview_chars = 0  # chars of the live preview in the current model step

    # -- model steps -----------------------------------------------------
    def begin_think(self, label: str = "思考") -> None:
        with self._lock:
            self._think_started = self._now()
            self._preview_chars = 0
            self._think_step = self._add("think", label)

    def reasoning_preview(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            self._preview_chars += len(text)
            self._append(text)

    def preview_reset(self) -> None:
        """The provider started the thought over (retry or backup model)."""
        with self._lock:
            if self._preview_chars:
                self._text = self._text[:-self._preview_chars] if self._preview_chars <= len(self._text) else ""
                self._chars = max(0, self._chars - self._preview_chars)
                self._preview_chars = 0

    def reasoning_final(self, text: str) -> None:
        """Authoritative reasoning of a finished model step (when nothing streamed)."""
        if not text:
            return
        with self._lock:
            if self._preview_chars:
                return  # already shown live
            self._append(text)

    def end_think(self, *, failed: bool = False, detail: str = "") -> None:
        with self._lock:
            if self._think_started is not None:
                self._thinking_ms += int(max(0.0, self._now() - self._think_started) * 1000)
                self._think_started = None
            if self._think_step is not None:
                self._finish(self._think_step, "failed" if failed else "completed", detail)
                self._think_step = None
            if self._text and not self._text.endswith("\n\n"):
                self._text += "\n\n"  # keep separate model steps apart
                self._trim()

    # -- tool / answer steps ---------------------------------------------
    def begin_tool(self, call_id: str, tool_id: str, args: Optional[Dict[str, Any]] = None,
                   description: str = "") -> None:
        kind = "dispatch" if tool_id in DISPATCH_TOOLS else "tool"
        with self._lock:
            for step in self._steps:
                if step.get("callId") == call_id and step.get("status") == "started":
                    return
            step = self._add(kind, tool_label(tool_id, args, description))
            step["callId"] = call_id

    def end_tool(self, call_id: str, status: str, detail: str = "") -> None:
        with self._lock:
            for step in reversed(self._steps):
                if step.get("callId") == call_id and step.get("status") == "started":
                    self._finish(step, "completed" if status == "completed" else "failed", detail)
                    return

    def answer(self) -> None:
        with self._lock:
            step = self._add("answer", "整理回复")
            self._finish(step, "completed", "")

    # -- views -----------------------------------------------------------
    def live(self) -> Dict[str, Any]:
        with self._lock:
            return self._view(LIVE_TAIL, streaming=self._think_started is not None)

    def stored(self) -> Dict[str, Any]:
        with self._lock:
            view = self._view(STORED_CHARS, streaming=False)
            view["thoughtSeconds"] = round(view["thinkingMs"] / 1000)
            return view

    # -- internals -------------------------------------------------------
    def _view(self, tail: int, *, streaming: bool) -> Dict[str, Any]:
        thinking = self._thinking_ms
        if self._think_started is not None:
            thinking += int(max(0.0, self._now() - self._think_started) * 1000)
        text = self._text.strip()
        reasoning = None
        if text:
            reasoning = {"text": scrub(text[-tail:]), "chars": self._chars, "streaming": streaming}
        steps = []
        for step in self._steps:
            item = {key: step[key] for key in ("stepId", "kind", "label", "status", "startedAt", "endedAt")
                    if key in step}
            if step.get("detail"):
                item["detail"] = step["detail"]
            steps.append(item)
        return {"reasoning": reasoning, "thinkingMs": thinking, "steps": steps}

    def _append(self, text: str) -> None:
        self._text += text
        self._chars += len(text)
        self._trim()

    def _trim(self) -> None:
        if len(self._text) > STORED_CHARS:
            self._text = self._text[-STORED_CHARS:]

    def _add(self, kind: str, label: str) -> Dict[str, Any]:
        self._seq += 1
        step = {"stepId": f"t{self._seq}", "kind": kind, "label": label, "status": "started",
                "startedAt": _iso_ms(self._now()), "endedAt": None}
        self._steps.append(step)
        if len(self._steps) > MAX_STEPS:
            del self._steps[: len(self._steps) - MAX_STEPS]
        return step

    def _finish(self, step: Dict[str, Any], status: str, detail: str) -> None:
        step["status"] = status
        step["endedAt"] = _iso_ms(self._now())
        if detail:
            step["detail"] = scrub(" ".join(str(detail).split()))[:80]


class TraceStore:
    """Live traces in memory, finished ones in the workspace database."""

    def __init__(self, db) -> None:
        self.db = db
        self._live: Dict[str, RunTrace] = {}
        self._lock = threading.Lock()
        self._ready = False

    def _table(self) -> None:
        if self._ready:
            return
        self.db.execute("CREATE TABLE IF NOT EXISTS run_traces (run_id TEXT PRIMARY KEY, message_id TEXT,"
                        " trace_json TEXT NOT NULL, updated_utc TEXT NOT NULL)")
        self.db.execute("CREATE INDEX IF NOT EXISTS run_traces_message ON run_traces(message_id)")
        self._ready = True

    def open(self, run_id: str) -> RunTrace:
        """The live trace of a run, resuming a stored one after an approval or pause."""
        with self._lock:
            trace = self._live.get(run_id)
            if trace is None:
                stored = self._load(run_id)
                trace = RunTrace(stored[0] if stored else None)
                self._live[run_id] = trace
            return trace

    def live(self, run_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            trace = self._live.get(run_id)
        return trace.live() if trace is not None else None

    def close(self, run_id: str, message_id: Optional[str], now_iso: str) -> None:
        with self._lock:
            trace = self._live.pop(run_id, None)
        if trace is None:
            return
        data = trace.stored()
        try:
            self._table()
            previous = self._load(run_id)
            target = message_id or (previous[1] if previous else None)
            with self.db.tx():
                self.db.execute(
                    "INSERT INTO run_traces (run_id, message_id, trace_json, updated_utc) VALUES (?,?,?,?)"
                    " ON CONFLICT(run_id) DO UPDATE SET message_id=excluded.message_id,"
                    " trace_json=excluded.trace_json, updated_utc=excluded.updated_utc",
                    (run_id, target, json.dumps(data, ensure_ascii=False), now_iso),
                )
        except Exception:  # noqa: BLE001 - losing a trace must never fail a run
            pass

    def for_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        live = self.live(run_id)
        if live is not None:
            return live
        stored = self._load(run_id)
        if not stored:
            return None
        data = dict(stored[0])
        data.pop("thoughtSeconds", None)
        reasoning = data.get("reasoning")
        if isinstance(reasoning, dict):
            data["reasoning"] = {**reasoning, "text": str(reasoning.get("text") or "")[-LIVE_TAIL:],
                                 "streaming": False}
        return data

    def for_messages(self, message_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        if not message_ids:
            return {}
        try:
            self._table()
            marks = ",".join("?" for _ in message_ids)
            rows = self.db.query(f"SELECT message_id, trace_json FROM run_traces WHERE message_id IN ({marks})",
                                 tuple(message_ids))
        except Exception:  # noqa: BLE001
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            try:
                out[row["message_id"]] = json.loads(row["trace_json"])
            except (TypeError, ValueError):
                continue
        return out

    def _load(self, run_id: str):
        try:
            self._table()
            row = self.db.one("SELECT message_id, trace_json FROM run_traces WHERE run_id=?", (run_id,))
        except Exception:  # noqa: BLE001
            return None
        if row is None:
            return None
        try:
            return json.loads(row["trace_json"]), row["message_id"]
        except (TypeError, ValueError):
            return None
