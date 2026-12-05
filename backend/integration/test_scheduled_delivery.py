"""0.6.1 排期执行器（审计后）：能力未证实只落本地、无适配器不谎报、过期不补写、
写入前重验版本、结果未知不重试、待对账时整轮停写。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from integration import (platform_adapters, platform_schedule as ps, schedule_buffer as sb,
                         scheduled_delivery as sd, writer_runner as writer)
from integration import chapter_versions, publication_state, quality

BOOK, ACCOUNT, PLATFORM = "潮汐钟", "acc", "fanqie"


def capability(**overrides):
    caps = {"can_read_schedule": True, "can_schedule": True, "can_confirm_schedule": True,
            "can_confirm_body": True, "lead_time_minutes": 0, "max_scheduled": 10,
            "max_chapters_per_day": 6}
    caps.update(overrides)
    return {"platform": PLATFORM, "account": ACCOUNT, "book_id": BOOK,
            "observed_at": "2026-11-21T00:00:00+08:00", "source": "author_confirmed",
            "capabilities": caps}


class FakeAdapter:
    def __init__(self, *, fail: bool = False, reject: bool = False, vague: bool = False):
        self.fail, self.reject, self.vague = fail, reject, vague
        self.calls = []

    def submit_scheduled(self, job, intent, chapter_path):
        self.calls.append((str(intent["chapter_id"]), chapter_path))
        if self.fail:
            raise RuntimeError("平台超时，结果未知")
        if self.reject:
            return {"scheduled": False, "reason": "平台拒绝：该书今日排期满"}
        if self.vague:
            return {"status": "ok"}
        return {"scheduled": True, "remote_id": f"r-{intent['chapter_id']}",
                "planned_at": intent["planned_at"], "chapter_id": intent["chapter_id"],
                "book_id": BOOK, "account": ACCOUNT}

    def read_schedule(self, platform, account, book_id):
        return []


def job(**overrides):
    values = {
        "name": "日更", "project": str(Path(tempfile.gettempdir())), "book": BOOK,
        "account": ACCOUNT, "platform": PLATFORM, "publication_mode": "platform_scheduled",
        "timezone": "Asia/Shanghai", "daily_time": "08:00", "daily_times": [],
        "schedule_buffer": {"enabled": True, "target_days": 1, "slots": ["08:00", "12:00"],
                            "chapters_per_slot": 1, "keep_local": 0, "stop_after_gap": True},
    }
    values.update(overrides)
    return values


def receipt(chapter: int, sha: str) -> dict:
    return {"sha256": sha, "word_count": "2000", "destination": f"正文/第{chapter}章.md"}


class ScheduledDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="scheduled-delivery-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "works" / BOOK
        self.project.mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, {"NOVEL_HELPER_DATA": str(self.root / "data")}))
        platform_adapters.clear()
        self.addCleanup(platform_adapters.clear)
        # 生成/审查/落稿由 draft_delivery 自己的测试覆盖；这里只验证排期口径。
        self.enterContext(patch.object(sd.draft_delivery, "step", side_effect=self._fake_generate))
        self.receipts = {1: receipt(1, "a" * 64), 2: receipt(2, "b" * 64)}
        self.reviewed = self.enterContext(patch.object(
            writer, "reviewed_chapters", side_effect=lambda p: dict(self.receipts)))
        self.record = {"job_id": "daily"}
        self.cycle = {"status": "running"}
        self.job = job(project=str(self.project))
        # 调度器存储不在本测试职责内：只验证 cycle 投影本身。
        self.enterContext(patch.object(sd.s, "_update_run"))

    @staticmethod
    def _fake_generate(job_id, job_doc, cycle, quota, record, force, **kwargs):
        cycle["remote_state"] = "not_attempted"
        return {"status": "success", "job_id": job_id, "record": record, **kwargs}

    # --- 夹具：直接种一条“已计划”意图，避开真实时钟与时段 -------------------
    def seed(self, chapter: int, sha: str, *, offset_minutes: int = 180,
             state: str = "planned") -> str:
        planned_at = (datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)) \
            .astimezone(ps.job_zone("Asia/Shanghai")[0]).isoformat(timespec="seconds")
        key = ps.schedule_intent_key("daily", PLATFORM, ACCOUNT, BOOK, chapter, sha)
        store = sb.load_store("daily")
        store["intents"] = [item for item in store["intents"] if item.get("key") != key]
        store["intents"].append({
            "key": key, "job_id": "daily", "platform": PLATFORM, "account": ACCOUNT,
            "book_id": BOOK, "chapter_id": str(chapter), "version_sha256": sha,
            "planned_at": planned_at, "state": state, "attempts": 0, "submitted_at": "",
            "remote": {"content_sha256": sha, "body_verified": True} if state == "published" else {},
            "last_error": "", "created_at": planned_at,
        })
        sb.save_store("daily", store)
        return key

    def submit(self, **cap) -> dict:
        return sd._submit_planned("daily", self.job, capability(**cap), sb.load_store("daily"))

    def states(self) -> dict:
        return {item["chapter_id"]: item["state"] for item in sb.load_store("daily")["intents"]}

    def test_changed_book_does_not_submit_planned_intent_for_previous_book(self):
        self.seed(1, "a" * 64)
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.job["book"] = "新作品"

        self.assertEqual(self.submit()["submitted"], 0)
        self.assertEqual(adapter.calls, [])
        self.assertEqual(self.states(), {"1": "planned"})

    def test_other_account_does_not_block_current_target(self):
        self.seed(1, "a" * 64, state="needs_review")
        self.seed(2, "b" * 64)
        store = sb.load_store("daily")
        store["intents"][0]["account"] = "old-account"
        sb.save_store("daily", store)
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)

        self.assertEqual(self.submit()["submitted"], 1)
        self.assertEqual([chapter for chapter, _ in adapter.calls], ["2"])
        self.assertEqual(self.states(), {"1": "needs_review", "2": "submitted"})

    def test_receipt_for_different_account_stops_before_next_submission(self):
        self.seed(1, "a" * 64)
        self.seed(2, "b" * 64)
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        submit = adapter.submit_scheduled
        with patch.object(adapter, "submit_scheduled",
                          side_effect=lambda *args: {**submit(*args), "account": "other"}):
            result = self.submit()

        self.assertEqual((result["submitted"], result["unknown"]), (0, 1))
        self.assertEqual([chapter for chapter, _ in adapter.calls], ["1"])
        self.assertEqual(self.states(), {"1": "needs_review", "2": "planned"})

    # --- 能力与开关 -----------------------------------------------------------
    def test_capability_unknown_only_leaves_local_draft(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        result = sd.step("daily", self.job, self.cycle, {}, self.record, False)
        self.assertEqual(result["schedule_status"], "capability_unknown")
        self.assertEqual(result["remote_state"], "capability_unknown")
        self.assertEqual(result["publication"]["mode"], "platform_scheduled")
        self.assertEqual(adapter.calls, [])
        self.assertEqual(sb.load_store("daily")["intents"], [])
        self.assertEqual(self.cycle["remote_state"], "capability_unknown")

    def test_stopped_buffer_does_not_touch_remote_plan(self):
        ps.record_capability(capability())
        key = self.seed(1, "a" * 64, offset_minutes=180)
        sb.stop_replenish("daily")
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        result = sd.step("daily", self.job, self.cycle, {}, self.record, False)
        self.assertEqual(result["schedule_status"], "stopped")
        self.assertEqual(adapter.calls, [])
        self.assertEqual(self.states()["1"], "planned", "关闭补货不得撤销已有意图")
        self.assertEqual(sb.load_store("daily")["intents"][0]["key"], key)

    def test_disabling_buffer_does_not_submit_existing_plans(self):
        ps.record_capability(capability())
        self.seed(1, "a" * 64)
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.job["schedule_buffer"]["enabled"] = False
        result = sd.step("daily", self.job, self.cycle, {}, self.record, False)
        self.assertEqual(result["schedule_status"], "disabled")
        self.assertFalse(result["schedule"]["auto_allowed"])
        self.assertEqual(self.states()["1"], "planned")
        self.assertEqual(adapter.calls, [])

    def test_stale_executor_cannot_overwrite_a_concurrent_stop(self):
        self.seed(1, "a" * 64)
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        stale = sb.load_store("daily")
        sb.stop_replenish("daily")
        with self.assertRaises(sb.ScheduleStoreConflict):
            sb.save_store("daily", stale)
        with self.assertRaises(sb.ScheduleStoreConflict):
            sd._submit_planned("daily", self.job, capability(), stale)
        self.assertTrue(sb.load_store("daily")["replenish_stopped"])
        self.assertEqual(self.states()["1"], "planned")
        self.assertEqual(adapter.calls, [])

    def test_corrupt_store_cannot_be_replaced_by_an_empty_plan(self):
        target = sb.store_path("daily")
        target.parent.mkdir(parents=True)
        broken = b'{"intents": ['
        target.write_bytes(broken)
        with self.assertRaises(sb.ScheduleStoreConflict):
            sb.save_store("daily", {"revision": 0, "intents": []})
        self.assertEqual(target.read_bytes(), broken)

    def test_ledger_conflict_reports_schedule_status_without_failing_saved_draft(self):
        ps.record_capability(capability())
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        def stop_while_writing(*args, **kwargs):
            sb.stop_replenish("daily")
            return {"status": "success", "cycle": {"status": "success", "target_ids": [1]}}
        with patch.object(sd.draft_delivery, "step", side_effect=stop_while_writing):
            result = sd.step("daily", self.job, self.cycle, {}, self.record, False)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["cycle"]["status"], "success")
        self.assertEqual(result["cycle"]["target_ids"], [1])
        self.assertEqual(result["schedule_status"], "schedule_conflict")
        self.assertEqual(adapter.calls, [])

    def test_completed_schedule_keeps_published_status_without_pending_intents(self):
        self.seed(1, "a" * 64, state="published")
        store = sb.load_store("daily")
        target = sb.schedule_target(self.job)
        self.assertEqual(sd._remote_state_from(store, {}, {}, target=target), "published")
        self.assertEqual(sd._remote_state_from(store, {"planned_count": 1}, {}, target=target), "scheduled_pending")
        self.assertEqual(sd._remote_state_from(store, {}, {}, target=(PLATFORM, ACCOUNT, "别的作品")), "local_draft")

    def test_remote_publication_needs_a_matching_body_before_run_completion(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        digest = "a" * 64
        self.seed(1, digest)
        store = sb.load_store("daily")
        moment = store["intents"][0]["planned_at"]

        def reconcile(body):
            snapshot = ps.read_snapshot([{
                "chapter_id": "1", "book_id": BOOK, "account": ACCOUNT, "state": "已发布",
                "planned_at": moment, "content_sha256": body,
            }], platform=PLATFORM, account=ACCOUNT, book_id=BOOK, complete=True)
            return sb.reconcile("daily", snapshot, capability=capability())

        reconcile("")
        store = sb.load_store("daily")
        target = sb.schedule_target(self.job)
        self.assertEqual(sd._remote_state_from(store, {}, {}, target=target, target_versions={"1": digest}),
                         "needs_review")
        self.assertEqual(sb.coverage_summary("daily")["published"], 0)
        self.assertEqual(self.submit()["submitted"], 0)
        self.assertEqual(adapter.calls, [])

        reconcile(digest)
        store = sb.load_store("daily")
        self.assertEqual(sd._remote_state_from(store, {}, {}, target=target, target_versions={"1": digest}), "published")
        self.assertEqual(sb.coverage_summary("daily")["published"], 1)

    def test_unverified_publication_pauses_other_chapters_until_read_only_confirmation(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)
        self.seed(2, "b" * 64)
        moment = sb.load_store("daily")["intents"][0]["planned_at"]

        def reconcile(body):
            snapshot = ps.read_snapshot([{
                "chapter_id": "1", "book_id": BOOK, "account": ACCOUNT, "state": "已发布",
                "planned_at": moment, "content_sha256": body,
            }], platform=PLATFORM, account=ACCOUNT, book_id=BOOK, complete=True)
            return sb.reconcile("daily", snapshot, capability=capability())

        reconcile("")
        stopped = self.submit()
        self.assertIn("待对账", stopped["blocked"])
        self.assertEqual(stopped["submitted"], 0)
        self.assertEqual(adapter.calls, [])
        self.assertEqual(self.states()["2"], "planned")

        reconcile("a" * 64)
        self.assertEqual(self.submit()["submitted"], 1)
        self.assertEqual([chapter for chapter, _ in adapter.calls], ["2"])

    def test_old_publication_does_not_count_as_this_stopped_run(self):
        self.seed(1, "a" * 64, state="published")
        sb.stop_replenish("daily")
        for targets, state in (([2], "local_draft"), ([1, 2], "local_draft"), ([1], "published")):
            with self.subTest(targets=targets), patch.object(
                    sd.draft_delivery, "step", return_value={"status": "success", "cycle": {"target_ids": targets}}):
                result = sd.step("daily", self.job, self.cycle, {}, dict(self.record), False)
                self.assertEqual(result["remote_state"], state)
                self.assertEqual(result["cycle"]["remote_state"], state)
        saved = {"status": "success", "cycle": {"target_ids": [1],
                 "draft_chapters": [{"chapter_id": 1, "sha256": "b" * 64}]}}
        with patch.object(sd.draft_delivery, "step", return_value=saved):
            self.assertEqual(sd.step("daily", self.job, self.cycle, {}, dict(self.record), False)["remote_state"],
                             "local_draft")

    # --- 提交 ---------------------------------------------------------------
    def test_submit_records_remote_identity_and_counts_once(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)
        self.seed(2, "b" * 64)
        stats = self.submit()
        self.assertEqual(stats["submitted"], 2)
        self.assertEqual([chapter for chapter, _ in adapter.calls], ["1", "2"])
        store = sb.load_store("daily")
        self.assertEqual({item["state"] for item in store["intents"]}, {"submitted"})
        first = store["intents"][0]
        self.assertEqual(first["remote"]["remote_id"], "r-1")
        self.assertEqual(first["remote"]["book_id"], BOOK)
        self.assertEqual(first["attempts"], 1)
        # 再跑一轮：已提交的章不得重复写。
        again = self.submit()
        self.assertEqual(again["submitted"], 0)
        self.assertEqual(len(adapter.calls), 2)

    def test_missing_adapter_blocks_without_fake_schedule(self):
        self.seed(1, "a" * 64)
        stats = self.submit()
        self.assertIn("适配器", stats["blocked"])
        self.assertEqual(stats["submitted"], 0)
        intent = sb.load_store("daily")["intents"][0]
        self.assertEqual(intent["state"], "planned", "没有适配器不等于平台已收")
        self.assertEqual(intent["attempts"], 0)

    def test_current_quality_veto_blocks_submission_and_attempt(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        (self.project / "正文").mkdir()
        commit = chapter_versions.write_chapter(self.project, 1, "合成章节", title="开端",
                                               op_id="veto-target", allow_new=True)
        digest = commit["content_sha256"]
        self.receipts[1] = receipt(1, digest)
        self.seed(1, digest)
        reviewed = quality.review(self.project, 1, judgments=[{"scores": {d: 20 for d in quality.DIMENSIONS}}],
                                  reviewed_sha256=digest)
        self.assertEqual(reviewed["verdict"], "block")
        self.assertEqual(publication_state.quality_advisory(self.project, 1)["gate"], "block")

        stats = self.submit()

        self.assertIn("质量审查", stats["blocked"])
        self.assertEqual(stats["submitted"], 0)
        self.assertEqual(adapter.calls, [])
        intent = sb.load_store("daily")["intents"][0]
        self.assertEqual((intent["state"], intent["attempts"]), ("planned", 0))

    def test_unreadable_quality_keeps_schedule_planned(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)

        with patch.object(quality, "history", side_effect=quality.QualityError("db_unavailable")):
            stats = self.submit()

        self.assertIn("质量审查记录暂不可读", stats["blocked"])
        self.assertEqual(stats["submitted"], 0)
        self.assertEqual(adapter.calls, [])
        intent = sb.load_store("daily")["intents"][0]
        self.assertEqual((intent["state"], intent["attempts"]), ("planned", 0))

    def test_rejected_is_terminal_not_retried(self):
        adapter = FakeAdapter(reject=True)
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)
        stats = self.submit()
        self.assertEqual(stats["rejected"], 1)
        intent = sb.load_store("daily")["intents"][0]
        self.assertEqual(intent["state"], "failed")
        self.assertEqual(intent["attempts"], 1)
        self.submit()
        self.assertEqual(len(adapter.calls), 1, "明确拒绝不得自动重试")

    def test_changed_body_is_stale_and_never_submitted(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)
        self.seed(2, "b" * 64)
        # 计划时是 a/b，提交前第 1 章正文被改过。
        self.reviewed.side_effect = lambda p: {1: receipt(1, "c" * 64), 2: receipt(2, "b" * 64)}
        stats = self.submit()
        self.assertEqual(stats["stale"], 1)
        self.assertEqual([chapter for chapter, _ in adapter.calls], ["2"])
        states = self.states()
        self.assertEqual(states["1"], "stale")
        self.assertEqual(states["2"], "submitted")

    def test_unknown_result_stops_batch_and_never_retries(self):
        adapter = FakeAdapter(fail=True)
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)
        self.seed(2, "b" * 64)
        stats = self.submit()
        self.assertEqual(stats["unknown"], 1)
        self.assertIn("只读对账", stats["blocked"])
        self.assertEqual(len(adapter.calls), 1, "结果未知必须先停下，不能继续写第二章")
        states = self.states()
        self.assertEqual(states["1"], "needs_review")
        self.assertEqual(states["2"], "planned")
        # 有待对账的章时整轮不写：第二章也不得被顺带提交。
        again = self.submit()
        self.assertEqual(again["submitted"], 0)
        self.assertIn("待对账", again["blocked"])
        self.assertEqual(len(adapter.calls), 1)

    def test_interrupted_adapter_call_stays_blocked_after_restart(self):
        self.seed(1, "a" * 64)
        self.seed(2, "b" * 64, state="scheduled_verified")
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)

        def interrupt_after_acceptance(job, intent, path):
            self.assertEqual(intent["state"], "planned")
            self.assertEqual(self.states()["1"], "needs_review")
            raise KeyboardInterrupt

        with patch.object(adapter, "submit_scheduled", side_effect=interrupt_after_acceptance):
            with self.assertRaises(KeyboardInterrupt):
                self.submit()
        stats = self.submit()
        self.assertIn("待对账", stats["blocked"])
        self.assertEqual(adapter.calls, [])
        store = sb.load_store("daily")
        self.assertEqual(store["intents"][0]["attempts"], 1)
        self.assertEqual(sd._remote_state_from(store, {}, stats, target=sb.schedule_target(self.job)), "needs_review")

    def test_later_intent_is_not_submitted_after_its_time_passes(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64, offset_minutes=10)
        self.seed(2, "b" * 64, offset_minutes=15)
        now = datetime.now(timezone.utc)
        with patch.object(sd, "datetime", wraps=datetime) as clock:
            clock.now.side_effect = [now, now + timedelta(minutes=16)]
            stats = self.submit()
        self.assertEqual(stats["submitted"], 1)
        self.assertEqual(stats["expired"], 1)
        self.assertEqual(self.states()["2"], "expired")
        self.assertEqual([chapter for chapter, _ in adapter.calls], ["1"])

    def test_vague_result_is_unknown_not_success(self):
        adapter = FakeAdapter(vague=True)
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)
        stats = self.submit()
        self.assertEqual(stats["submitted"], 0)
        self.assertEqual(stats["unknown"], 1)
        self.assertEqual(self.states()["1"], "needs_review")

    def test_expired_intent_is_not_submitted(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64, offset_minutes=-5)
        stats = self.submit()
        self.assertEqual(stats["expired"], 1)
        self.assertEqual(adapter.calls, [], "过期意图迟到提交在平台上等于立即发布")
        intent = sb.load_store("daily")["intents"][0]
        self.assertEqual(intent["state"], "expired")
        self.assertEqual(intent["attempts"], 0)

    def test_lead_time_defers_slot_without_writing(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64, offset_minutes=30)
        stats = self.submit(lead_time_minutes=120)
        self.assertEqual(stats["too_soon"], 1)
        self.assertEqual(adapter.calls, [])
        self.assertEqual(self.states()["1"], "planned")

    def test_max_scheduled_limits_batch(self):
        adapter = FakeAdapter()
        platform_adapters.register(PLATFORM, adapter)
        self.seed(1, "a" * 64)
        self.seed(2, "b" * 64)
        stats = self.submit(max_scheduled=1)
        self.assertEqual(stats["submitted"], 1)
        self.assertIn("上限", stats["blocked"])
        self.assertEqual(len(adapter.calls), 1)


class FreshCyclePreservationTest(unittest.TestCase):
    def test_scheduled_delivery_preserves_draft_step_fresh_cycle(self):
        from integration import draft_delivery, scheduler as s_mod

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "integration_data"
            with patch.dict(os.environ, {"NOVEL_HELPER_DATA": str(data_dir)}):
                job_data = job(id="daily-fresh", project=tmp)
                cycle = {}
                seen = {}

                def fake_draft_step(jid, jdata, cyc, quota, rec, force, **kwargs):
                    seen["input_cycle"] = dict(cyc)
                    fresh = {"run_date": "2026-11-22", "slot": rec.get("slot"), "status": "success", "target_ids": [10]}
                    return {"status": "success", "cycle": fresh, "target_ids": [10]}

                with patch.object(draft_delivery, "step", side_effect=fake_draft_step), \
                     patch.object(sb, "approved_candidates", return_value=[]), \
                     patch.object(s_mod, "_update_run"):
                    result = sd.step(
                        "daily-fresh",
                        job_data,
                        cycle,
                        {"chapters_per_run": 1, "word_count": 3000},
                        {"slot": "2026-11-22@08:00"},
                        False,
                    )
                self.assertEqual(seen.get("input_cycle"), {})
                self.assertEqual(cycle.get("run_date"), "2026-11-22")
                self.assertEqual(result["cycle"]["run_date"], "2026-11-22")


if __name__ == "__main__":
    unittest.main()
