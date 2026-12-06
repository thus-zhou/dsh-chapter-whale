"""DSH host model adapter: no credentials cross the boundary, only opaque handles."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List

from cw_core.errors import CapabilityUnavailable
from cw_core.ports.model import Binding, ModelEvent, ModelRequest


class HostModelAdapter:
    def __init__(self, bridge, *, host_version: str = "unknown") -> None:
        self.bridge = bridge
        self.host_version = host_version

    def list_models(self) -> List[Dict[str, Any]]:
        if not hasattr(self.bridge, "list_models"):
            raise CapabilityUnavailable("host does not expose model discovery")
        return self.bridge.list_models()

    def capabilities(self, binding: Binding) -> Dict[str, Any]:
        return self.bridge.capabilities(binding.provider_id, binding.model_id)

    def stream(self, request: ModelRequest, cancel=None) -> Iterable[ModelEvent]:
        if not hasattr(self.bridge, "stream"):
            raise CapabilityUnavailable("host does not expose model streaming")
        yield from self.bridge.stream(request, cancel)
