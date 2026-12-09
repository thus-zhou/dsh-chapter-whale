"""Deterministic plugin registry with explicit dependencies and cleanup."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from ..errors import PluginRejected
from .context import RuntimeContext

SUPPORTED_API_MAJOR = 1


@dataclass(frozen=True)
class PluginSpec:
    id: str
    version: str
    apiMajor: int
    requires: Tuple[str, ...] = ()
    optional: Tuple[str, ...] = ()
    provides: Tuple[str, ...] = ()
    platforms: Tuple[str, ...] = ("portable",)


@dataclass
class Plugin:
    spec: PluginSpec
    start: Callable[[RuntimeContext], None]
    stop: Callable[[RuntimeContext], None] = lambda ctx: None


@dataclass
class PluginState:
    spec: PluginSpec
    state: str = "registered"  # registered | started | failed | skipped | stopped
    reason: str = ""


@dataclass
class RegistryResult:
    started: List[str] = field(default_factory=list)
    skipped: Dict[str, str] = field(default_factory=dict)
    failed: Dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.failed


PLATFORM_TAGS = {
    "linux": "portable",
    "darwin": "darwin-arm64",
    "win32": "win32-x64",
}


class Registry:
    def __init__(self, platform: str = "portable") -> None:
        self.platform = platform
        self._plugins: Dict[str, Plugin] = {}
        self._state: Dict[str, PluginState] = {}
        self._provided: Dict[str, str] = {}
        self._started: List[str] = []

    def register(self, plugin: Plugin) -> None:
        spec = plugin.spec
        if spec.apiMajor != SUPPORTED_API_MAJOR:
            raise PluginRejected(
                f"plugin {spec.id} targets contract major {spec.apiMajor}, this build supports {SUPPORTED_API_MAJOR}"
            )
        if spec.id in self._plugins:
            raise PluginRejected(f"duplicate plugin id {spec.id}")
        for capability in spec.provides:
            if capability in self._provided:
                raise PluginRejected(
                    f"capability {capability!r} already provided by {self._provided[capability]}"
                )
            self._provided[capability] = spec.id
        self._plugins[spec.id] = plugin
        self._state[spec.id] = PluginState(spec=spec)

    def _order(self) -> List[str]:
        order: List[str] = []
        visited: Dict[str, int] = {}

        def visit(node: str, stack: Tuple[str, ...]) -> None:
            if visited.get(node) == 2:
                return
            if visited.get(node) == 1:
                raise PluginRejected("dependency cycle: " + " -> ".join(stack + (node,)))
            visited[node] = 1
            plugin = self._plugins.get(node)
            if plugin is None:
                raise PluginRejected(f"missing required plugin {node!r} (required by {stack[0] if stack else node})")
            for dep in plugin.spec.requires:
                visit(dep, stack + (node,))
            visited[node] = 2
            order.append(node)

        for name in sorted(self._plugins):
            visit(name, ())
        return order

    def start_all(self, ctx: RuntimeContext) -> RegistryResult:
        result = RegistryResult()
        try:
            order = self._order()
        except PluginRejected as exc:
            result.failed["*"] = str(exc)
            return result
        for name in order:
            plugin = self._plugins[name]
            if self.platform not in plugin.spec.platforms:
                self._state[name].state = "skipped"
                self._state[name].reason = f"platform {self.platform} unsupported"
                result.skipped[name] = self._state[name].reason
                for capability in plugin.spec.provides:
                    if self._provided.get(capability) == name:
                        self._provided.pop(capability, None)
                continue
            missing_optional = [
                dep for dep in plugin.spec.optional if dep not in self._plugins or self._state[dep].state != "started"
            ]
            try:
                plugin.start(ctx)
            except Exception as exc:  # noqa: BLE001 - recorded and cleaned up
                self._state[name].state = "failed"
                self._state[name].reason = f"{type(exc).__name__}: {exc}"
                result.failed[name] = self._state[name].reason
                for capability in plugin.spec.provides:
                    if self._provided.get(capability) == name:
                        self._provided.pop(capability, None)
                for started in reversed(self._started):
                    try:
                        self._plugins[started].stop(ctx)
                    except Exception:  # noqa: BLE001 - best effort cleanup
                        pass
                    self._state[started].state = "stopped"
                self._started.clear()
                return result
            self._state[name].state = "started"
            if missing_optional:
                self._state[name].reason = "optional missing: " + ", ".join(missing_optional)
            self._started.append(name)
            result.started.append(name)
            for dep, reason in ((d, "optional dependency unavailable") for d in missing_optional):
                result.skipped.setdefault(dep, reason)
        return result

    def stop_all(self, ctx: RuntimeContext) -> None:
        for name in reversed(self._started):
            try:
                self._plugins[name].stop(ctx)
                self._state[name].state = "stopped"
            except Exception as exc:  # noqa: BLE001 - one failing plugin must not strand the rest
                self._state[name].state = "stop_failed"
                self._state[name].reason = f"{type(exc).__name__}: {exc}"
        self._started.clear()

    def state(self, plugin_id: str) -> PluginState:
        return self._state[plugin_id]

    def capabilities(self) -> Dict[str, object]:
        return {
            "contractMajor": SUPPORTED_API_MAJOR,
            "platform": self.platform,
            "plugins": [
                {
                    "id": st.spec.id,
                    "version": st.spec.version,
                    "state": st.state,
                    "reason": st.reason,
                    "provides": list(st.spec.provides),
                }
                for st in sorted(self._state.values(), key=lambda s: s.spec.id)
            ],
        }
