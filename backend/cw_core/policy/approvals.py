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
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?,?)",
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
        }

    def decide(self, approval_id: str, *, decision: str, nonce: str, scope_choice: str = "once") -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM approvals WHERE approval_id=?", (approval_id,))
        if row is None:
            raise StaleApproval("approval not found")
        if row["state"] != "pending":
            raise StaleApproval("approval already decided")
        if nonce != row["nonce"]:
            raise StaleApproval("challenge mismatch")
        if parse_iso(row["expires_at"]) <= self.clock.now():
            raise StaleApproval("approval expired")
        if decision not in ("allow", "deny"):
            raise ValueError("invalid decision")
        with self.db.tx():
            self.db.execute(
                "UPDATE approvals SET state=?, decision_json=?, decided_utc=? WHERE approval_id=? AND state='pending'",
                (decision, json.dumps({"scopeChoice": scope_choice}), iso_utc(self.clock.now()), approval_id),
            )
        return {"approvalId": approval_id, "decision": decision, "scopeChoice": scope_choice}

    def get(self, approval_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM approvals WHERE approval_id=?", (approval_id,))
        if row is None:
            raise StaleApproval("approval not found")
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
        }

    def pending(self, subject: str) -> Dict[str, Any] | None:
        row = self.db.one(
            "SELECT * FROM approvals WHERE subject=? AND state='pending' ORDER BY created_utc DESC LIMIT 1",
            (subject,),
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
        }
