"""Typed business errors shared by core, domain, adapters and API."""

from __future__ import annotations

from typing import Any, Dict, Optional


class CwError(Exception):
    code = "internal_error"
    status = 500
    retryable = False

    def __init__(
        self,
        message: str = "",
        *,
        code: Optional[str] = None,
        status: Optional[int] = None,
        retryable: Optional[bool] = None,
        details: Optional[Dict[str, Any]] = None,
        op_id: Optional[str] = None,
    ) -> None:
        super().__init__(message or self.code)
        self.message = message or self.code
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status
        if retryable is not None:
            self.retryable = retryable
        self.details = details or {}
        self.op_id = op_id

    def to_dict(self) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "retryable": bool(self.retryable),
        }
        if self.op_id:
            body["opId"] = self.op_id
        if self.details:
            body["details"] = self.details
        return body


class NotFound(CwError):
    code = "not_found"
    status = 404


class Conflict(CwError):
    code = "conflict"
    status = 409


class RevisionConflict(Conflict):
    code = "revision_conflict"


class IdempotencyConflict(Conflict):
    code = "idempotency_conflict"


class Forbidden(CwError):
    code = "forbidden"
    status = 403


class ScopeUnenforceable(Forbidden):
    code = "scope_unenforceable"


class ApprovalRequired(Forbidden):
    code = "approval_required"


class StaleApproval(Conflict):
    code = "stale_approval"


class Invalid(CwError):
    code = "invalid_request"
    status = 422


class CapabilityUnavailable(CwError):
    code = "capability_unavailable"
    status = 503
    retryable = True


class BudgetExceeded(CwError):
    code = "budget_exceeded"
    status = 402


class NeedsLogin(CwError):
    code = "needs_login"
    status = 401


class NeedsReconciliation(CwError):
    code = "needs_reconciliation"
    status = 409


class ResyncRequired(Conflict):
    code = "resync_required"


class PluginRejected(CwError):
    code = "plugin_rejected"
    status = 500
