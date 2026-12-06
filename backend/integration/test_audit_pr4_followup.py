"""Regressions for transactional and concurrency findings from PR #4."""
import hashlib
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import ANY, AsyncMock, patch

from integration import chapter_editor, chapter_versions
from integration import concurrent_engine, memory_library, model_roles, publication_state, quality, resident_service, scheduler, studio
from integration.test_chapter_editor import make_project
from manager import worker


IMPORT = "第1章 开端\n第一个场景。\n第2章 转折\n第二个场景。\n"


class ChapterTransactions(unittest.TestCase):
    def test_interrupted_import_resumes_original_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            commit = chapter_versions.commit_raw_bytes

            def interrupt(project, chapter, *args, **kwargs):
                if chapter == 2:
                    raise KeyboardInterrupt
                return commit(project, chapter, *args, **kwargs)

            with patch.object(chapter_versions, "commit_raw_bytes", side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="import-retry")
            self.assertEqual(sorted(chapter_versions.chapter_map(project)), [1])
            result = chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="import-retry")
            self.assertEqual(result["count"], 2)
            self.assertEqual(sorted(chapter_versions.chapter_map(project)), [1, 2])

    def test_repair_replaces_legacy_partial_import_response(self):
        from integration import workbench_db

        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            commit = chapter_versions.commit_raw_bytes

            def interrupt(project, chapter, *args, **kwargs):
                if chapter == 2:
                    raise KeyboardInterrupt
                return commit(project, chapter, *args, **kwargs)

            with patch.object(chapter_versions, 'commit_raw_bytes', side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id='legacy-import')
            workbench_db.idempotency_complete(
                project, actor='author', project_id=str(project.resolve()), action='chapter_import',
                op_id='legacy-import', response={'status': 'imported', 'count': 1})
            repaired = chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id='legacy-import')
            self.assertEqual(repaired['count'], 2)
            commit(project, 1, b'author revision', title='first', source='author_edit')
            replayed = chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id='legacy-import')
            self.assertEqual(replayed, {**repaired, 'reused': True})
            self.assertEqual(chapter_versions.chapter_path(project, 1).read_bytes(), b'author revision')

    def test_import_retry_does_not_recover_an_unrelated_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            write_body = chapter_versions._write_chapter_bytes

            def interrupt(project, chapter, *args):
                if chapter in (2, 7):
                    raise KeyboardInterrupt
                return write_body(project, chapter, *args)

            with patch.object(chapter_versions, "_write_chapter_bytes", side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    chapter_versions.commit_raw_bytes(
                        project, 7, b"independent draft", op_id="separate",
                        title="seventh", allow_new=True)
                with self.assertRaises(KeyboardInterrupt):
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="scoped")
            result = chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="scoped")
            self.assertEqual(result["count"], 2)
            self.assertEqual(sorted(chapter_versions.chapter_map(project)), [1, 2])
            self.assertEqual(chapter_versions._load_commit(project, "separate")["state"], "prepared")

    def test_import_validates_all_targets_before_replaying_a_prepared_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            with patch.object(chapter_versions, "_write_chapter_bytes", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="prepared")
            chapter_versions.commit_raw_bytes(project, 2, b"author body", title="second", allow_new=True)
            with self.assertRaises(chapter_editor.ChapterError) as error:
                chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="prepared")
            self.assertEqual(error.exception.code, "chapter_exists")
            self.assertIsNone(chapter_versions.chapter_path(project, 1))
            self.assertEqual(chapter_versions._load_commit(project, "prepared-1")["state"], "prepared")

    def test_import_retries_its_unwritten_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            with patch.object(chapter_versions, "_store_object", side_effect=OSError("no version object")):
                with self.assertRaises(OSError):
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="unwritten")
            self.assertEqual(sorted(chapter_versions.chapter_map(project)), [])
            result = chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="unwritten")
            self.assertEqual(result["count"], 2)
            self.assertEqual(sorted(chapter_versions.chapter_map(project)), [1, 2])

    def test_conflicting_import_does_not_move_to_a_new_tail_on_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            with patch.object(chapter_versions, "commit_raw_bytes", side_effect=OSError("busy")):
                with self.assertRaises(OSError):
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="planned")
            chapter_versions.commit_raw_bytes(project, 1, b"concurrent body", title="first", allow_new=True)
            for _ in range(2):
                with self.assertRaises(chapter_editor.ChapterError) as error:
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="planned")
                self.assertEqual(error.exception.code, "chapter_exists")
            self.assertEqual(sorted(chapter_versions.chapter_map(project)), [1])

    def test_import_conflict_leaves_new_author_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            commit = chapter_versions.commit_raw_bytes

            def race(project, chapter, *args, **kwargs):
                if chapter == 2:
                    commit(project, 1, b"author revision", title="author", source="author_edit")
                    commit(project, 2, b"concurrent new chapter", title="second", allow_new=True)
                return commit(project, chapter, *args, **kwargs)

            with patch.object(chapter_versions, "commit_raw_bytes", side_effect=race):
                with self.assertRaises(chapter_versions.VersionConflict):
                    chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="import-race")
            self.assertEqual(chapter_versions.chapter_path(project, 1).read_bytes(), b"author revision")
            self.assertEqual(chapter_versions.chapter_path(project, 2).read_bytes(), b"concurrent new chapter")

    def test_merge_rejects_a_new_tail_after_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            chapter_editor.import_chapters(project, text=IMPORT, preview=False, op_id="seed-pair")
            expected = chapter_editor._tail_binding(project)
            chapter_versions.commit_raw_bytes(project, 3, b"new tail", title="third", allow_new=True)
            with self.assertRaises(chapter_editor.ChapterError) as error:
                chapter_editor.merge_tail(project, op_id="confirmed-pair", expected=expected)
            self.assertEqual(error.exception.code, "merge_target_changed")
            self.assertEqual(sorted(chapter_versions.chapter_map(project)), [1, 2, 3])

    def test_search_reconciles_legacy_outlines_and_renames(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            chapter_versions.commit_raw_bytes(project, 1, b"old chapter sentinel", title="old", allow_new=True)
            (project / "大纲").mkdir(exist_ok=True)
            original = project / "大纲" / "总纲.md"
            original.write_text("afternoon sentinel", encoding="utf-8")
            chapter_editor.wb.index_document(project, doc_key="draft:2:example", kind="draft",
                                             chapter_id=2, title="", content="draft reminder")
            self.assertEqual(chapter_editor.search_project(project, "afternoon")["count"], 1)
            original.rename(original.with_name("新纲.md"))
            results = chapter_editor.search_project(project, "afternoon")["results"]
            self.assertEqual([item["title"] for item in results], ["新纲"])
            self.assertEqual(chapter_editor.search_project(project, "reminder")["count"], 1)

    def test_search_only_reloads_changed_disk_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            folder = project / "大纲"
            folder.mkdir(exist_ok=True)
            first = folder / "甲.md"
            second = folder / "乙.md"
            first.write_text("original outline", encoding="utf-8")
            second.write_text("unrelated outline", encoding="utf-8")
            self.assertEqual(chapter_editor.search_project(project, "original")["count"], 1)
            with patch.object(Path, "read_bytes", side_effect=AssertionError("unchanged file reread")):
                self.assertEqual(chapter_editor.search_project(project, "original")["count"], 1)

            first.write_text("external revision has arrived", encoding="utf-8")
            read_bytes = Path.read_bytes
            read_paths = []

            def read(path):
                read_paths.append(path.name)
                return read_bytes(path)

            with patch.object(Path, "read_bytes", read):
                self.assertEqual(chapter_editor.search_project(project, "external")["count"], 1)
            self.assertEqual(read_paths, ["甲.md"])
            second.unlink()
            self.assertEqual(chapter_editor.search_project(project, "unrelated")["count"], 0)

    def test_readonly_workbench_lookup_preserves_the_previous_index(self):
        from integration import workbench_db as wb

        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            chapter = project / "正文" / "第1章 开端.md"
            chapter.write_text("a cached phrase", encoding="utf-8")
            self.assertEqual(chapter_editor.search_project(project, "cached")["count"], 1)
            path = wb.db_path(project)
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as readonly:
                def refresh(_project, *, force):
                    readonly.execute("CREATE TABLE readonly_check (id INTEGER)")

                with patch.object(chapter_editor, "index_project", side_effect=refresh):
                    self.assertEqual(chapter_editor.search_project(project, "cached")["count"], 1)
                    with self.assertRaises(sqlite3.OperationalError):
                        chapter_editor.search_project(project, "cached", reindex=True)

    def test_search_refresh_does_not_overwrite_a_concurrent_save(self):
        from integration import workbench_db as wb

        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            path = project / "正文" / "第1章-first.md"
            path.write_text("old manuscript", encoding="utf-8")
            wb.index_document(project, doc_key="正文:1", kind="chapter", chapter_id=1,
                              title=path.stem, content="old manuscript")
            sync = wb.sync_search_sources

            def save_then_sync(project, documents, active_keys, observed):
                path.write_text("updated manuscript", encoding="utf-8")
                wb.index_document(project, doc_key="正文:1", kind="chapter", chapter_id=1,
                                  title=path.stem, content="updated manuscript")
                sync(project, documents, active_keys, observed)

            with patch.object(wb, "sync_search_sources", side_effect=save_then_sync):
                result = chapter_editor.search_project(project, "updated")
            self.assertEqual(result["count"], 1)
            self.assertEqual(wb.search(project, "old"), [])

    def test_existing_workbench_database_gets_all_additive_columns(self):
        from integration import workbench_db as wb

        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            path = wb.db_path(project)
            path.parent.mkdir(parents=True, exist_ok=True)
            schema = wb.SCHEMA
            for declaration in ("resolved_chapter_id INTEGER", "evidence_sha256 TEXT", "source_stamp TEXT"):
                schema = schema.replace(f"    {declaration},\n", "")
            with closing(sqlite3.connect(path)) as old, old:
                old.executescript(schema)
                old.execute("INSERT INTO workbench_meta VALUES ('schema_version', ?)", (str(wb.SCHEMA_VERSION),))
                old.execute(
                    "INSERT INTO search_docs (doc_key,kind,title,content,updated_at) VALUES (?,?,?,?,?)",
                    ("大纲:old.md", "outline", "old", "old content", "2026-01-01"))
            wb.initialize(project)
            with wb.connect(project) as upgraded:
                self.assertIsNone(upgraded.execute("SELECT resolved_chapter_id FROM task_queue").fetchone())
                self.assertIsNone(upgraded.execute("SELECT evidence_sha256 FROM quality_reviews").fetchone())
                row = upgraded.execute("SELECT title, source_stamp FROM search_docs").fetchone()
                self.assertEqual(tuple(row), ("old", None))

    def test_unindexed_external_revision_keeps_its_fresh_quality_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            chapter_versions.commit_raw_bytes(project, 1, b"old body", title="first", allow_new=True)
            path = chapter_versions.chapter_path(project, 1)
            path.write_bytes(b"manually updated body")
            result = quality.review(project, 1)
            row = quality.dashboard(project)["chapters"][0]
            self.assertEqual(row["review_key"], result["review_key"])
            self.assertFalse(row["stale_review"])

    def test_quality_dashboard_reuses_paths_and_index_for_legacy_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            chapter_versions.commit_raw_bytes(project, 1, b"first body", title="first", allow_new=True)
            source = project / "正文" / "第2章-legacy.md"
            source.write_bytes(b"legacy punctuation: \x96")
            tracked = quality.review(project, 1)
            legacy = quality.review(project, 2)
            load_index = chapter_versions.load_index
            with patch.object(chapter_versions, "chapter_path", side_effect=AssertionError("extra chapter lookup")), \
                 patch.object(chapter_versions, "load_index", wraps=load_index) as load:
                rows = quality.dashboard(project)["chapters"]
            self.assertEqual([row["review_key"] for row in rows], [tracked["review_key"], legacy["review_key"]])
            self.assertEqual([row["stale_review"] for row in rows], [False, False])
            load.assert_called_once()

    def test_ui_quality_scores_are_advisory_and_version_changes_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            chapter_versions.commit_raw_bytes(project, 1, b"new body", title="chapter", allow_new=True)
            digest = hashlib.sha256(b"new body").hexdigest()
            judgments = [{"scores": {dim: 85 for dim in quality.DIMENSIONS}}]
            quality.review(project, 1, judgments=judgments, expected_content_sha256=digest)
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "unknown")
            binding = publication_state.review_binding(project, 1, content_sha256=digest, text="new body")
            self.assertFalse(binding["ok"])
            with self.assertRaises(quality.QualityError) as error:
                quality.review(project, 1, judgments=judgments, expected_content_sha256="a" * 64)
            self.assertEqual(error.exception.code, "chapter_changed")

    def test_current_version_veto_is_binding_but_ui_pass_remains_advisory(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            raw = b"qualified chapter"
            chapter_versions.commit_raw_bytes(project, 1, raw, title="chapter", allow_new=True)
            digest = hashlib.sha256(raw).hexdigest()
            low = [{"scores": {dim: 10 for dim in quality.DIMENSIONS}}]
            high = [{"scores": {dim: 90 for dim in quality.DIMENSIONS}}]
            quality.review(project, 1, judgments=low, expected_content_sha256=digest)
            quality.review(project, 1, judgments=high, expected_content_sha256=digest)
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "block")
            board = quality.dashboard(project)
            self.assertEqual(board["effective_verdict_counts"], {"pass": 0, "block": 1, "revise": 0})
            self.assertEqual((board["passed"], board["blocked"]), (1, 0))
            self.assertEqual(board["chapters"][0]["verdict"], "pass")
            self.assertEqual(board["chapters"][0]["effective_verdict"], "block")
            chapter_versions.commit_raw_bytes(project, 1, b"new chapter", title="chapter")
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "unknown")

    def test_author_can_explicitly_clear_the_exact_version_veto(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            raw = b"qualified chapter"
            committed = chapter_versions.commit_raw_bytes(project, 1, raw, title="chapter", allow_new=True)
            digest = hashlib.sha256(raw).hexdigest()
            low = [{"scores": {dim: 10 for dim in quality.DIMENSIONS}}]
            quality.review(project, 1, judgments=low, expected_content_sha256=digest)
            confirmation = {"expected_version_id": committed["version_id"], "expected_content_sha256": digest}
            chapter_editor.author_confirm(project, 1, confirmation)
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "block")
            decision = chapter_editor.author_confirm(
                project, 1, {**confirmation, "clear_quality_veto": True, "op_id": "clear-veto"})
            self.assertTrue(decision["quality_veto_cleared"])
            advisory = publication_state.quality_advisory(project, 1)
            self.assertEqual((advisory["gate"], advisory["reason"]), ("unknown", "quality_veto_cleared"))
            self.assertIsNone(quality.dashboard(project)["chapters"][0]["total"])
            quality.review(project, 1, judgments=low, expected_content_sha256=digest)
            replay = chapter_editor.author_confirm(
                project, 1, {**confirmation, "clear_quality_veto": True, "op_id": "clear-veto"})
            self.assertTrue(replay["reused"])
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "block")

    def test_upgraded_quality_block_stays_bound_to_unchanged_content(self):
        from integration import workbench_db

        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            source = project / "正文" / "第1章-旧稿.md"
            source.write_bytes(b"\xef\xbb\xbflegacy body")
            judgments = [{"scores": {dim: 10 for dim in quality.DIMENSIONS}}]
            quality.review(project, 1, judgments=judgments)
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "unknown")
            with workbench_db.write_tx(project) as db:
                db.execute("UPDATE quality_reviews SET evidence_sha256=NULL")

            high_scores = [{"scores": {dim: 90 for dim in quality.DIMENSIONS}}]
            quality.review(project, 1, judgments=high_scores)
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "block")
            source.write_bytes(b"modified body")
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "unknown")

    def test_external_edit_must_be_saved_as_a_new_version_before_clearing_veto(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            committed = chapter_versions.commit_raw_bytes(project, 1, b"initial chapter", title="chapter", allow_new=True)
            source = chapter_versions.chapter_path(project, 1)
            edited = b"externally edited chapter"
            source.write_bytes(edited)
            digest = hashlib.sha256(edited).hexdigest()
            quality.review(project, 1, judgments=[{"scores": dict.fromkeys(quality.DIMENSIONS, 10)}],
                           expected_content_sha256=digest)
            prior = publication_state.chapter_receipt(project, 1)

            with self.assertRaises(chapter_editor.ChapterError) as error:
                chapter_editor.author_confirm(project, 1, {
                    "expected_version_id": committed["version_id"], "expected_content_sha256": digest,
                    "clear_quality_veto": True, "op_id": "external-veto",
                })

            self.assertEqual(error.exception.code, "concurrent_modification")
            self.assertEqual(publication_state.chapter_receipt(project, 1), prior)
            self.assertEqual(publication_state.quality_advisory(project, 1)["gate"], "block")

    def test_search_refresh_keeps_uppercase_markdown_chapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            source = project / "正文" / "第1章-开端.MD"
            source.write_text("林溪走进档案馆。\n", encoding="utf-8")
            self.assertEqual(chapter_versions.chapter_path(project, 1), source)
            chapter_editor.index_project(project)
            results = chapter_editor.search_project(project, "林溪")["results"]
            self.assertEqual([row["chapter_id"] for row in results], [1])


class QueueTransactions(unittest.TestCase):
    def test_paused_batch_does_not_claim_another_operations_chapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            batch = "a" * 32
            with patch.object(studio.writer, "_generate_chapter_locked", side_effect=RuntimeError("fixture interrupted")):
                with self.assertRaisesRegex(RuntimeError, "fixture interrupted"):
                    studio.batch(project, 1, 1000, 0, batch)
            body = b"created by another operation"
            chapter = chapter_versions.commit_raw_bytes(
                project, 1, body, title="chapter", allow_new=True, op_id="different-operation")
            chapter_editor.author_confirm(project, 1, {
                "expected_version_id": chapter["version_id"],
                "expected_content_sha256": hashlib.sha256(body).hexdigest(),
            })
            self.assertIn(1, studio.writer.reviewed_chapters(project))

            with self.assertRaisesRegex(FileExistsError, "其他操作"):
                studio.batch(project, 1, 1000, 0, batch)

            self.assertEqual(chapter_versions.chapter_path(project, 1).read_bytes(), body)
            state = studio.writer.strict_json(studio.project_file(project, "batches", batch), {})
            self.assertEqual(state["status"], "partial")
            self.assertEqual(state["completed"], [])

    def test_batch_recovers_its_own_commit_after_batch_progress_is_interrupted(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            batch = "b" * 32
            body = b"saved by this batch"

            async def save_then_interrupt(root, _words, _revisions, chapter, _dry_run, _scenes, *, generation_op_id):
                committed = chapter_versions.commit_raw_bytes(
                    root, chapter, body, title="chapter", allow_new=True, op_id=generation_op_id)
                chapter_editor.author_confirm(root, chapter, {
                    "expected_version_id": committed["version_id"],
                    "expected_content_sha256": hashlib.sha256(body).hexdigest(),
                })
                raise RuntimeError("fixture interrupted after commit")

            with patch.object(studio.writer, "_generate_chapter_locked", side_effect=save_then_interrupt):
                with self.assertRaisesRegex(RuntimeError, "fixture interrupted after commit"):
                    studio.batch(project, 1, 1000, 0, batch)

            with patch.object(memory_library, "sync_chapter", AsyncMock(return_value={"status": "synced"})):
                result = studio.batch(project, 1, 1000, 0, batch)

            self.assertEqual((result["status"], result["completed"]), ("generated", [1]))
            self.assertEqual(chapter_versions.chapter_path(project, 1).read_bytes(), body)

    def test_generate_passes_chapter_and_zero_revisions_to_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            concurrent_engine.submit(project, {"action": "generate", "max_revisions": 0}, chapter_id=7)
            with patch.object(worker.writer_runner, "generate_chapter", return_value={"status": "generated"}) as run:
                self.assertEqual(worker.process_one_task(project, "test")["status"], "completed")
            run.assert_called_once_with(project, 3500, 0, chapter_id=7, generation_op_id=ANY)
            self.assertTrue(run.call_args.kwargs["generation_op_id"].startswith("writer-task-"))

    def test_implicit_generate_reuses_target_after_completion_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task_id = concurrent_engine.submit(project, {"action": "generate"})["task_id"]
            completed = []

            def generate(_project, _words, _revisions, *, chapter_id, generation_op_id, pick_chapter=None):
                selected = chapter_id if chapter_id is not None else len(completed) + 1
                if selected in completed:
                    return {"status": "recovered"}
                concurrent_engine.commit_checkpoint()
                if pick_chapter is not None:
                    pick_chapter(selected)
                completed.append(selected)
                return {"status": "generated"}

            with patch.object(worker.writer_runner, "generate_chapter", side_effect=generate):
                with patch.object(concurrent_engine, "complete", side_effect=RuntimeError("interrupted")):
                    self.assertEqual(worker.process_one_task(project, "test")["status"], "failed")
                self.assertEqual(concurrent_engine.get(project, task_id)["state"], "recovery_required")
                concurrent_engine.retry(project, task_id)
                self.assertEqual(worker.process_one_task(project, "test")["status"], "completed")
            self.assertEqual(completed, [1])

    def test_pause_after_claim_prevents_the_next_durable_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task = concurrent_engine.submit(project, {"action": "generate"})
            destination = project / "body"

            scope = "task:" + task["task_id"]

            def generate(*args, **kwargs):
                if not resumed:
                    concurrent_engine.pause(project, scope)
                concurrent_engine.commit_checkpoint()
                destination.write_text("body", encoding="utf-8")
                return {"status": "generated"}

            resumed = False
            with patch.object(worker.writer_runner, "generate_chapter", side_effect=generate):
                result = worker.process_one_task(project, "test", max_attempts=1)
                self.assertEqual(result["status"], "deferred")
                item = concurrent_engine.get(project, task["task_id"])
                self.assertEqual((item["state"], item["attempts"]), ("pending", 0))
                self.assertFalse(destination.exists())
                self.assertIsNone(concurrent_engine.claim(project, "another", max_attempts=1))
                concurrent_engine.resume(project, scope)
                resumed = True
                self.assertEqual(worker.process_one_task(project, "test", max_attempts=1)["status"], "completed")
            self.assertTrue(destination.is_file())

    def test_memory_rebuild_resumes_at_the_first_unsynced_chapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task = concurrent_engine.submit(project, {"action": "memory-rebuild"})
            completed = {}
            calls = []

            async def sync(_project, chapter, _content):
                calls.append(chapter)
                if calls == [1, 2]:
                    raise TimeoutError("temporary model error")
                concurrent_engine.commit_checkpoint()
                completed[str(chapter)] = {"sha256": f"sha-{chapter}"}
                return {"status": "synced"}

            with patch.object(memory_library.writer, "reviewed_chapters", return_value={1: {}, 2: {}}), \
                 patch.object(memory_library, "read", side_effect=lambda _: {"chapters": dict(completed)}), \
                 patch.object(memory_library, "_chapter", side_effect=lambda _, chapter: ("body", f"sha-{chapter}")), \
                 patch.object(memory_library, "sync_chapter", side_effect=sync):
                worker.process_one_task(project, "test")
                self.assertEqual(concurrent_engine.get(project, task["task_id"])["state"], "pending")
                self.assertEqual(set(completed), {"1"})
                self.assertEqual(worker.process_one_task(project, "test")["status"], "completed")
            self.assertEqual(calls, [1, 2, 2])

    def test_review_failure_keeps_dependency_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task = concurrent_engine.submit(project, {"action": "review"}, chapter_id=1)
            concurrent_engine.submit(project, {"action": "noop"}, blocked_by=[task["task_id"]])
            with patch.object(worker.writer_runner, "review_existing_chapter",
                              return_value={"status": "review_failed"}) as review:
                result = worker.process_one_task(project, "test")
                self.assertEqual(worker.process_one_task(project, "test")["status"], "idle")
                review.assert_called_once()
            self.assertEqual(result["status"], "failed")
            self.assertEqual(concurrent_engine.get(project, task["task_id"])["state"], "failed")
            self.assertIsNone(concurrent_engine.claim(project, "test"))

    def test_review_provider_error_can_retry_after_invalidating_the_old_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task = concurrent_engine.submit(project, {"action": "review"}, chapter_id=1)

            def review(*args, **kwargs):
                concurrent_engine.commit_checkpoint(prepare_only=True)
                raise TimeoutError("provider timeout")

            with patch.object(worker.writer_runner, "review_existing_chapter", side_effect=review):
                self.assertEqual(worker.process_one_task(project, "test")["status"], "failed")
            self.assertEqual(concurrent_engine.get(project, task["task_id"])["state"], "pending")

    def test_pause_after_durable_write_still_allows_task_completion(self):
        for level in ("project", "task"):
            with self.subTest(level=level), tempfile.TemporaryDirectory() as tmp:
                project = Path(tmp)
                task = concurrent_engine.submit(project, {"action": "plan"})
                scope = level + ":" + (tmp if level == "project" else task["task_id"])
                outline = project / "outline.md"

                def save_plan(_project, _task):
                    outline.write_text("final outline", encoding="utf-8")
                    concurrent_engine.commit_completed()
                    concurrent_engine.pause(project, scope)
                    return {"status": "planned"}

                result = worker.process_one_task(project, "test", executor=save_plan)
                self.assertEqual(result["status"], "completed", result)
                self.assertEqual(concurrent_engine.get(project, task["task_id"])["state"], "completed")
                self.assertEqual(outline.read_text(encoding="utf-8"), "final outline")

    def test_pause_before_commit_prevents_completion_and_holds_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task = concurrent_engine.submit(project, {"action": "plan"})
            identity = task["task_id"]
            concurrent_engine.submit(project, {"action": "noop"}, blocked_by=[identity])
            concurrent_engine.claim(project, "test")
            concurrent_engine.pause(project, "task:" + identity)
            with self.assertRaises(concurrent_engine.SchedulerError) as error:
                concurrent_engine.complete(project, identity, owner="test")
            self.assertEqual(error.exception.code, "task_paused")
            self.assertEqual(concurrent_engine.get(project, identity)["state"], "running")
            self.assertIsNone(concurrent_engine.claim(project, "other"))

    def test_expired_worker_cannot_record_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task = concurrent_engine.submit(project, {"action": "noop"})
            concurrent_engine.claim(project, "test")
            deadline = concurrent_engine.get(project, task["task_id"])["lease_expires"]
            with patch.object(concurrent_engine, "_now", return_value=deadline + 1):
                with self.assertRaises(concurrent_engine.SchedulerError):
                    concurrent_engine.complete(project, task["task_id"], owner="test")

    def test_second_retry_cannot_erase_a_new_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task_id = concurrent_engine.submit(project, {"action": "noop"})["task_id"]
            concurrent_engine.claim(project, "original")
            concurrent_engine.fail(project, task_id, owner="original", max_attempts=1)
            get = concurrent_engine.get
            failed = get(project, task_id)

            def race(*args):
                with patch.object(concurrent_engine, "get", get):
                    concurrent_engine.retry(project, task_id)
                    concurrent_engine.claim(project, "new-owner")
                return failed

            with patch.object(concurrent_engine, "get", side_effect=race):
                with self.assertRaises(concurrent_engine.SchedulerError):
                    concurrent_engine.retry(project, task_id)
            self.assertEqual(get(project, task_id)["lease_owner"], "new-owner")

    def test_amendment_release_sees_a_task_retried_before_taking_its_write_lock(self):
        from integration import workbench_db as wb

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            task = concurrent_engine.submit(project, {"action": "noop"})
            task_id = task["task_id"]
            concurrent_engine.claim(project, "test")
            concurrent_engine.begin_commit(project, task_id, "test")
            concurrent_engine.hold_for_amendment(project, "amendment", [task_id])
            concurrent_engine.fail(project, task_id, owner="test")
            self.assertEqual(concurrent_engine.get(project, task_id)["state"], "recovery_required")
            transaction = wb.write_tx
            retried = False

            @contextmanager
            def retry_first(book):
                nonlocal retried
                if not retried:
                    retried = True
                    self.assertEqual(concurrent_engine.retry(project, task_id)["state"], "held")
                with transaction(book) as db:
                    yield db

            with patch.object(wb, "write_tx", side_effect=retry_first):
                release = concurrent_engine.release_amendment(project, "amendment")
            self.assertEqual(release["released_task_ids"], [task_id])
            self.assertEqual(concurrent_engine.claim(project, "new-owner")["task_id"], task_id)


class PublicationRecoveryBoundaries(unittest.TestCase):
    def test_serial_coordinator_skips_corrupt_jobs_and_recovers_the_rest(self):
        from integration import serial_service

        valid = {"delivery_mode": "serial", "cycle": {"status": "running", "stage": "generation"}}
        invalid_retry = {"delivery_mode": "serial", "cycle": {"status": "failed", "recovery": {
            "automatic_retry": True, "next_retry_at": "bad timestamp"}}}
        missing_timezone = {"delivery_mode": "serial", "timezone": "Invalid/Fixture", "cycle": {"status": "continuing"}}
        jobs = {"non-object": ["corrupt"], "bad-retry": invalid_retry, "bad-zone": missing_timezone,
                "bad-cycle": {"delivery_mode": "serial", "cycle": ["corrupt"]}, "valid": valid}
        document = {"jobs": jobs}

        @contextmanager
        def transaction():
            yield document

        with tempfile.TemporaryDirectory() as temp, patch.object(scheduler, "SCHEDULER_PATH", Path(temp) / "jobs.json"), \
                patch.object(scheduler, "config_transaction", transaction):
            self.assertTrue(serial_service.recover_interrupted())
        self.assertEqual(valid["cycle"]["status"], "continuing")
        self.assertEqual(serial_service._next_eligible_job(document), "valid")

    def test_coordinator_respects_the_configured_scheduler_execution_lock(self):
        from integration import serial_service, writer_runner

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(scheduler, "SCHEDULER_PATH", root / "custom/jobs.json"), \
                    patch.object(serial_service.bridge, "RUNTIME_ROOT", root / "default-runtime"), \
                    patch.object(serial_service, "_pending_request", return_value={"state": "pending"}), \
                    patch.object(scheduler, "config_transaction") as transaction:
                with writer_runner.file_lock(scheduler._execution_lock_path()):
                    self.assertFalse(serial_service.apply_pending())
                    self.assertFalse(serial_service.recover_interrupted())
                transaction.assert_not_called()

    def test_serial_child_uses_the_selected_workspace_data(self):
        from integration import serial_service

        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp) / "integration_data" / "serial_service"
            data.mkdir(parents=True)
            with patch.object(serial_service, "DATA", data), \
                    patch.object(serial_service, "recover_interrupted"), \
                    patch.object(serial_service.subprocess, "Popen") as popen:
                popen.return_value.poll.return_value = 0
                popen.return_value.returncode = 0
                self.assertEqual(serial_service.run_child("fixture"), 0)
        env = popen.call_args.kwargs["env"]
        self.assertEqual(Path(env["NOVEL_HELPER_COST_DB"]), data.parent / "costs.sqlite3")
        self.assertEqual(Path(env["NOVEL_HELPER_AI_CONFIG"]), data.parent / "ai_config.json")

    def test_declines_legacy_recovery_for_other_cycle_types(self):
        from integration import recovery

        for fields in ({}, {"publication_mode": "draft_only"}, {"publication_mode": "platform_scheduled"},
                       {"cycle": {"status": "failed", "local_only": True, "current_chapter": 52}}):
            job = {"delivery_mode": "serial" if fields else "batch",
                   "cycle": {"status": "failed", "current_chapter": 52}, **fields}
            with self.subTest(job=job), patch.object(scheduler, "load_scheduler", return_value={"jobs": {"job": job}}), \
                    patch.object(recovery, "_queue_entry") as queue, patch.object(scheduler, "config_transaction") as mutate:
                result = recovery._recover_locked("job")
                self.assertEqual(result["status"], "unsupported_cycle")
                self.assertFalse(result["applied"])
                queue.assert_not_called()
                mutate.assert_not_called()

    def test_malformed_recovery_does_not_skip_other_jobs(self):
        from integration import recovery

        job = {"delivery_mode": "serial", "cycle": {"status": "failed", "current_chapter": 52}}
        broken = {**job, "cycle": {**job["cycle"], "recovery": ["corrupt"]}}
        document = {"settings": {"auto_schedule": True}, "jobs": {"broken": broken, "valid": job}}
        with patch.object(recovery, "recover", return_value={"applied": True}) as recover_job:
            self.assertEqual(recovery.reconcile_waiting(document), [{"applied": True}])
        recover_job.assert_called_once_with("valid", apply=True, automatic=True)

    def test_group_submit_rechecks_authorization_after_staging(self):
        from datetime import datetime, timezone
        from integration import ten_chapter_delivery as delivery

        scenarios = [
            (True, False, {"enabled": False}), (True, True, {"enabled": False}),
            (True, False, {"approval_mode": "confirm_24h"}),
            (True, False, {"publication_mode": "draft_only"}),
            (True, False, {"publication_mode": "platform_scheduled"}),
            (True, False, {"cycle": {"status": "continuing", "local_only": True}}),
            (True, False, {}), (False, True, {}),
            (False, True, {"approval_mode": "confirm_24h"}),
        ]
        for enabled, force, change in scenarios:
            with self.subTest(enabled=enabled, force=force, change=change), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                cycle = {"status": "continuing", "local_only": True, "publish_every": 10,
                         "target_ids": delivery.TARGET_IDS, "run_date": "2026-01-01", "slot": "2026-01-01@09:00"}
                job = {"project": str(root), "book": "fixture", "account": "sandbox", "delivery_mode": "serial",
                       "daily_time": "09:00", "enabled": enabled, "cycle": cycle.copy()}
                current = {**job, **change, "last_status": "running", "last_attempt_id": "same-attempt"}
                job.update(publication_mode="publish_now", platform="fanqie", timezone="Asia/Shanghai")
                queue = dict.fromkeys(range(51, 61))

                @contextmanager
                def transaction():
                    yield {"jobs": {"job": current}}

                with patch.object(scheduler, "config_transaction", transaction), \
                        patch.object(scheduler, "_write_run_record", return_value="run.json"), \
                        patch.object(scheduler, "_now_for_job", return_value=datetime(2026, 1, 1, tzinfo=timezone.utc)), \
                        patch.object(delivery, "_sources", return_value={}), \
                        patch.object(delivery, "_verified_archive_ids", side_effect=[set(), set(queue), set(queue)]), \
                        patch.object(delivery.writer, "reviewed_chapters", return_value={}), \
                        patch.object(delivery, "_sealed_51", return_value={}), \
                        patch.object(delivery, "_chapter_ready", return_value=True), \
                        patch.object(delivery, "_manifest_guard"), \
                        patch.object(delivery, "_queue_snapshot", return_value=(queue, [], {})), \
                        patch.object(delivery.bridge, "stage_project", return_value={}) as stage, \
                        patch.object(delivery.bridge, "validate_queue_origin"), \
                        patch.object(delivery, "_report", return_value={}), \
                        patch.object(delivery.bridge, "run_publish", return_value=0) as publish:
                    result = delivery.maybe_publish("job", job, cycle, {"attempt_id": "same-attempt"},
                                                    force=force)
                self.assertEqual(stage.call_count, 2)
                if change:
                    self.assertEqual(result.get("reason"), "publication_not_authorized", result)
                    self.assertEqual(current["cycle"], change.get("cycle", job["cycle"]))
                    self.assertEqual(current["last_status"], "blocked")
                    self.assertEqual(current["enabled"], change.get("enabled", enabled))
                    self.assertNotIn("batch_delivery", cycle)
                    publish.assert_not_called()
                else:
                    self.assertEqual(result["status"], "progress", result)
                    self.assertEqual(result["published_ids"], list(queue))
                    publish.assert_called_once()


class ResidentBoundaries(unittest.TestCase):
    def test_legacy_job_can_claim_before_normalized_defaults_are_persisted(self):
        from integration import bridge, draft_delivery

        for count in (0, 1):
            with self.subTest(chapters=count), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                project = make_project(tmp)
                job = {"project": str(project), "book": "fixture", "name": "legacy", "publication_mode": "draft_only"}
                with patch.object(scheduler, "SCHEDULER_PATH", base / "config/jobs.json"), \
                     patch.object(bridge, "RUNTIME_ROOT", base / "workspace/runtime"), \
                     patch.object(scheduler, "quota_for_date", return_value={"chapters_per_run": count}), \
                     patch.object(draft_delivery, "step", return_value={"status": "success"}) as dispatch:
                    scheduler.save_scheduler({"jobs": {"fixture": job}})
                    result = scheduler.run_once("fixture", draft_only=True)
                    live = scheduler.load_scheduler()["jobs"]["fixture"]
                if count:
                    self.assertEqual(result["status"], "success")
                    self.assertEqual(dispatch.call_args.args[1]["platform"], "fanqie")
                    self.assertEqual(live["last_status"], "running")
                else:
                    self.assertEqual(result["reason"], "inactive_slot")
                    dispatch.assert_not_called()
                self.assertNotIn("platform", live)

    def test_scheduler_rechecks_settings_after_locking_the_project(self):
        from integration import bridge, writer_runner

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = make_project(tmp)
            job = {"project": str(project), "publication_mode": "draft_only"}
            original_lock = writer_runner.file_lock

            for changes, status in (({"enabled": False}, "disabled"),
                                    ({"project": str(base / "different")}, "busy")):
                @contextmanager
                def edit_at_lock(path, *args, **kwargs):
                    with original_lock(path, *args, **kwargs) as handle:
                        if path.name == "scheduler-run.lock":
                            with scheduler.config_transaction() as live:
                                live["jobs"]["fixture"].update(changes)
                        yield handle

                with self.subTest(changes=changes), \
                     patch.object(scheduler, "SCHEDULER_PATH", base / "config/jobs.json"), \
                     patch.object(bridge, "RUNTIME_ROOT", base / "workspace/runtime"), \
                     patch.object(writer_runner, "file_lock", side_effect=edit_at_lock), \
                     patch.object(scheduler, "_run_once_locked") as dispatch:
                    scheduler.save_scheduler({**scheduler.load_scheduler(), "jobs": {"fixture": dict(job)}})
                    result = scheduler.run_once("fixture", draft_only=True)
                    self.assertEqual(result["status"], status)
                    dispatch.assert_not_called()

    def test_scheduler_claim_does_not_write_to_changed_job(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(scheduler, "SCHEDULER_PATH", Path(tmp) / "jobs.json"):
            original = {"enabled": True, "project": str(Path(tmp) / "first")}
            current = {**original, "project": str(Path(tmp) / "second")}
            scheduler.save_scheduler({"jobs": {"fixture": current}})
            revision = scheduler.load_scheduler()["revision"]
            self.assertFalse(scheduler._update_run("fixture", {"last_status": "running"}, expected_job=original))
            data = scheduler.load_scheduler()
            self.assertEqual(data["revision"], revision)
            self.assertEqual(data["jobs"]["fixture"], current)

    def test_custom_schedule_draft_and_platform_runs_respect_workspace_upgrade_lock(self):
        from integration import bridge, writer_runner

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = make_project(tmp)
            runtime = root / "workspace" / "runtime"
            for mode in ("draft_only", "platform_scheduled", "publish_now"):
                job = {"project": str(project), "book": "fixture", "publication_mode": mode}
                with self.subTest(mode=mode), patch.object(scheduler, "SCHEDULER_PATH", root / "custom/jobs.json"), \
                        patch.object(bridge, "RUNTIME_ROOT", runtime), \
                        patch.object(scheduler, "load_scheduler", return_value={"jobs": {"job": job}}), \
                        patch.object(scheduler, "_run_once_locked") as run:
                    with writer_runner.file_lock(runtime / "scheduler-execution.lock"):
                        self.assertEqual(scheduler.run_once("job")["status"], "busy")
                    run.assert_not_called()

    def test_custom_schedule_normalizes_path_before_acquiring_both_locks(self):
        from integration import bridge, writer_runner

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = make_project(tmp)
            runtime = root / "workspace" / "runtime"
            job = {"project": f"  ~/{project.name}  ", "publication_mode": "draft_only"}
            with patch.dict("os.environ", {"HOME": tmp, "USERPROFILE": tmp}), \
                 patch.object(scheduler, "SCHEDULER_PATH", root / "custom/jobs.json"), \
                 patch.object(bridge, "RUNTIME_ROOT", runtime), \
                 patch.object(scheduler, "load_scheduler", return_value={"jobs": {"job": job}}), \
                 patch.object(scheduler, "_run_once_locked", return_value={"status": "success"}) as dispatch:
                for lock in (runtime / "scheduler-execution.lock",
                             project / ".webnovel" / "scheduler-run.lock"):
                    with self.subTest(lock=lock), writer_runner.file_lock(lock):
                        self.assertEqual(scheduler.run_once("job", draft_only=True)["status"], "busy")
                dispatch.assert_not_called()
                self.assertEqual(scheduler.run_once("job", draft_only=True)["status"], "success")
                dispatch.assert_called_once()

    def test_backup_excludes_unlisted_databases_and_refuses_failed_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "volume"
            outside = root / "unlisted" / "other.sqlite3"
            outside.parent.mkdir(parents=True)
            with sqlite3.connect(outside) as db:
                db.execute("CREATE TABLE sample(id INTEGER)")
            db.close()
            dest = Path(tmp) / "backup"
            with patch.object(resident_service, "_reconcile_resident_versions",
                              return_value=[{"book": "sample", "problems": ["missing version"]}]):
                result = resident_service.backup(root, dest)
            self.assertFalse(result["ok"])
            self.assertFalse((dest / "unlisted" / "other.sqlite3").exists())
            with self.assertRaisesRegex(ValueError, "不一致"):
                resident_service.restore(root, dest)

    def test_resident_and_manual_runners_share_a_custom_schedule_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            schedule = Path(tmp) / "custom" / "schedule.json"

            def execute(job_id, force=False, *, draft_only=False, scheduler_data=None):
                return scheduler.run_once(job_id, draft_only=True)

            with patch.object(scheduler, "SCHEDULER_PATH", schedule), \
                 patch.object(scheduler, "load_scheduler", return_value={"jobs": {}}), \
                 patch.object(scheduler, "_run_once_locked", side_effect=execute):
                result = scheduler.run_once("job")
            self.assertEqual(result["status"], "busy")

    def test_cannot_remove_job_mid_execution_with_custom_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            schedule = Path(tmp) / "custom" / "schedule.json"

            def execute(job_id, force=False, *, draft_only=False, scheduler_data=None):
                with ThreadPoolExecutor(max_workers=1) as threads:
                    with self.assertRaisesRegex(RuntimeError, "已有任务正在运行"):
                        threads.submit(scheduler.remove_job, job_id).result(timeout=5)
                return {"status": "success"}

            with patch.object(scheduler, "SCHEDULER_PATH", schedule), \
                 patch.object(scheduler, "_run_once_locked", side_effect=execute):
                self.assertEqual(scheduler.run_once("job", draft_only=True)["status"], "success")

    def test_distinct_schedule_files_cannot_reserve_the_same_projects_next_chapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "novel"
            project.mkdir()
            job = {"project": str(project), "publication_mode": "draft_only"}

            def execute(job_id, force=False, *, draft_only=False, scheduler_data=None):
                self.assertEqual(job_id, "resident")
                with ThreadPoolExecutor(max_workers=1) as threads:
                    result = threads.submit(scheduler.run_once, "manual").result(timeout=5)
                self.assertEqual(result["status"], "busy")
                return {"status": "success"}

            with patch.object(scheduler, "_execution_lock_path", side_effect=[
                base / "resident" / "execution.lock", base / "manual" / "execution.lock",
            ]), patch.object(scheduler, "load_scheduler", return_value={"jobs": {"resident": job, "manual": job}}), \
                    patch.object(scheduler, "_run_once_locked", side_effect=execute):
                self.assertEqual(scheduler.run_once("resident", draft_only=True)["status"], "success")

    def test_model_configuration_is_scoped_to_resident_data_volume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict("os.environ", {"NOVEL_HELPER_AI_CONFIG": ""}), model_roles.config_root(root):
                self.assertEqual(model_roles.config_path(), root / "integration_data" / "ai_config.json")
