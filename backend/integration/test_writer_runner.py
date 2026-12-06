import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

try:
    from . import writer_runner as writer
    from . import chapter_versions as versions
except ImportError:
    import writer_runner as writer
    import chapter_versions as versions

PASS = {"success": True, "review_decision": "pass", "needs_revision": False,
        "quality": {"format": "json", "verdict": "pass", "issues": [], "not_applicable": [],
                    "scores": {"setting": 90, "plot": 90, "character": 90,
                               "prose": 90, "dialogue": 90, "style": 90}}}
REVISE = {"success": True, "review_decision": "needs_revision", "needs_revision": True,
          "raw_review": "修正时间线"}


async def stream(events):
    for event in events:
        yield json.dumps(event, ensure_ascii=False) if not isinstance(event, str) else event


class WriterRunnerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=writer.COMBINED_ROOT)
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        self.enterContext(patch.dict(os.environ, {"NOVEL_HELPER_AI_CONFIG": str(self.project / "offline-ai.json"),"AI_API_KEY":"","AI_MODEL":""}))
        (self.project / ".webnovel").mkdir()
        (self.project / "正文").mkdir()
        (self.project / "大纲").mkdir()
        self.state = self.project / ".webnovel" / "state.json"
        self.state.write_text(json.dumps({"project_info": {"title": "隔离作品"},
                                          "progress": {"current_chapter": 0}, "keep": "原字段"}),
                              encoding="utf-8")
        (self.project / "大纲" / "卷一.md").write_text(
            "\n".join(f"## 第{i}章 标题{i}\n故事梗概。" for i in range(1, 15)), encoding="utf-8")
        self.executor = Mock()
        from integration import memory_library, character_state
        self.enterContext(patch.object(memory_library,"sync_chapter",AsyncMock(return_value={"status":"synced"})))
        self.executor._extract_chapter_entities = AsyncMock(return_value={"extraction": {}})
        self.executor._apply_extraction_results = AsyncMock(return_value={"success": True, "created": 0})
        self.executor.sync_post_save_artifacts = AsyncMock(
            return_value={"rag_indexed": True, "continuity_written": True})
        self.loader = self.enterContext(patch.object(writer, "_load_webnovel_services",
            side_effect=AssertionError("禁止加载真实 AI")))
        self.generator_patch = patch.object(writer, "_generate_and_review",
                                            new_callable=AsyncMock)
        self.generator = self.generator_patch.start()
        self.addCleanup(self.generator_patch.stop)
        self.generator.side_effect = self.generated

    async def generated(self, project, chapter, words, revisions, scenes=0):
        return {"content": f"第{chapter}章的正文，因果与时间线完整。",
                "review": dict(PASS), "revision_rounds": 0, "executor": self.executor}

    def generate(self, **kwargs):
        return writer.generate_chapter(self.project, **kwargs)

    def configure_recovery_executor(self):
        self.loader.side_effect = None
        self.loader.return_value = (Mock(return_value=self.executor), lambda: object())

    def pipeline(self, events, reviews=None, polished=None):
        self.generator_patch.stop()
        executor = Mock()
        executor.execute_write_stream.side_effect = lambda *a, **k: stream(events)
        executor.execute_polish = AsyncMock(return_value=polished or {"success": True, "content": "修正后正文"})
        executor.execute_review = AsyncMock(side_effect=reviews or [dict(PASS)])
        self.loader.side_effect = None
        self.loader.return_value = (Mock(return_value=executor), lambda: object())
        return executor

    def test_dry_run_never_initializes_ai_or_writes(self):
        result = self.generate(dry_run=True)
        self.assertEqual((result["status"], result["chapter_id"], result["title"]),
                         ("would_generate", 1, "标题1"))
        self.loader.assert_not_called()
        self.generator.assert_not_called()
        self.assertEqual(list((self.project / "正文").iterdir()), [])
        self.assertFalse((self.project / ".webnovel" / "writer.lock").exists())

    def test_dry_run_validates_an_empty_placeholder_without_moving_it(self):
        path = self.project / "正文" / "第1章-空章.md"
        original = b" \r\n\t"
        path.write_bytes(original)
        result = self.generate(chapter_id=1, dry_run=True)
        self.assertEqual((result["status"], result["chapter_id"]), ("would_generate", 1))
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.project / ".webnovel" / "originals").exists())
        self.generator.assert_not_awaited()

    def test_nested_and_legacy_progress_and_saved_body(self):
        self.state.write_text(json.dumps({"current_chapter": 2, "progress": {"current_chapter": 5}}),
                              encoding="utf-8")
        self.assertEqual(writer.next_chapter_id(self.project), 6)
        (self.project / "正文" / "第8章-已有.md").write_text("既有正文", encoding="utf-8")
        self.assertEqual(writer.next_chapter_id(self.project), 9)

    def test_invalid_numbers_and_corrupt_state_block_before_ai(self):
        for kwargs in ({"chapter_id": 0}, {"chapter_id": -1}, {"word_count": True},
                       {"max_revisions": -1}, {"chapter_id": False}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.generate(**kwargs)
        self.state.write_text("{破损", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.generate()
        self.generator.assert_not_called()
        self.assertEqual(self.state.read_text(encoding="utf-8"), "{破损")

    def test_commit_records_review_hash_and_both_progress_fields(self):
        result = self.generate()
        self.assertEqual(result["status"], "generated")
        state = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual((state["current_chapter"], state["progress"]["current_chapter"]), (1, 1))
        self.assertEqual(state["keep"], "原字段")
        self.assertIn(1, writer.reviewed_chapters(self.project))
        self.assertEqual(result["post_save"]["entities"]["status"], "synced")
        self.assertEqual(list(self.project.rglob("*.tmp")), [])

    def test_generated_body_commits_through_chapter_versions(self):
        """生成正文必须同时生成版本索引、版本列表、当前版本和绑定回执。"""
        result = self.generate()
        body = Path(result["destination"])
        payload = body.read_bytes()
        digest = writer.hashlib.sha256(payload).hexdigest()
        meta = versions.current_version(self.project, 1)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["source"], "writer_runner")
        self.assertEqual(meta["sha256"], digest)
        self.assertEqual(meta["content_sha256"], digest)
        self.assertEqual(meta["version_id"], result["version_id"])
        self.assertEqual(meta["title"], "标题1")
        self.assertEqual(versions.chapter_path(self.project, 1), body)
        self.assertEqual(versions.file_sha256(body), digest)
        index_entry = versions.load_index(self.project)["chapters"]["1"]
        self.assertEqual(index_entry["current"], digest)
        self.assertEqual(index_entry["current_version_id"], meta["version_id"])
        self.assertEqual([item["version_id"] for item in versions.list_versions(self.project, 1)],
                         [meta["version_id"]])
        self.assertTrue(versions.compare_current(self.project, 1, digest)["version_matches_disk"])
        receipt = json.loads((self.project / ".webnovel" / "writer_receipts.json").read_text(encoding="utf-8"))["1"]
        self.assertEqual(receipt["sha256"], digest)
        self.assertEqual(receipt["version_id"], meta["version_id"])
        self.assertEqual(receipt["destination"], str(body.resolve()))
        from integration import chapter_editor
        state = chapter_editor.chapter_state(self.project, 1)
        self.assertEqual(state["version_id"], meta["version_id"])
        self.assertEqual(state["version_source"], "writer_runner")
        self.assertEqual(state["content_sha256"], digest)
        self.assertEqual(state["review_state"]["current_version_id"], meta["version_id"])
        self.assertFalse(state["review_state"]["stale"])

    def test_queued_generation_retries_after_a_prerequisite_outline(self):
        from integration import concurrent_engine, model_roles, studio
        from manager import worker

        (self.project / "大纲" / "卷一.md").unlink()

        async def plan(project, *, count, start, locked):
            concurrent_engine.commit_checkpoint()
            (project / "大纲" / "AI规划.md").write_text(
                "## 第1章 标题1\n故事梗概。", encoding="utf-8")
            return {"status": "planned"}

        self.generator.side_effect = [
            TimeoutError("provider unavailable"),
            {"content": "第1章的正文。", "review": dict(PASS),
                                 "revision_rounds": 0, "executor": self.executor},
        ]
        task = concurrent_engine.submit(self.project, {"action": "generate"})
        with patch.object(model_roles, "load_config", return_value={"provider_schema": 1}), \
             patch.object(studio, "plan_async", side_effect=plan) as planner:
            worker.process_one_task(self.project, "test")
            first = concurrent_engine.get(self.project, task["task_id"])
            self.assertEqual(first["state"], "pending")
            self.assertIsNone(versions.chapter_path(self.project, 1))
            worker.process_one_task(self.project, "test")
        self.assertEqual(concurrent_engine.get(self.project, task["task_id"])["state"], "completed")
        self.assertIsNotNone(versions.chapter_path(self.project, 1))
        planner.assert_awaited_once()

    def test_queued_generation_requires_its_own_commit_for_recovery(self):
        self.generate(generation_op_id="writer-task-owned")
        with self.assertRaisesRegex(FileExistsError, "其他操作提交"):
            self.generate(chapter_id=1, generation_op_id="writer-task-other")
        result = self.generate(chapter_id=1, generation_op_id="writer-task-owned")
        self.assertEqual(result["status"], "recovered")
        self.generator.assert_awaited_once()

    def test_implicit_generation_can_pick_a_new_chapter_after_a_provider_failure(self):
        from integration import concurrent_engine
        from manager import worker

        calls = []

        async def generate(project, chapter, words, revisions, scenes=0):
            calls.append(chapter)
            if len(calls) == 1:
                raise TimeoutError("temporary provider failure")
            return await self.generated(project, chapter, words, revisions, scenes)

        self.generator.side_effect = generate
        first = concurrent_engine.submit(self.project, {"action": "generate"})
        worker.process_one_task(self.project, "test")
        pending = concurrent_engine.get(self.project, first["task_id"])
        self.assertEqual(pending["state"], "pending")
        self.assertIsNone(pending["resolved_chapter_id"])

        urgent = concurrent_engine.submit(self.project, {"action": "generate"}, priority="P0")
        first_commit = worker.process_one_task(self.project, "test")
        self.assertEqual((first_commit["task_id"], first_commit["result"]["chapter_id"]),
                         (urgent["task_id"], 1))
        second_commit = worker.process_one_task(self.project, "test")
        self.assertEqual((second_commit["task_id"], second_commit["result"]["chapter_id"]),
                         (first["task_id"], 2))
        self.assertEqual(calls, [1, 1, 2])

    def test_pending_receipt_lock_contention_can_retry_before_body_commit(self):
        from integration import concurrent_engine
        from manager import worker

        task = concurrent_engine.submit(self.project, {"action": "generate"})
        with patch.object(writer, "_update_receipt_locked", return_value={"recorded": False, "reason": "receipts_busy"}):
            worker.process_one_task(self.project, "test")
        pending = concurrent_engine.get(self.project, task["task_id"])
        self.assertEqual(pending["state"], "pending")
        self.assertIsNone(pending["resolved_chapter_id"])
        self.assertIsNone(versions.chapter_path(self.project, 1))
        self.assertEqual(worker.process_one_task(self.project, "test")["status"], "completed")

    def test_queued_generation_resumes_post_save_after_a_pause(self):
        from integration import concurrent_engine, memory_library
        from manager import worker

        task = concurrent_engine.submit(self.project, {"action": "generate"})
        scope = "task:" + task["task_id"]
        resumed = False

        async def sync(project, _chapter, _content):
            if not resumed:
                concurrent_engine.pause(project, scope)
            concurrent_engine.commit_checkpoint()
            return {"status": "synced"}

        with patch.object(memory_library, "sync_chapter", side_effect=sync):
            first = worker.process_one_task(self.project, "test", max_attempts=1)
            self.assertEqual(first["status"], "deferred", first)
            item = concurrent_engine.get(self.project, task["task_id"])
            self.assertEqual((item["state"], item["attempts"], item["resolved_chapter_id"]), ("pending", 0, 1))
            self.assertTrue(writer.reviewed_chapters(self.project)[1]["post_save_pending"])
            self.configure_recovery_executor()
            concurrent_engine.resume(self.project, scope)
            resumed = True
            second = worker.process_one_task(self.project, "test", max_attempts=1)
        self.assertEqual(second["status"], "completed", second)
        self.assertNotIn("post_save_pending", writer.reviewed_chapters(self.project)[1])
        self.generator.assert_awaited_once()
        self.executor._apply_extraction_results.assert_awaited_once()
        self.executor.sync_post_save_artifacts.assert_awaited_once()

    def test_pause_during_entity_extraction_prevents_artifact_writes(self):
        from integration import concurrent_engine
        from manager import worker

        task = concurrent_engine.submit(self.project, {"action": "generate"})
        scope = "task:" + task["task_id"]

        async def extract(_chapter, _content):
            concurrent_engine.pause(self.project, scope)
            return {"extraction": {}}

        self.executor._extract_chapter_entities.side_effect = extract
        result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "deferred", result)
        self.executor._apply_extraction_results.assert_not_awaited()
        self.executor.sync_post_save_artifacts.assert_not_awaited()

        self.configure_recovery_executor()
        self.executor._extract_chapter_entities.side_effect = None
        concurrent_engine.resume(self.project, scope)
        result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "completed", result)
        self.executor._apply_extraction_results.assert_awaited_once()
        self.executor.sync_post_save_artifacts.assert_awaited_once()

    def test_queued_review_resumes_paused_artifacts_without_repeating_the_review(self):
        from integration import concurrent_engine
        from manager import worker

        source = self.project / "正文" / "第1章-原稿.md"
        source.write_text("作者手稿。\n", encoding="utf-8")
        self.executor.execute_review = AsyncMock(return_value=PASS)
        self.configure_recovery_executor()
        task = concurrent_engine.submit(self.project, {"action": "review"}, chapter_id=1)
        scope = "task:" + task["task_id"]

        async def extract(_chapter, _content):
            concurrent_engine.pause(self.project, scope)
            return {"extraction": {}}

        self.executor._extract_chapter_entities.side_effect = extract
        first = worker.process_one_task(self.project, "test", max_attempts=1)
        self.assertEqual(first["status"], "deferred", first)
        item = concurrent_engine.get(self.project, task["task_id"])
        self.assertEqual((item["state"], item["attempts"]), ("pending", 0))
        self.executor._apply_extraction_results.assert_not_awaited()
        self.executor.sync_post_save_artifacts.assert_not_awaited()
        self.executor._extract_chapter_entities.side_effect = None
        concurrent_engine.resume(self.project, scope)
        second = worker.process_one_task(self.project, "test", max_attempts=1)
        self.assertEqual(second["status"], "completed", second)
        self.assertEqual(source.read_text(encoding="utf-8"), "作者手稿。\n")
        self.executor.execute_review.assert_awaited_once()
        self.executor._apply_extraction_results.assert_awaited_once()
        self.executor.sync_post_save_artifacts.assert_awaited_once()

    def test_following_task_repairs_the_previous_paused_chapter_before_drafting(self):
        from integration import concurrent_engine
        from manager import worker

        first = concurrent_engine.submit(self.project, {'action': 'generate'}, chapter_id=1)['task_id']

        async def extract(_chapter, _content):
            concurrent_engine.pause(self.project, 'task:' + first)
            return {'extraction': {}}

        self.executor._extract_chapter_entities.side_effect = extract
        self.assertEqual(worker.process_one_task(self.project, 'test')['status'], 'deferred')
        self.assertTrue(writer.reviewed_chapters(self.project)[1]['post_save_pending'])
        self.executor._extract_chapter_entities.side_effect = None
        self.configure_recovery_executor()

        async def verify_previous(project, chapter, words, revisions, scenes=0):
            self.assertEqual(chapter, 2)
            previous = writer.reviewed_chapters(self.project)[1]
            self.assertNotIn('post_save_pending', previous)
            self.assertTrue(previous['post_save']['rag_indexed'])
            return await self.generated(project, chapter, words, revisions, scenes)

        self.generator.side_effect = verify_previous
        concurrent_engine.submit(self.project, {'action': 'generate'}, chapter_id=2)
        result = worker.process_one_task(self.project, 'test')
        self.assertEqual(result['status'], 'completed', result)
        self.assertIsNotNone(versions.chapter_path(self.project, 2))

    def test_review_of_edited_pending_chapter_rebuilds_the_old_artifacts(self):
        from integration import publication_state

        first = self.generate()
        writer._update_receipt_locked(self.project, 1, lambda entry: entry.update(post_save_pending=True))
        source = Path(first['destination'])
        source.write_text('作者修订后的正文。\n', encoding='utf-8')
        self.executor.execute_review = AsyncMock(return_value=PASS)
        self.configure_recovery_executor()
        result = writer.review_existing_chapter(self.project, 1)
        self.assertEqual(result['status'], 'reviewed')
        self.assertEqual(self.executor.sync_post_save_artifacts.await_count, 2)
        self.assertIn('作者修订', self.executor.sync_post_save_artifacts.await_args.args[1])
        receipt = publication_state.chapter_receipt(self.project, 1)
        self.assertNotIn('post_save_pending', receipt)
        self.assertEqual(receipt['sha256'], versions.file_sha256(source))

    def test_pause_after_rag_write_resumes_at_continuity(self):
        from integration import concurrent_engine
        from manager import worker

        task = concurrent_engine.submit(self.project, {"action": "generate"})
        scope = "task:" + task["task_id"]

        async def sync(_chapter, _content, *, on_rag_saved):
            concurrent_engine.commit_checkpoint()
            on_rag_saved()
            concurrent_engine.pause(self.project, scope)
            concurrent_engine.commit_checkpoint()

        self.executor.sync_post_save_artifacts.side_effect = sync
        result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "deferred", result)
        partial = writer.reviewed_chapters(self.project)[1]["post_save"]
        self.assertTrue(partial["rag_indexed"])
        self.assertFalse(partial.get("continuity_written"))

        self.configure_recovery_executor()
        self.executor._generate_continuity_summary = AsyncMock(return_value="接续状态")
        concurrent_engine.resume(self.project, scope)
        result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "completed", result)
        self.assertTrue(writer.reviewed_chapters(self.project)[1]["post_save"]["continuity_written"])
        self.executor.sync_post_save_artifacts.assert_awaited_once()
        self.executor._apply_extraction_results.assert_awaited_once()

    def test_transient_review_response_retries_with_old_approval_revoked(self):
        from integration import concurrent_engine, publication_state
        from manager import worker

        self.generate()
        self.loader.side_effect = None
        self.loader.return_value = (Mock(return_value=self.executor), lambda: object())
        self.executor.execute_review = AsyncMock(side_effect=[
            {"success": False, "retryable": True, "failure_kind": "transport", "error": "timeout"},
            PASS,
        ])
        task = concurrent_engine.submit(self.project, {"action": "review"}, chapter_id=1)["task_id"]
        dependent = concurrent_engine.submit(self.project, {"action": "noop"}, blocked_by=[task])["task_id"]
        result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(concurrent_engine.get(self.project, task)["state"], "pending")
        self.assertEqual(concurrent_engine.get(self.project, dependent)["state"], "pending")
        receipt = publication_state.chapter_receipt(self.project, 1)
        self.assertTrue(receipt["review_pending"])
        self.assertNotIn("review", receipt)
        result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "completed", result)
        self.assertNotIn("review_pending", publication_state.chapter_receipt(self.project, 1))

    def test_committed_review_rejection_does_not_require_manual_recovery(self):
        from integration import concurrent_engine, publication_state
        from manager import worker

        self.generate()
        self.executor.execute_review = AsyncMock(return_value={
            'success': True, 'review_decision': 'needs_revision', 'needs_revision': True,
        })
        self.configure_recovery_executor()
        task = concurrent_engine.submit(self.project, {'action': 'review'}, chapter_id=1)['task_id']
        result = worker.process_one_task(self.project, 'test', max_attempts=1)
        self.assertEqual(result['status'], 'failed', result)
        self.assertEqual(concurrent_engine.get(self.project, task)['state'], 'failed')
        receipt = publication_state.chapter_receipt(self.project, 1)
        self.assertEqual(receipt['review']['review_decision'], 'needs_revision')
        self.assertNotIn('review_pending', receipt)

    def test_paused_shared_memory_repair_does_not_complete_the_recovered_task(self):
        from integration import concurrent_engine, memory_library
        from manager import worker

        item = concurrent_engine.submit(self.project, {'action': 'generate'}, chapter_id=1)
        task = item['task_id']
        dependent = concurrent_engine.submit(self.project, {'action': 'noop'}, blocked_by=[task])['task_id']
        with patch.object(concurrent_engine, 'complete', side_effect=TimeoutError('lost completion update')):
            first = worker.process_one_task(self.project, 'test')
        self.assertEqual(first['status'], 'failed', first)
        self.assertEqual(concurrent_engine.get(self.project, task)['state'], 'pending')
        writer._update_receipt_locked(self.project, 1, lambda entry: entry['post_save'].update(
            shared_memory={'status': 'failed'}))

        async def sync(project, _chapter, _content):
            concurrent_engine.pause(project, 'project:book')
            concurrent_engine.commit_checkpoint()

        with patch.object(memory_library, 'sync_chapter', side_effect=sync):
            result = worker.process_one_task(self.project, 'test')
        self.assertEqual(result['status'], 'deferred', result)
        self.assertEqual(concurrent_engine.get(self.project, task)['state'], 'pending')
        self.assertEqual(concurrent_engine.get(self.project, dependent)['state'], 'pending')
        self.assertEqual(writer.reviewed_chapters(self.project)[1]['post_save']['shared_memory']['status'], 'failed')
        self.generator.assert_awaited_once()

    def test_recovered_memory_result_requires_receipt_write(self):
        from integration import concurrent_engine, memory_library
        from manager import worker

        task = concurrent_engine.submit(self.project, {'action': 'generate'}, chapter_id=1)['task_id']
        with patch.object(concurrent_engine, 'complete', side_effect=TimeoutError('lost completion update')):
            self.assertEqual(worker.process_one_task(self.project, 'test')['status'], 'failed')
        self.assertTrue(writer._update_receipt_locked(
            self.project, 1, lambda entry: entry['post_save'].update(shared_memory={'status': 'failed'}),
        )['recorded'])

        with patch.object(memory_library, 'sync_chapter', return_value={'status': 'synced'}):
            with patch.object(writer, '_update_receipt_locked', return_value={'recorded': False, 'reason': 'receipts_busy'}):
                failed = worker.process_one_task(self.project, 'test')
            self.assertEqual(failed['status'], 'failed', failed)
            self.assertIn('receipts_busy', failed['error'])
            self.assertEqual(concurrent_engine.get(self.project, task)['state'], 'pending')
            self.assertEqual(writer.reviewed_chapters(self.project)[1]['post_save']['shared_memory']['status'], 'failed')

            completed = worker.process_one_task(self.project, 'test')
        self.assertEqual(completed['status'], 'completed', completed)
        self.assertEqual(writer.reviewed_chapters(self.project)[1]['post_save']['shared_memory']['status'], 'synced')
        self.generator.assert_awaited_once()

    def test_generation_keeps_cost_context_after_body_commit(self):
        from integration import costs

        seen = []

        async def sync(_chapter, _content, **_options):
            seen.append(dict(costs.META.get()))
            return {"rag_indexed": True, "continuity_written": True}

        self.executor.sync_post_save_artifacts.side_effect = sync
        self.generate()
        self.assertEqual([(row["role"], row["chapter"]) for row in seen], [("B", 1)])

    def test_pause_during_failed_memory_repair_does_not_consume_an_attempt(self):
        from integration import concurrent_engine, memory_library
        from manager import worker

        self.generate()
        writer._update_receipt_locked(self.project, 1, lambda receipt: receipt["post_save"].update(
            {"shared_memory": {"status": "failed"}}))
        task = concurrent_engine.submit(self.project, {"action": "generate"})

        async def sync(project, _chapter, _content):
            concurrent_engine.pause(project, "project:book")
            concurrent_engine.commit_checkpoint()

        with patch.object(memory_library, "sync_chapter", side_effect=sync):
            result = worker.process_one_task(self.project, "test", max_attempts=1)
        self.assertEqual(result["status"], "deferred", result)
        self.assertEqual(concurrent_engine.get(self.project, task["task_id"])["attempts"], 0)
        self.assertIsNone(versions.chapter_path(self.project, 2))

    def test_provider_timeout_after_approved_chapter_repair_can_retry(self):
        from integration import concurrent_engine
        from manager import worker

        prior = self.generate()
        body = Path(prior["destination"]).read_text(encoding="utf-8-sig")
        writer._update_receipt_locked(self.project, 1, lambda receipt: receipt.update(
            review={"review_decision": "human_approved", "human_review_approved": True,
                    "body_sha256": writer.body_digest(body)},
            post_save={"status": "pending_approval"}))
        task = concurrent_engine.submit(self.project, {"action": "generate"})

        async def sync(*args, **_options):
            concurrent_engine.commit_checkpoint()
            return {"status": "synced"}

        async def generate(project, chapter, *args):
            await writer._repair_approved_artifacts(project, chapter, self.executor)
            raise TimeoutError("draft provider unavailable")

        self.generator.side_effect = generate
        with patch.object(writer, "_sync_committed_artifacts", side_effect=sync) as repair:
            result = worker.process_one_task(self.project, "test")
        repair.assert_awaited_once()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(concurrent_engine.get(self.project, task["task_id"])["state"], "pending")
        self.assertIsNone(versions.chapter_path(self.project, 2))

    def test_pause_during_approved_chapter_repair_prevents_artifact_writes(self):
        from integration import concurrent_engine
        from manager import worker

        first = self.generate()
        body = Path(first['destination']).read_text(encoding='utf-8-sig')
        writer._update_receipt_locked(self.project, 1, lambda receipt: receipt.update(
            review={'review_decision': 'human_approved', 'human_review_approved': True,
                    'body_sha256': writer.body_digest(body)},
            post_save={'status': 'pending_approval'}))
        task = concurrent_engine.submit(self.project, {'action': 'generate'}, chapter_id=2)['task_id']

        async def extract(_chapter, _content):
            concurrent_engine.pause(self.project, 'task:' + task)
            return {'extraction': {}}

        async def generate(project, chapter, words, revisions, scenes=0):
            await writer._repair_approved_artifacts(project, chapter, self.executor)
            return await self.generated(project, chapter, words, revisions, scenes)

        self.executor._extract_chapter_entities.side_effect = extract
        self.generator.side_effect = generate
        result = worker.process_one_task(self.project, 'test')
        self.assertEqual(result['status'], 'deferred', result)
        self.assertIsNone(versions.chapter_path(self.project, 2))
        self.executor._apply_extraction_results.assert_awaited_once()
        self.executor.sync_post_save_artifacts.assert_awaited_once()

    def test_queued_batch_retries_provider_failure_between_chapters(self):
        from integration import concurrent_engine, scheduler
        from manager import worker

        calls = []

        async def between_chapters(project, chapter, words, revisions, scenes=0):
            calls.append(chapter)
            if calls == [1, 2]:
                raise TimeoutError("interrupted model call")
            return await self.generated(project, chapter, words, revisions, scenes)

        self.generator.side_effect = between_chapters
        task = concurrent_engine.submit(self.project, {"action": "batch", "count": 2})
        with patch.object(scheduler, "load_scheduler", return_value={"jobs": {}}):
            worker.process_one_task(self.project, "test")
            first = concurrent_engine.get(self.project, task["task_id"])
            self.assertEqual(first["state"], "pending")
            self.assertIsNotNone(versions.chapter_path(self.project, 1))
            self.assertIsNone(versions.chapter_path(self.project, 2))
            worker.process_one_task(self.project, "test")
        self.assertEqual(concurrent_engine.get(self.project, task["task_id"])["state"], "completed")
        self.assertIsNotNone(versions.chapter_path(self.project, 2))
        self.assertEqual(calls, [1, 2, 2])

    def test_batch_waits_for_the_saved_chapter_receipt_to_finalize(self):
        from integration import scheduler, studio

        identity = "a" * 32
        original = writer._update_receipt_locked

        def interrupt(project, chapter, mutate):
            if mutate.__name__ == 'save_post_save':
                return {"recorded": False, "reason": "receipts_busy"}
            return original(project, chapter, mutate)

        with patch.object(scheduler, "load_scheduler", return_value={"jobs": {}}):
            with patch.object(writer, "_update_receipt_locked", side_effect=interrupt):
                with self.assertRaisesRegex(RuntimeError, "仍待写回回执"):
                    studio.batch(self.project, 1, 3500, 1, identity)
            self.assertIsNotNone(versions.chapter_path(self.project, 1))
            batch_path = studio.project_file(self.project, "batches", identity)
            self.assertEqual(writer.strict_json(batch_path, {})["completed"], [])
            self.assertTrue(writer.reviewed_chapters(self.project)[1]["post_save_pending"])
            self.configure_recovery_executor()
            result = studio.batch(self.project, 1, 3500, 1, identity)
        self.assertEqual(result["completed"], [1])
        self.assertNotIn("post_save_pending", writer.reviewed_chapters(self.project)[1])
        self.generator.assert_awaited_once()

    def test_queued_generation_retries_a_commit_without_saved_bytes(self):
        from integration import concurrent_engine
        from manager import worker

        task = concurrent_engine.submit(self.project, {"action": "generate"})
        with patch.object(versions, "_store_object", side_effect=OSError("interrupted before object")):
            worker.process_one_task(self.project, "test")
        first = concurrent_engine.get(self.project, task["task_id"])
        self.assertEqual(first["state"], "recovery_required")
        self.assertIsNone(versions.chapter_path(self.project, 1))

        concurrent_engine.retry(self.project, task["task_id"])
        worker.process_one_task(self.project, "test")
        second = concurrent_engine.get(self.project, task["task_id"])
        self.assertEqual(second["state"], "completed")
        self.assertIsNotNone(versions.chapter_path(self.project, 1))
        self.assertIsNone(versions.chapter_path(self.project, 2))
        self.assertEqual(self.generator.await_count, 2)

    def test_repeated_generation_reuses_the_committed_version(self):
        first = self.generate()
        before = Path(first["destination"]).read_bytes()
        second = self.generate(chapter_id=1)
        self.assertEqual(second["status"], "recovered")
        self.assertEqual(second["destination"], first["destination"])
        self.generator.assert_awaited_once()
        self.assertEqual(Path(second["destination"]).read_bytes(), before)
        self.assertEqual([item["version_id"] for item in versions.list_versions(self.project, 1)],
                         [first["version_id"]])
        self.assertEqual(versions.current_version(self.project, 1)["version_id"], first["version_id"])

    def test_changed_or_duplicate_body_invalidates_receipt(self):
        result = self.generate()
        Path(result["destination"]).write_text("改动正文", encoding="utf-8")
        self.assertNotIn(1, writer.reviewed_chapters(self.project))
        with self.assertRaises(FileExistsError):
            self.generate(chapter_id=1)
        self.generator.assert_awaited_once()
        (self.project / "正文" / "第1章-同章.md").write_text("第二文件", encoding="utf-8")
        self.assertEqual(writer.reviewed_chapters(self.project), {})

    def test_post_save_failure_is_committed_and_retry_does_not_generate(self):
        self.executor.sync_post_save_artifacts.side_effect = RuntimeError("模拟索引失败")
        result = self.generate()
        self.assertEqual(result["post_save"]["status"], "failed")
        recovered = self.generate(chapter_id=1)
        self.assertEqual(recovered["status"], "recovered")
        self.generator.assert_awaited_once()
        self.executor.sync_post_save_artifacts.assert_awaited_once()

    def test_review_same_body_reuses_completed_source_artifacts(self):
        self.generate()
        self.executor.execute_review=AsyncMock(return_value=PASS)
        self.loader.side_effect=None
        self.loader.return_value=(Mock(return_value=self.executor),lambda:object())
        result=writer.review_existing_chapter(self.project,1)
        self.assertEqual(result['review_decision'],'pass')
        self.executor._extract_chapter_entities.assert_awaited_once()
        self.executor.sync_post_save_artifacts.assert_awaited_once()
        self.assertTrue(result['post_save']['entities']['reused'])

    def test_missing_continuity_directory_is_created_on_same_body_repair(self):
        self.generate()
        path=self.project/'.webnovel'/'writer_receipts.json'
        receipts=writer.strict_json(path,{})
        receipts['1']['post_save']['continuity_written']=False
        writer.atomic_json(path,receipts)
        self.executor.execute_review=AsyncMock(return_value=PASS)
        self.executor._generate_continuity_summary=AsyncMock(return_value='本章状态：主角已确认来电。')
        self.loader.side_effect=None
        self.loader.return_value=(Mock(return_value=self.executor),lambda:object())
        result=writer.review_existing_chapter(self.project,1)
        self.assertTrue(result['post_save']['continuity_written'])
        self.assertEqual((self.project/'正文'/'.continuity'/'第1章_状态.md').read_text(encoding='utf-8'),'本章状态：主角已确认来电。')
        self.executor.sync_post_save_artifacts.assert_awaited_once()

    def test_continuity_cooldown_keeps_saved_artifacts_and_is_retryable(self):
        from integration import studio
        from integration.failure_info import PostSaveIncomplete
        from integration.retry_budget import RecoveryDeferred

        self.generate()
        path = self.project / '.webnovel' / 'writer_receipts.json'
        receipts = writer.strict_json(path, {})
        receipts['1']['post_save']['continuity_written'] = False
        writer.atomic_json(path, receipts)
        self.executor._generate_continuity_summary = AsyncMock(
            side_effect=RecoveryDeferred('2026-10-22T12:30:00+08:00'))
        self.loader.side_effect = None
        self.loader.return_value = (Mock(return_value=self.executor), lambda: object())

        with self.assertRaises(PostSaveIncomplete) as caught:
            studio.sync_existing_artifacts(self.project, 1)

        self.assertEqual(caught.exception.failure_kind, 'recovery_cooldown')
        self.assertEqual(caught.exception.next_retry_at, '2026-10-22T12:30:00+08:00')
        saved = writer.strict_json(path, {})['1']['post_save']
        self.assertTrue(saved['rag_indexed'])
        self.assertFalse(saved['continuity_written'])
        self.assertEqual(saved['entities']['status'], 'synced')

    def test_progress_write_failure_recovers_same_chapter(self):
        with patch.object(writer, "_save_progress", side_effect=OSError("模拟状态写入失败")):
            with self.assertRaises(OSError):
                self.generate()
        self.assertIn(1, writer.reviewed_chapters(self.project))
        self.configure_recovery_executor()
        self.assertEqual(self.generate(chapter_id=1)["status"], "recovered")
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8"))["current_chapter"], 1)
        self.generator.assert_awaited_once()

    def test_receipt_failure_before_body_does_not_leave_formal_chapter(self):
        with patch.object(writer, "atomic_json", side_effect=OSError("模拟审查记录写入失败")):
            with self.assertRaises(OSError):
                self.generate()
        self.assertEqual(list((self.project / "正文").glob("*.md")), [])
        self.assertEqual(writer.reviewed_chapters(self.project), {})

    def test_receipt_failure_after_body_recovers_without_regenerating(self):
        original = writer._update_receipt_locked
        updates = 0

        def interrupt_finalization(*args):
            nonlocal updates
            updates += 1
            if updates == 2:
                return {"recorded": False, "reason": "receipts_busy"}
            return original(*args)

        with patch.object(writer, "_update_receipt_locked", side_effect=interrupt_finalization):
            with self.assertRaisesRegex(RuntimeError, "receipts_busy"):
                self.generate()
        body = versions.chapter_path(self.project, 1)
        self.assertEqual(versions.current_version(self.project, 1)["sha256"], versions.file_sha256(body))
        self.assertEqual(writer.reviewed_chapters(self.project), {})
        self.configure_recovery_executor()
        result = self.generate()
        self.assertEqual((result["status"], result["chapter_id"]), ("recovered", 1))
        self.generator.assert_awaited_once()
        self.executor._extract_chapter_entities.assert_awaited_once()
        self.executor.sync_post_save_artifacts.assert_awaited_once()
        receipt = writer.reviewed_chapters(self.project)[1]
        self.assertIn("candidates", receipt)
        self.assertNotIn("post_save_pending", receipt)
        self.assertTrue(receipt["post_save"]["rag_indexed"])
        self.assertTrue(receipt["post_save"]["continuity_written"])

    def test_contract_change_abandons_an_unwritten_draft_before_replaying(self):
        chapter = 1
        operation = "retry-under-new-contract"
        with patch.object(versions, "_write_chapter_bytes", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.generate(chapter_id=chapter, generation_op_id=operation)
        commit = versions._load_commit(self.project, operation)
        self.assertEqual(commit["done"], ["object"])
        # Exercise the older on-disk shape during service recovery.
        commit.pop("creative_contract_hash")
        versions.atomic_json(versions._commit_path(self.project, operation), commit)
        (self.project / ".webnovel" / "creative_brief.json").write_text(
            json.dumps({"brief": {"premise": "采用新设定"}}), encoding="utf-8")
        recovered = versions.recover_pending(self.project)
        self.assertEqual(recovered[0]["reason"], "creative_contract_changed")
        self.assertIsNone(versions.chapter_path(self.project, chapter))
        result = self.generate(chapter_id=chapter, generation_op_id=operation)
        self.assertEqual(result["status"], "generated")
        self.assertEqual(self.generator.await_count, 2)
        self.assertNotEqual(writer.reviewed_chapters(self.project)[chapter]["creative_contract_hash"], "")

    def test_generating_the_next_chapter_does_not_recover_interrupted_polish(self):
        from integration import publication_state

        first = self.generate(chapter_id=1)
        source = Path(first["destination"])
        op_id = "polish-task-legacy"
        text = "已润色的第一章正文，等待原任务补写回执。\n"
        body = text.encode("utf-8")
        pending = {"op_id": op_id, "sha256": versions.raw_sha256(body), "destination": str(source),
                   "creative_contract_hash": writer.creative_contract_hash(self.project),
                   "review": {**PASS, "body_sha256": writer.body_digest(text)}}
        writer._require_receipt_update(self.project, 1, lambda entry: entry.update(pending_writer_commit=pending))
        versions.commit_raw_bytes(self.project, 1, body, op_id=op_id, source="studio_polish")
        self.configure_recovery_executor()
        generated = self.generate()
        self.assertEqual((generated["status"], generated["chapter_id"]), ("generated", 2))
        self.assertEqual(publication_state.chapter_receipt(self.project, 1)["pending_writer_commit"], pending)
        self.assertEqual(source.read_bytes(), body)
        self.assertEqual(writer._recover_writer_commit(self.project, 1, op_id, commit_kind="polish"), 1)

    def test_queue_retry_finishes_a_receipt_that_failed_after_artifacts(self):
        from integration import concurrent_engine
        from manager import worker

        task = concurrent_engine.submit(self.project, {"action": "generate"})
        original = writer._update_receipt_locked

        def interrupt(project, chapter, mutate):
            if mutate.__name__ == 'save_post_save':
                return {"recorded": False, "reason": "receipts_busy"}
            return original(project, chapter, mutate)

        with patch.object(writer, "_update_receipt_locked", side_effect=interrupt):
            result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(concurrent_engine.get(self.project, task["task_id"])["state"], "pending")
        self.assertTrue(writer.reviewed_chapters(self.project)[1]["post_save_pending"])

        self.configure_recovery_executor()
        result = worker.process_one_task(self.project, "test")
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual(result["result"]["chapter_id"], 1)
        self.assertNotIn("post_save_pending", writer.reviewed_chapters(self.project)[1])
        self.generator.assert_awaited_once()

    def test_metadata_repair_finalizes_a_pending_generated_receipt(self):
        from integration import studio

        original = writer._update_receipt_locked

        def fail_final_write(project, chapter, mutate):
            if mutate.__name__ == 'save_post_save':
                return {'recorded': False, 'reason': 'receipts_busy'}
            return original(project, chapter, mutate)

        with patch.object(writer, '_update_receipt_locked', side_effect=fail_final_write):
            result = self.generate()
        self.assertEqual(result['post_save']['status'], 'receipt_update_failed')
        self.assertTrue(writer.reviewed_chapters(self.project)[1]['post_save_pending'])

        self.configure_recovery_executor()
        repaired = studio.sync_existing_artifacts(self.project, 1)
        self.assertTrue(repaired['continuity_written'])
        self.assertNotIn('post_save_pending', writer.reviewed_chapters(self.project)[1])
        self.generator.assert_awaited_once()
        self.executor._apply_extraction_results.assert_awaited_once()

    def test_version_commit_failure_leaves_no_body_or_eligible_receipt(self):
        with patch.object(versions, "commit_raw_bytes",
                          side_effect=versions.VersionConflict("simulated_commit_failure")):
            with self.assertRaises(versions.VersionConflict):
                self.generate()
        self.assertEqual(list((self.project / "正文").glob("*.md")), [])
        self.assertEqual(versions.list_versions(self.project, 1), [])
        self.assertEqual(writer.reviewed_chapters(self.project), {})

    def test_body_created_during_generation_is_not_overwritten(self):
        async def concurrent_write(*args):
            versions.commit_raw_bytes(
                self.project, 1, "保留原文".encode("utf-8"), title="他人保存",
                source="chapter_editor", allow_new=True, expect_absent=True)
            return await self.generated(*args)
        self.generator.side_effect = concurrent_write
        with self.assertRaises(FileExistsError):
            self.generate()
        body = self.project / "正文" / "第1章-他人保存.md"
        self.assertEqual(body.read_text(encoding="utf-8"), "保留原文")
        committed = versions.list_versions(self.project, 1)
        self.assertEqual(len(committed), 1)
        self.assertEqual(committed[0]["source"], "chapter_editor")
        self.assertEqual(versions.current_version(self.project, 1)["sha256"],
                         versions.file_sha256(body))
        self.assertEqual(writer.reviewed_chapters(self.project), {})

    def test_chapter_created_at_commit_boundary_is_not_overwritten(self):
        """expect_absent：章锁外出现的同名章必须让生成失败，而不是覆盖它。"""
        real_commit = versions.commit_raw_bytes

        def racing_commit(*args, **kwargs):
            (self.project / "正文" / "第1章-并发保存.md").write_text("并发正文", encoding="utf-8")
            return real_commit(*args, **kwargs)

        with patch.object(versions, "commit_raw_bytes", side_effect=racing_commit):
            with self.assertRaises(versions.VersionConflict):
                self.generate()
        self.assertEqual((self.project / "正文" / "第1章-并发保存.md").read_text(encoding="utf-8"),
                         "并发正文")
        self.assertEqual([path.name for path in (self.project / "正文").glob("*.md")],
                         ["第1章-并发保存.md"])
        self.assertEqual(versions.list_versions(self.project, 1), [])
        self.assertEqual(writer.reviewed_chapters(self.project), {})

    def test_chapter_editor_lock_blocks_generated_body_publication(self):
        """发布点必须与工作台共用 chapter_editor 的章锁，而不是只持有 writer.lock。"""
        from integration import chapter_editor
        acquired, release = threading.Event(), threading.Event()

        def hold():
            with chapter_editor._locked(self.project, 1):
                acquired.set()
                release.wait(5)

        holder = threading.Thread(target=hold)
        holder.start()
        try:
            self.assertTrue(acquired.wait(5))
            with self.assertRaises(chapter_editor.ChapterError) as caught:
                self.generate()
            self.assertEqual(caught.exception.code, "file_in_use_retry")
            self.assertEqual(list((self.project / "正文").glob("*.md")), [])
            self.assertEqual(versions.list_versions(self.project, 1), [])
            self.assertFalse((self.project / ".webnovel" / "writer_receipts.json").exists())
        finally:
            release.set()
            holder.join(5)
        self.assertFalse(holder.is_alive())

    def test_unclear_or_contradictory_review_cannot_be_saved(self):
        for review in ({"success": "true", "review_decision": "pass"},
                       {**PASS, "needs_revision": True}, {"success": True, "review_decision": "unknown"}):
            with self.subTest(review=review):
                self.generator.return_value = {"content": "正文", "review": review}
                self.generator.side_effect = None
                with self.assertRaises(RuntimeError):
                    self.generate()
        self.assertEqual(list((self.project / "正文").glob("*.md")), [])

    def test_stream_requires_explicit_success_and_final_content_review(self):
        base = [{"type": "content", "chunk": "正文"},
                {"type": "review", "result": dict(PASS)}]
        bad_tails = [[], [{"type": "done"}], [{"type": "done", "success": "true"}],
                     [{"type": "done", "success": True, "content": "未经审查的变化"}],
                     [{"type": "done", "success": True, "content": ""}],
                     [{"type": "done", "success": True}, {"type": "content", "chunk": "晚到"}]]
        for tail in bad_tails:
            with self.subTest(tail=tail):
                result = asyncio.run(writer._read_stream_result(stream(base + tail)))
                self.assertTrue(not result["success"] or result["review"] is None or result["errors"])

    def test_malformed_and_warning_events_fail_closed(self):
        for bad in ("invalid", "[]", {"type": "error", "level": "warning", "message": "守卫失败"}):
            result = asyncio.run(writer._read_stream_result(stream([
                bad, {"type": "content", "chunk": "正文"},
                {"type": "review", "result": dict(PASS)}, {"type": "done", "success": True}])))
            self.assertTrue(result["errors"])

    def test_generation_injects_world_state_context(self):
        executor = self.pipeline([{"type": "content", "chunk": "正文"},
                                  {"type": "review", "result": dict(PASS)},
                                  {"type": "done", "success": True}])
        prepared = {"status": "injected", "text": "- 林舟在码头",
                    "manifest": {"chapter_id": 1, "chars": 6}, "chars": 6}
        with patch.object(writer, "_prepare_world_context", return_value=prepared):
            result = asyncio.run(writer._generate_and_review(self.project, 1, 100, 2))
        self.assertEqual(executor.world_state_context, "- 林舟在码头")
        self.assertEqual(executor.world_state_manifest["chapter_id"], 1)
        self.assertEqual(result["world_state"]["text"], "- 林舟在码头")

    def test_revision_rechecks_exact_polished_body(self):
        executor = self.pipeline([{"type": "content", "chunk": "初稿"},
            {"type": "review", "result": dict(REVISE)}, {"type": "done", "success": True}])
        result = asyncio.run(writer._generate_and_review(self.project, 1, 100, 2))
        self.assertEqual((result["content"], result["revision_rounds"]), ("修正后正文", 1))
        executor.execute_review.assert_awaited_once_with(chapter_id=1, content="修正后正文")

    def test_revision_limit_blocks_unpassed_body(self):
        executor = self.pipeline([{"type": "content", "chunk": "初稿"},
            {"type": "review", "result": dict(REVISE)}, {"type": "done", "success": True}],
            reviews=[dict(REVISE)])
        result = asyncio.run(writer._generate_and_review(self.project, 1, 100, 1))
        executor.execute_polish.assert_awaited_once()
        self.assertTrue(result["human_review_required"])
        self.assertEqual(result["review"]["review_decision"], "needs_human_review")
        self.assertEqual(result["review"]["auto_review_count"], writer.MAX_AUTO_REVIEWS)

    def test_editorial_recovery_reuses_latest_polished_body_and_history(self):
        executor=self.pipeline([{'type':'content','chunk':'初稿'},
            {'type':'review','result':dict(REVISE)},{'type':'done','success':True}],reviews=[dict(REVISE)])
        result=asyncio.run(writer._generate_and_review(self.project,1,100,2))
        self.assertEqual(executor.execute_write_stream.call_count,1)
        self.assertEqual(executor.execute_review.await_count,1)
        self.assertEqual(executor.execute_polish.await_count,1)
        call=executor.execute_polish.await_args
        self.assertEqual(call.args[1],'初稿')
        self.assertEqual(call.kwargs['mode'],'targeted_fix')
        self.assertIn('历轮防回归',call.args[2])
        self.assertEqual(result['content'],'修正后正文')
        self.assertEqual(result['review']['review_decision'],'needs_human_review')
        self.assertTrue(result['review']['human_review_required'])

    def test_C_failure_preserves_checkpoint_error_class_and_resumes_without_B(self):
        from .failure_info import PolishIncomplete,details
        executor=self.pipeline([{'type':'content','chunk':'完整初稿'},
            {'type':'review','result':dict(REVISE)},{'type':'done','success':True}])
        executor.execute_polish=AsyncMock(return_value={'success':False,'error':'输出 Token 上限',
            'failure_kind':'model_output','retryable':True})
        with self.assertRaises(PolishIncomplete) as caught:
            asyncio.run(writer._generate_and_review(self.project,1,100,2))
        self.assertEqual(details(caught.exception)['failure_kind'],'model_output')
        saved=list((self.project/'.webnovel'/'draft_checkpoints').glob('*.json'))[0]
        self.assertEqual(writer.strict_json(saved,{})['revision_attempts'],1)
        self.assertEqual(writer.strict_json(saved,{})['polished'],'完整初稿')
        executor.execute_review=AsyncMock(side_effect=[dict(REVISE),dict(PASS)])
        executor.execute_polish=AsyncMock(return_value={'success':True,'content':'合格修订正文'})
        result=asyncio.run(writer._generate_and_review(self.project,1,100,2))
        self.assertEqual(result['content'],'合格修订正文')
        self.assertEqual(executor.execute_write_stream.call_count,1)
        self.assertEqual(writer.strict_json(saved,{})['revision_attempts'],2)

    def test_editorial_budget_persists_across_process_style_restarts(self):
        executor=self.pipeline([{'type':'content','chunk':'初稿'},
            {'type':'review','result':dict(REVISE)},{'type':'done','success':True}])
        executor.execute_review=AsyncMock(return_value=dict(REVISE))
        executor.execute_polish=AsyncMock(side_effect=lambda *a,**k:{'success':True,'content':a[1]+'改'})
        first=asyncio.run(writer._generate_and_review(self.project,1,100,3))
        self.assertEqual(first['review']['review_decision'],'needs_human_review')
        self.assertEqual(executor.execute_polish.await_count,1)
        self.assertEqual(executor.execute_review.await_count,1)
        second=asyncio.run(writer._generate_and_review(self.project,1,100,3))
        self.assertEqual(second['review']['review_decision'],'needs_human_review')
        self.assertEqual(executor.execute_polish.await_count,1)
        self.assertEqual(executor.execute_review.await_count,1)

    def test_editorial_budget_persists_across_new_executor_instance(self):
        """A fresh executor (process restart) must reuse the checkpoint budget."""
        first_executor = self.pipeline([{'type':'content','chunk':'初稿'},
            {'type':'review','result':dict(REVISE)},{'type':'done','success':True}])
        first_executor.execute_review = AsyncMock(return_value=dict(REVISE))
        first_executor.execute_polish = AsyncMock(side_effect=lambda *a,**k:{'success':True,'content':a[1]+'改'})
        first = asyncio.run(writer._generate_and_review(self.project,1,100,3))
        self.assertEqual(first['review']['review_decision'], 'needs_human_review')

        second_executor = self.pipeline([{'type':'content','chunk':'不应再写'},
            {'type':'review','result':dict(REVISE)},{'type':'done','success':True}])
        second_executor.execute_review = AsyncMock(return_value=dict(REVISE))
        second_executor.execute_polish = AsyncMock(side_effect=lambda *a,**k:{'success':True,'content':a[1]+'改'})
        second = asyncio.run(writer._generate_and_review(self.project,1,100,3))
        self.assertEqual(second['review']['review_decision'], 'needs_human_review')
        self.assertEqual(second_executor.execute_write_stream.call_count, 0)
        self.assertEqual(second_executor.execute_polish.await_count, 0)
        self.assertEqual(second_executor.execute_review.await_count, 0)

    def test_untyped_or_changed_checkpoint_never_enables_editorial_retry(self):
        from . import editorial_recovery as editorial
        path=self.project/'.webnovel'/'draft_checkpoints'/'0001-fixture.json'
        writer.atomic_json(path,{'chapter':1,'polished':'现稿','revision_attempts':1})
        pending=editorial.EditorialReviewPending(1,1,path,writer.body_digest('现稿'))
        self.assertTrue(editorial.can_retry(pending,self.project,1))
        self.assertFalse(editorial.can_retry(RuntimeError(str(pending)),self.project,1))
        self.assertFalse(editorial.can_retry(pending,self.project,2))
        writer.atomic_json(path,{'chapter':1,'polished':'已改变','revision_attempts':1})
        self.assertFalse(editorial.can_retry(pending,self.project,1))
        writer.atomic_json(path,[])
        self.assertFalse(editorial.can_retry(pending,self.project,1))

    def test_project_lock_blocks_simultaneous_writer(self):
        started, release = threading.Event(), threading.Event()
        async def slow(*args):
            started.set()
            if not release.wait(30):
                raise AssertionError("测试超时")
            return await self.generated(*args)
        self.generator.side_effect = slow
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.generate)
            try:
                self.assertTrue(started.wait(30))
                with self.assertRaisesRegex(RuntimeError, "已有任务"):
                    self.generate()
            finally:
                release.set()
            self.assertEqual(future.result(timeout=30)["chapter_id"], 1)
        self.generator.assert_awaited_once()

    def configure_existing_review(self, review=None):
        self.loader.side_effect = None
        self.executor.execute_review = AsyncMock(return_value=review or dict(PASS))
        self.loader.return_value = (Mock(return_value=self.executor), lambda: object())
        body = self.project / "正文" / "第1章-手写正文.md"
        body.write_bytes("# 第1章 手写正文\r\n完整的原文。\r\n".encode("utf-8"))
        return body

    def test_review_existing_preserves_bytes_and_syncs_receipt_progress_entities(self):
        body = self.configure_existing_review()
        before = body.read_bytes()
        result = writer.review_existing_chapter(self.project, 1)
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(body.read_bytes(), before)
        self.assertIn(1, writer.reviewed_chapters(self.project))
        self.generator.assert_not_awaited()
        self.executor._apply_extraction_results.assert_awaited_once()
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8"))["progress"]["current_chapter"], 1)

    def test_retry_saved_review_finishes_progress_without_another_review(self):
        body = self.configure_existing_review()
        before = body.read_bytes()
        task_id = "fixture-review"
        with patch.object(writer, "_save_progress", side_effect=TimeoutError("progress write interrupted")):
            with self.assertRaisesRegex(TimeoutError, "progress write interrupted"):
                writer.review_existing_chapter(self.project, 1, task_id=task_id)
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8"))["progress"]["current_chapter"], 0)
        self.assertIn(1, writer.reviewed_chapters(self.project))

        result = writer.review_existing_chapter(self.project, 1, task_id=task_id)

        self.assertEqual(result["status"], "reviewed")
        state = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(state["current_chapter"], 1)
        self.assertEqual(state["progress"]["current_chapter"], 1)
        self.assertEqual(body.read_bytes(), before)
        self.executor.execute_review.assert_awaited_once()

    def test_retry_saved_review_finishes_candidates_for_the_new_receipt(self):
        self.configure_existing_review()
        writer.review_existing_chapter(self.project, 1)
        prior = writer.publication_state.chapter_receipt(self.project, 1)
        self.assertIn("candidates", prior)
        self.executor.execute_review.reset_mock()
        task_id = "fixture-candidates"

        with patch.object(writer, "_commit_review_candidates", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                writer.review_existing_chapter(self.project, 1, task_id=task_id)
        interrupted = writer.publication_state.chapter_receipt(self.project, 1)
        self.assertEqual(interrupted["review_task_id"], task_id)
        self.assertNotIn("candidates", interrupted)
        original = writer._commit_review_candidates

        with patch.object(writer, "_commit_review_candidates", wraps=original) as resume:
            result = writer.review_existing_chapter(self.project, 1, task_id=task_id)
            resume.assert_called_once()

        self.assertEqual(result["status"], "reviewed")
        receipt = writer.publication_state.chapter_receipt(self.project, 1)
        self.assertEqual(set(receipt["candidates"]), {"memory_library", "character_state"})
        self.assertNotIn("review_candidates_pending", receipt)
        self.executor.execute_review.assert_awaited_once()

    def test_failed_existing_review_revokes_previous_pass_without_body_changes(self):
        body = self.configure_existing_review()
        writer.review_existing_chapter(self.project, 1)
        before = body.read_bytes()
        self.executor.execute_review.return_value = dict(REVISE)
        result = writer.review_existing_chapter(self.project, 1)
        self.assertEqual(result["status"], "review_failed")
        self.assertNotIn(1, writer.reviewed_chapters(self.project))
        self.assertEqual(body.read_bytes(), before)
        self.assertEqual(self.executor._apply_extraction_results.await_count, 1)

    def test_failed_recheck_write_never_leaves_old_approval_eligible(self):
        self.configure_existing_review()
        writer.review_existing_chapter(self.project, 1)
        self.executor.execute_review.return_value = dict(REVISE)
        original = writer._update_receipt_locked
        updates = 0

        def interrupt_finalization(*args):
            nonlocal updates
            updates += 1
            if updates == 2:
                return {"recorded": False, "reason": "receipts_busy"}
            return original(*args)

        with patch.object(writer, "_update_receipt_locked", side_effect=interrupt_finalization):
            with self.assertRaisesRegex(RuntimeError, "receipts_busy"):
                writer.review_existing_chapter(self.project, 1)
        self.assertNotIn(1, writer.reviewed_chapters(self.project))
        self.assertEqual(writer.review_existing_chapter(self.project, 1)["status"], "review_failed")

    def test_existing_review_detects_edit_during_review(self):
        body = self.configure_existing_review()
        async def edited(**kwargs):
            body.write_text("审查期间改动正文", encoding="utf-8")
            return dict(PASS)
        self.executor.execute_review.side_effect = edited
        with self.assertRaisesRegex(RuntimeError, "正文已改变"):
            writer.review_existing_chapter(self.project, 1)
        self.assertEqual(writer.reviewed_chapters(self.project), {})
        self.executor.sync_post_save_artifacts.assert_not_awaited()

    def test_existing_review_cli_and_no_rewrite_contract(self):
        body = self.configure_existing_review()
        with self.assertRaises(ValueError):
            writer.review_existing_chapter(self.project, 1, max_revisions=1)
        with patch("builtins.print"):
            self.assertEqual(writer.main(["--project", str(self.project), "--review-existing", "--chapter", "1"]), 0)
            self.executor.execute_review.return_value = dict(REVISE)
            self.assertEqual(writer.main(["--project", str(self.project), "--review-existing", "--chapter", "1"]), 2)

    def test_entity_sync_failure_is_visible_without_regeneration(self):
        self.executor._extract_chapter_entities.return_value = None
        result = self.generate()
        self.assertEqual(result["post_save"]["entities"]["status"], "failed")
        self.assertIn(1, writer.reviewed_chapters(self.project))
        self.generate(chapter_id=1)
        self.generator.assert_awaited_once()

    def test_os_lock_is_cross_process_and_released_on_termination(self):
        path = self.project / "process.lock"
        code = ("import sys,time; from pathlib import Path; "
                f"sys.path.insert(0,{str(writer.COMBINED_ROOT)!r}); "
                "from integration.writer_runner import file_lock; "
                f"ctx=file_lock(Path({str(path)!r})); ctx.__enter__(); "
                "print('locked',flush=True); time.sleep(30)")
        process = subprocess.Popen([sys.executable, "-B", "-c", code],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertEqual(process.stdout.readline().strip(), "locked")
            with self.assertRaises(RuntimeError):
                with writer.file_lock(path):
                    pass
        finally:
            process.terminate()
            process.communicate(timeout=5)
        with writer.file_lock(path):
            pass

    def test_ai_config_path_is_set_before_get_and_cache_refreshed(self):
        services = types.ModuleType("services")
        ai = types.ModuleType("services.ai_service")
        skills = types.ModuleType("services.skill_executor")
        skills.SkillExecutor = Mock()
        services.ai_service = ai
        target = self.project / "ai_config.json"
        target.write_text("{}", encoding="utf-8")
        seen = []
        ai._ai_service = object()
        def get():
            seen.append(ai.CONFIG_FILE)
            if ai._ai_service is None:
                ai._ai_service = object()
            return ai._ai_service
        ai.get_ai_service = get
        # Exercise the original loader without importing upstream or credentials.
        with patch.dict(sys.modules, {"services": services, "services.ai_service": ai,
                                     "services.skill_executor": skills}), \
             patch.dict(os.environ, {"NOVEL_HELPER_AI_CONFIG": str(target)}):
            original = self.loader_pure
            _, getter = original()
            first = getter()
            target.write_text('{"model":"fake"}', encoding="utf-8")
            second = getter()
            self.assertIsNot(first, second)
            self.assertEqual(seen, [target.resolve(), target.resolve()])

    loader_pure = staticmethod(writer._load_webnovel_services)


    def test_generated_body_commits_candidates_without_extra_model_call(self):
        """主链路：正文落盘后立即提交 D 候选，并且不再额外调一次共享记忆抽取。"""
        from integration import memory_library

        body = "第1章的正文，因果与时间线完整。"
        from integration import character_state
        character_state.upsert_person(self.project, name="阿岚")
        scored = dict(PASS, quality={"scores": {name: 90 for name in
                                               ("setting", "plot", "character", "prose", "dialogue", "style")}},
                      fact_candidates=[{"title": "时间线完整", "content": "本章时间线完整",
                                        "quote": "因果与时间线完整"}],
                      character_candidates=[{"kind": "knowledge", "person": "阿岚", "info": "时间线完整",
                                             "event": "核对", "quote": "因果与时间线完整"}])

        async def generated(project, chapter, words, revisions, scenes=0):
            return {"content": body, "review": scored, "revision_rounds": 0, "executor": self.executor}

        self.generator.side_effect = generated
        with patch.object(memory_library, "sync_chapter", AsyncMock(return_value={"status": "synced"})) as sync:
            result = self.generate()
        self.assertEqual(result["status"], "generated")
        receipts = json.loads((self.project / ".webnovel" / "writer_receipts.json").read_text(encoding="utf-8"))
        candidates = receipts["1"]["candidates"]["memory_library"]
        self.assertEqual(candidates["committed"], "committed")
        self.assertGreaterEqual(candidates["added"], 1)
        titles = [item["title"] for item in memory_library.read(self.project)["items"]]
        self.assertIn("时间线完整", titles)
        self.assertEqual(receipts["1"]["candidates"]["character_state"]["added"]["knowledge"], 1)
        self.assertEqual(len(character_state.read(self.project)["knowledge"]), 1)
        self.assertEqual(sync.await_count, 0)

class ChapterTitleUniquenessTests(unittest.TestCase):
    """Fanqie rejects a repeated chapter title with -3011; generation must not emit one."""

    def test_duplicate_title_gets_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "正文").mkdir()
            (root / "正文" / "第1章-同名.md").write_text(
                "# 第1章 同名\n\n正文\n", encoding="utf-8"
            )
            self.assertEqual(writer._unique_chapter_title(root, 2, "同名"), "同名（续）")
            self.assertEqual(writer._unique_chapter_title(root, 1, "同名"), "同名")

    def test_suffix_escalates_when_suffixed_title_also_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "正文").mkdir()
            for name in ("第1章-同名.md", "第2章-同名（续）.md"):
                (root / "正文" / name).write_text(
                    f"# {name.split('-')[0]} 同名\n\n正文\n", encoding="utf-8"
                )
            self.assertEqual(writer._unique_chapter_title(root, 3, "同名"), "同名（续2）")

    def test_heading_is_rewritten_to_the_unique_title(self):
        content = "# 第31章 写名字的人\n\n正文第一段。\n"
        self.assertEqual(
            writer._retitle_chapter_heading(content, 31, "写名字的人（续）"),
            "# 第31章 写名字的人（续）\n\n正文第一段。",
        )


if __name__ == "__main__":
    unittest.main()
