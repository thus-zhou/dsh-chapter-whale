"""Policy engine: host deny rules, explicit grants, risk ceilings and approvals."""

from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from ..errors import Forbidden
from ..timeutil import is_expired, parse_iso

RISK_NAMES = ("R0", "R1", "R2", "R3")


def risk_name(risk: int) -> str:
    if risk < 0 or risk > 3:
        raise ValueError(f"invalid risk {risk}")
    return RISK_NAMES[risk]


@dataclass(frozen=True)
class ToolSpec:
    id: str
    version: str
    risk: int
    effect: str
    idempotency: str = "pure"
    timeout_ms: int = 30000
    capabilities: tuple[str, ...] = ()
    scope_fields: tuple[str, ...] = ()
    input_schema: Dict[str, Any] = field(default_factory=dict)
    output_schema: Dict[str, Any] = field(default_factory=dict)
    description: str = ""

    def to_contract(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "inputSchema": self.input_schema or {"type": "object"},
            "outputSchema": self.output_schema or {"type": "object"},
            "risk": risk_name(self.risk),
            "effect": self.effect,
            "capabilities": list(self.capabilities),
            "idempotency": self.idempotency,
            "timeoutMs": self.timeout_ms,
        }


@dataclass
class Decision:
    outcome: str  # allow | ask | deny
    reason: str = ""
    grant_id: Optional[str] = None
    matched_rule: Optional[str] = None
    approval: Optional[Dict[str, Any]] = None


def _scope_matches(grant_scope: Dict[str, Any], required: Dict[str, Any]) -> bool:
    for key, value in required.items():
        if key not in grant_scope:
            return False
        allowed = grant_scope[key]
        if isinstance(value, list):
            if not isinstance(allowed, list) or not all(item in allowed for item in value):
                return False
        elif allowed != value:
            return False
    return True


class PolicyEngine:
    def __init__(self, grant_store, approvals, clock, host_policy=None) -> None:
        self.grants = grant_store
        self.approvals = approvals
        self.clock = clock
        self.host_policy = host_policy

    def decide(
        self,
        *,
        subject: str,
        tool: ToolSpec,
        scope: Dict[str, Any],
        constraints: Optional[Dict[str, Any]] = None,
        run_mode: str = "interactive",
        run_id: Optional[str] = None,
    ) -> Decision:
        if self.host_policy is not None:
            host_reason = self.host_policy.denies(tool.id, tool.risk)
            if host_reason:
                return Decision("deny", host_reason, matched_rule="host")

        grants = self.grants.for_subject(subject)
        # explicit deny wins
        for grant in grants:
            if grant["effect"] == "deny" and self._matches(grant, tool, scope):
                return Decision("deny", f"denied by {grant['grantId']}", matched_rule="grant-deny")
        for grant in grants:
            if grant["effect"] != "allow":
                continue
            if not self._matches(grant, tool, scope):
                continue
            constraint_error = self._constraints_ok(grant.get("constraints") or {}, constraints or {}, run_mode)
            if constraint_error:
                continue
            consumed = self.grants.consume(grant["grantId"])
            if not consumed:
                continue
            return Decision("allow", "", grant_id=grant["grantId"], matched_rule="grant-allow")

        if tool.risk == 0:
            return Decision("allow", "", matched_rule="r0")
        if run_mode == "background":
            approval = self.approvals.request(
                subject=subject, tool=tool, scope=scope, constraints=constraints or {}, run_id=run_id
            )
            return Decision("ask", "background run needs an author grant", approval=approval)
        approval = self.approvals.request(
            subject=subject,
            tool=tool,
            scope=scope,
            constraints=constraints or {},
            run_id=run_id,
        )
        return Decision("ask", "author approval required", approval=approval)

    def _matches(self, grant: Dict[str, Any], tool: ToolSpec, scope: Dict[str, Any]) -> bool:
        pattern = grant["toolPattern"]
        if not (fnmatch.fnmatchcase(tool.id, pattern) or pattern == tool.id):
            return False
        if tool.risk > int(grant["riskCeiling"]):
            return False
        now = self.clock.now()
        if grant.get("revokedAt"):
            return False
        if is_expired(grant.get("expiresAt"), now):
            return False
        if grant.get("usesRemaining") is not None and int(grant["usesRemaining"]) <= 0:
            return False
        if not _scope_matches(grant.get("scope") or {}, scope):
            return False
        return True

    def _constraints_ok(self, grant_constraints: Dict[str, Any], call_constraints: Dict[str, Any], run_mode: str) -> str:
        if grant_constraints.get("runMode") and grant_constraints["runMode"] != run_mode:
            return "run mode mismatch"
        max_bytes = grant_constraints.get("maxBytes")
        if max_bytes is not None and call_constraints.get("bytes") is not None:
            if int(call_constraints["bytes"]) > int(max_bytes):
                return "payload exceeds grant"
        actions = grant_constraints.get("actions")
        if actions and call_constraints.get("action") and call_constraints["action"] not in actions:
            return "action not permitted"
        template = grant_constraints.get("commandTemplateId")
        if template and call_constraints.get("commandTemplateId") not in (None, template):
            return "command template mismatch"
        script = grant_constraints.get("scriptSha256")
        if script and call_constraints.get("scriptSha256") not in (None, script):
            return "script hash changed"
        return ""

    def assert_allowed(self, decision: Decision) -> None:
        if decision.outcome == "deny":
            raise Forbidden(decision.reason)
        if decision.outcome == "ask":
            from ..errors import ApprovalRequired

            raise ApprovalRequired(decision.reason or "approval required", details={"approval": decision.approval})
