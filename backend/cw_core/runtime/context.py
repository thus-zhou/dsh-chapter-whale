from __future__ import annotations

from typing import Any, Dict

from ..ports.clock import Clock, SystemClock
from ..ports.host import HostCapabilities


class RuntimeContext:
    """Explicit dependency container.  Core code never reaches for globals."""

    def __init__(
        self,
        *,
        workspace_id: str,
        generation: str,
        clock: Clock | None = None,
        host: HostCapabilities | None = None,
        config: Dict[str, Any] | None = None,
    ) -> None:
        self.workspace_id = workspace_id
        self.generation = generation
        self.clock = clock or SystemClock()
        self.host = host or HostCapabilities()
        self.config = dict(config or {})
        self.services: Dict[str, Any] = {}

    def provide(self, name: str, service: Any) -> None:
        if name in self.services:
            raise KeyError(f"service already registered: {name}")
        self.services[name] = service

    def require(self, name: str) -> Any:
        if name not in self.services:
            from ..errors import CapabilityUnavailable

            raise CapabilityUnavailable(f"service {name!r} is not available in this build")
        return self.services[name]

    def has(self, name: str) -> bool:
        return name in self.services
