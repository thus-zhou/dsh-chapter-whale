"""Opt-in mount of the conversational Agent v1 API inside the existing manager app.

Disabled unless ``CW_AGENT_V1=1``.  The candidate switch keeps the legacy
routes intact and makes every failure reversible by unsetting the env var.
"""

from __future__ import annotations

import contextvars
import json
import os
import queue
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from cw_adapters.models.usage_normalize import dsh_split_usage, openai_usage
from cw_core.errors import CapabilityUnavailable
from cw_core.ports.model import ModelEvent, ModelRequest


DEFAULT_PROVIDER = "dsh-gateway"
DEFAULT_MODEL = "author-default"


def _model_ids(provider: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for item in provider.get("models") or []:
        value = item.get("id") if isinstance(item, dict) else item
        if isinstance(value, str) and value.strip() and value not in out:
            out.append(value.strip())
    return out


class GatewayModelPort:
    """Adapt gateway responses to native tool and normalized usage events.

    ``gateway`` may be a gateway instance or a zero-argument factory.  With a
    factory every model call reads the author's current model settings, so a
    model configured after the service started is used immediately instead of
    failing with "missing model or key" until a restart.
    """

    provider_id = DEFAULT_PROVIDER
    model_id = DEFAULT_MODEL

    def __init__(self, gateway, role: str = "B") -> None:
        self._gateway = gateway
        self.role = role

    @property
    def gateway(self):
        return self._gateway() if callable(self._gateway) and not hasattr(self._gateway, "invoke_sync") \
            else self._gateway

    def list_models(self) -> List[Dict[str, Any]]:
        gateway = self.gateway
        config = getattr(gateway, "config", None)
        config = config if isinstance(config, dict) else {}
        default = config.get("default_binding") or {}
        from cw_adapters.novel_engine import effort_map, model_efforts

        current = str(default.get("model_id") or config.get("model") or "")
        providers = config.get("providers")
        default_provider = (providers or {}).get(str(default.get("provider_id"))) or {}
        current_url = str(default_provider.get("base_url") or config.get("base_url") or "") \
            if isinstance(default_provider, dict) else ""
        label = f"跟随 DSH（当前：{current}）" if current else "跟随 DSH"
        models: List[Dict[str, Any]] = [{"providerId": DEFAULT_PROVIDER, "modelId": DEFAULT_MODEL,
                                         "displayName": label, "default": True, "source": "dsh",
                                         "currentModel": current,
                                         "efforts": model_efforts(current, current_url)}]
        models[0]["effortMap"] = effort_map(models[0]["efforts"])
        models[0]["nativeEfforts"] = [level for level in models[0]["efforts"] if level != "auto"]
        for provider_id, provider in (providers or {}).items():
            if not isinstance(provider, dict) or provider.get("enabled") is False:
                continue
            # The host's own models are "follow DSH"; retired free pools never show.
            if provider.get("protocol") in ("free_pool", "ofm_standalone", "dsh_channel", "dsh_local"):
                continue
            name = str(provider.get("name") or provider_id)
            for model_id in _model_ids(provider):
                models.append({"providerId": str(provider_id), "modelId": model_id,
                               "displayName": model_id, "providerName": name, "source": "custom",
                               "efforts": model_efforts(model_id, str(provider.get("base_url") or ""))})
                models[-1]["effortMap"] = effort_map(models[-1]["efforts"])
                models[-1]["nativeEfforts"] = [level for level in models[-1]["efforts"] if level != "auto"]
        return models

    def capabilities(self, binding) -> Dict[str, Any]:
        return {"toolMode": "native", "efforts": ["auto", "off", "minimal", "low", "medium", "high", "xhigh", "max"],
                "usageProtocol": "gateway", "streamUsage": "reported_or_unknown",
                "toolTransport": "chat_with_tools"}

    def stream(self, request: ModelRequest, cancel=None) -> Iterable[ModelEvent]:
        op_id = request.logical_call_id or request.attempt_id
        if not op_id:
            yield ModelEvent("error", error="logical_call_id or attempt_id is required")
            return
        try:
            gateway = self.gateway
        except Exception as exc:  # noqa: BLE001 - config errors become a typed event
            yield ModelEvent("error", error=f"模型设置无法读取：{exc}")
            return
        binding = getattr(request, "binding", None)
        override = None
        config = getattr(gateway, "config", None)
        providers = config.get("providers") if isinstance(config, dict) else None
        providers = providers if isinstance(providers, dict) else {}
        # Only a provider that exists in the author's model settings is a real
        # choice; the kernel's placeholder bindings mean "follow the settings".
        if binding is not None and binding.model_id and binding.provider_id in providers:
            override = {"provider_id": binding.provider_id, "model_id": binding.model_id}
        elif isinstance(config, dict) and config.get("multi_model"):
            # "Follow DSH" means the default model, not whatever the writer
            # sub-agent (role B) was routed to.
            default = config.get("default_binding") or {}
            if default.get("provider_id") in providers and default.get("model_id"):
                override = {"provider_id": default["provider_id"], "model_id": default["model_id"]}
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
        # Failover: the author's backup models (default_binding.fallbacks) are
        # tried in order when the chosen model fails before answering.  Budget
        # stops and cancellation never fail over.
        default = (config.get("default_binding") or {}) if isinstance(config, dict) else {}
        candidates = [override]
        for item in default.get("fallbacks") or []:
            if isinstance(item, dict) and item.get("provider_id") in providers and item.get("model_id"):
                backup = {"provider_id": item["provider_id"], "model_id": item["model_id"]}
                if backup != override and backup not in candidates:
                    candidates.append(backup)
        failures = []
        response = None
        streamed = False
        for index, candidate in enumerate(candidates):
            attempt = dict(params)
            if candidate is not None:
                attempt["override_binding"] = candidate
            if index:
                attempt["op_id"] = f"{op_id}:fb{index}"
            try:
                if request.tools:
                    call = lambda attempt=attempt: gateway.invoke_with_tools_sync(  # noqa: E731
                        self.role, request.messages, tools=request.tools, **attempt)
                else:
                    call = lambda attempt=attempt: gateway.invoke_sync(  # noqa: E731
                        self.role, request.messages, return_response=True, **attempt)
                if index and streamed:
                    yield ModelEvent("preview_reset")  # the backup model thinks from scratch
                    streamed = False
                for kind, value in _live_call(call, cancel):
                    if kind == "preview":
                        streamed = True
                        yield value
                    else:
                        response = value
                break
            except Exception as exc:  # noqa: BLE001 - mapped to a typed event
                failures.append(str(exc))
                stop = type(exc).__name__ in ("BudgetExceeded", "PolicyDenied") or \
                    (cancel is not None and cancel.cancelled)
                if stop or index == len(candidates) - 1:
                    message = failures[0] if len(failures) == 1 else \
                        f"{failures[0]}（备选模型也失败：{'；'.join(failures[1:])}）"
                    yield ModelEvent("error", error=message)
                    return
        if cancel is not None and cancel.cancelled:
            yield ModelEvent("final", finish_reason="cancelled")
            return
        if isinstance(response, dict):
            text = str(response.get("content") or "")
            raw_calls = response.get("tool_calls") or []
            reported_usage = response.get("usage")
            reasoning = str(response.get("reasoning_content") or "")
            if reasoning:
                yield ModelEvent("reasoning_delta", text=reasoning)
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


def _delta_sink_var():
    try:
        from services.ai_service import MODEL_DELTA_SINK
    except Exception:  # noqa: BLE001 - standalone kernels without the writer have no live sink
        return None
    return MODEL_DELTA_SINK


def _live_call(call, cancel=None):
    """Run a blocking gateway call and yield live thinking while it works.

    Yields ``("preview", ModelEvent)`` for every reasoning/text fragment the
    provider streams, then ``("result", response)`` once.  Previews are for
    display only (``reasoning_preview`` / ``text_preview``); the authoritative
    reasoning and text still come from the final response, so a retried or
    failed-over attempt cannot leave half a thought in the model context.
    A ``reset`` preview means the provider started over (retry or backup).
    """
    sink_var = _delta_sink_var()
    if sink_var is None:
        yield ("result", call())
        return
    events: "queue.Queue" = queue.Queue()

    def sink(kind, text):
        events.put(("delta", kind, text))

    def work():
        token = sink_var.set(sink)
        try:
            events.put(("done", call(), None))
        except BaseException as exc:  # noqa: BLE001 - re-raised in the caller's thread
            events.put(("error", exc, None))
        finally:
            sink_var.reset(token)

    context = contextvars.copy_context()
    worker = threading.Thread(target=context.run, args=(work,), name="cw-model-call", daemon=True)
    worker.start()
    while True:
        item = events.get()
        if item[0] == "delta":
            _, kind, text = item
            if kind == "reasoning":
                yield ("preview", ModelEvent("reasoning_preview", text=text))
            elif kind == "text":
                yield ("preview", ModelEvent("text_preview", text=text))
            elif kind == "reset":
                yield ("preview", ModelEvent("preview_reset"))
            continue
        if item[0] == "error":
            raise item[1]
        yield ("result", item[1])
        return


def enabled() -> bool:
    return os.environ.get("CW_AGENT_V1", "").strip().lower() in ("1", "true", "yes")


def mount(app, *, workspace: Path, db_path: Optional[Path] = None, gateway=None,
          engine_url: Optional[str] = None) -> Any:
    from cw_adapters.api.server import create_app
    from cw_app.bootstrap import Application

    token = os.environ.get("CW_AUTHOR_TOKEN") or None
    if not token:
        raise RuntimeError("CW_AUTHOR_TOKEN is required when CW_AGENT_V1 is enabled")
    if gateway is None:
        raise CapabilityUnavailable("Agent v1 requires a connected model gateway")
    kwargs: Dict[str, Any] = {}
    if engine_url:
        from cw_adapters.novel_engine import ENGINE_SYSTEM_PROMPT, autopilot_allows
        from cw_core.ports.host import HostPolicy

        # R3 (publish to a platform, host commands) is allowed to *ask*: each
        # call still needs one explicit author approval in the chat window.
        kwargs.update(auto_allow=autopilot_allows, system_prompt=ENGINE_SYSTEM_PROMPT,
                      host_policy=HostPolicy(maxRisk=3, allowedRoots=(str(Path(workspace).resolve()),)))
    application = Application(workspace, model=GatewayModelPort(gateway), **kwargs)
    if engine_url:
        from cw_adapters.novel_engine import EngineClient, register_novel_engine_tools
        application.engine = register_novel_engine_tools(application.tools, EngineClient(engine_url))
        application.engine.workflow_setting = lambda: application.preferences().get("workflow", "auto")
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
