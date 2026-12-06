from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from ..ids import new_id
from ..timeutil import iso_utc


class GrantStore:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock

    def add(
        self,
        *,
        subject: str,
        tool_pattern: str,
        risk_ceiling: int,
        scope: Dict[str, Any],
        constraints: Optional[Dict[str, Any]] = None,
        effect: str = "allow",
        policy_rev: int = 0,
        expires_at: Optional[str] = None,
        uses_remaining: Optional[int] = None,
        grant_id: Optional[str] = None,
        family: str = "",
    ) -> Dict[str, Any]:
        gid = grant_id or new_id("gr")
        now = iso_utc(self.clock.now())
        if effect not in ("allow", "deny"):
            raise ValueError("effect must be allow or deny")
        with self.db.tx():
            self.db.execute(
                "INSERT INTO grants (grant_id, subject, effect, tool_pattern, family, risk_ceiling, scope_json,"
                " constraints_json, policy_rev, expires_at, uses_remaining, revoked_at, created_utc)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?)",
                (
                    gid,
                    subject,
                    effect,
                    tool_pattern,
                    family,
                    int(risk_ceiling),
                    json.dumps(scope, ensure_ascii=False, sort_keys=True),
                    json.dumps(constraints or {}, ensure_ascii=False, sort_keys=True),
                    int(policy_rev),
                    expires_at,
                    uses_remaining,
                    now,
                ),
            )
        return self.get(gid)

    def get(self, grant_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM grants WHERE grant_id=?", (grant_id,))
        if row is None:
            from ..errors import NotFound

            raise NotFound(f"grant {grant_id} not found")
        return self._row(row)

    def for_subject(self, subject: str) -> List[Dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM grants WHERE subject=? AND revoked_at IS NULL ORDER BY created_utc",
            (subject,),
        )
        return [self._row(r) for r in rows]

    def revoke(self, grant_id: str) -> None:
        with self.db.tx():
            self.db.execute("UPDATE grants SET revoked_at=? WHERE grant_id=?", (iso_utc(self.clock.now()), grant_id))

    def consume(self, grant_id: str) -> bool:
        with self.db.tx():
            row = self.db.one("SELECT uses_remaining, revoked_at FROM grants WHERE grant_id=?", (grant_id,))
            if row is None or row["revoked_at"]:
                return False
            remaining = row["uses_remaining"]
            if remaining is None:
                return True
            if int(remaining) <= 0:
                return False
            self.db.execute("UPDATE grants SET uses_remaining=? WHERE grant_id=?", (int(remaining) - 1, grant_id))
            return True

    def _row(self, row) -> Dict[str, Any]:
        return {
            "grantId": row["grant_id"],
            "subject": row["subject"],
            "effect": row["effect"],
            "toolPattern": row["tool_pattern"],
            "family": row["family"],
            "riskCeiling": int(row["risk_ceiling"]),
            "scope": json.loads(row["scope_json"]),
            "constraints": json.loads(row["constraints_json"]),
            "policyRev": int(row["policy_rev"]),
            "expiresAt": row["expires_at"],
            "usesRemaining": row["uses_remaining"],
            "revokedAt": row["revoked_at"],
            "createdUtc": row["created_utc"],
        }
