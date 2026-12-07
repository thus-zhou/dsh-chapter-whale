"""Background job worker: one coordinator, leased slots, no duplicate effects."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from cw_core.errors import Conflict, CwError


class JobRunner:
    def __init__(self, application) -> None:
        self.app = application

    def tick(self, *, owner: str = "worker:local", limit: int = 1) -> List[Dict[str, Any]]:
        self.app.jobs.release_expired()
        self._reconcile_author_grants()
        results: List[Dict[str, Any]] = []
        jobs = self.app.db.query("SELECT job_id FROM jobs WHERE enabled=1 ORDER BY created_utc")
        for row in jobs:
            try:
                job = self.app.jobs.job(row["job_id"])
                self.app.jobs.materialize(job["jobId"])
                self.app.jobs.apply_misfire(job["jobId"])
            except Exception as exc:  # noqa: BLE001 - one bad job must not stop the scheduler
                results.append({"jobId": row["job_id"], "state": "error",
                                "error": f"{type(exc).__name__}: {exc}"})
        for _ in range(limit):
            slot = self.app.jobs.claim(owner)
            if slot is None:
                break
            try:
                results.append(self._run_slot(slot, owner))
            except Exception as exc:  # noqa: BLE001 - release the slot and continue
                try:
                    self.app.jobs.requeue(slot["slotId"], fence=slot["fence"])
                except Exception:
                    pass
                results.append({"slotId": slot["slotId"], "state": "error",
                                "error": f"{type(exc).__name__}: {exc}"})
        return results

    def _complete(self, slot: Dict[str, Any], state: str) -> str:
        try:
            self.app.jobs.complete(slot["slotId"], state, fence=slot["fence"])
        except Conflict:
            return "stale_fence"
        return state

    def _reconcile_author_grants(self) -> None:
        """Finish slots whose paused run was resumed and completed by the author."""
        rows = self.app.db.query("SELECT * FROM job_slots WHERE state='needs_author_grant'")
        for row in rows:
            slot = self.app.jobs.slot(row["slot_id"])
            run_state = self.app.jobs.run_state_for_slot(slot["slotId"])
            if run_state == "completed":
                self._complete(slot, "done")
            elif run_state in ("failed", "cancelled"):
                self._complete(slot, "failed")
            elif run_state == "needs_reconciliation":
                self._complete(slot, "needs_reconciliation")

    def _materialize_grants(self, job: Dict[str, Any]) -> None:
        """Apply a job's declared grants to the grant store (idempotently)."""
        grants = job.get("grants") or []
        if not grants:
            return
        # Match the scope shape the agent loop builds for a tool call; a grant
        # carrying an extra key (workspacePath) fails closed instead of matching.
        base_scope = {key: value for key, value in self.app._scope(job["bookId"]).items()
                      if key != "workspacePath"}
        for index, grant in enumerate(grants):
            tool_pattern = grant.get("toolPattern") or grant.get("tool")
            if not tool_pattern:
                continue
            grant_id = f"gr_{job['jobId']}_{index}"
            if self.app.db.one("SELECT 1 FROM grants WHERE grant_id=?", (grant_id,)):
                continue
            scope = dict(base_scope)
            extra = grant.get("scope")
            if isinstance(extra, dict):
                scope.update(extra)
            scope["bookId"] = job["bookId"]
            self.app.grants.add(
                subject=job["principalId"], tool_pattern=tool_pattern,
                risk_ceiling=int(grant.get("riskCeiling", grant.get("risk", 2))),
                scope=scope, constraints=grant.get("constraints"),
                uses_remaining=grant.get("usesRemaining", grant.get("uses")),
                policy_rev=job["revision"], grant_id=grant_id,
                family="job",
            )

    def _budget_for(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Resolve a job's budgetGroup into a hard per-run cap.

        A group may be a JSON object (advanced) or a name.  Named groups get a
        conservative default so an unattended job is never unbounded; this is
        the product-level cap the audit required, not just a ledger column.
        """
        raw = job.get("budgetGroup") or "default"
        if isinstance(raw, str) and raw.lstrip().startswith("{"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except ValueError:
                pass
        return {"maxCny": "50", "maxCalls": 100}

    def _run_slot(self, slot: Dict[str, Any], owner: str) -> Dict[str, Any]:
        job = self.app.jobs.job(slot["jobId"])
        self._materialize_grants(job)
        session_id = self._session_for(job)
        try:
            response = self.app.submit_turn(
                session_id, self._instruction(job),
                run_mode="background", subject=job["principalId"],
                client_message_id=f"job-{slot['slotId']}", budget=self._budget_for(job),
            )
        except CwError as exc:
            state = self._complete(slot, "failed")
            return {"slotId": slot["slotId"], "state": state, "error": exc.to_dict()}
        if response.get("deduped"):
            run_state = self.app.jobs.run_state_for_slot(slot["slotId"])
            if run_state == "completed":
                final = self._complete(slot, "done")
            elif run_state in ("failed", "cancelled"):
                final = self._complete(slot, "failed")
            elif run_state == "needs_reconciliation":
                final = self._complete(slot, "needs_reconciliation")
            elif run_state is None:
                self.app.jobs.requeue(slot["slotId"], fence=slot["fence"])
                final = "error"
            else:
                # The original run is still alive; leave the slot leased so a
                # second worker cannot run the same turn.
                self.app.jobs.extend_lease(slot["slotId"], slot["fence"], seconds=300)
                final = "already_running"
            return {"slotId": slot["slotId"], "runId": response.get("runId"), "state": final}
        state = response.get("state")
        if state == "completed":
            final = self._complete(slot, "done")
        elif state == "awaiting_approval":
            final = self._complete(slot, "needs_author_grant")
        elif state == "needs_reconciliation":
            final = self._complete(slot, "needs_reconciliation")
        elif state is None:
            # A response without state is a protocol error, not a failed run:
            # give the slot back instead of burning the occurrence.
            self.app.jobs.requeue(slot["slotId"], fence=slot["fence"])
            final = "error"
        else:
            final = self._complete(slot, "failed")
        return {"slotId": slot["slotId"], "runId": response.get("runId"), "state": final}

    def _session_for(self, job: Dict[str, Any]) -> str:
        # One session per (book, job) so concurrent background turns never
        # interleave in the same conversation.
        label = f"job:{job['jobId']}"
        row = self.app.db.one(
            "SELECT session_id FROM sessions WHERE book_id=? AND label=? ORDER BY created_utc LIMIT 1",
            (job["bookId"], label),
        )
        if row:
            return row["session_id"]
        return self.app.create_session(book_id=job["bookId"], label=label)["sessionId"]

    def _instruction(self, job: Dict[str, Any]) -> str:
        if job["kind"] == "daily_write":
            return "按当前大纲与设定写下一章并保存；完成后报告章节号和字数。"
        if job["kind"] == "publish":
            return "核验待发布章节并按已授权范围提交发布；结果不明时先对账。"
        if job["kind"] == "poll_comments":
            return "采集本书最新评论并生成简报。"
        if job["kind"] == "poll_rankings":
            return "采集本书相关榜单并记录快照。"
        return "执行已授权的定时任务。"
