import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_app.worker import JobRunner  # noqa: E402
from cw_core.errors import Conflict  # noqa: E402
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
        self.assertEqual(2, reclaimed["fence"])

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
        self.assertIsNotNone(self.app.approvals.pending(job["principalId"]))


if __name__ == "__main__":
    unittest.main()
