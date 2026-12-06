"""Model configuration proposals with CAS, redacted diffs and one write path."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from ..errors import Conflict, Invalid, NotFound
from ..ids import new_id
from ..timeutil import iso_utc

ALLOWED_KEYS = {"defaultBinding", "defaultEffort", "scenes"}
SECRET_KEYS = {"apiKey", "secret", "token", "password"}


def redact(payload: Any) -> Any:
    if isinstance(payload, dict):
        out = {}
        for key, value in payload.items():
            if key in SECRET_KEYS or key.lower() in {item.lower() for item in SECRET_KEYS}:
                out[key] = "***"
            else:
                out[key] = redact(value)
        return out
    if isinstance(payload, list):
        return [redact(item) for item in payload]
    return payload


class ConfigService:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock

    def ensure_default(self, binding: Dict[str, str]) -> None:
        if self.db.one("SELECT workspace_id FROM routing_config LIMIT 1") is None:
            with self.db.tx():
                self.db.execute(
                    "INSERT INTO routing_config (workspace_id, revision, default_binding_json, default_effort,"
                    " scenes_json) VALUES (?,?,?,?,?)",
                    ("default", 1, json.dumps(binding, ensure_ascii=False), "auto", "{}"),
                )

    def snapshot(self) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM routing_config LIMIT 1")
        if row is None:
            raise NotFound("routing config has no default binding")
        return {
            "revision": int(row["revision"]),
            "defaultBinding": json.loads(row["default_binding_json"]),
            "defaultEffort": row["default_effort"],
            "scenes": json.loads(row["scenes_json"]),
        }

    def propose(self, *, diff: Dict[str, Any], expected_rev: int, op_id: str = "") -> Dict[str, Any]:
        unknown = set(diff) - ALLOWED_KEYS
        if unknown:
            raise Invalid(f"unsupported config fields: {', '.join(sorted(unknown))}")
        current = self.snapshot()
        if int(expected_rev) != current["revision"]:
            raise Conflict("config revision changed", details={"currentRevision": current["revision"]})
        proposal_id = new_id("cfg")
        with self.db.tx():
            self.db.execute(
                "INSERT INTO config_proposals (proposal_id, op_id, diff_json, redacted_json, state,"
                " expected_rev, created_utc) VALUES (?,?,?,?,?,?,?)",
                (proposal_id, op_id or new_id("op"), json.dumps(diff, ensure_ascii=False),
                 json.dumps(redact(diff), ensure_ascii=False), "proposed", int(expected_rev),
                 iso_utc(self.clock.now())),
            )
        return {"proposalId": proposal_id, "expectedRev": int(expected_rev), "diff": redact(diff),
                "current": current}

    def apply(self, proposal_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM config_proposals WHERE proposal_id=?", (proposal_id,))
        if row is None:
            raise NotFound(f"proposal {proposal_id} not found")
        if row["state"] != "proposed":
            return {"proposalId": proposal_id, "state": row["state"], "config": self.snapshot()}
        diff = json.loads(row["diff_json"])
        current = self.snapshot()
        if int(row["expected_rev"]) != current["revision"]:
            raise Conflict("config changed since the proposal was created",
                           details={"currentRevision": current["revision"]})
        merged = {
            "defaultBinding": diff.get("defaultBinding", current["defaultBinding"]),
            "defaultEffort": diff.get("defaultEffort", current["defaultEffort"]),
            "scenes": {**current["scenes"], **(diff.get("scenes") or {})},
        }
        with self.db.tx():
            self.db.execute(
                "UPDATE routing_config SET revision=revision+1, default_binding_json=?, default_effort=?,"
                " scenes_json=?",
                (json.dumps(merged["defaultBinding"], ensure_ascii=False), merged["defaultEffort"],
                 json.dumps(merged["scenes"], ensure_ascii=False)),
            )
            self.db.execute("UPDATE config_proposals SET state='applied', applied_utc=? WHERE proposal_id=?",
                            (iso_utc(self.clock.now()), proposal_id))
        return {"proposalId": proposal_id, "state": "applied", "config": self.snapshot()}
