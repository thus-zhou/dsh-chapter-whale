"""Fanqie (番茄小说) adapter boundary.

Real page automation is intentionally gated: the Playwright transport reports
write capabilities as unavailable until a maintainer verifies a real test book.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol

from cw_core.errors import CapabilityUnavailable, Invalid


@dataclass
class Capability:
    login: bool = False
    read_comments: bool = False
    read_rankings: bool = False
    submit_now: bool = False
    schedule: bool = False
    verify: bool = False

    def to_dict(self) -> Dict[str, bool]:
        return {
            "login": self.login,
            "read_comments": self.read_comments,
            "read_rankings": self.read_rankings,
            "submit_now": self.submit_now,
            "schedule": self.schedule,
            "verify": self.verify,
        }


class FanqieTransport(Protocol):
    def capabilities(self) -> Capability: ...

    def read_comments(self, account_id: str, remote_book_id: str, cursor: Optional[str] = None,
                      until: Optional[str] = None) -> Dict[str, Any]: ...

    def read_rankings(self, genre: str, list_id: str, window: str) -> Dict[str, Any]: ...

    def submit(self, payload: Dict[str, Any]) -> Dict[str, Any]: ...

    def verify(self, payload: Dict[str, Any]) -> Dict[str, Any]: ...


class FixtureTransport:
    """Deterministic transport used by tests and offline acceptance."""

    def __init__(self, fixtures: Dict[str, Any] | None = None, *, page_size: int = 2,
                 auto_publish: bool = False) -> None:
        self.fixtures = fixtures or {}
        self.page_size = page_size
        self.auto_publish = auto_publish
        self.submissions: List[Dict[str, Any]] = []
        self.remote_state: Dict[str, Dict[str, Any]] = {}
        self.fail_next_submit: Optional[str] = None
        self.schedule_supported = True

    def capabilities(self) -> Capability:
        return Capability(login=True, read_comments=True, read_rankings=True,
                          submit_now=True, schedule=self.schedule_supported, verify=True)

    def read_comments(self, account_id: str, remote_book_id: str, cursor: Optional[str] = None,
                      until: Optional[str] = None) -> Dict[str, Any]:
        items = list(self.fixtures.get("comments", []))
        start = int(cursor or 0)
        page = items[start:start + self.page_size]
        next_cursor = str(start + self.page_size) if start + self.page_size < len(items) else None
        return {
            "items": page,
            "nextCursor": next_cursor,
            "coverage": {"observedAt": "2026-12-01T00:00:00Z", "complete": next_cursor is None},
            "sourceUrl": f"https://fanqienovel.com/author/{remote_book_id}/comments",
        }

    def read_rankings(self, genre: str, list_id: str, window: str) -> Dict[str, Any]:
        rows = self.fixtures.get("rankings", [])
        return {
            "snapshotId": f"rank:{genre}:{list_id}:{window}",
            "genre": genre,
            "listId": list_id,
            "window": window,
            "rows": rows,
            "sourceUrl": f"https://fanqienovel.com/rank/{list_id}",
            "observedAt": "2026-12-01T00:00:00Z",
        }

    def submit(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if self.fail_next_submit == "lost_response":
            self.fail_next_submit = None
            self.submissions.append(payload)
            key = payload["key"]
            self.remote_state[key] = {"state": "published", "bodySha256": payload["bodySha256"],
                                      "remoteChapterId": "remote-1"}
            raise CapabilityUnavailable("connection dropped after submit; outcome unknown")
        if self.fail_next_submit == "rejected":
            self.fail_next_submit = None
            return {"state": "rejected", "remoteState": "rejected", "reason": "platform rejected"}
        self.submissions.append(payload)
        key = payload["key"]
        state = "published" if self.auto_publish and payload.get("mode") != "scheduled" else (
            "reviewing" if payload.get("mode") != "scheduled" else "scheduled")
        self.remote_state[key] = {"state": state, "bodySha256": payload["bodySha256"],
                                  "remoteChapterId": "remote-1"}
        return {"state": "remote_pending", "remoteState": state, "remoteChapterId": "remote-1"}

    def verify(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        key = payload["key"]
        state = self.remote_state.get(key)
        if state is None:
            return {"remoteState": "unknown", "observedUtc": "2026-12-01T00:00:00Z", "evidence": {}}
        if state["state"] == "published":
            return {"remoteState": "published", "bodySha256": state["bodySha256"],
                    "observedUtc": "2026-12-01T01:00:00Z", "evidence": {"remoteChapterId": state["remoteChapterId"]}}
        return {"remoteState": state["state"], "bodySha256": state.get("bodySha256"),
                "observedUtc": "2026-12-01T00:30:00Z", "evidence": {}}


class PlaywrightTransport:
    """Read-only-by-default real browser adapter.

    Write capabilities stay disabled until a maintainer runs the documented
    verification against an owned test book; this class never fabricates success.
    """

    def __init__(self, profile_dir: str, *, write_enabled: bool = False) -> None:
        self.profile_dir = profile_dir
        self.write_enabled = write_enabled

    def capabilities(self) -> Capability:
        # submit()/verify() still raise CapabilityUnavailable, so never
        # advertise a write capability this transport cannot honour.
        return Capability(login=False, read_comments=False, read_rankings=False,
                          submit_now=False, schedule=False, verify=False)

    def read_comments(self, account_id: str, remote_book_id: str, cursor: Optional[str] = None,
                      until: Optional[str] = None) -> Dict[str, Any]:
        raise CapabilityUnavailable("fanqie comment collection is not verified on a real account")

    def read_rankings(self, genre: str, list_id: str, window: str) -> Dict[str, Any]:
        raise CapabilityUnavailable("fanqie ranking collection is not verified")

    def submit(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        raise CapabilityUnavailable("fanqie publishing transport is not verified; keep writes disabled")

    def verify(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        raise CapabilityUnavailable("fanqie verification transport is not verified")
