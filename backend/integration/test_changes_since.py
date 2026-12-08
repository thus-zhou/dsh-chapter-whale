"""Rewind preview: which chapters changed after a moment (offline)."""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from integration import chapter_versions, version_history


class ChangesSinceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "book"
        (self.project / "正文").mkdir(parents=True)
        (self.project / ".webnovel").mkdir()
        chapter_versions.write_chapter(self.project, 1, "第一章旧稿。\n", op_id="c1-a", title="开端", allow_new=True)
        chapter_versions.write_chapter(self.project, 2, "第二章旧稿。\n", op_id="c2-a", title="雨夜", allow_new=True)
        time.sleep(0.01)
        self.at = datetime.now(timezone.utc).isoformat()
        time.sleep(0.01)

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        return {row["chapter"]: row for row in version_history.changes_since(self.project, self.at)["chapters"]}

    def test_untouched_book_has_nothing_to_undo(self):
        self.assertEqual({}, self.rows())

    def test_rewritten_chapter_goes_back_and_new_tail_goes_to_trash(self):
        before = chapter_versions.current_version(self.project, 1)
        chapter_versions.write_chapter(self.project, 1, "第一章新稿。\n", op_id="c1-b", title="开端")
        chapter_versions.write_chapter(self.project, 3, "第三章。\n", op_id="c3-a", title="新章", allow_new=True)
        chapter_versions.write_chapter(self.project, 4, "第四章。\n", op_id="c4-a", title="再新", allow_new=True)
        rows = self.rows()
        self.assertEqual({1, 3, 4}, set(rows))
        self.assertEqual(("restore", before["version_id"], None), (rows[1]["action"], rows[1]["to_version"], rows[1]["blocked"]))
        self.assertEqual(("trash", None), (rows[3]["action"], rows[3]["blocked"]))
        self.assertEqual(("trash", None), (rows[4]["action"], rows[4]["blocked"]))
        self.assertIsNone(rows[1]["conflict"])

    def test_restored_back_to_the_same_text_counts_as_unchanged(self):
        before = chapter_versions.current_version(self.project, 1)
        chapter_versions.write_chapter(self.project, 1, "第一章新稿。\n", op_id="c1-b", title="开端")
        version_history.restore(self.project, 1, before["version_id"])
        self.assertNotIn(1, self.rows())

    def test_author_edit_is_a_conflict_and_published_chapter_is_blocked(self):
        chapter_versions.write_chapter(self.project, 1, "作者手改。\n", op_id="c1-m", title="开端", source="author_edit")
        chapter_versions.write_chapter(self.project, 2, "第二章新稿。\n", op_id="c2-b", title="雨夜")
        receipts = {"2": {"published_sha256": chapter_versions.current_version(self.project, 2)["sha256"]}}
        (self.project / ".webnovel" / "writer_receipts.json").write_text(json.dumps(receipts), encoding="utf-8")
        rows = self.rows()
        self.assertEqual("author_edit", rows[1]["conflict"])
        self.assertEqual("published", rows[2]["blocked"])

    def test_new_chapter_followed_by_an_old_one_cannot_be_trashed(self):
        chapter_versions.write_chapter(self.project, 3, "第三章。\n", op_id="c3-a", title="新章", allow_new=True)
        receipts = {"3": {"published_sha256": chapter_versions.current_version(self.project, 3)["sha256"]}}
        (self.project / ".webnovel" / "writer_receipts.json").write_text(json.dumps(receipts), encoding="utf-8")
        chapter_versions.write_chapter(self.project, 4, "第四章。\n", op_id="c4-a", title="再新", allow_new=True)
        rows = self.rows()
        self.assertEqual("published", rows[3]["blocked"])
        self.assertIsNone(rows[4]["blocked"])

    def test_bad_moment_is_refused(self):
        with self.assertRaises(ValueError):
            version_history.changes_since(self.project, "yesterday")


if __name__ == "__main__":
    unittest.main()
