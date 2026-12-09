"""Run/step/tool-call persistence with revision CAS and dispatch intents."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from ..errors import Conflict, NotFound
from ..ids import new_id
from ..timeutil import iso_utc

RUN_STATES = (
    "queued", "running", "awaiting_approval", "waiting_dependency", "paused",
    "completed", "failed", "cancelled", "needs_reconciliation",
)


def _digest(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class RunStore:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock

    def create_run(self, *, session_id: str, book_id: Optional[str], subject: str, purpose: str = "",
                   budget: Optional[Dict[str, Any]] = None, run_mode: str = "interactive") -> Dict[str, Any]:
        run_id = new_id("run")
        now = iso_utc(self.clock.now())
        with self.db.tx():
            self.db.execute(
                "INSERT INTO runs (run_id, session_id, book_id, subject, state, plan_rev, rev, created_utc,"
                " updated_utc, budget_json, purpose, run_mode) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, session_id, book_id, subject, "queued", 0, 0, now, now,
                 json.dumps(budget or {}, ensure_ascii=False), purpose, run_mode),
            )
        return self.run(run_id)

    def run(self, run_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if row is None:
            raise NotFound(f"run {run_id} not found")
        return {
            "runId": row["run_id"],
            "sessionId": row["session_id"],
            "bookId": row["book_id"],
            "subject": row["subject"],
            "state": row["state"],
            "planRev": int(row["plan_rev"]),
            "rev": int(row["rev"]),
            "createdUtc": row["created_utc"],
            "updatedUtc": row["updated_utc"],
            "budget": json.loads(row["budget_json"]),
            "purpose": row["purpose"],
            "runMode": row["run_mode"],
            "fence": int(row["fence"]),
            "amendment": json.loads(row["amendment_json"]) if row["amendment_json"] else None,
        }

    def transition(self, run_id: str, state: str, *, expected_rev: Optional[int] = None,
                   amendment: Optional[Dict[str, Any]] = None, final_text: Optional[str] = None) -> Dict[str, Any]:
        if state not in RUN_STATES:
            raise ValueError(f"invalid run state {state}")
        with self.db.tx():
            row = self.db.one("SELECT rev, plan_rev, state FROM runs WHERE run_id=?", (run_id,))
            if row is None:
                raise NotFound(f"run {run_id} not found")
            if row["state"] in ("completed", "failed", "cancelled") and state != row["state"]:
                raise Conflict("run is already terminal", details={"state": row["state"]})
            if expected_rev is not None and int(row["rev"]) != int(expected_rev):
                raise Conflict("run revision changed", details={"currentRev": int(row["rev"])})
            if amendment is not None:
                self.db.execute(
                    "UPDATE runs SET state=?, rev=rev+1, plan_rev=plan_rev+1, amendment_json=?, updated_utc=?"
                    " WHERE run_id=? AND rev=?",
                    (state, json.dumps(amendment, ensure_ascii=False), iso_utc(self.clock.now()), run_id,
                     int(row["rev"])),
                )
            else:
                self.db.execute(
                    "UPDATE runs SET state=?, rev=rev+1, updated_utc=? WHERE run_id=? AND rev=?",
                    (state, iso_utc(self.clock.now()), run_id, int(row["rev"])),
                )
            if state in ("completed", "failed", "cancelled"):
                # A retry can observe the terminal run as soon as this transaction commits.
                self.db.execute(
                    "UPDATE messages SET response_json=json_patch(response_json, ?), status='completed'"
                    " WHERE session_id=(SELECT session_id FROM runs WHERE run_id=?) AND role='user'"
                    " AND CASE WHEN json_valid(response_json) THEN json_extract(response_json, '$.runId') END=?",
                    (json.dumps({"state": state, **({"finalText": final_text} if final_text is not None else {})}),
                     run_id, run_id),
                )
        return self.run(run_id)

    def next_ordinal(self, run_id: str) -> int:
        return int(self.db.scalar("SELECT COALESCE(MAX(ordinal),0)+1 FROM steps WHERE run_id=?", (run_id,)) or 1)

    def add_step(self, run_id: str, *, ordinal: int, kind: str, status: str = "running",
                 plan_rev: int = 0, payload: Optional[Dict[str, Any]] = None) -> str:
        step_id = new_id("stp")
        now = iso_utc(self.clock.now())
        with self.db.tx():
            self.db.execute(
                "INSERT INTO steps (step_id, run_id, ordinal, kind, status, plan_rev, payload_json,"
                " created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?)",
                (step_id, run_id, int(ordinal), kind, status, int(plan_rev),
                 json.dumps(payload or {}, ensure_ascii=False), now, now),
            )
        return step_id

    def finish_step(self, step_id: str, status: str, payload: Optional[Dict[str, Any]] = None) -> None:
        with self.db.tx():
            if payload is None:
                self.db.execute("UPDATE steps SET status=?, updated_utc=? WHERE step_id=?",
                                (status, iso_utc(self.clock.now()), step_id))
            else:
                self.db.execute("UPDATE steps SET status=?, payload_json=?, updated_utc=? WHERE step_id=?",
                                (status, json.dumps(payload, ensure_ascii=False), iso_utc(self.clock.now()), step_id))

    def add_call(self, run_id: str, *, step_id: str, tool_id: str, tool_version: str,
                 op_id: str, args: Dict[str, Any], plan_rev: int) -> Dict[str, Any]:
        call_id = new_id("cal")
        now = iso_utc(self.clock.now())
        digest = _digest({"tool": tool_id, "args": args})
        with self.db.tx():
            self.db.execute(
                "INSERT INTO tool_calls (call_id, run_id, step_id, tool_id, tool_version, op_id, input_digest,"
                " args_json, status, plan_rev, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (call_id, run_id, step_id, tool_id, tool_version, op_id, digest,
                 json.dumps(args, ensure_ascii=False, sort_keys=True), "planned", int(plan_rev), now, now),
            )
        return self.call(call_id)

    def call(self, call_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM tool_calls WHERE call_id=?", (call_id,))
        if row is None:
            raise NotFound(f"call {call_id} not found")
        return {
            "callId": row["call_id"],
            "runId": row["run_id"],
            "stepId": row["step_id"],
            "toolId": row["tool_id"],
            "toolVersion": row["tool_version"],
            "opId": row["op_id"],
            "inputDigest": row["input_digest"],
            "args": json.loads(row["args_json"]),
            "status": row["status"],
            "planRev": int(row["plan_rev"]),
            "dispatchStarted": bool(row["dispatch_started"]),
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error": json.loads(row["error_json"]) if row["error_json"] else None,
        }

    def calls(self, run_id: str) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT call_id FROM tool_calls WHERE run_id=? ORDER BY created_utc, rowid", (run_id,))
        return [self.call(row["call_id"]) for row in rows]

    def mark_dispatching(self, call_id: str) -> None:
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE tool_calls SET status='dispatching', dispatch_started=1, updated_utc=?"
                " WHERE call_id=? AND status='planned'",
                (iso_utc(self.clock.now()), call_id),
            )
            if cursor.rowcount == 0:
                raise Conflict("call is not in planned state")

    def _assert_call_fence(self, call_id: str, fence: Optional[int]) -> None:
        if fence is None:
            return
        row = self.db.one(
            "SELECT r.fence FROM runs r JOIN tool_calls c ON c.run_id=r.run_id WHERE c.call_id=?",
            (call_id,),
        )
        if row is None or int(row["fence"]) != int(fence):
            raise Conflict("run fence is stale", details={"callId": call_id,
                                                          "currentFence": int(row["fence"]) if row else None})

    def mark_result(self, call_id: str, result: Dict[str, Any], *, fence: Optional[int] = None) -> None:
        with self.db.tx():
            self._assert_call_fence(call_id, fence)
            self.db.execute(
                "UPDATE tool_calls SET status='succeeded', result_json=?, updated_utc=? WHERE call_id=?",
                (json.dumps(result, ensure_ascii=False), iso_utc(self.clock.now()), call_id),
            )

    def mark_error(self, call_id: str, error: Dict[str, Any], *, fence: Optional[int] = None) -> None:
        with self.db.tx():
            self._assert_call_fence(call_id, fence)
            self.db.execute(
                "UPDATE tool_calls SET status='failed', error_json=?, updated_utc=? WHERE call_id=?",
                (json.dumps(error, ensure_ascii=False), iso_utc(self.clock.now()), call_id),
            )

    def mark_unknown(self, call_id: str, detail: Dict[str, Any], *, fence: Optional[int] = None) -> None:
        with self.db.tx():
            self._assert_call_fence(call_id, fence)
            self.db.execute(
                "UPDATE tool_calls SET status='unknown_external', error_json=?, updated_utc=? WHERE call_id=?",
                (json.dumps(detail, ensure_ascii=False), iso_utc(self.clock.now()), call_id),
            )

    def reset_for_replay(self, call_id: str) -> None:
        with self.db.tx():
            self.db.execute(
                "UPDATE tool_calls SET status='planned', dispatch_started=0, updated_utc=?"
                " WHERE call_id=? AND status='dispatching'",
                (iso_utc(self.clock.now()), call_id),
            )

    def acquire_lease(self, run_id: str, owner: str, seconds: int = 120) -> int:
        from datetime import timedelta

        now = self.clock.now()
        until = iso_utc(now + timedelta(seconds=seconds))
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE runs SET lease_owner=?, lease_until_utc=?, fence=fence+1, updated_utc=?"
                " WHERE run_id=? AND (lease_owner IS NULL OR lease_until_utc<?)",
                (owner, until, iso_utc(now), run_id, iso_utc(now)),
            )
            if cursor.rowcount == 0:
                raise Conflict("run lease is held by another worker", details={"runId": run_id})
        return int(self.db.scalar("SELECT fence FROM runs WHERE run_id=?", (run_id,)))

    def release_lease(self, run_id: str, owner: str) -> None:
        with self.db.tx():
            self.db.execute(
                "UPDATE runs SET lease_owner=NULL, lease_until_utc=NULL WHERE run_id=? AND lease_owner=?",
                (run_id, owner),
            )

    def assert_fence(self, run_id: str, fence: int) -> None:
        current = int(self.db.scalar("SELECT fence FROM runs WHERE run_id=?", (run_id,)) or 0)
        if current != int(fence):
            raise Conflict("run fence is stale", details={"currentFence": current})

    def steps(self, run_id: str) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT * FROM steps WHERE run_id=? ORDER BY ordinal", (run_id,))
        return [
            {
                "stepId": r["step_id"], "ordinal": int(r["ordinal"]), "kind": r["kind"],
                "status": r["status"], "planRev": int(r["plan_rev"]),
                "payload": json.loads(r["payload_json"]),
            }
            for r in rows
        ]
