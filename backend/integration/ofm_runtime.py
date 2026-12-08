"""Retired OFM runtime stub.

The third-party ``our-free-model`` bundle and free-channel runtime have been
permanently removed from ChapterWhale distributions.  This module keeps the
historical symbol surface so legacy diagnostics/importers fail cleanly instead
of spawning any external process.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.getenv("NOVEL_HELPER_OFM_HOME") or (Path.home() / ".novel-helper" / "ofm"))
SOURCE_LOCK = ROOT / "vendor" / "ofm-source-lock.json"
SERVICE_SCRIPT = ROOT / "integration" / "ofm_service.mjs"
_RETIRED_MESSAGE = "免费渠道（our-free-model）已移出发行包并永久停用，请改用自有 API 或 DSH 宿主模型"


def node_version_supported(version: object) -> bool:
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", str(version or "").strip())
    if not match:
        return False
    major, minor, patch = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    return (major == 22 and (minor, patch) >= (21, 0)) or (major == 24 and (minor, patch) >= (5, 0)) or major > 24


def verify_source() -> None:
    raise RuntimeError(_RETIRED_MESSAGE)


def strict(path: Path) -> Dict[str, Any]:
    raise RuntimeError(_RETIRED_MESSAGE)


def endpoint() -> str:
    return ""


def persist_service_url(live_base: str) -> bool:
    return False


def health() -> Dict[str, Any]:
    return {"running": False, "removed": True}


def status() -> Dict[str, Any]:
    return {
        "available": False,
        "running": False,
        "enabled": False,
        "removed": True,
        "reason": "free_channel_removed",
        "message": _RETIRED_MESSAGE,
    }


def ensure_started(start: bool = False) -> Dict[str, Any]:
    raise RuntimeError(_RETIRED_MESSAGE)


def request(path: str, body: Optional[dict] = None, timeout: int = 30) -> Any:
    raise RuntimeError(_RETIRED_MESSAGE)


def clean(value: Any) -> Any:
    return value


def rpc(method: str, payload: Optional[dict] = None) -> Any:
    raise RuntimeError(_RETIRED_MESSAGE)


def restore_if_enabled() -> bool:
    return False
