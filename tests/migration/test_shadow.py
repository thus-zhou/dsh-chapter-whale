import json
import os
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.migration.support import assert_owner_only
from tests.migration.support import confirm_external_roots, fixture, shadow_counts, shadow_generation

from cw_migrate import inventory, shadow
from cw_migrate.shadow import ShadowError, read_current, run_shadow, write_current


def _book_db(destination: Path, book_id: str) -> sqlite3.Connection:
    return sqlite3.connect(str(shadow_generation(destination) / "books" / book_id / "book.sqlite3"))


def _workspace_db(destination: Path) -> sqlite3.Connection:
    return sqlite3.connect(str(shadow_generation(destination) / "workspace.sqlite3"))


def _book_id_for(destination: Path, source_path: Path) -> str:
    conn = _workspace_db(destination)
    try:
        row = conn.execute("SELECT book_id FROM books WHERE root=?", (str(source_path),)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise AssertionError(f"book not migrated: {source_path}")
    return row[0]


class ShadowImportTests(unittest.TestCase):
    def test_chapters_preserve_raw_bytes_bom_and_crlf(self):
        with fixture("0.7.2") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                result, _detail = run_shadow(built.workspace, destination)
                self.assertEqual("shadow-complete", result["state"], result["unresolved"])
                book_id = _book_id_for(destination, built.books[0].path)
                db = _book_db(destination, book_id)
                try:
                    rows = {
                        row[0]: row
                        for row in db.execute(
                            "SELECT rel_path, sha256, object_path, length, bom, crlf FROM chapters ORDER BY rel_path"
                        )
                    }
                finally:
                    db.close()
                self.assertEqual(2, len(rows))
                first = rows["正文/第1章 星门初开.md"]
                second = rows["正文/第2章 风从海底来.md"]
                self.assertEqual(0, first[4])
                self.assertEqual(1, second[4])
                self.assertEqual(1, second[5])
                source = built.books[0].path / "正文" / "第2章 风从海底来.md"
                object_path = shadow_generation(destination) / second[2]
                self.assertEqual(source.read_bytes(), object_path.read_bytes())
                self.assertTrue(source.read_bytes().startswith(b"\xef\xbb\xbf"))
                self.assertIn(b"\r\n", source.read_bytes())

    def test_both_setting_directories_are_kept_side_by_side(self):
        with fixture("0.7.3") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                book_id = _book_id_for(destination, built.books[0].path)
                db = _book_db(destination, book_id)
                try:
                    rows = list(
                        db.execute(
                            "SELECT kind, rel_path, sha256 FROM resources WHERE rel_path IN ('设定/主角.md','设定集/主角.md') ORDER BY kind"
                        )
                    )
                finally:
                    db.close()
                self.assertEqual(2, len(rows))
                self.assertEqual({"setting", "setting_collection"}, {row[0] for row in rows})
                self.assertNotEqual(rows[0][2], rows[1][2])

    def test_outline_and_fact_provenance(self):
        with fixture("0.7.4") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                book_id = _book_id_for(destination, built.books[0].path)
                db = _book_db(destination, book_id)
                try:
                    resources = list(db.execute("SELECT kind, rel_path FROM resources"))
                    facts = list(db.execute("SELECT kind, provenance, staged FROM facts"))
                finally:
                    db.close()
                self.assertIn(("outline", "大纲/第一卷 星门.md"), resources)
                self.assertTrue(any(kind == "entity" for kind, _, _ in facts))
                self.assertTrue(any(kind == "character" for kind, _, _ in facts))
                self.assertTrue(all(provenance.startswith(".webnovel/") for _, provenance, _ in facts))
                self.assertTrue(all(staged == 1 for _, _, staged in facts))

    def test_scheduler_jobs_are_imported_but_never_runnable(self):
        with fixture("0.7.5") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                conn = _workspace_db(destination)
                try:
                    rows = list(conn.execute("SELECT job_id, enabled, runnable, schedule_json FROM jobs ORDER BY job_id"))
                finally:
                    conn.close()
                self.assertEqual(2, len(rows))
                for _job_id, _enabled, runnable, _payload in rows:
                    self.assertEqual(0, runnable)
                enabled = [json.loads(row[3]) for row in rows if row[1] == 1]
                self.assertEqual(1, len(enabled))
                self.assertEqual(0, enabled[0]["max_revisions"])

    def test_accounts_are_copied_as_ciphertext_only(self):
        with fixture("0.8.0") as built:
            source = built.workspace / "accounts" / "acc-main" / "state.json"
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                conn = _workspace_db(destination)
                try:
                    row = conn.execute("SELECT account_id, cipher_sha256, length, object_path FROM accounts").fetchone()
                finally:
                    conn.close()
                self.assertEqual("acc-main", row[0])
                self.assertEqual(len(source.read_bytes()), row[2])
                self.assertEqual(source.read_bytes(), (shadow_generation(destination) / row[3]).read_bytes())

    def test_costs_keep_unattributed_rows_and_wal_only_rows(self):
        with fixture("0.7.5") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                conn = _workspace_db(destination)
                try:
                    rows = list(conn.execute("SELECT book_id, table_name, attributed, payload_json FROM costs"))
                finally:
                    conn.close()
                self.assertGreaterEqual(len(rows), 4)
                self.assertTrue(any(row[0] is None and row[2] == 0 for row in rows))
                self.assertTrue(any("cost-wal-only" in row[3] for row in rows))
                self.assertTrue(any(row[0] is not None and row[2] == 1 for row in rows))

    def test_publication_receipts_are_imported(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                conn = _workspace_db(destination)
                try:
                    kinds = {row[0] for row in conn.execute("SELECT kind FROM publication_receipts")}
                finally:
                    conn.close()
                self.assertIn("report", kinds)
                self.assertIn("manifest", kinds)
                self.assertIn("platform_binding", kinds)

    def test_08_drafts_and_annotations_are_imported(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                book_id = _book_id_for(destination, built.books[0].path)
                db = _book_db(destination, book_id)
                try:
                    draft = db.execute("SELECT content, title FROM drafts").fetchone()
                    annotation = db.execute("SELECT instruction, status FROM annotations").fetchone()
                finally:
                    db.close()
                self.assertIn("作者尚未提交的草稿", draft[0])
                self.assertEqual("open", annotation[1])
                self.assertIn("海面", annotation[0])

    def test_rerun_is_idempotent(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                first = shadow_counts(destination)
                result, _detail = run_shadow(built.workspace, destination)
                second = shadow_counts(destination)
                self.assertEqual("shadow-complete", result["state"])
                self.assertEqual(first, second)

    def test_generation_pointer_points_at_g1(self):
        with fixture("0.7.4") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                pointer = read_current(destination)
                self.assertEqual("G1", pointer["generation"])
                self.assertTrue(pointer["migrationId"].startswith("migrate_"))
                self.assertTrue(pointer["fence"])
                self.assertEqual(len(built.books), len(pointer["books"]))
                for row in pointer["books"]:
                    self.assertTrue(
                        (shadow_generation(destination) / row["database"]).is_file(),
                        row,
                    )

    def test_pointer_switch_is_atomic_and_leaves_old_generation(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                old_pointer = read_current(destination)
                payload = write_current(
                    destination,
                    generation="G2",
                    migration_id=old_pointer["migrationId"],
                    workspace_id=old_pointer["workspaceId"],
                    books=old_pointer["books"],
                    fence="fence-test",
                )
                self.assertEqual("G2", payload["generation"])
                self.assertEqual("G2", read_current(destination)["generation"])
                self.assertTrue((shadow_generation(destination) / "workspace.sqlite3").is_file())
                self.assertFalse((destination / ".chapterwhale" / "current.json.tmp").exists())


class ShadowGuardTests(unittest.TestCase):
    def test_empty_workspace_is_refused_before_any_pointer(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "empty"
            workspace.mkdir()
            destination = Path(tmp) / "shadow"
            result, _detail = run_shadow(workspace, destination)
            self.assertEqual("failed", result["state"])
            codes = [row["code"] for row in result["unresolved"]]
            self.assertIn("no_books", codes)
            self.assertFalse((destination / ".chapterwhale" / "current.json").exists())
            self.assertFalse((destination / ".chapterwhale" / "generations").exists())

    def test_root_level_chapters_are_refused_with_a_named_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "root-layout"
            (workspace / "正文").mkdir(parents=True)
            (workspace / "正文" / "0001 第一章.md").write_text("# 第一章\n\n根级正文。\n", encoding="utf-8")
            (workspace / "大纲").mkdir()
            (workspace / "大纲" / "第一卷.md").write_text("# 第一卷\n", encoding="utf-8")
            destination = Path(tmp) / "shadow"
            result, _detail = run_shadow(workspace, destination)
            self.assertEqual("failed", result["state"])
            codes = [row["code"] for row in result["unresolved"]]
            self.assertIn("root_chapters_unsupported", codes)
            self.assertFalse((destination / ".chapterwhale" / "current.json").exists())

    def test_hard_problem_blocks_shadow_even_when_one_book_is_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            db_path = workspace / "integration_data" / "manager.sqlite3"
            db_path.parent.mkdir(parents=True)
            conn = sqlite3.connect(str(db_path))
            try:
                conn.execute("CREATE TABLE projects (id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL)")
                conn.execute("INSERT INTO projects VALUES ('gone', ?)", (str(Path(tmp) / "missing"),))
                conn.commit()
            finally:
                conn.close()
            destination = Path(tmp) / "shadow"
            result, _detail = run_shadow(workspace, destination)
            self.assertEqual("failed", result["state"])
            self.assertIn("book_root_missing", [row["code"] for row in result["unresolved"]])
            self.assertFalse((destination / ".chapterwhale" / "current.json").exists())

    def test_allow_empty_is_explicit_and_writes_an_empty_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "empty"
            workspace.mkdir()
            destination = Path(tmp) / "shadow"
            result, _detail = run_shadow(workspace, destination, allow_empty=True)
            self.assertEqual("shadow-complete", result["state"], result["unresolved"])
            pointer = read_current(destination)
            self.assertEqual([], pointer["books"])
            self.assertTrue((shadow_generation(destination) / "workspace.sqlite3").is_file())
            self.assertTrue((shadow_generation(destination) / "books").is_dir())

    def test_manifest_books_list_is_recorded_not_crashing(self):
        with fixture("0.8.0") as built:
            manifest_path = built.workspace / "integration_data" / "manifest.json"
            manifest_path.write_text(
                json.dumps({"books": [{"account": "a", "project": str(built.books[0].path)}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                result, _detail = run_shadow(built.workspace, destination)
                self.assertEqual("shadow-partial", result["state"], result["unresolved"])
                conn = _workspace_db(destination)
                try:
                    codes = {row[0] for row in conn.execute("SELECT code FROM unresolved")}
                finally:
                    conn.close()
                self.assertIn("manifest_books_not_object", codes)
                self.assertIn(
                    "manifest_books_not_object",
                    [row["code"] for row in result["unresolved"]],
                )
                # A retry must still be idempotent, not stuck in 'running'.
                second, _ = run_shadow(built.workspace, destination)
                self.assertEqual("shadow-partial", second["state"], second["unresolved"])

    def test_account_object_is_owner_only(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                run_shadow(built.workspace, destination)
                conn = _workspace_db(destination)
                try:
                    row = conn.execute("SELECT account_id, object_path FROM accounts").fetchone()
                finally:
                    conn.close()
                self.assertIsNotNone(row)
                object_path = shadow_generation(destination) / row[1]
                assert_owner_only(self, object_path)


class ShadowInterruptionTests(unittest.TestCase):
    def _run_with_interrupt(self, tag: str, point: str):
        temporary = tempfile.TemporaryDirectory()
        built = __import__("tests.fixtures.make_legacy", fromlist=["build_fixture"]).build_fixture(
            tag, Path(temporary.name) / "fixture"
        )
        confirm_external_roots(built)
        destination = Path(temporary.name) / "shadow"
        os.environ["CW_MIGRATE_INTERRUPT_AT"] = point
        try:
            with self.assertRaises(shadow.MigrationInterrupted):
                run_shadow(built.workspace, destination)
        finally:
            os.environ.pop("CW_MIGRATE_INTERRUPT_AT", None)
        result, _detail = run_shadow(built.workspace, destination)
        self.assertEqual("shadow-complete", result["state"], result["unresolved"])
        first = shadow_counts(destination)
        result_again, _ = run_shadow(built.workspace, destination)
        self.assertEqual("shadow-complete", result_again["state"])
        self.assertEqual(first, shadow_counts(destination))
        pointer = read_current(destination)
        self.assertEqual("G1", pointer["generation"])
        built.close()
        temporary.cleanup()

    def test_each_checkpoint_resumes_without_duplicates(self):
        for point in ("files_half", "book_complete", "pointer_before", "pointer_after"):
            with self.subTest(point=point):
                self._run_with_interrupt("0.8.0", point)

    def test_source_change_before_pointer_aborts(self):
        with fixture("0.7.4") as built:
            original = inventory.build_plan
            calls = []

            def fake_plan(workspace, **kwargs):
                plan = original(workspace, **kwargs)
                calls.append(plan)
                if len(calls) == 2:
                    plan.source_signature = "changed-signature"
                return plan

            with tempfile.TemporaryDirectory() as tmp:
                with mock.patch("cw_migrate.shadow.inventory.build_plan", side_effect=fake_plan):
                    with self.assertRaises(ShadowError) as context:
                        run_shadow(built.workspace, Path(tmp) / "shadow")
                self.assertIn("source changed", str(context.exception))
                self.assertFalse((Path(tmp) / "shadow" / ".chapterwhale" / "current.json").exists())


if __name__ == "__main__":
    unittest.main()
