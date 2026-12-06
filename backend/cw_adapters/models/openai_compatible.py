"""OpenAI-compatible streaming adapter (standard library only)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List, Optional

from cw_core.errors import CapabilityUnavailable, Invalid
from cw_core.ports.model import Binding, ModelEvent, ModelRequest
from .usage_normalize import openai_usage, estimate_from_text

# Explicit effort -> provider field values.  The set advertised by
# capabilities() is deliberately smaller than the full routing enum unless the
# model profile declares more: never claim an effort the wire call cannot send.
DEFAULT_EFFORT_MAP = {
    "off": "minimal",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "max": "high",
}
DEFAULT_SUPPORTED_EFFORTS = ("auto", "low", "medium", "high")


class OpenAICompatibleModel:
    def __init__(
        self,
        *,
        provider_id: str,
        base_url: str,
        api_key: Optional[str] = None,
        model_catalog: List[Dict[str, Any]],
        timeout: float = 120.0,
        protocol: str = "openai-chat",
        effort_field: Optional[str] = "reasoning_effort",
        effort_map: Optional[Dict[str, str]] = None,
        supported_efforts: Optional[Iterable[str]] = None,
        reasoning_included_in_output: Optional[bool] = None,
        secret_ref: Optional[str] = None,
        secret_resolver: Any = None,
    ) -> None:
        self.provider_id = provider_id
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_catalog = model_catalog
        self.timeout = timeout
        self.protocol = protocol
        self.effort_field = effort_field
        self.effort_map = dict(DEFAULT_EFFORT_MAP if effort_map is None else effort_map)
        self.supported_efforts = tuple(supported_efforts) if supported_efforts is not None else None
        self.reasoning_included_in_output = reasoning_included_in_output
        self.secret_ref = secret_ref
        self.secret_resolver = secret_resolver

    def __repr__(self) -> str:  # never expose a credential through logs
        return (f"OpenAICompatibleModel(provider_id={self.provider_id!r}, base_url={self.base_url!r},"
                f" secret_ref={self.secret_ref!r})")

    def _entry(self, binding: Binding) -> Dict[str, Any]:
        for item in self.model_catalog:
            if item.get("modelId") == binding.model_id:
                return item
        return {}

    def _reasoning_included(self, binding: Binding) -> Optional[bool]:
        entry = self._entry(binding)
        value = entry.get("reasoningIncludedInOutput")
        if value is None:
            return self.reasoning_included_in_output
        return bool(value)

    def list_models(self) -> List[Dict[str, Any]]:
        return [{"providerId": self.provider_id, **item} for item in self.model_catalog]

    def capabilities(self, binding: Binding) -> Dict[str, Any]:
        entry = self._entry(binding)
        if not self.effort_field:
            efforts = ["auto"]
        elif entry.get("efforts"):
            efforts = list(entry["efforts"])
        elif self.supported_efforts is not None:
            efforts = list(self.supported_efforts)
        else:
            efforts = list(DEFAULT_SUPPORTED_EFFORTS)
        return {
            "toolMode": entry.get("toolMode", "native"),
            "efforts": efforts,
            "usageProtocol": entry.get("usageProtocol", self.protocol),
            "streamUsage": entry.get("streamUsage", "complete"),
        }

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
        if request.effort and request.effort != "auto" and self.effort_field:
            mapped = self.effort_map.get(request.effort)
            if mapped is not None:
                body[self.effort_field] = mapped
        return body

    def _resolve_api_key(self) -> str:
        if self.api_key:
            return self.api_key
        if self.secret_ref and self.secret_resolver is not None:
            resolver = self.secret_resolver
            key = resolver.resolve(self.secret_ref) if hasattr(resolver, "resolve") else resolver(self.secret_ref)
            if key:
                return key
        raise CapabilityUnavailable("model API key is not configured; bind a secretRef first")

    def stream(self, request: ModelRequest, cancel=None) -> Iterable[ModelEvent]:
        url = f"{self.base_url}/chat/completions"
        data = json.dumps(self._payload(request, True)).encode("utf-8")
        http_request = urllib.request.Request(url, data=data, method="POST", headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._resolve_api_key()}",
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
                    included = self._reasoning_included(request.binding)
                    if included is None:
                        usage = openai_usage(chunk["usage"], protocol=self.protocol)
                    else:
                        usage = openai_usage(
                            chunk["usage"], protocol=self.protocol,
                            reasoning_included=included,
                        )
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
