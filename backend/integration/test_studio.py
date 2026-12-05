"""Studio polish write-back must not overwrite a save made in its window."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from integration import chapter_editor as ce
from integration import chapter_versions as cv
from integration import revision_workflow, studio
from integration import writer_runner as writer


class DummyExecutor:
    def __init__(self, *args, **kwargs):
        self.polish_token_budget = 0


async def fake_revise(project, chapter, content, sha, contract, executor, config,
                      min_words, meta=None):
    return "润色后的正文\n", {"success": True, "review_decision": "pass", "needs_revision": False}


async def fake_sync(*args, **kwargs):
    return {}


def make_project(folder):
    project = Path(folder) / "书"
    (project / "正文").mkdir(parents=True)
    (project / ".webnovel").mkdir(parents=True)
    return project


def seed(book):
    path = book / "正文" / "第1章-开端.md"
    path.write_text("原始正文\n", encoding="utf-8", newline="\n")
    sha = cv.raw_sha256(path.read_bytes())
    ce.save_version(book, 1, {"title": "开端", "content": "原始正文\n", "op_id": "seed",
                              "expected_content_sha256": sha})
    return path


class SampleDeletionTest(unittest.TestCase):
    def test_delete_waits_until_the_learning_writer_releases_its_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            book = make_project(folder)
            sample = studio.upload(book, "fixture.txt", b"sample fixture with readable text")
            sample_path = studio.project_file(book, "samples", sample["id"], ".txt")
            with writer.file_lock(book / ".webnovel" / "writer.lock"):
                with self.assertRaisesRegex(RuntimeError, "已有任务"):
                    studio.delete_sample(book, sample["id"])
                self.assertTrue(sample_path.is_file())
            self.assertEqual(studio.delete_sample(book, sample["id"])["deleted"], sample["id"])
            self.assertFalse(sample_path.exists())


class LegacyBatchRecoveryTest(unittest.TestCase):
    def test_resumes_a_reviewed_legacy_writer_commit_within_the_batch_window(self):
        from integration import chapter_versions as versions
        from integration import writer_runner as writer
        from integration.test_chapter_editor import make_project
        from integration.test_writer_runner import PASS

        for scenario in ("within_window", "before_window", "no_durable_end"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as folder:
                project = make_project(folder).resolve()
                batch_id = "b" * 32
                record = studio.project_file(project, "batches", batch_id)
                payload = b"Persisted local chapter"
                op_id = "writer-1-" + "a" * 32
                started = ("2020-01-01T00:00:00+00:00" if scenario == "no_durable_end"
                           else writer.now_iso())
                commit = versions.commit_raw_bytes(project, 1, payload, title="saved", op_id=op_id,
                                                   source="writer_runner", allow_new=True)
                if scenario == "before_window":
                    started = "2099-01-01T00:00:00+00:00"
                finished = writer.now_iso() if scenario != "no_durable_end" else None
                path = versions.chapter_path(project, 1)
                writer.atomic_json(record, {"id": batch_id, "targets": [1], "word_count": 1000,
                                            "max_revisions": 0, "status": "partial" if finished else "running",
                                            "created_at": started, "finished_at": finished})
                writer.atomic_json(project / ".webnovel" / "writer_receipts.json", {"1": {
                    "op_id": op_id, "version_id": commit["version_id"], "destination": str(path.resolve()),
                    "sha256": versions.file_sha256(path), "creative_contract_hash": writer.creative_contract_hash(project),
                    "review": {**PASS, "body_sha256": writer.body_digest(payload.decode())},
                    "post_save": {"shared_memory": {"status": "synced"}},
                }})
                if scenario == "within_window":
                    result = studio.batch(project, 1, 1000, 0, batch_id)
                    self.assertEqual((result["status"], result["completed"]), ("generated", [1]))
                    self.assertEqual(studio.batch(project, 1, 1000, 0, batch_id)["completed"], [1])
                else:
                    original_batch = record.read_bytes()
                    with self.assertRaisesRegex(FileExistsError, "没有可核对的提交归属"):
                        studio.batch(project, 1, 1000, 0, batch_id)
                    self.assertEqual(record.read_bytes(), original_batch)
                self.assertEqual(path.read_bytes(), payload)


class PolishRaceTest(unittest.TestCase):
    def test_paused_polish_resumes_artifacts_without_making_a_second_version(self):
        from integration import concurrent_engine, memory_library
        from manager import worker

        with tempfile.TemporaryDirectory() as folder:
            book = make_project(folder)
            seed(book)
            task = concurrent_engine.submit(book, {"action": "polish"}, chapter_id=1)
            scope = "task:" + task["task_id"]
            executor = Mock()

            async def pause_once(*_):
                concurrent_engine.pause(book, scope)
                return {"extraction": {}}

            executor._extract_chapter_entities = AsyncMock(side_effect=pause_once)
            executor._apply_extraction_results = AsyncMock(return_value={"success": True})
            executor.sync_post_save_artifacts = AsyncMock(return_value={"rag_indexed": True, "continuity_written": True})
            with patch.object(revision_workflow, "revise", AsyncMock(side_effect=fake_revise)) as revise, \
                 patch.object(writer, "_load_webnovel_services", return_value=(Mock(return_value=executor), lambda: None)), \
                 patch.object(studio.bridge, "load_manifest", return_value={"books": {}}), \
                 patch.object(memory_library, "sync_chapter", AsyncMock(return_value={"status": "synced"})):
                first = worker.process_one_task(book, "test", max_attempts=1)
                self.assertEqual(first["status"], "deferred", first)
                version = cv.current_version(book, 1)["version_id"]
                self.assertTrue(studio.publication_state.chapter_receipt(book, 1)["post_save_pending"])
                executor._apply_extraction_results.assert_not_awaited()
                executor._extract_chapter_entities.side_effect = None
                executor._extract_chapter_entities.return_value = {"extraction": {}}
                concurrent_engine.resume(book, scope)
                second = worker.process_one_task(book, "test", max_attempts=1)
                self.assertEqual(second["status"], "completed", second)
                self.assertEqual(cv.current_version(book, 1)["version_id"], version)
                self.assertEqual(len(cv.list_versions(book, 1)), 2)
                self.assertNotIn("post_save_pending", studio.publication_state.chapter_receipt(book, 1))
                revise.assert_awaited_once()

    def test_polish_replaces_version_bound_pending_review(self):
        with tempfile.TemporaryDirectory() as folder:
            book = make_project(folder)
            path = seed(book)
            writer._require_receipt_update(book, 1, lambda entry: entry.update(
                review_pending=cv.file_sha256(path), post_save_pending=True,
                post_save={"rag_indexed": True}, staged_at="earlier"))

            with patch.object(revision_workflow, "revise", fake_revise), \
                    patch.object(writer, "_load_webnovel_services",
                                 return_value=(DummyExecutor, lambda: None)), \
                    patch.object(writer, "_sync_committed_artifacts", fake_sync), \
                    patch.object(studio.bridge, "load_manifest", return_value={"books": {}}):
                self.assertEqual(studio.polish_existing(book, 1)["status"], "polished")
            receipt = studio.publication_state.chapter_receipt(book, 1)
            self.assertNotIn("review_pending", receipt)
            self.assertNotIn("post_save_pending", receipt)
            self.assertNotIn("post_save", receipt)
            self.assertEqual(receipt["staged_at"], "earlier")
            self.assertEqual(receipt["sha256"], cv.file_sha256(cv.chapter_path(book, 1)))
            self.assertEqual(receipt["review"]["review_decision"], "pass")

    def test_polish_refuses_to_overwrite_a_concurrent_save(self):
        with tempfile.TemporaryDirectory() as folder:
            book = make_project(folder)
            path = seed(book)
            saved = {}

            real_write = studio.bridge._write_text_atomic

            def hook(target, text):
                if "originals" in str(target) and not saved:
                    saved.update(ce.save_version(book, 1, {
                        "title": "开端",
                        "content": "作者在润色回写窗口保存的新正文\n",
                        "op_id": "race-save",
                        "expected_content_sha256": cv.file_sha256(cv.chapter_path(book, 1)),
                        "expected_version_id": cv.current_version(book, 1)["version_id"]}))
                return real_write(target, text)

            with patch.object(revision_workflow, "revise", fake_revise), \
                    patch.object(writer, "_load_webnovel_services",
                                 return_value=(DummyExecutor, lambda: None)), \
                    patch.object(writer, "_sync_committed_artifacts", fake_sync), \
                    patch.object(studio.bridge, "load_manifest", return_value={"books": {}}), \
                    patch.object(studio.bridge, "_write_text_atomic", side_effect=hook):
                with self.assertRaises(cv.VersionConflict) as caught:
                    studio.polish_existing(book, 1)
            self.assertEqual(caught.exception.args[0], "concurrent_modification")
            self.assertEqual(saved.get("status"), "saved")
            self.assertEqual(path.read_text(encoding="utf-8"),
                             "作者在润色回写窗口保存的新正文\n")
            sources = [row.get("source") for row in cv.list_versions(book, 1)]
            self.assertNotIn("studio_polish", sources)


if __name__ == "__main__":
    unittest.main()
