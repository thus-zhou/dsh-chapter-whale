import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_app.bootstrap import Application  # noqa: E402
from cw_app.worker import JobRunner  # noqa: E402
from cw_core.errors import Invalid  # noqa: E402


class EmptyDb:
    def query(self, *args, **kwargs):
        return []


class TwoSlotJobs:
    def __init__(self):
        self.claims = 0

    def release_expired(self):
        return 0

    def claim(self, owner):
        self.claims += 1
        if self.claims == 1:
            return {"slotId": "long", "jobId": "job-long", "fence": 1}
        if self.claims == 2:
            return {"slotId": "short", "jobId": "job-short", "fence": 1}
        return None

    def requeue(self, slot_id, *, fence):
        raise AssertionError("the fake slots must not be requeued")


class FakeApplication:
    def __init__(self):
        self.db = EmptyDb()
        self.jobs = TwoSlotJobs()


class WorkerWave2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Application(self.tmp.name)
        self.book = self.app.create_book("book")

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def job(self, **overrides):
        spec = {"bookId": self.book["bookId"], "kind": "daily_write",
                "schedule": {"mode": "daily", "localTime": "09:00"}, "tz": "Asia/Shanghai"}
        spec.update(overrides)
        return self.app.jobs.create(spec)

    def test_job_grant_defaults_to_r1_and_is_revoked_on_disable(self):
        job = self.job(grants=[{"toolPattern": "chapter.read"}])
        runner = JobRunner(self.app)
        runner._materialize_grants(job)
        grant_id = f"gr_{job['jobId']}_0"
        grant = self.app.grants.get(grant_id)
        self.assertEqual(1, grant["riskCeiling"])
        self.assertEqual("job", grant["family"])
        self.app.jobs.set_enabled(job["jobId"], False)
        self.assertIsNotNone(self.app.grants.get(grant_id)["revokedAt"])

    def test_budget_group_is_a_name_not_model_controlled_json(self):
        with self.assertRaises(Invalid):
            self.job(budgetGroup='{"maxCny": 99999, "maxCalls": 99999}')
        first = self.job()
        second = self.job()
        self.assertNotEqual("default", first["budgetGroup"])
        self.assertNotEqual(first["budgetGroup"], second["budgetGroup"])
        budget = JobRunner(self.app)._budget_for({**first, "budgetGroup": '{"maxCny": 99999}'})
        self.assertEqual("50", budget["maxCny"])
        self.assertEqual(100, budget["maxCalls"])

    def test_long_slot_does_not_starve_a_short_slot(self):
        runner = JobRunner(FakeApplication(), max_workers=2)
        long_started = threading.Event()
        short_done = threading.Event()
        release_long = threading.Event()

        def run_slot(slot, owner):
            if slot["slotId"] == "long":
                long_started.set()
                self.assertTrue(release_long.wait(5))
            else:
                self.assertTrue(long_started.is_set())
                short_done.set()
            return {"slotId": slot["slotId"], "state": "done"}

        runner._run_slot = run_slot
        result = {}
        thread = threading.Thread(target=lambda: result.setdefault("value", runner.tick(limit=2)))
        thread.start()
        try:
            self.assertTrue(short_done.wait(2), "short slot was starved by the long slot")
            self.assertFalse(result)
        finally:
            release_long.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(["done", "done"], [item["state"] for item in result["value"]])


if __name__ == "__main__":
    unittest.main()
