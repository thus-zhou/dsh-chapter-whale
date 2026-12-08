"""Scene routing: this turn > book scene > global scene > default, then auto inference."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from ..ports.model import Binding

EFFORTS = ("auto", "off", "minimal", "low", "medium", "high", "xhigh", "max")
SCENE_DEFAULTS = {
    "outline": "high",
    "reader_analysis": "high",
    "trend_analysis": "high",
    "climax_edit": "high",
    "draft": "medium",
    "revision": "medium",
    "memory": "medium",
    "style": "medium",
    "quality": "low",
    "proofread": "low",
    "general": "low",
    "connectivity_test": "off",
}


@dataclass
class RoutingConfig:
    revision: int
    default_binding: Binding
    default_effort: str = "auto"
    scenes: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "revision": self.revision,
            "defaultBinding": {"providerId": self.default_binding.provider_id, "modelId": self.default_binding.model_id},
            "defaultEffort": self.default_effort,
            "scenes": self.scenes,
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "RoutingConfig":
        binding = payload["defaultBinding"]
        return cls(
            revision=int(payload["revision"]),
            default_binding=Binding(binding["providerId"], binding["modelId"]),
            default_effort=payload.get("defaultEffort", "auto"),
            scenes=dict(payload.get("scenes") or {}),
        )


def resolve_effort(
    scene: str,
    *,
    requested: Optional[str] = None,
    book_scene: Optional[Dict[str, Any]] = None,
    global_scene: Optional[Dict[str, Any]] = None,
    default_effort: str = "auto",
    supported: tuple[str, ...] = EFFORTS,
) -> Dict[str, str]:
    """Return requested/effective/mappingReason without inventing support."""
    explicit = requested
    if explicit and explicit != "auto":
        effective = explicit
        reason = "author requested"
    else:
        chosen = "auto"
        source = "global default"
        for candidate, label in ((book_scene, "book scene"), (global_scene, "global scene")):
            if candidate and candidate.get("effort") and candidate["effort"] != "auto":
                chosen = candidate["effort"]
                source = label
                break
        if chosen == "auto" and default_effort and default_effort != "auto":
            # The workspace-wide default is an author setting: it outranks the
            # per-scene inference but never a book/global scene override.
            chosen = default_effort
            source = "global default"
        if chosen == "auto":
            chosen = SCENE_DEFAULTS.get(scene, "medium")
            source = f"auto inference for {scene}"
        effective = chosen
        reason = source
    if effective not in supported:
        if explicit and explicit != "auto":
            raise ValueError(
                f"effort {effective!r} is not supported by this model; options: {', '.join(supported)}"
            )
        fallback = "medium" if "medium" in supported else ("low" if "low" in supported else supported[0])
        return {
            "requested": requested or "auto",
            "effective": fallback,
            "mappingReason": f"{effective} unsupported, downgraded to {fallback}",
        }
    return {"requested": requested or "auto", "effective": effective, "mappingReason": reason}
