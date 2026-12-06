import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_core.errors import Conflict, Forbidden, IdempotencyConflict, RevisionConflict  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_domain.books.patches import Patch, apply_patch, merge3, relocate  # noqa: E402
from cw_domain.books.store import BookStore  # noqa: E402
from cw_domain.memory.facts import FactStore  # noqa: E402
from cw_domain.quality.gates import QualityGate, run_checks  # noqa: E402


class BookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = FixedClock()
        self.store = BookStore(Path(self.tmp.name) / "book", self.clock, book_id="bk_1", title="测试书")
        self.chapter = self.store.add_chapter(number=1, title="第一章", text="开头。\n\n旧段落。\n结尾？")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_commit_creates_version_and_visible_file(self):
        result = self.store.commit(self.chapter["chapterId"], expected_version_id=self.chapter["currentVersionId"],
                                   draft_epoch=1, text="新正文。\n\n结尾？", op_id="op_1")
        self.assertEqual(2, result["seq"])
        self.assertEqual(1, len(self.store.chapters()))
        visible = list((Path(self.tmp.name) / "book" / "正文").glob("*.md"))
        self.assertEqual(1, len(visible))
        self.assertIn("新正文", visible[0].read_text(encoding="utf-8"))
        self.assertEqual(result["versionId"], self.store.chapter(self.chapter["chapterId"])["currentVersionId"])

    def test_op_id_is_idempotent_and_content_bound(self):
        first = self.store.commit(self.chapter["chapterId"], expected_version_id=self.chapter["currentVersionId"],
                                  draft_epoch=1, text="正文 A", op_id="op_same")
        second = self.store.commit(self.chapter["chapterId"], expected_version_id=self.chapter["currentVersionId"],
                                   draft_epoch=1, text="正文 A", op_id="op_same")
        self.assertEqual(first["versionId"], second["versionId"])
        with self.assertRaises(IdempotencyConflict):
            self.store.commit(self.chapter["chapterId"], expected_version_id=self.chapter["currentVersionId"],
                              draft_epoch=1, text="正文 B", op_id="op_same")

    def test_stale_expected_version_conflicts(self):
        self.store.commit(self.chapter["chapterId"], expected_version_id=self.chapter["currentVersionId"],
                          draft_epoch=1, text="正文 A", op_id="op_a")
        with self.assertRaises(RevisionConflict):
            self.store.commit(self.chapter["chapterId"], expected_version_id=self.chapter["currentVersionId"],
                              draft_epoch=2, text="正文 B", op_id="op_b")

    def test_patch_with_anchor_after_edit(self):
        chapter = self.store.chapter(self.chapter["chapterId"])
        base = self.store.read_version(chapter["currentVersionId"])
        patch = Patch(base_version_id=chapter["currentVersionId"], hunks=[{"expected": "旧段落。",
                                                                          "replacement": "新段落。"}],
                      anchor={"before": "开头。", "selection": "旧段落。", "after": "结尾？"})
        new_version = self.store.commit(chapter["chapterId"], expected_version_id=chapter["currentVersionId"],
                                        draft_epoch=1, patch=patch, op_id="op_patch")
        self.assertIn("新段落。", self.store.read_version(new_version["versionId"]))

    def test_merge3_merges_disjoint_and_flags_conflict(self):
        base = "a\nb\nc\n"
        clean = merge3(base, "a\nB\nc\n", "a\nb\nC\n")
        self.assertTrue(clean["resolved"])
        self.assertEqual("a\nB\nC\n", clean["text"])
        conflicting = merge3(base, "a\nX\nc\n", "a\nY\nc\n")
        self.assertFalse(conflicting["resolved"])
        self.assertEqual(1, conflicting["conflictCount"])
        self.assertEqual("X", conflicting["conflicts"][0]["ours"].strip())

    def test_relocate_unique_selection(self):
        text = "前文。目标句。后文。"
        found = relocate(text, {"before": "前文。", "selection": "目标句。", "after": "后文。"})
        self.assertEqual((3, 7), found)


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = FixedClock()
        self.store = BookStore(Path(self.tmp.name) / "book", self.clock, book_id="bk_1")
        self.facts = FactStore(self.store)
        self.chapter = self.store.add_chapter(number=10, title="第十章", text="正文")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_future_fact_is_not_recalled(self):
        self.facts.add(subject="林晚", predicate="状态", value="活着", valid_from_chapter=1)
        self.facts.add(subject="林晚", predicate="状态", value="死亡", valid_from_chapter=50)
        early = self.facts.for_chapter(10)
        self.assertEqual(["活着"], [fact["value"] for fact in early["facts"]])
        late = self.facts.for_chapter(55)
        self.assertIn("死亡", [fact["value"] for fact in late["facts"]])

    def test_manifest_records_omissions(self):
        for index in range(5):
            self.facts.add(subject=f"角色{index}", predicate="身份", value="学生", valid_from_chapter=1)
        result = self.facts.for_chapter(10, limit=2)
        self.assertEqual(2, len(result["facts"]))
        self.assertEqual("partial", result["contextManifest"]["coverage"])

    def test_impact_lists_downstream(self):
        version_id = self.chapter["currentVersionId"]
        self.store.add_chapter(number=11, title="第十一章", text="后续")
        self.facts.add(subject="信件", predicate="归属", value="林晚", source_version_id=version_id)
        impact = self.facts.impact(version_id)
        self.assertEqual(1, impact["affectedFactCount"])
        self.assertTrue(any(chapter["number"] == 11 for chapter in impact["downstreamChapters"]))

    def test_books_do_not_leak(self):
        other = BookStore(Path(self.tmp.name) / "book2", self.clock, book_id="bk_2")
        other_facts = FactStore(other)
        other_facts.add(subject="只有乙书", predicate="存在", value="是", valid_from_chapter=1)
        self.assertEqual(0, len(self.facts.for_chapter(10)["facts"]))
        other.close()


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = FixedClock()
        self.store = BookStore(Path(self.tmp.name) / "book", self.clock, book_id="bk_1")
        self.chapter = self.store.add_chapter(number=1, title="第一章", text="正常正文。" * 60)
        self.gate = QualityGate(self.store)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_meta_reference_blocks(self):
        report = run_checks("作为一个AI语言模型，我不能写。" * 5)
        self.assertEqual("blocked", report["decision"])

    def test_auto_review_escalates_after_two(self):
        version_id = self.chapter["currentVersionId"]
        self.gate.review(version_id)
        self.gate.review(version_id)
        third = self.gate.review(version_id)
        self.assertEqual("needs_human_review", third["decision"])
        with self.assertRaises(Forbidden):
            self.gate.publish_gate(version_id)
        self.assertTrue(self.gate.publish_gate(version_id, author_approved=True)["allowed"])

    def test_blocked_version_cannot_publish(self):
        result = self.store.commit(self.chapter["chapterId"],
                                   expected_version_id=self.chapter["currentVersionId"],
                                   draft_epoch=1, text="作为一个AI语言模型，我不能写。" * 10, op_id="op_bad")
        self.gate.review(result["versionId"])
        with self.assertRaises(Forbidden):
            self.gate.publish_gate(result["versionId"], author_approved=True)


if __name__ == "__main__":
    unittest.main()
