"""Model port shared by host, compatible APIs and free channels."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Protocol


@dataclass(frozen=True)
class Binding:
    provider_id: str
    model_id: str


@dataclass
class ModelRequest:
    binding: Binding
    messages: List[Dict[str, Any]]
    tools: List[Dict[str, Any]] = field(default_factory=list)
    effort: str = "auto"
    book_id: Optional[str] = None
    chapter_id: Optional[str] = None
    scene: str = "draft"
    logical_call_id: str = ""
    attempt_id: str = ""
    config_rev: int = 0
    max_output_tokens: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ModelEvent:
    # text_delta | reasoning_delta | tool_call_delta | usage | final | error, plus
    # display-only live previews: reasoning_preview | text_preview | preview_reset
    type: str
    text: str = ""
    tool_call: Optional[Dict[str, Any]] = None
    usage: Optional[Dict[str, Any]] = None
    finish_reason: Optional[str] = None
    error: Optional[str] = None


class CancelToken:
    def __init__(self) -> None:
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled


class ModelPort(Protocol):
    def list_models(self) -> List[Dict[str, Any]]: ...

    def capabilities(self, binding: Binding) -> Dict[str, Any]: ...

    def stream(self, request: ModelRequest, cancel: Optional[CancelToken] = None) -> Iterable[ModelEvent]: ...
