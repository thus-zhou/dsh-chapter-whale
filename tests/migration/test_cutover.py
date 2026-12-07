import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from cw_core.errors import Conflict, Invalid  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.timeutil import iso_utc  # noqa: E402
from cw_migrate.cutover import (  # noqa: E402
    GenerationManager,
    export_legacy_copy,
    generation_layout,
    resolve_generation,
)


def _canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _write_verify_marker(root: Path, source: str = "test-source", state: str = "verified") -> None:
    manifest = {
        "schema": 1,
        "kind": "shadow",
        "generation": root.name,
        "sourceSignature": source,
        "books": {},
    }
    manifest_bytes = _canonical(manifest)
    (root / "shadow-manifest.json").write_bytes(manifest_bytes)
    database = (root / "workspace.sqlite3").read_bytes()
    marker = {
        "schema": 1,
        "state": state,
        "generation": root.name,
        "sourceSignature": source,
        "shadowManifestSha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "workspaceDbSha256": hashlib.sha256(database).hexdigest(),
        "verifiedUtc": iso_utc(),
    }
    (root / "verify.json").write_text(json.dumps(marker), encoding="utf-8")


class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.clock = FixedClock()
        self.manager = GenerationManager(self.ws, self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def _generation(self, name: str, chapter: str = "正文"):
        gen = self.manager.prepare(name)
        (gen.root / "workspace.sqlite3").write_bytes(b"sqlite-placeholder")
        (gen.root / "books" / "bk_1" / "正文").mkdir(parents=True)
        (gen.root / "books" / "bk_1" / "正文" / "0001.md").write_bytes(chapter.encode("utf-8"))
        _write_verify_marker(gen.root)
        return gen

    def _generation_with_db(self, name: str, chapters) -> object:
        """Create a generation whose book database really has chapters."""

        gen = self.manager.prepare(name)
        (gen.root / "workspace.sqlite3").write_bytes(b"sqlite-placeholder")
        book_dir = gen.root / "books" / "bk_1"
        (book_dir / "正文").mkdir(parents=True)
        (book_dir / "正文" / "0001.md").write_text("visible file", encoding="utf-8")
        conn = sqlite3.connect(str(book_dir / "book.sqlite3"))
        try:
            conn.execute(
                "CREATE TABLE chapters (book_id TEXT, chapter_number INTEGER, rel_path TEXT, source_path TEXT, "
                "version INTEGER, title TEXT, sha256 TEXT, object_path TEXT, length INTEGER)"
            )
            for number, title, text in chapters:
                raw = text.encode("utf-8")
                digest = hashlib.sha256(raw).hexdigest()
                relative = f"objects/{digest[:2]}/{digest}"
                object_path = gen.root / relative
                object_path.parent.mkdir(parents=True, exist_ok=True)
                object_path.write_bytes(raw)
                conn.execute(
                    "INSERT INTO chapters(book_id, chapter_number, rel_path, source_path, version, title, sha256, object_path, length) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        "bk_1",
                        number,
                        f"正文/{number:04d} {title}.md",
                        str(book_dir / "正文" / f"{number:04d} {title}.md"),
                        1,
                        title,
                        digest,
                        relative,
                        len(raw),
                    ),
                )
            conn.commit()
        finally:
            conn.close()
        _write_verify_marker(gen.root)
        return gen

    def _append_chapter(self, gen, number: int, title: str, text: str) -> None:
        raw = text.encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        relative = f"objects/{digest[:2]}/{digest}"
        object_path = gen.root / relative
        object_path.parent.mkdir(parents=True, exist_ok=True)
        object_path.write_bytes(raw)
        conn = sqlite3.connect(str(gen.root / "books" / "bk_1" / "book.sqlite3"))
        try:
            conn.execute(
                "INSERT INTO chapters(book_id, chapter_number, rel_path, source_path, version, title, sha256, object_path, length) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    "bk_1",
                    number,
                    f"正文/{number:04d} {title}.md",
                    "",
                    1,
                    title,
                    digest,
                    relative,
                    len(raw),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def test_atomic_switch_and_fence(self):
        self._generation("G1")
        self._generation("G2")
        first = self.manager.switch("G1")
        self.assertEqual(1, first["fence"])
        second = self.manager.switch("G2", expected_fence=1)
        self.assertEqual(2, second["fence"])
        self.assertEqual("G1", second["previous"])
        with self.assertRaises(Conflict):
            self.manager.switch("G1", expected_fence=1)
        with self.assertRaises(Conflict):
            self.manager.assert_writable("G1", 2)
        self.manager.assert_writable("G2", 2)

    def test_unverified_generation_cannot_switch(self):
        gen = self.manager.prepare("G1")
        (gen.root / "workspace.sqlite3").write_bytes(b"x")
        (gen.root / "books").mkdir()
        with self.assertRaises(Exception):
            self.manager.switch("G1")

    def test_verify_marker_is_bound_to_generation_content(self):
        gen = self._generation("G1")
        self.assertTrue(self.manager.verify_ready("G1")["ready"])
        with (gen.root / "workspace.sqlite3").open("ab") as handle:
            handle.write(b"tamper")
        with self.assertRaises(Invalid) as context:
            self.manager.verify_ready("G1")
        self.assertIn("verify.json:workspaceDbSha256", context.exception.details["missing"])

    def test_state_only_verify_marker_is_rejected(self):
        gen = self.manager.prepare("G1")
        (gen.root / "workspace.sqlite3").write_bytes(b"sqlite-placeholder")
        (gen.root / "books" / "bk_1").mkdir(parents=True)
        (gen.root / "verify.json").write_text(json.dumps({"state": "verified"}), encoding="utf-8")
        with self.assertRaises(Invalid) as context:
            self.manager.verify_ready("G1")
        missing = context.exception.details["missing"]
        self.assertIn("verify.json:sourceSignature", missing)
        self.assertIn("verify.json:workspaceDbSha256", missing)

    def test_generation_ids_cannot_escape_or_use_windows_separators(self):
        for bad in ("..\\..\\evil", "a:b", "../evil", ".", "..", "", "x" * 65, "a/b"):
            with self.subTest(generation=bad):
                with self.assertRaises(Invalid):
                    self.manager.prepare(bad)

    def test_layout_is_the_single_chapterwhale_tree(self):
        generations, pointer = generation_layout(self.ws)
        self.assertEqual(self.ws / ".chapterwhale" / "generations", generations)
        self.assertEqual(self.ws / ".chapterwhale" / "current.json", pointer)
        self._generation("G1")
        self.manager.switch("G1")
        resolved = resolve_generation(self.ws)
        self.assertEqual("G1", resolved.generation_id)
        self.assertEqual(generations / "G1", resolved.root)
        self.assertEqual("G1", self.manager.resolve().generation_id)

    def test_rollback_preserves_changed_outline_facts_and_workspace_rows(self):
        self._generation("G1")
        gen = self._generation("G2")
        for name in ("G1", "G2"):
            root = resolve_generation(self.ws, name).root
            dbpath = root / "workspace.sqlite3"
            dbpath.unlink()  # replace the fixture's placeholder with a real database
            for path, table in [(dbpath, "jobs"), (root / "books/bk_1/book.sqlite3", "facts")]:
                conn = sqlite3.connect(path)
                try:
                    conn.execute(f"CREATE TABLE {table}(value TEXT)")
                    conn.execute(f"INSERT INTO {table} VALUES (?)", (name,))
                    conn.commit()
                finally:
                    conn.close()
            _write_verify_marker(root)
        self.manager.switch("G1")
        self.manager.switch("G2")
        outline = gen.root / "books/bk_1/大纲/outline.md"
        outline.parent.mkdir()
        outline.write_text("changed", encoding="utf-8")
        with self.assertRaises(Conflict) as caught:
            self.manager.rollback(export_unmerged=True)
        self.assertCountEqual(["workspace.sqlite3:jobs", "books/bk_1/book.sqlite3:facts",
                               "books/bk_1/大纲/outline.md"], caught.exception.details["unmergedState"])
        self.assertEqual("G2", self.manager.require_current()["generation"])

    def test_rollback_returns_previous_generation(self):
        self._generation("G1")
        self._generation("G2")
        self.manager.switch("G1")
        self.manager.switch("G2")
        rolled = self.manager.rollback()
        self.assertEqual("G1", rolled["generation"])
        self.assertEqual("G2", rolled["previous"])
        self.assertEqual(3, rolled["fence"])

    def test_rollback_refuses_to_abandon_unmerged_chapters(self):
        gen0 = self._generation_with_db("G1", [(1, "第一章", "第一章正文")])
        gen1 = self._generation_with_db("G2", [(1, "第一章", "第一章正文")])
        self.manager.switch("G1")
        self.manager.switch("G2")
        self._append_chapter(gen1, 2, "第二章", "切换之后写的新章节")
        with self.assertRaises(Conflict) as context:
            self.manager.rollback()
        self.assertIn("unmergedChapters", context.exception.details)
        unmerged = context.exception.details["unmergedChapters"]
        self.assertEqual(1, len(unmerged))
        self.assertEqual("第二章", unmerged[0]["title"])
        self.assertEqual("new", unmerged[0]["status"])
        # The pointer must not move on a refused rollback.
        self.assertEqual("G2", self.manager.current()["generation"])

    def test_rollback_can_export_unmerged_chapters_before_switching_back(self):
        gen0 = self._generation_with_db("G1", [(1, "第一章", "第一章正文")])
        gen1 = self._generation_with_db("G2", [(1, "第一章", "第一章正文")])
        self.manager.switch("G1")
        self.manager.switch("G2")
        self._append_chapter(gen1, 2, "第二章", "切换之后写的新章节")
        rolled = self.manager.rollback(export_unmerged=True)
        self.assertEqual("G1", rolled["generation"])
        history = rolled["history"][-1]
        receipt = history["export"]
        self.assertEqual("rollback-export", receipt["kind"])
        exported = [row for row in receipt["files"] if row.get("exported")]
        self.assertEqual(1, len(exported))
        self.assertEqual("切换之后写的新章节", Path(exported[0]["path"]).read_text(encoding="utf-8"))
        self.assertTrue(gen0.root.is_dir())

    def test_generation_modified_after_verify_is_rejected(self):
        gen = self._generation("G1")
        chapter = gen.root / "books" / "bk_1" / "正文" / "0001.md"
        future = chapter.stat().st_mtime + 60
        import os as _os

        _os.utime(chapter, (future, future))
        with self.assertRaises(Invalid) as context:
            self.manager.verify_ready("G1")
        self.assertIn("verify.json:stale", context.exception.details["missing"])

    def test_switch_points_writers_at_the_new_generation(self):
        gen = self._generation_with_db("G1", [(1, "第一章", "第一章正文")])
        switched = self.manager.switch("G1")
        resolved = self.manager.resolve()
        self.assertEqual(gen.root, resolved.root)
        self.assertEqual("G1", self.manager.current()["generation"])
        self.manager.assert_writable("G1", switched["fence"])
        with self.assertRaises(Conflict):
            self.manager.assert_writable("G2", switched["fence"])

    def test_rollback_detects_visible_file_only_chapter_writes(self):
        self._generation("G1", chapter="第一章正文")
        gen2 = self._generation("G2", chapter="第一章正文")
        self.manager.switch("G1")
        self.manager.switch("G2")
        (gen2.root / "books" / "bk_1" / "正文" / "0002.md").write_text(
            "只在文件树里写的新章", encoding="utf-8"
        )
        with self.assertRaises(Conflict) as context:
            self.manager.rollback()
        rows = context.exception.details["unmergedChapters"]
        self.assertEqual(1, len(rows))
        self.assertEqual("正文/0002.md", rows[0]["relPath"])
        self.assertEqual("new", rows[0]["status"])

    def test_export_legacy_copy_preserves_chapter_bytes(self):
        gen = self._generation("G1", chapter="第一稿\r\n第二行")
        out = Path(self.tmp.name) / "legacy-export"
        report = export_legacy_copy(gen.root, out, clock=self.clock)
        self.assertIn("bk_1/正文", report["copied"])
        exported = (out / "bk_1" / "正文" / "0001.md").read_bytes()
        self.assertEqual("第一稿\r\n第二行".encode("utf-8"), exported)


if __name__ == "__main__":
    unittest.main()
