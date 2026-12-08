"""Opt-in mount of the conversational Agent v1 API inside the existing manager app.

Disabled unless ``CW_AGENT_V1=1``.  The candidate switch keeps the legacy
routes intact and makes every failure reversible by unsetting the env var.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from cw_adapters.models.usage_normalize import dsh_split_usage, openai_usage
from cw_core.errors import CapabilityUnavailable
from cw_core.ports.model import ModelEvent, ModelRequest


class GatewayModelPort:
    """Adapt gateway responses to native tool and normalized usage events."""

    def __init__(self, gateway, role: str = "B") -> None:
        self.gateway = gateway
        self.role = role

    def list_models(self) -> List[Dict[str, Any]]:
        return [{"providerId": "dsh-gateway", "modelId": "author-default"}]

    def capabilities(self, binding) -> Dict[str, Any]:
        return {"toolMode": "native", "efforts": ["auto", "off", "low", "medium", "high", "max"],
                "usageProtocol": "gateway", "streamUsage": "reported_or_unknown",
                "toolTransport": "chat_with_tools"}

    def stream(self, request: ModelRequest, cancel=None) -> Iterable[ModelEvent]:
        op_id = request.logical_call_id or request.attempt_id
        if not op_id:
            yield ModelEvent("error", error="logical_call_id or attempt_id is required")
            return
        params = {
            "op_id": op_id,
            "logical_call_id": request.logical_call_id,
            "attempt_id": request.attempt_id,
            "config_rev": request.config_rev,
            "effort": request.effort,
            "scene": request.scene,
            "book_id": request.book_id,
            "chapter_id": request.chapter_id,
            "max_tokens": request.max_output_tokens or 4096,
            "metadata": dict(request.metadata or {}),
            "external_ledger_owner": request.attempt_id or op_id,
        }
        try:
            if request.tools:
                response = self.gateway.invoke_with_tools_sync(
                    self.role, request.messages, tools=request.tools, **params)
            else:
                response = self.gateway.invoke_sync(self.role, request.messages, return_response=True, **params)
        except Exception as exc:  # noqa: BLE001 - mapped to a typed event
            yield ModelEvent("error", error=str(exc))
            return
        if cancel is not None and cancel.cancelled:
            yield ModelEvent("final", finish_reason="cancelled")
            return
        if isinstance(response, dict):
            text = str(response.get("content") or "")
            raw_calls = response.get("tool_calls") or []
            reported_usage = response.get("usage")
        else:
            text = str(response or "")
            raw_calls = []
            reported_usage = None
        if text:
            yield ModelEvent("text_delta", text=text)
        for index, call in enumerate(raw_calls):
            arguments = call.get("arguments", {})
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments, ensure_ascii=False)
            yield ModelEvent("tool_call_delta", tool_call={
                "id": call.get("id") or f"{op_id}:call:{index}",
                "name": call.get("name") or call.get("toolId") or "",
                "arguments": arguments,
            })
        if isinstance(reported_usage, dict):
            if "prompt_tokens" in reported_usage or "completion_tokens" in reported_usage:
                usage = openai_usage(reported_usage)
            elif "uncachedInput" in reported_usage or "outputTotal" in reported_usage:
                usage = reported_usage
            else:
                usage = dsh_split_usage(reported_usage)
            if usage.get("source") != "unknown":
                yield ModelEvent("usage", usage=usage)
        yield ModelEvent("final", finish_reason="tool_calls" if raw_calls else "stop")


def enabled() -> bool:
    return os.environ.get("CW_AGENT_V1", "").strip().lower() in ("1", "true", "yes")


def mount(app, *, workspace: Path, db_path: Optional[Path] = None, gateway=None) -> Any:
    from cw_adapters.api.server import create_app
    from cw_app.bootstrap import Application

    token = os.environ.get("CW_AUTHOR_TOKEN") or None
    if not token:
        raise RuntimeError("CW_AUTHOR_TOKEN is required when CW_AGENT_V1 is enabled")
    if gateway is None:
        raise CapabilityUnavailable("Agent v1 requires a connected model gateway")
    application = Application(workspace, model=GatewayModelPort(gateway))
    sub = create_app(application, author_token=token, prefix="")
    app.mount("/api/v1", sub)
    try:
        from fastapi.staticfiles import StaticFiles
        from pathlib import Path as _Path

        dist = _Path(__file__).resolve().parents[2] / "packages" / "workbench" / "dist"
        if dist.is_dir():
            app.mount("/workbench", StaticFiles(directory=str(dist), html=True), name="workbench")
    except Exception:  # noqa: BLE001 - the workbench is optional in the candidate build
        pass
    return application
