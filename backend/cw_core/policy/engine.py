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
    # Fail closed: every key the grant restricts must be present in the call
    # scope.  The old loop iterated `required`, so omitting bookId/domainIds (or
    # sending an empty list) made a narrow grant match the whole workspace.
    for key, allowed in grant_scope.items():
        if key not in required:
            return False
        value = required[key]
        if isinstance(allowed, list):
            if not allowed or not isinstance(value, list) or not value:
                return False
            if not all(item in allowed for item in value):
                return False
        elif allowed != value:
            return False
    return True


class PolicyEngine:
    def __init__(self, grant_store, approvals, clock, host_policy=None, auto_allow=None) -> None:
        # Optional autopilot rule: a predicate over the tool contract that lets
        # routine, reversible tools run without an approval round-trip.  It is
        # consulted after host deny rules and explicit deny grants, and never
        # for R3 (irreversible / host-wide) tools.
        self.auto_allow = auto_allow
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
        hook = getattr(self, "deny_hook", None)
        if hook is not None:
            author_reason = hook(tool)
            if author_reason:
                return Decision("deny", author_reason, matched_rule="author-preference")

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
            if tool.risk >= 3 and (
                grant["family"] != "approval_once" or grant["usesRemaining"] != 1
                or not grant["constraints"].get("argsDigest")
            ):
                continue
            constraint_error = self._constraints_ok(grant.get("constraints") or {}, constraints or {}, run_mode)
            if constraint_error:
                continue
            if not self._same_task(grant.get("constraints") or {}, run_id):
                continue
            consumed = self.grants.consume(grant["grantId"])
            if not consumed:
                continue
            return Decision("allow", "", grant_id=grant["grantId"], matched_rule="grant-allow")

        if tool.risk == 0:
            return Decision("allow", "", matched_rule="r0")
        if self.auto_allow is not None and tool.risk < 3:
            try:
                auto = bool(self.auto_allow(tool))
            except Exception:  # noqa: BLE001 - a faulty rule must fail closed
                auto = False
            if auto:
                return Decision("allow", "", matched_rule="autopilot")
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
        grant_scope = grant.get("scope") or {}
        # A tool contract that names a target (publish account/remote book,
        # model provider) must have that target inside the grant.  Otherwise a
        # grant approved for account A silently applies to account B.
        for key in tool.scope_fields:
            if key not in grant_scope:
                return False
        return True

    def _same_task(self, grant_constraints: Dict[str, Any], run_id: Optional[str]) -> bool:
        """"只在本任务 / 本次对话" grants are bound to a run or a session."""
        if grant_constraints.get("runId") and grant_constraints["runId"] != run_id:
            return False
        wanted = grant_constraints.get("sessionId")
        if wanted:
            lookup = getattr(self, "run_session", None)
            try:
                return bool(run_id and lookup and lookup(run_id) == wanted)
            except Exception:  # noqa: BLE001 - unknown means no
                return False
        return True

    def _constraints_ok(self, grant_constraints: Dict[str, Any], call_constraints: Dict[str, Any], run_mode: str) -> str:
        if grant_constraints.get("runMode") and grant_constraints["runMode"] != run_mode:
            return "run mode mismatch"
        max_bytes = grant_constraints.get("maxBytes")
        if max_bytes is not None:
            if call_constraints.get("bytes") is None:
                return "payload size unknown"
            if int(call_constraints["bytes"]) > int(max_bytes):
                return "payload exceeds grant"
        actions = grant_constraints.get("actions")
        if actions:
            if not call_constraints.get("action"):
                return "action unknown"
            if call_constraints["action"] not in actions:
                return "action not permitted"
        digest = grant_constraints.get("argsDigest")
        if digest and call_constraints.get("argsDigest") != digest:
            return "argument digest changed"
        template = grant_constraints.get("commandTemplateId")
        if template and call_constraints.get("commandTemplateId") != template:
            return "command template mismatch"
        script = grant_constraints.get("scriptSha256")
        if script and call_constraints.get("scriptSha256") != script:
            return "script hash changed"
        return ""

    def assert_allowed(self, decision: Decision) -> None:
        if decision.outcome == "deny":
            raise Forbidden(decision.reason)
        if decision.outcome == "ask":
            from ..errors import ApprovalRequired

            raise ApprovalRequired(decision.reason or "approval required", details={"approval": decision.approval})
