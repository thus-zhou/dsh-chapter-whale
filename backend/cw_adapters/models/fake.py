"""Deterministic model used by tests and the acceptance harness."""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional

from cw_core.ports.model import Binding, ModelEvent, ModelRequest


class FakeModel:
    def __init__(self, script: List[Dict[str, Any]], *, provider_id: str = "fake",
                 model_id: str = "fake-1", usage: Optional[Dict[str, Any]] = None) -> None:
        self.script = list(script)
        self.provider_id = provider_id
        self.model_id = model_id
        self.usage = usage or {"uncachedInput": 120, "cacheRead": 0, "cacheWrite": 0,
                               "outputTotal": 80, "reasoning": 0, "reasoningIncludedInOutput": True,
                               "source": "reported"}
        self.requests: List[ModelRequest] = []
        self.index = 0

    def list_models(self) -> List[Dict[str, Any]]:
        return [{"providerId": self.provider_id, "modelId": self.model_id, "toolMode": "native"}]

    def capabilities(self, binding: Binding) -> Dict[str, Any]:
        return {"toolMode": "native", "efforts": ["auto", "off", "minimal", "low", "medium", "high", "xhigh", "max"],
                "streamUsage": "complete", "usageProtocol": "fake"}

    def stream(self, request: ModelRequest, cancel=None) -> Iterable[ModelEvent]:
        self.requests.append(request)
        step = self.script[min(self.index, len(self.script) - 1)] if self.script else {"text": "完成"}
        self.index += 1
        if callable(step):
            step = step(request, self.requests)
        if "error" in step:
            yield ModelEvent("error", error=step["error"])
            return
        text = step.get("text", "")
        for chunk in _chunks(text):
            yield ModelEvent("text_delta", text=chunk)
        if step.get("reasoning"):
            yield ModelEvent("reasoning_delta", text=step["reasoning"])
        for call in step.get("toolCalls", []):
            yield ModelEvent("tool_call_delta", tool_call={
                "id": call.get("id", f"call_{self.index}_{len(call.get('args', {}))}"),
                "name": call["name"],
                "arguments": json.dumps(call.get("args", {}), ensure_ascii=False),
            })
        yield ModelEvent("usage", usage=self.usage)
        yield ModelEvent("final", finish_reason=step.get("finishReason", "stop"))


def _chunks(text: str, size: int = 40) -> List[str]:
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]
