"""Host capability handshake.  Missing capabilities degrade, never fake success."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

CAPABILITIES = (
    "models",
    "search",
    "authorChannel",
    "protectedInput",
    "filePicker",
    "notifications",
    "browser",
)


@dataclass(frozen=True)
class HostCapabilities:
    host: str = "standalone"
    version: str = "0.0.0"
    available: Dict[str, str] = field(default_factory=dict)
    missing: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_probe(cls, host: str, version: str, findings: Dict[str, Any]) -> "HostCapabilities":
        available: Dict[str, str] = {}
        missing: Dict[str, str] = {}
        for name in CAPABILITIES:
            value = findings.get(name)
            if isinstance(value, str) and value:
                available[name] = value
            else:
                missing[name] = "not reported by host"
        return cls(host=host, version=version, available=available, missing=missing)

    def has(self, capability: str) -> bool:
        return capability in self.available

    def require(self, capability: str) -> str:
        if capability not in self.available:
            from ..errors import CapabilityUnavailable

            raise CapabilityUnavailable(
                f"host capability {capability!r} is unavailable",
                details={"capability": capability, "reason": self.missing.get(capability, "")},
            )
        return self.available[capability]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "host": self.host,
            "version": self.version,
            "available": dict(sorted(self.available.items())),
            "missing": dict(sorted(self.missing.items())),
        }


@dataclass(frozen=True)
class HostPolicy:
    """Host-side deny rules that intersect with workspace grants."""

    deniedTools: tuple[str, ...] = ()
    maxRisk: int = 2
    allowedRoots: tuple[str, ...] = ()

    def denies(self, tool_id: str, risk: int) -> Optional[str]:
        if risk > self.maxRisk:
            return f"risk {risk} above host ceiling {self.maxRisk}"
        for pattern in self.deniedTools:
            if tool_id == pattern or pattern.endswith(".*") and tool_id.startswith(pattern[:-1]):
                return f"host policy denies {pattern}"
        return None

    def allows_root(self, path: str) -> bool:
        # An omitted root allowlist is a configuration error, not permission to
        # access the whole host.  Composition roots must explicitly declare the
        # workspace/book roots they intend to expose.
        if not self.allowedRoots:
            return False
        from pathlib import Path as _Path

        target = _Path(path).resolve()
        for root in self.allowedRoots:
            candidate = _Path(root).expanduser().resolve()
            try:
                target.relative_to(candidate)
                return True
            except ValueError:
                if target == candidate:
                    return True
        return False
