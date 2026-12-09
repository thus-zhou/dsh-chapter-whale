"""Model calls billed to the author's ChatGPT plan (Sign in with ChatGPT).

A drop-in ``AIService`` whose transport is the official Responses API
(``POST https://api.openai.com/v1/responses``, ``store=false``,
``stream=true``) with the access token from ``chatgpt_login``.  The writing
engine keeps calling ``chat`` / ``chat_with_tools`` / ``chat_stream``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from . import chatgpt_login

PLAN_ERRORS = {
    "subscription_sharing_usage_limit_exceeded": "ChatGPT 套餐额度已用完（或达到本应用的上限），请在 ChatGPT 设置 → 用量 查看，或先换用 API Key 模型",
    "subscription_sharing_user_not_eligible": "这个 ChatGPT 账号或工作区不能在其他应用里使用套餐额度",
    "subscription_sharing_usage_unavailable": "ChatGPT 暂时无法核对额度，请稍后再试",
    "subscription_sharing_user_unavailable": "ChatGPT 暂时不可用，请稍后再试",
    "subscription_sharing_unsupported_capability": "ChatGPT 套餐模式不支持这次请求的某个参数或模型",
    "subscription_sharing_invalid_user": "ChatGPT 登录已失效，请重新登录",
}
RETRYABLE = {"subscription_sharing_usage_unavailable", "subscription_sharing_user_unavailable"}


class PlanRequestError(RuntimeError):
    def __init__(self, status: int, code: Optional[str]):
        self.http_status = status
        self.error_code = code
        self.retryable = code in RETRYABLE or (code is None and (status == 429 or status >= 500))
        super().__init__(PLAN_ERRORS.get(code or "", f"ChatGPT 请求失败（HTTP {status}）"))


def responses_input(messages: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """Chat-completions messages -> (instructions, Responses input items)."""
    instructions: List[str] = []
    items: List[Dict[str, Any]] = []
    for message in messages or []:
        role = message.get("role")
        content = message.get("content")
        text = content if isinstance(content, str) else "".join(
            part.get("text", "") for part in content or [] if isinstance(part, dict))
        if role in ("system", "developer"):
            if text:
                instructions.append(text)
        elif role == "tool":
            items.append({"type": "function_call_output", "call_id": str(message.get("tool_call_id") or ""),
                          "output": text})
        else:
            if text:
                items.append({"role": "assistant" if role == "assistant" else "user", "content": text})
            for call in message.get("tool_calls") or [] if role == "assistant" else []:
                fn = call.get("function") or {}
                arguments = fn.get("arguments")
                items.append({"type": "function_call", "call_id": str(call.get("id") or ""),
                              "name": fn.get("name", ""),
                              "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments or {})})
    return "\n\n".join(instructions), items


def responses_tools(tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for tool in tools or []:
        fn = tool.get("function") if tool.get("type") == "function" else None
        if fn:
            out.append({"type": "function", "name": fn.get("name"), "description": fn.get("description", ""),
                        "parameters": fn.get("parameters") or {"type": "object", "properties": {}}})
    return out


def _load_ai_service():
    import os
    import sys

    backend = Path(os.getenv("NOVEL_HELPER_WEBNOVEL_ROOT", str(Path(__file__).resolve().parents[1] / "webnovel-writer"))) / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from services.ai_service import AIService
    return AIService


def make_service(root: Path, model: str, **kwargs: Any):
    AIService = _load_ai_service()

    class ChatGPTPlanService(AIService):
        plan = True

        def __init__(self) -> None:
            super().__init__(base_url=chatgpt_login.API_BASE, api_key="", model=model)
            self.root = Path(root)
            self.opener = kwargs.get("opener")
            self.transport = kwargs.get("transport")  # tests: async (payload, headers) -> iterator of events

        # -- request building ------------------------------------------------
        def _payload(self, messages, max_tokens, effort=None, tools=None) -> Dict[str, Any]:
            instructions, items = responses_input(messages)
            payload: Dict[str, Any] = {"model": self.model, "input": items, "store": False, "stream": True}
            if instructions:
                payload["instructions"] = instructions
            if max_tokens and not self.provider_managed_tokens:
                payload["max_output_tokens"] = int(max_tokens)
            native = self._reasoning_options(effort)
            if "reasoning_effort" in native:
                payload["reasoning"] = {"effort": native["reasoning_effort"]}
            if tools:
                payload["tools"] = responses_tools(tools)
                payload["tool_choice"] = "auto"
            return payload

        async def _events(self, payload) -> AsyncIterator[Dict[str, Any]]:
            token = chatgpt_login.access_token(self.root, opener=self.opener)
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                       "Accept": "text/event-stream", "User-Agent": "ChapterWhale"}
            if self.transport is not None:
                async for event in self.transport(payload, headers):
                    yield event
                return
            import aiohttp

            timeout = aiohttp.ClientTimeout(total=self.timeout, connect=30, sock_read=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(chatgpt_login.API_BASE + "/responses", json=payload, headers=headers,
                                        allow_redirects=False) as response:
                    if response.status != 200:
                        code = None
                        try:
                            error = (await response.json(content_type=None)).get("error") or {}
                            code = error.get("code") if isinstance(error, dict) else None
                        except Exception:  # noqa: BLE001 - only the code crosses
                            pass
                        if code == "subscription_sharing_invalid_user":
                            chatgpt_login.clear_tokens(self.root)
                        raise PlanRequestError(response.status, code)
                    buffer = ""
                    async for chunk in response.content.iter_any():
                        buffer += chunk.decode("utf-8", errors="replace")
                        while "\n\n" in buffer:
                            block, buffer = buffer.split("\n\n", 1)
                            data = "\n".join(line[5:].lstrip() for line in block.splitlines()
                                             if line.startswith("data:"))
                            if data and data != "[DONE]":
                                try:
                                    yield json.loads(data)
                                except ValueError:
                                    continue

        async def _run(self, payload, on_text=None) -> Dict[str, Any]:
            text: List[str] = []
            calls: List[Dict[str, Any]] = []
            usage = None
            finish = "stop"
            async for event in self._events(payload):
                kind = event.get("type")
                if kind == "response.output_text.delta":
                    piece = str(event.get("delta") or "")
                    text.append(piece)
                    if on_text is not None:
                        await on_text(piece)
                elif kind == "response.output_item.done":
                    item = event.get("item") or {}
                    if item.get("type") == "function_call":
                        try:
                            arguments = json.loads(item.get("arguments") or "{}")
                        except ValueError:
                            arguments = {}
                        calls.append({"id": item.get("call_id") or f"call_{len(calls)}",
                                      "name": item.get("name", ""), "arguments": arguments})
                elif kind in ("response.completed", "response.incomplete"):
                    response = event.get("response") or {}
                    usage = response.get("usage")
                    if kind == "response.incomplete":
                        finish = "length"
                elif kind in ("response.failed", "error"):
                    error = (event.get("response") or {}).get("error") or event.get("error") or event
                    code = error.get("code") if isinstance(error, dict) else None
                    raise PlanRequestError(400 if code == "subscription_sharing_unsupported_capability" else 502, code)
            self.last_response_meta = {"finish_reason": finish, "content_chars": len("".join(text)),
                                       "reasoning_chars": 0}
            self.last_finish_reason = finish
            return {"content": "".join(text), "tool_calls": calls, "usage": _chat_usage(usage)}

        # -- AIService surface -------------------------------------------------
        async def chat(self, messages, temperature: float = 0.7, max_tokens: int = 4000, response_format=None) -> str:
            if response_format in {"json", "json_object"}:
                messages = list(messages) + [{"role": "system", "content": "只输出一个合法 JSON 对象，不要输出其他文字。"}]
            result = await self._with_retry(self._payload(messages, max_tokens))
            if not result["content"].strip():
                from services.ai_service import AIOutputError
                raise AIOutputError("provider returned empty content")
            return result["content"]

        async def chat_with_tools(self, messages, tools, temperature: float = 0.3, max_tokens: int = 2000,
                                  effort=None) -> Dict[str, Any]:
            return await self._with_retry(self._payload(messages, max_tokens, effort, tools))

        async def chat_stream(self, messages, temperature: float = 0.7, max_tokens: int = 16000):
            import asyncio

            queue: asyncio.Queue = asyncio.Queue()

            async def push(piece):
                await queue.put(piece)

            async def runner():
                try:
                    await self._run(self._payload(messages, max_tokens), on_text=push)
                except Exception as exc:  # noqa: BLE001 - stream contract reports errors inline
                    await queue.put(f"[ERROR] {exc}")
                finally:
                    await queue.put(None)

            task = asyncio.ensure_future(runner())
            while True:
                piece = await queue.get()
                if piece is None:
                    break
                yield piece
            await task

        async def list_models(self) -> List[str]:
            return chatgpt_login.list_models(self.root, opener=self.opener)

        async def _with_retry(self, payload) -> Dict[str, Any]:
            import asyncio

            attempts = max(1, int(getattr(self, "max_retries", 2) or 1))
            for attempt in range(attempts):
                try:
                    return await self._run(payload)
                except PlanRequestError as exc:
                    if not exc.retryable or attempt == attempts - 1:
                        raise
                    await asyncio.sleep(2 + attempt * 2)
            raise RuntimeError("unreachable")

    return ChatGPTPlanService()


def _chat_usage(usage: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(usage, dict):
        return None
    prompt = int(usage.get("input_tokens") or 0)
    completion = int(usage.get("output_tokens") or 0)
    return {"prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": int(usage.get("total_tokens") or prompt + completion)}
