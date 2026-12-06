"""Background job worker: one coordinator, leased slots, no duplicate effects."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from cw_core.errors import CwError


class JobRunner:
    def __init__(self, application) -> None:
        self.app = application

    def tick(self, *, owner: str = "worker:local", limit: int = 1) -> List[Dict[str, Any]]:
        self.app.jobs.release_expired()
        results: List[Dict[str, Any]] = []
        jobs = self.app.db.query("SELECT job_id FROM jobs WHERE enabled=1 ORDER BY created_utc")
        for row in jobs:
            job = self.app.jobs.job(row["job_id"])
            self.app.jobs.materialize(job["jobId"])
            self.app.jobs.apply_misfire(job["jobId"])
        for _ in range(limit):
            slot = self.app.jobs.claim(owner)
            if slot is None:
                break
            results.append(self._run_slot(slot, owner))
        return results

    def _run_slot(self, slot: Dict[str, Any], owner: str) -> Dict[str, Any]:
        job = self.app.jobs.job(slot["jobId"])
        session_id = self._session_for(job)
        try:
            response = self.app.submit_turn(
                session_id, self._instruction(job),
                run_mode="background", subject=job["principalId"], client_message_id=f"job-{slot['slotId']}",
            )
        except CwError as exc:
            self.app.jobs.complete(slot["slotId"], "failed", fence=slot["fence"])
            return {"slotId": slot["slotId"], "state": "failed", "error": exc.to_dict()}
        state = response.get("state")
        if state == "completed":
            self.app.jobs.complete(slot["slotId"], "done", fence=slot["fence"])
            final = "done"
        elif state == "awaiting_approval":
            self.app.jobs.complete(slot["slotId"], "failed", fence=slot["fence"])
            final = "needs_author_grant"
        elif state == "needs_reconciliation":
            self.app.jobs.complete(slot["slotId"], "needs_reconciliation", fence=slot["fence"])
            final = "needs_reconciliation"
        else:
            self.app.jobs.complete(slot["slotId"], "failed", fence=slot["fence"])
            final = state or "failed"
        return {"slotId": slot["slotId"], "runId": response.get("runId"), "state": final}

    def _session_for(self, job: Dict[str, Any]) -> str:
        row = self.app.db.one(
            "SELECT session_id FROM sessions WHERE book_id=? AND label='jobs' ORDER BY created_utc LIMIT 1",
            (job["bookId"],),
        )
        if row:
            return row["session_id"]
        return self.app.create_session(book_id=job["bookId"], label="jobs")["sessionId"]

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
