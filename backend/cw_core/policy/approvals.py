from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any, Dict, Optional

from ..errors import StaleApproval
from ..ids import new_id
from datetime import timedelta

from ..timeutil import iso_utc, parse_iso


class ApprovalService:
    """Author-channel approvals.  The model never receives the decision token."""

    def __init__(self, db, clock, ttl_seconds: int = 900) -> None:
        self.db = db
        self.clock = clock
        self.ttl_seconds = ttl_seconds

    def request(self, *, subject: str, tool, scope: Dict[str, Any], constraints: Dict[str, Any],
                run_id: Optional[str] = None) -> Dict[str, Any]:
        approval_id = new_id("apv")
        nonce = secrets.token_urlsafe(32)
        digest = hashlib.sha256(
            json.dumps(
                {"tool": tool.id, "scope": scope, "constraints": constraints},
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        now = self.clock.now()
        expires = iso_utc(now + timedelta(seconds=self.ttl_seconds))
        with self.db.tx():
            self.db.execute(
                "INSERT INTO approvals (approval_id, subject, tool_id, args_digest, scope_json, risk, op_id,"
                " policy_rev, nonce, state, run_id, decision_json, created_utc, expires_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    approval_id,
                    subject,
                    tool.id,
                    digest,
                    json.dumps(scope, ensure_ascii=False, sort_keys=True),
                    tool.risk,
                    new_id("op"),
                    0,
                    nonce,
                    "pending",
                    run_id,
                    json.dumps({"constraints": constraints or {}}, ensure_ascii=False),
                    iso_utc(now),
                    expires,
                ),
            )
        return {
            "approvalId": approval_id,
            "nonce": nonce,
            "toolId": tool.id,
            "risk": tool.risk,
            "scope": scope,
            "expiresAt": expires,
            "digest": digest,
            "operation": self._summarize(tool.id, (constraints or {}).get("args") or {}),
        }

    def decide(self, approval_id: str, *, decision: str, nonce: str, scope_choice: str = "once") -> Dict[str, Any]:
        if decision not in ("allow", "deny"):
            raise ValueError("invalid decision")
        with self.db.tx():
            row = self.db.one("SELECT * FROM approvals WHERE approval_id=?", (approval_id,))
            if row is None:
                raise StaleApproval("approval not found")
            if row["state"] != "pending":
                raise StaleApproval("approval already decided")
            if not secrets.compare_digest(str(nonce), str(row["nonce"])):
                raise StaleApproval("challenge mismatch")
            if parse_iso(row["expires_at"]) <= self.clock.now():
                raise StaleApproval("approval expired")
            cursor = self.db.execute(
                "UPDATE approvals SET state=?, decision_json=?, decided_utc=?"
                " WHERE approval_id=? AND state='pending' AND nonce=?",
                (decision, json.dumps({"scopeChoice": scope_choice}), iso_utc(self.clock.now()),
                 approval_id, row["nonce"]),
            )
            if cursor.rowcount != 1:
                raise StaleApproval("approval already decided")
        return {"approvalId": approval_id, "decision": decision, "scopeChoice": scope_choice}

    @staticmethod
    def _summarize(tool_id: str, args: Dict[str, Any]) -> str:
        """A short, human-readable line the author can actually approve."""
        if tool_id in ("os.shell", "os.run_script"):
            if args.get("argv"):
                return " ".join(str(part) for part in args["argv"])
            return str(args.get("command") or args.get("scriptPath") or "")
        if tool_id == "web.fetch":
            return str(args.get("url") or "")
        if tool_id.startswith("fs."):
            target = args.get("path") or args.get("source") or args.get("destination") or ""
            return f"{tool_id} {target}"
        if tool_id == "publish.prepare":
            return (f"publish {args.get('remoteBookId')} slot {args.get('remoteChapterSlot')} "
                    f"version {args.get('versionId')}")
        text = json.dumps(args, ensure_ascii=False, sort_keys=True)
        return text[:300]

    def get(self, approval_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM approvals WHERE approval_id=?", (approval_id,))
        if row is None:
            raise StaleApproval("approval not found")
        pending = {}
        try:
            pending = json.loads(row["decision_json"]) if row["decision_json"] else {}
        except (TypeError, ValueError):
            pending = {}
        return {
            "approvalId": row["approval_id"],
            "subject": row["subject"],
            "toolId": row["tool_id"],
            "risk": int(row["risk"]),
            "scope": json.loads(row["scope_json"]),
            "state": row["state"],
            "runId": row["run_id"],
            "policyRev": int(row["policy_rev"]),
            "expiresAt": row["expires_at"],
            "operation": self._operation_for(row),
            "digest": row["args_digest"],
            "constraints": pending.get("constraints") or {},
            "scopeChoice": pending.get("scopeChoice"),
            "nonce": row["nonce"],
        }

    def _operation_for(self, row) -> str:
        if not row["run_id"]:
            return ""
        call = self.db.one(
            "SELECT args_json FROM tool_calls WHERE run_id=? AND tool_id=?"
            " AND status IN ('planned','dispatching') ORDER BY created_utc DESC, rowid DESC LIMIT 1",
            (row["run_id"], row["tool_id"]),
        )
        if call is None:
            return ""
        try:
            args = json.loads(call["args_json"])
        except (TypeError, ValueError):
            return ""
        return self._summarize(row["tool_id"], args)

    def pending(self, subject: str, run_id: Optional[str] = None) -> Dict[str, Any] | None:
        now = iso_utc(self.clock.now())
        if run_id:
            row = self.db.one(
                "SELECT * FROM approvals WHERE subject=? AND state='pending' AND run_id=?"
                " AND (expires_at IS NULL OR expires_at > ?)"
                " ORDER BY created_utc DESC LIMIT 1",
                (subject, run_id, now),
            )
        else:
            row = self.db.one(
                "SELECT * FROM approvals WHERE subject=? AND state='pending'"
                " AND (expires_at IS NULL OR expires_at > ?)"
                " ORDER BY created_utc DESC LIMIT 1",
                (subject, now),
            )
        if row is None:
            return None
        return {
            "approvalId": row["approval_id"],
            "toolId": row["tool_id"],
            "scope": json.loads(row["scope_json"]),
            "risk": int(row["risk"]),
            "expiresAt": row["expires_at"],
            "nonce": row["nonce"],
            "operation": self._operation_for(row),
            "digest": row["args_digest"],
            "runId": row["run_id"],
        }
