import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_app.worker import JobRunner  # noqa: E402
from cw_core.errors import Conflict, Invalid  # noqa: E402
from cw_core.jobs.scheduler import Schedule  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402


class JobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = FixedClock(datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc))  # 20:00 Shanghai
        self.app = Application(self.tmp.name, clock=self.clock, model=FakeModel([{"text": "完成"}]))
        self.book = self.app.create_book("任务书")
        self.store = self.app.open_book(self.book["bookId"])
        self.chapter = self.store.add_chapter(number=1, title="第一章", text="正文。" * 100)

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def test_daily_slot_is_unique_and_claimed_with_fence(self):
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai"})
        slots = self.app.jobs.materialize(job["jobId"], lookback_minutes=10)
        self.assertEqual(1, len(slots))
        again = self.app.jobs.materialize(job["jobId"], lookback_minutes=10)
        self.assertEqual([], again)
        claimed = self.app.jobs.claim("worker:a")
        self.assertEqual(slots[0]["slotId"], claimed["slotId"])
        self.assertEqual(1, claimed["fence"])
        with self.assertRaises(Conflict):
            self.app.jobs.complete(claimed["slotId"], "done", fence=0)
        self.app.jobs.complete(claimed["slotId"], "done", fence=1)

    def test_disabled_job_is_never_claimed_and_invalid_schedule_is_rejected(self):
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai", "enabled": False})
        slots = self.app.jobs.materialize(job["jobId"], lookback_minutes=10)
        self.assertEqual(0, len(slots))
        self.assertIsNone(self.app.jobs.claim("worker:a"))
        with self.assertRaises(Invalid):
            self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                  "schedule": {"mode": "daily", "localTime": "25:00"},
                                  "tz": "Asia/Shanghai"})
        with self.assertRaises(Invalid):
            self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                  "schedule": {"mode": "daily", "localTime": "20:00"},
                                  "tz": "Not/AZone"})

    def test_expired_lease_returns_to_queue(self):
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai"})
        self.app.jobs.materialize(job["jobId"], lookback_minutes=10)
        slot = self.app.jobs.claim("worker:a", lease_seconds=30)
        self.clock.advance(120)
        self.assertEqual(1, self.app.jobs.release_expired())
        reclaimed = self.app.jobs.claim("worker:b")
        self.assertEqual(slot["slotId"], reclaimed["slotId"])
        self.assertEqual(3, reclaimed["fence"])

    def test_dst_skipped_local_time_maps_to_next_valid_instant(self):
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "02:30"},
                                    "tz": "America/New_York"})
        clock = FixedClock(datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc))
        self.app.jobs.clock = clock
        slots = self.app.jobs.materialize(job["jobId"], lookback_minutes=600, lookahead_minutes=10)
        self.assertEqual(1, len(slots))
        self.assertIn("2026-03-08T0", slots[0]["localOccurrence"])

    def test_worker_completes_granted_job_once(self):
        grant_scope = {"workspaceId": self.app.workspace_id, "bookId": self.book["bookId"],
                       "rootIds": [str(Path(self.book["root"]))]}
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai", "principalId": "job:test"})
        for tool in ("chapter.draft", "chapter.commit"):
            self.app.grants.add(subject=job["principalId"], tool_pattern=tool, risk_ceiling=2, scope=grant_scope)
        self.app.model.script = [
            {"toolCalls": [{"name": "chapter.draft", "args": {"chapterNumber": 2, "outline": "下一章",
                                                               "targetWords": 800}}]},
            {"toolCalls": [{"name": "chapter.commit", "args": {"chapterId": self.chapter["chapterId"],
                                                                "expectedVersionId": self.chapter["currentVersionId"],
                                                                "draftEpoch": 1, "text": "新章正文"}}]},
            {"text": "本章已完成。"},
        ]
        runner = JobRunner(self.app)
        results = runner.tick()
        self.assertEqual(1, len(results))
        self.assertEqual("done", results[0]["state"])
        self.assertEqual(0, len(self.app.jobs.materialize(job["jobId"], lookback_minutes=10)))
        # granted background run must not create an author approval
        self.assertIsNone(self.app.approvals.pending(job["principalId"]))

    def test_ungranted_background_run_waits_for_author(self):
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai"})
        self.app.model.script = [
            {"toolCalls": [{"name": "chapter.draft", "args": {"chapterNumber": 2, "outline": "下一章"}}]},
            {"text": "等待授权。"},
        ]
        results = JobRunner(self.app).tick()
        self.assertEqual("needs_author_grant", results[0]["state"])
        pending = self.app.approvals.pending(job["principalId"])
        self.assertIsNotNone(pending)
        slot = self.app.db.one("SELECT * FROM job_slots LIMIT 1")
        self.assertEqual("needs_author_grant", slot["state"])
        # The author approves; the resumed run completes and the next tick
        # must close the waiting slot instead of leaving it failed forever.
        self.app.decide_approval(pending["approvalId"], decision="allow", nonce=pending["nonce"])
        JobRunner(self.app).tick()
        self.assertEqual("done", self.app.jobs.slot(slot["slot_id"])["state"])

    def test_interval_occurrences_align_to_fixed_grid(self):
        schedule = Schedule({"mode": "interval", "intervalMinutes": 60})
        start = datetime(2026, 1, 1, 9, 59, tzinfo=timezone.utc)
        end = datetime(2026, 1, 1, 11, 30, tzinfo=timezone.utc)
        first = [key for key, _ in schedule.occurrences("Asia/Shanghai", start, end)]
        later = [key for key, _ in schedule.occurrences("Asia/Shanghai",
                                                        start + timedelta(minutes=6), end)]
        self.assertEqual(["2026-01-01T18:00", "2026-01-01T19:00"], first)
        self.assertEqual(["2026-01-01T19:00"], later)

    def test_interval_materialize_does_not_drift_with_the_clock(self):
        clock = FixedClock(datetime(2026, 1, 1, 9, 59, tzinfo=timezone.utc))
        self.app.jobs.clock = clock
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "interval", "intervalMinutes": 60},
                                    "tz": "Asia/Shanghai"})
        self.assertEqual(1, len(self.app.jobs.materialize(job["jobId"], lookahead_minutes=60)))
        clock.advance(5 * 60)
        self.assertEqual(1, len(self.app.jobs.materialize(job["jobId"], lookahead_minutes=60)))
        clock.advance(5 * 60)
        self.assertEqual([], self.app.jobs.materialize(job["jobId"], lookahead_minutes=60))
        keys = [row["slot_key"] for row in self.app.db.query("SELECT slot_key FROM job_slots")]
        self.assertEqual(2, len(keys))
        self.assertTrue(any("T18:00" in key for key in keys))
        self.assertTrue(any("T19:00" in key for key in keys))

    def test_misfire_cursor_sees_occurrences_older_than_lookback(self):
        clock = FixedClock(datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc))  # 17:00 Shanghai
        self.app.jobs.clock = clock
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai", "misfirePolicy": "skip"})
        clock.advance(3 * 3600)  # worker was down for three hours
        slots = self.app.jobs.materialize(job["jobId"], lookback_minutes=1)
        self.assertEqual(1, len(slots))
        self.assertEqual("2026-01-01T20:00", slots[0]["localOccurrence"])
        clock.advance(40 * 60)
        misfire = self.app.jobs.apply_misfire(job["jobId"])
        self.assertEqual(1, len(misfire["acted"]))
        self.assertEqual("skipped", self.app.jobs.slot(slots[0]["slotId"])["state"])

    def test_deduped_completed_run_closes_the_slot(self):
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai"})
        slots = self.app.jobs.materialize(job["jobId"], lookback_minutes=10)
        slot = self.app.jobs.claim("worker:a")
        runner = JobRunner(self.app)
        session_id = runner._session_for(job)
        started = self.app.loop.start_run(
            session_id=session_id, book_id=self.book["bookId"], subject=job["principalId"],
            text=runner._instruction(job), client_message_id=f"job-{slot['slotId']}",
        )
        self.app.store.transition(started["run"]["runId"], "completed")
        result = runner._run_slot(slot, "worker:a")
        self.assertEqual("done", result["state"])
        self.assertEqual("done", self.app.jobs.slot(slots[0]["slotId"])["state"])

    def test_deduped_running_run_keeps_slot_leased(self):
        job = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                    "schedule": {"mode": "daily", "localTime": "20:00"},
                                    "tz": "Asia/Shanghai"})
        self.app.jobs.materialize(job["jobId"], lookback_minutes=10)
        slot = self.app.jobs.claim("worker:a")
        runner = JobRunner(self.app)
        session_id = runner._session_for(job)
        started = self.app.loop.start_run(
            session_id=session_id, book_id=self.book["bookId"], subject=job["principalId"],
            text=runner._instruction(job), client_message_id=f"job-{slot['slotId']}",
        )
        self.app.store.transition(started["run"]["runId"], "running")
        result = runner._run_slot(slot, "worker:a")
        self.assertEqual("already_running", result["state"])
        self.assertEqual("leased", self.app.jobs.slot(slot["slotId"])["state"])

    def test_job_grants_cannot_mint_shell_or_r3(self):
        with self.assertRaises(Invalid):
            self.app.jobs.create({
                "bookId": self.book["bookId"], "kind": "daily_write",
                "schedule": {"mode": "daily", "localTime": "20:00"}, "tz": "Asia/Shanghai",
                "grants": [{"toolPattern": "os.shell", "riskCeiling": 3}],
            })
        with self.assertRaises(Invalid):
            self.app.jobs.create({
                "bookId": self.book["bookId"], "kind": "daily_write",
                "schedule": {"mode": "daily", "localTime": "20:00"}, "tz": "Asia/Shanghai",
                "grants": [{"toolPattern": "*", "riskCeiling": 2}],
            })

    def test_job_declared_grants_are_applied(self):
        job = self.app.jobs.create({
            "bookId": self.book["bookId"], "kind": "daily_write",
            "schedule": {"mode": "daily", "localTime": "20:00"}, "tz": "Asia/Shanghai",
            "grants": [{"toolPattern": "chapter.draft", "riskCeiling": 2},
                       {"toolPattern": "chapter.commit", "riskCeiling": 2}],
        })
        self.app.model.script = [
            {"toolCalls": [{"name": "chapter.draft", "args": {"chapterNumber": 2, "outline": "下一章"}}]},
            {"toolCalls": [{"name": "chapter.commit", "args": {
                "chapterId": self.chapter["chapterId"],
                "expectedVersionId": self.chapter["currentVersionId"],
                "draftEpoch": 1, "text": "定时任务新章"}}]},
            {"text": "定时任务完成。"},
        ]
        results = JobRunner(self.app).tick()
        self.assertEqual(1, len(results))
        self.assertEqual("done", results[0]["state"])
        self.assertIsNone(self.app.approvals.pending(job["principalId"]))
        grants = self.app.db.query("SELECT tool_pattern FROM grants WHERE subject=? ORDER BY tool_pattern",
                                   (job["principalId"],))
        self.assertEqual(["chapter.commit", "chapter.draft"], [row["tool_pattern"] for row in grants])

    def test_each_job_gets_its_own_session(self):
        first = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "daily_write",
                                      "schedule": {"mode": "daily", "localTime": "20:00"},
                                      "tz": "Asia/Shanghai"})
        second = self.app.jobs.create({"bookId": self.book["bookId"], "kind": "publish",
                                       "schedule": {"mode": "daily", "localTime": "21:00"},
                                       "tz": "Asia/Shanghai"})
        runner = JobRunner(self.app)
        first_session = runner._session_for(self.app.jobs.job(first["jobId"]))
        second_session = runner._session_for(self.app.jobs.job(second["jobId"]))
        self.assertNotEqual(first_session, second_session)


if __name__ == "__main__":
    unittest.main()
