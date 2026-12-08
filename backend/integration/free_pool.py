"""Retired free-pool channel client stub."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List

from . import bridge

_RETIRED_MESSAGE = "免费渠道池功能已移出发行包，请改用自有 API 或 DSH 宿主模型"


class PoolWait(RuntimeError):
    def __init__(self, message: str, *, next_retry_at: str, model: str) -> None:
        super().__init__(message)
        self.failure_kind = "free_pool_wait"
        self.retryable = True
        self.next_retry_at = next_retry_at
        self.model = model


def state_path() -> Path:
    return bridge.RUNTIME_ROOT / "free-pool-recovery.json"


def blocked(project: Any, model: str) -> bool:
    return False


def defer(project: Any, model: str, failure: Any) -> None:
    return None


def clear_recovery(project: Any = None) -> None:
    return None


def recovered(project: Any, model: str) -> None:
    return None


def validate_members(rows: Any, catalog: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    raise ValueError(_RETIRED_MESSAGE)


class FreePoolClient:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise ValueError(_RETIRED_MESSAGE)
