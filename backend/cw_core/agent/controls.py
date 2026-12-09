from __future__ import annotations

from typing import Any, Dict, Optional

from ..errors import Conflict, Invalid, NotFound
from .steps import RunStore


class RunControls:
    def __init__(self, store: RunStore) -> None:
        self.store = store

    def apply(self, run_id: str, *, action: str, op_id: str, expected_rev: Optional[int] = None,
              amendment: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        run = self.store.run(run_id)
        if action == "pause":
            if run["state"] == "paused":
                return run
            if run["state"] not in ("queued", "running"):
                raise Conflict(f"cannot pause a run in state {run['state']}")
            return self.store.transition(run_id, "paused", expected_rev=expected_rev)
        if action == "resume":
            if run["state"] not in ("paused", "awaiting_approval"):
                raise Conflict(f"cannot resume a run in state {run['state']}")
            return self.store.transition(run_id, "queued", expected_rev=expected_rev)
        if action == "cancel":
            if run["state"] in ("completed", "failed", "cancelled"):
                return run
            return self.store.transition(run_id, "cancelled", expected_rev=expected_rev)
        if action == "amend":
            if run["state"] in ("completed", "failed", "cancelled"):
                raise Conflict("run already finished")
            if not amendment or not amendment.get("text"):
                raise Invalid("amend requires amendment.text")
            return self.store.transition(
                run_id, "running", expected_rev=expected_rev,
                amendment={"text": amendment["text"], "opId": op_id, "appliedUtc": None},
            )
        raise Invalid(f"unknown action {action}")
