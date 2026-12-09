"""Model configuration proposals with CAS, redacted diffs and one write path."""

from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, List, Optional

from ..errors import Conflict, Invalid, NotFound
from ..ids import new_id
from ..timeutil import iso_utc
from .routing import EFFORTS, SCENE_DEFAULTS

ALLOWED_KEYS = {"defaultBinding", "defaultEffort", "scenes"}
SCENE_KEYS = {"providerId", "modelId", "effort"}
SCENES = set(SCENE_DEFAULTS)
SECRET_KEYS = {
    "apikey", "secret", "token", "password", "authorization", "credential", "credentials",
    "accesskey", "secretkey", "privatekey", "apisecret", "clientsecret", "bearertoken",
    "refreshtoken", "accesstoken",
}


def _normal_key(key: Any) -> str:
    return re.sub(r"[-_\s]", "", str(key)).lower()


def is_secret_key(key: Any) -> bool:
    normalized = _normal_key(key)
    if normalized in SECRET_KEYS:
        return True
    return normalized.endswith(("token", "secret", "password", "apikey", "authorization", "credential"))


def redact(payload: Any) -> Any:
    if isinstance(payload, dict):
        return {
            key: ("***" if is_secret_key(key) else redact(value))
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [redact(item) for item in payload]
    return payload


def _reject_secret_keys(payload: Any, path: str = "") -> None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            where = f"{path}.{key}" if path else str(key)
            if is_secret_key(key):
                raise Invalid(f"secret field {where} cannot enter model configuration; store a secretRef")
            _reject_secret_keys(value, where)
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            _reject_secret_keys(item, f"{path}[{index}]")


def _check_binding(binding: Any, path: str) -> None:
    if not isinstance(binding, dict):
        raise Invalid(f"{path} must be an object")
    unknown = set(binding) - {"providerId", "modelId"}
    if unknown:
        raise Invalid(f"{path} has unsupported fields: {', '.join(sorted(unknown))}")
    for key in ("providerId", "modelId"):
        value = binding.get(key)
        if not isinstance(value, str) or not value.strip():
            raise Invalid(f"{path}.{key} is required")


def _check_scenes(scenes: Any) -> None:
    if not isinstance(scenes, dict):
        raise Invalid("scenes must be an object")
    for name, scene in scenes.items():
        if name not in SCENES:
            raise Invalid(f"unknown scene {name!r}")
        if not isinstance(scene, dict) or not scene:
            raise Invalid(f"scenes.{name} must be a non-empty object")
        unknown = set(scene) - SCENE_KEYS
        if unknown:
            raise Invalid(f"scenes.{name} has unsupported fields: {', '.join(sorted(unknown))}")
        if scene.get("effort") is not None and scene["effort"] not in EFFORTS:
            raise Invalid(f"scenes.{name}.effort must be one of {', '.join(EFFORTS)}")
        if ("providerId" in scene) != ("modelId" in scene):
            raise Invalid(f"scenes.{name} needs both providerId and modelId")
        for key in ("providerId", "modelId"):
            if key in scene and (not isinstance(scene[key], str) or not scene[key].strip()):
                raise Invalid(f"scenes.{name}.{key} must be a non-empty string")


def _validate_diff(diff: Dict[str, Any]) -> None:
    unknown = set(diff) - ALLOWED_KEYS
    if unknown:
        raise Invalid(f"unsupported config fields: {', '.join(sorted(unknown))}")
    if "defaultBinding" in diff:
        _check_binding(diff["defaultBinding"], "defaultBinding")
    if "defaultEffort" in diff and diff["defaultEffort"] not in EFFORTS:
        raise Invalid(f"defaultEffort must be one of {', '.join(EFFORTS)}")
    if "scenes" in diff:
        _check_scenes(diff["scenes"])


def _merge(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge mappings so a partial scene update keeps other fields."""
    out = copy.deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _validate_merged(config: Dict[str, Any]) -> None:
    _check_binding(config.get("defaultBinding"), "defaultBinding")
    if config.get("defaultEffort") not in EFFORTS:
        raise Invalid(f"defaultEffort must be one of {', '.join(EFFORTS)}")
    _check_scenes(config.get("scenes") or {})


class ConfigService:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock

    def _snapshot_row(self) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM routing_config LIMIT 1")
        if row is None:
            raise NotFound("routing config has no default binding")
        return {
            "workspaceId": row["workspace_id"],
            "revision": int(row["revision"]),
            "defaultBinding": json.loads(row["default_binding_json"]),
            "defaultEffort": row["default_effort"],
            "scenes": json.loads(row["scenes_json"]),
        }

    def ensure_default(self, binding: Dict[str, str]) -> None:
        _check_binding(binding, "defaultBinding")
        if self.db.one("SELECT workspace_id FROM routing_config LIMIT 1") is None:
            with self.db.tx():
                self.db.execute(
                    "INSERT INTO routing_config (workspace_id, revision, default_binding_json, default_effort,"
                    " scenes_json) VALUES (?,?,?,?,?)",
                    ("default", 1, json.dumps(binding, ensure_ascii=False), "auto", "{}"),
                )

    def snapshot(self) -> Dict[str, Any]:
        payload = self._snapshot_row()
        payload.pop("workspaceId", None)
        return redact(payload)

    def propose(self, *, diff: Dict[str, Any], expected_rev: int, op_id: str = "") -> Dict[str, Any]:
        if not isinstance(diff, dict):
            raise Invalid("diff must be an object")
        _reject_secret_keys(diff)
        _validate_diff(diff)
        current = self.snapshot()
        if int(expected_rev) != current["revision"]:
            raise Conflict("config revision changed", details={"currentRevision": current["revision"]})
        proposal_id = new_id("cfg")
        # Secrets are rejected above; redact as a second line of defence so a
        # future key that is not yet in the deny list still cannot reach SQLite.
        safe_diff = redact(diff)
        with self.db.tx():
            self.db.execute(
                "INSERT INTO config_proposals (proposal_id, op_id, diff_json, redacted_json, state,"
                " expected_rev, created_utc) VALUES (?,?,?,?,?,?,?)",
                (proposal_id, op_id or new_id("op"), json.dumps(safe_diff, ensure_ascii=False),
                 json.dumps(safe_diff, ensure_ascii=False), "proposed", int(expected_rev),
                 iso_utc(self.clock.now())),
            )
        return {"proposalId": proposal_id, "expectedRev": int(expected_rev), "diff": safe_diff,
                "current": redact(current)}

    def apply(self, proposal_id: str) -> Dict[str, Any]:
        with self.db.tx():
            row = self.db.one("SELECT * FROM config_proposals WHERE proposal_id=?", (proposal_id,))
            if row is None:
                raise NotFound(f"proposal {proposal_id} not found")
            if row["state"] != "proposed":
                return {"proposalId": proposal_id, "state": row["state"], "config": redact(self.snapshot())}
            diff = json.loads(row["diff_json"])
            _reject_secret_keys(diff)
            _validate_diff(diff)
            current = self._snapshot_row()
            if int(row["expected_rev"]) != current["revision"]:
                raise Conflict("config changed since the proposal was created",
                               details={"currentRevision": current["revision"]})
            merged = _merge(
                {
                    "defaultBinding": current["defaultBinding"],
                    "defaultEffort": current["defaultEffort"],
                    "scenes": current["scenes"],
                },
                diff,
            )
            _reject_secret_keys(merged)
            _validate_merged(merged)
            cursor = self.db.execute(
                "UPDATE routing_config SET revision=revision+1, default_binding_json=?, default_effort=?,"
                " scenes_json=? WHERE workspace_id=? AND revision=?",
                (
                    json.dumps(merged["defaultBinding"], ensure_ascii=False),
                    merged["defaultEffort"],
                    json.dumps(merged["scenes"], ensure_ascii=False),
                    current["workspaceId"],
                    current["revision"],
                ),
            )
            if cursor.rowcount != 1:
                raise Conflict("config revision changed", details={"currentRevision": current["revision"]})
            proposal_cursor = self.db.execute(
                "UPDATE config_proposals SET state='applied', applied_utc=?"
                " WHERE proposal_id=? AND state='proposed'",
                (iso_utc(self.clock.now()), proposal_id),
            )
            if proposal_cursor.rowcount != 1:
                raise Conflict("proposal was applied by another writer")
        return {"proposalId": proposal_id, "state": "applied", "config": redact(self.snapshot())}
