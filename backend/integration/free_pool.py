"""Retired free-pool channel client stub."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

from . import bridge

ZONE = ZoneInfo("Asia/Shanghai")
_RETIRED_MESSAGE = "免费渠道池功能已移出发行包，请改用自有 API 或 DSH 宿主模型"


def now() -> datetime:
    return datetime.now(ZONE)


def next_day() -> datetime:
    return (now() + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)


class PoolWait(RuntimeError):
    failure_kind = "free_pool_wait"
    retryable = True

    def __init__(
        self,
        message: str = "模型暂不可用，等待恢复",
        target: Optional[datetime] = None,
        *,
        next_retry_at: Optional[str] = None,
        model: str = "",
    ) -> None:
        super().__init__(message)
        if next_retry_at is not None:
            self.next_retry_at = next_retry_at
        else:
            self.next_retry_at = (target or (now() + timedelta(minutes=30))).isoformat()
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
