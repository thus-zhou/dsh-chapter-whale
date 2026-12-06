"""Opt-in mount of the conversational Agent v1 API inside the existing manager app.

Disabled unless ``CW_AGENT_V1=1``.  The candidate switch keeps the legacy
routes intact and makes every failure reversible by unsetting the env var.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from cw_core.errors import CapabilityUnavailable
from cw_core.ports.model import ModelEvent, ModelRequest


class GatewayModelPort:
    """ModelPort over the existing ModelGateway (text-only, usage unknown)."""

    def __init__(self, gateway, role: str = "B") -> None:
        self.gateway = gateway
        self.role = role

    def list_models(self) -> List[Dict[str, Any]]:
        return [{"providerId": "dsh-gateway", "modelId": "author-default"}]

    def capabilities(self, binding) -> Dict[str, Any]:
        return {"toolMode": "json_action", "efforts": ["auto", "off", "low", "medium", "high"],
                "usageProtocol": "gateway", "streamUsage": "unknown"}

    def stream(self, request: ModelRequest, cancel=None) -> Iterable[ModelEvent]:
        try:
            text = self.gateway.invoke_sync(self.role, request.messages)
        except Exception as exc:  # noqa: BLE001 - mapped to a typed event
            yield ModelEvent("error", error=str(exc))
            return
        yield ModelEvent("text_delta", text=text or "")
        yield ModelEvent("usage", usage={"uncachedInput": None, "cacheRead": None, "cacheWrite": None,
                                         "outputTotal": None, "reasoning": None,
                                         "reasoningIncludedInOutput": None, "source": "unknown"})
        yield ModelEvent("final", finish_reason="stop")


def enabled() -> bool:
    return os.environ.get("CW_AGENT_V1", "").strip() in ("1", "true", "yes")


def mount(app, *, workspace: Path, db_path: Optional[Path] = None, gateway=None) -> Any:
    from cw_adapters.api.server import create_app
    from cw_app.bootstrap import Application

    model = GatewayModelPort(gateway) if gateway is not None else None
    application = Application(workspace, model=model)
    token = os.environ.get("CW_AUTHOR_TOKEN") or None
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
