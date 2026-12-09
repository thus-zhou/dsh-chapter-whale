"""Metered model wrapper for model calls made inside tool handlers.

The agent loop meters its own top-level model call.  WritingService and
semantic skills call the model directly from a tool, so without this wrapper
their tokens never reach UsageLedger/BudgetService.  A context variable set by
AgentLoop around tool execution supplies the run/step/book identity.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import replace
from typing import Any, Dict, Iterable, List, Optional

from ..ids import new_id
from ..ports.model import CancelToken, ModelEvent, ModelRequest
from .ledger import UsageLedger
from .pricing import Usage

TOOL_SCOPE: ContextVar[Optional[Dict[str, Any]]] = ContextVar("chapterwhale_tool_scope", default=None)


def _usage(payload: Optional[Dict[str, Any]]) -> Optional[Usage]:
    if not payload:
        return None
    return Usage(
        uncached_input=payload.get("uncachedInput"),
        cache_read=payload.get("cacheRead"),
        cache_write=payload.get("cacheWrite"),
        output_total=payload.get("outputTotal"),
        reasoning=payload.get("reasoning"),
        reasoning_included_in_output=payload.get("reasoningIncludedInOutput"),
        source=payload.get("source", "reported"),
    )


class MeteredModel:
    """Delegate to a ModelPort, reserving and settling when called in a tool."""

    def __init__(self, model, ledger: UsageLedger) -> None:
        self.model = model
        self.ledger = ledger

    def list_models(self) -> List[Dict[str, Any]]:
        return self.model.list_models()

    def capabilities(self, binding) -> Dict[str, Any]:
        return self.model.capabilities(binding)

    def stream(self, request: ModelRequest, cancel: Optional[CancelToken] = None) -> Iterable[ModelEvent]:
        context = TOOL_SCOPE.get()
        if context is None:
            yield from self.model.stream(request, cancel)
            return
        logical_call_id = new_id("lc")
        attempt = self.ledger.reserve(
            logical_call_id=logical_call_id, ordinal=1,
            scope="book" if context.get("bookId") else "workspace",
            scene=request.scene,
            provider_id=request.binding.provider_id, model_id=request.binding.model_id,
            config_rev=request.config_rev, effort_requested=request.effort,
            effort_effective=request.effort, run_id=context.get("runId", ""),
            step_id=context.get("stepId", ""), book_id=context.get("bookId"),
        )
        attempt_id = attempt["attemptId"]
        request = replace(request, logical_call_id=logical_call_id, attempt_id=attempt_id,
                          book_id=context.get("bookId") or request.book_id)
        self.ledger.dispatch(attempt_id)
        usage: Optional[Dict[str, Any]] = None
        try:
            for event in self.model.stream(request, cancel):
                if event.type == "usage" and event.usage is not None:
                    usage = event.usage
                yield event
        except BaseException as exc:
            try:
                self.ledger.settle(attempt_id, usage=_usage(usage), status="failed",
                                   error=f"{type(exc).__name__}: {exc}")
            except Exception:
                pass
            raise
        try:
            self.ledger.settle(attempt_id, usage=_usage(usage),
                               status="success" if usage is not None else "unknown_charge",
                               error=None if usage is not None else "no usage reported")
        except Exception:
            # A bad provider counter must not turn a completed draft into a tool
            # failure; the ledger has already been asked to close the attempt.
            pass
