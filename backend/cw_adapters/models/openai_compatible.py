"""OpenAI-compatible streaming adapter (standard library only)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List, Optional

from cw_core.errors import CapabilityUnavailable, Invalid
from cw_core.ports.model import Binding, ModelEvent, ModelRequest
from .usage_normalize import openai_usage, estimate_from_text


class OpenAICompatibleModel:
    def __init__(self, *, provider_id: str, base_url: str, api_key: str, model_catalog: List[Dict[str, Any]],
                 timeout: float = 120.0, protocol: str = "openai-chat") -> None:
        self.provider_id = provider_id
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_catalog = model_catalog
        self.timeout = timeout
        self.protocol = protocol

    def list_models(self) -> List[Dict[str, Any]]:
        return [{"providerId": self.provider_id, **item} for item in self.model_catalog]

    def capabilities(self, binding: Binding) -> Dict[str, Any]:
        return {"toolMode": "native", "efforts": ["auto", "off", "low", "medium", "high", "max"],
                "usageProtocol": self.protocol, "streamUsage": "complete"}

    def _payload(self, request: ModelRequest, stream: bool) -> Dict[str, Any]:
        body = {
            "model": request.binding.model_id,
            "messages": request.messages,
            "stream": stream,
            "stream_options": {"include_usage": True},
        }
        if request.tools:
            body["tools"] = request.tools
        if request.max_output_tokens:
            body["max_tokens"] = request.max_output_tokens
        return body

    def stream(self, request: ModelRequest, cancel=None) -> Iterable[ModelEvent]:
        url = f"{self.base_url}/chat/completions"
        data = json.dumps(self._payload(request, True)).encode("utf-8")
        http_request = urllib.request.Request(url, data=data, method="POST", headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        })
        try:
            response = urllib.request.urlopen(http_request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:400]
            raise CapabilityUnavailable(f"model endpoint returned {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            raise CapabilityUnavailable(f"model endpoint unreachable: {exc}") from exc
        calls: Dict[int, Dict[str, Any]] = {}
        text_parts: List[str] = []
        usage = None
        with response:
            for raw in response:
                if cancel is not None and cancel.cancelled:
                    return
                line = raw.decode("utf-8", "replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload_text = line[5:].strip()
                if payload_text == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload_text)
                except json.JSONDecodeError:
                    continue
                if chunk.get("usage"):
                    usage = openai_usage(chunk["usage"], protocol=self.protocol)
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        text_parts.append(delta["content"])
                        yield ModelEvent("text_delta", text=delta["content"])
                    for call in delta.get("tool_calls") or []:
                        index = int(call.get("index", 0))
                        slot = calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
                        if call.get("id"):
                            slot["id"] = call["id"]
                        function = call.get("function") or {}
                        if function.get("name"):
                            slot["name"] = function["name"]
                        if function.get("arguments"):
                            slot["arguments"] += function["arguments"]
        for slot in calls.values():
            yield ModelEvent("tool_call_delta", tool_call=slot)
        if usage is None:
            usage = estimate_from_text(json.dumps(request.messages, ensure_ascii=False), "".join(text_parts))
        yield ModelEvent("usage", usage=usage)
        yield ModelEvent("final", finish_reason="stop")
