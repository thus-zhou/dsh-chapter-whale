import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.fanqie.transport import FixtureTransport, PlaywrightTransport  # noqa: E402
from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.errors import (CapabilityUnavailable, Conflict, Forbidden, IdempotencyConflict,  # noqa: E402
                            Invalid, RevisionConflict)
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.model import Binding  # noqa: E402
from cw_domain.books.patches import Patch, apply_patch, merge3, relocate  # noqa: E402
from cw_domain.books.store import BookStore  # noqa: E402
from cw_domain.memory.facts import FactStore  # noqa: E402
from cw_domain.publication.service import PublicationService, normalize_body  # noqa: E402
from cw_domain.quality.gates import QualityGate, QualityPolicy, run_checks  # noqa: E402
from cw_domain.writing.service import WritingService  # noqa: E402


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
        self.assertFalse(conflicting["applicable"])
        self.assertEqual(1, conflicting["conflictCount"])
        self.assertEqual("X", conflicting["conflicts"][0]["ours"].strip())
        self.assertIn("<<<<<<< ours", conflicting["text"])
        self.assertIn(">>>>>>> theirs", conflicting["text"])

    def test_relocate_unique_selection(self):
        text = "前文。目标句。后文。"
        found = relocate(text, {"before": "前文。", "selection": "目标句。", "after": "后文。"})
        self.assertEqual((3, 7), found)


    def test_concurrent_commit_from_same_base_has_one_winner(self):
        base = self.chapter["currentVersionId"]
        other = BookStore(Path(self.tmp.name) / "book", self.clock, book_id="bk_1", title="测试书")
        barrier = threading.Barrier(2)
        wins, errors = [], []

        def attempt(store, text, op_id):
            barrier.wait()
            try:
                wins.append(store.commit(self.chapter["chapterId"], expected_version_id=base,
                                         draft_epoch=1, text=text, op_id=op_id))
            except Exception as exc:  # noqa: BLE001 - asserted below
                errors.append(exc)

        threads = [threading.Thread(target=attempt, args=(self.store, "并发稿件 A", "op_race_a")),
                   threading.Thread(target=attempt, args=(other, "并发稿件 B", "op_race_b"))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        other.close()
        self.assertEqual(1, len(wins))
        self.assertEqual(1, len(errors))
        self.assertIsInstance(errors[0], RevisionConflict)
        chapter = self.store.chapter(self.chapter["chapterId"])
        self.assertEqual(wins[0]["versionId"], chapter["currentVersionId"])
        self.assertEqual(2, len(self.store.db.execute("SELECT * FROM versions").fetchall()))

    def test_patch_anchor_selects_second_duplicate_occurrence(self):
        base = "第一段。重复句。中间段。重复句。结尾？"
        patch = {"baseVersionId": "ver_1",
                 "anchor": {"before": "中间段。", "selection": "重复句。", "after": "结尾？"},
                 "hunks": [{"expected": "重复句。", "replacement": "已修改。"}]}
        self.assertEqual("第一段。重复句。中间段。已修改。结尾？", apply_patch(base, patch))

    def test_patch_anchor_selects_duplicate_across_a_newline(self):
        base = "第一段。\n重复句。\n中间段。\n重复句。\n结尾？"
        patch = {"baseVersionId": "ver_1",
                 "anchor": {"before": "中间段。", "selection": "重复句。", "after": "结尾？"},
                 "hunks": [{"expected": "重复句。", "replacement": "已修改。"}]}
        self.assertEqual("第一段。\n重复句。\n中间段。\n已修改。\n结尾？", apply_patch(base, patch))

    def test_duplicate_and_overlapping_hunks_are_rejected(self):
        duplicate = {"baseVersionId": "ver_1", "hunks": [
            {"expected": "重复句。", "replacement": "甲。", "start": 0, "end": 4},
            {"expected": "重复句。", "replacement": "乙。", "start": 0, "end": 4},
        ]}
        with self.assertRaises(Conflict):
            apply_patch("重复句。中间。重复句。", duplicate)
        overlapping = {"baseVersionId": "ver_1", "hunks": [
            {"expected": "abc", "replacement": "x"},
            {"expected": "bcd", "replacement": "y"},
        ]}
        with self.assertRaises(Conflict):
            apply_patch("abcdef", overlapping)

    def test_patch_base_version_must_match_current(self):
        patch = Patch(base_version_id="ver_stale",
                      hunks=[{"expected": "旧段落。", "replacement": "新段落。"}])
        with self.assertRaises(RevisionConflict):
            self.store.commit(self.chapter["chapterId"],
                              expected_version_id=self.chapter["currentVersionId"],
                              draft_epoch=1, patch=patch, op_id="op_stale_patch")

    def test_patch_offset_unit_must_be_codepoint(self):
        with self.assertRaises(Invalid):
            apply_patch("abc", {"baseVersionId": "ver_1", "offsetUnit": "utf16",
                                "hunks": [{"expected": "a", "replacement": "b"}]})

    def test_title_path_separator_is_sanitized_before_commit(self):
        chapter = self.store.add_chapter(number=2, title="安全标题", text="旧正文。")
        old = Path(self.tmp.name) / "book" / "正文" / "0002 安全标题.md"
        self.assertTrue(old.exists())
        result = self.store.commit(chapter["chapterId"], expected_version_id=chapter["currentVersionId"],
                                   draft_epoch=1, text="新正文。", op_id="op_title",
                                   title="第二章/开端")
        files = list((Path(self.tmp.name) / "book" / "正文").glob("0002 *.md"))
        self.assertEqual(1, len(files))
        self.assertIn("第二章／开端", files[0].name)
        self.assertFalse(old.exists())
        self.assertIn("新正文", files[0].read_text(encoding="utf-8"))
        self.assertEqual("第二章／开端", self.store.chapter(chapter["chapterId"])["title"])
        self.assertEqual(2, result["seq"])

    def test_visible_write_failure_records_pending_marker_and_repairs(self):
        chapter = self.store.add_chapter(number=3, title="第三章", text="旧正文。")
        real_replace = os.replace

        def flaky_replace(src, dst):
            if "正文" in str(dst):
                raise OSError("disk full")
            return real_replace(src, dst)

        with mock.patch("cw_domain.books.store.os.replace", side_effect=flaky_replace):
            result = self.store.commit(chapter["chapterId"], expected_version_id=chapter["currentVersionId"],
                                       draft_epoch=1, text="新正文。", op_id="op_visible_fail")
        self.assertTrue(result.get("visiblePending"))
        marker = self.store.data_dir / "pending-visible" / f"{chapter['chapterId']}.json"
        self.assertTrue(marker.exists())
        repaired = self.store.repair_visible()
        self.assertIn(chapter["chapterId"], repaired)
        self.assertFalse(marker.exists())
        visible = list((Path(self.tmp.name) / "book" / "正文").glob("0003 *.md"))
        self.assertEqual(1, len(visible))
        self.assertIn("新正文", visible[0].read_text(encoding="utf-8"))

    def test_outbox_dispatch_marks_delivered(self):
        self.store.commit(self.chapter["chapterId"], expected_version_id=self.chapter["currentVersionId"],
                          draft_epoch=1, text="新正文。", op_id="op_outbox")
        pending = self.store.outbox(undelivered_only=True)
        self.assertTrue(any(item["topic"] == "chapter.changed" for item in pending))
        seen = []
        delivered = self.store.dispatch_outbox(seen.append)
        self.assertEqual(len(pending), len(delivered))
        self.assertEqual([], self.store.outbox(undelivered_only=True))

    def test_put_resource_operation_key_is_idempotent(self):
        first = self.store.put_resource("outline", "大纲.md", "第一版", op_id="op_res")
        again = self.store.put_resource("outline", "大纲.md", "第一版", op_id="op_res")
        self.assertEqual(first["resourceId"], again["resourceId"])
        self.assertEqual(1, again["revision"])
        with self.assertRaises(IdempotencyConflict):
            self.store.put_resource("outline", "大纲.md", "第二版", op_id="op_res")

    def test_put_resource_same_content_does_not_bump_revision(self):
        first = self.store.put_resource("style", "文风.md", "克制")
        again = self.store.put_resource("style", "文风.md", "克制")
        self.assertEqual(first["resourceId"], again["resourceId"])
        self.assertEqual(1, again["revision"])

    def test_content_addressed_object_writes_are_concurrent_safe(self):
        object_path = self.store.objects / ("a" * 64 + ".md")
        barrier = threading.Barrier(2)
        errors = []

        def write():
            barrier.wait()
            try:
                self.store._write_object(object_path, "相同内容")
            except Exception as exc:  # noqa: BLE001 - asserted below
                errors.append(exc)

        threads = [threading.Thread(target=write), threading.Thread(target=write)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([], errors)
        self.assertEqual("相同内容", object_path.read_text(encoding="utf-8"))

    def test_object_rename_error_only_accepts_an_identical_concurrent_winner(self):
        target = self.store.objects / ("b" * 64 + ".md")
        for payload in (b"expected", b"wrong", None):
            with self.subTest(payload=payload):
                target.unlink(missing_ok=True)

                def concurrent_rename(source, destination):
                    if payload is not None:
                        destination.write_bytes(payload)
                    raise PermissionError("destination unavailable")

                with mock.patch("cw_domain.books.store.os.rename", side_effect=concurrent_rename):
                    if payload == b"expected":
                        self.store._write_object(target, "expected")
                    else:
                        with self.assertRaises(PermissionError):
                            self.store._write_object(target, "expected")
                self.assertEqual(payload, target.read_bytes() if target.exists() else None)

    def test_mark_published_updates_version_status(self):
        result = self.store.commit(self.chapter["chapterId"],
                                   expected_version_id=self.chapter["currentVersionId"],
                                   draft_epoch=1, text="已发布正文。", op_id="op_pub_status")
        self.assertEqual("published", self.store.mark_published(result["versionId"])["status"])

    def test_revise_selection_only_edits_inside_the_selection(self):
        class Skills:
            def run(self, *args, **kwargs):
                return {"edits": [{"expected": "他说。", "replacement": "他轻声道。"}]}

        chapter = self.store.add_chapter(number=9, title="第九章",
                                         text="他说。\n中间一段。\n他说。\n结尾。")
        service = WritingService(store=self.store, facts=None, skills=Skills(), quality=None,
                                 model=None, binding=Binding("fake", "fake-1"))
        result = service.revise_selection(chapter_id=chapter["chapterId"],
                                          selection="他说。\n结尾。")
        self.assertTrue(result["revisedText"].startswith("他说。\n中间一段。\n"))
        self.assertIn("他轻声道。\n结尾。", result["revisedText"])
        with self.assertRaises(Invalid):
            service.revise_selection(chapter_id=chapter["chapterId"], selection="他说。")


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


    def test_fact_valid_from_defaults_to_source_chapter(self):
        chapter = self.store.add_chapter(number=40, title="第四十章", text="第四十章正文。")
        fact = self.facts.add(subject="林晚", predicate="状态", value="死亡",
                              source_version_id=chapter["currentVersionId"])
        self.assertEqual(40, fact["validFromChapter"])
        self.assertEqual([], [item["value"] for item in self.facts.for_chapter(5)["facts"]])

    def test_explicit_valid_from_before_source_is_rejected(self):
        chapter = self.store.add_chapter(number=40, title="第四十章", text="第四十章正文。")
        with self.assertRaises(Exception):
            self.facts.add(subject="林晚", predicate="状态", value="死亡",
                           source_version_id=chapter["currentVersionId"], valid_from_chapter=5)

    def test_rewrite_marks_old_version_facts_stale(self):
        chapter = self.store.add_chapter(number=5, title="第五章", text="青石镇。")
        fact = self.facts.add(subject="地点", predicate="所在", value="青石镇",
                              source_version_id=chapter["currentVersionId"], valid_from_chapter=5)
        result = self.store.commit(chapter["chapterId"], expected_version_id=chapter["currentVersionId"],
                                   draft_epoch=1, text="新城。", op_id="op_rewrite")
        self.assertIn(fact["factId"], result["pendingRebuild"]["factIds"])
        self.assertEqual("stale", self.facts.get(fact["factId"])["status"])
        self.assertEqual([], self.facts.for_chapter(5)["facts"])
        rebuild = [item for item in self.store.outbox(undelivered_only=True)
                   if item["topic"] == "facts.rebuild"]
        self.assertEqual(1, len(rebuild))
        self.store.dispatch_outbox(lambda item: None)
        self.assertEqual([], self.store.outbox(undelivered_only=True))

    def test_confirm_never_downgrades_a_locked_fact(self):
        fact = self.facts.add(subject="规则", predicate="是", value="不可违背", valid_from_chapter=1)
        self.facts.lock(fact["factId"])
        confirmed = self.facts.confirm(fact["factId"])
        self.assertEqual("author_locked", confirmed["authority"])
        with self.assertRaises(Invalid):
            self.facts.add(subject="伪", predicate="规则", value="模型自称锁定",
                           valid_from_chapter=1, authority="author_locked")
        with self.assertRaises(Invalid):
            self.facts.invalidate(fact["factId"])

    def test_query_keeps_relevance_order_over_authority(self):
        self.facts.add(subject="林晚", predicate="状态", value="活着", valid_from_chapter=1,
                       authority="author")
        self.facts.add(subject="林晚", predicate="死因", value="死亡", valid_from_chapter=1,
                       authority="extracted")
        result = self.facts.for_chapter(10, query="林晚 死亡")
        self.assertEqual("死亡", result["facts"][0]["value"])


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

    def test_model_supplied_contract_values_are_ignored(self):
        result = self.store.commit(self.chapter["chapterId"],
                                   expected_version_id=self.chapter["currentVersionId"],
                                   draft_epoch=1, text="短", op_id="op_short")
        report = self.gate.review(result["versionId"], min_chars=1, require_hook=False, banned=[])
        self.assertEqual("warn", report["decision"])
        self.assertEqual(200, report["contract"]["minChars"])

    def test_receipt_from_another_contract_is_rejected(self):
        version_id = self.chapter["currentVersionId"]
        self.gate.review(version_id)
        stricter = QualityGate(self.store, policy=QualityPolicy(min_chars=100))
        with self.assertRaises(Forbidden):
            stricter.publish_gate(version_id)

    def test_auto_review_counter_is_per_version(self):
        first = self.chapter["currentVersionId"]
        self.gate.review(first)
        self.gate.review(first)
        result = self.store.commit(self.chapter["chapterId"], expected_version_id=first,
                                   draft_epoch=1, text="新正文。" * 100, op_id="op_v2")
        report = self.gate.review(result["versionId"])
        self.assertEqual("pass", report["decision"])
        self.assertEqual(0, report["autoReviewCount"])


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.clock = FixedClock()
        self.store = BookStore(self.root / "book", self.clock, book_id="bk_1", title="测试书")
        self.chapter = self.store.add_chapter(number=1, title="第一章", text="正文。" * 200)
        QualityGate(self.store).review(self.chapter["currentVersionId"])
        self.db = WorkspaceDatabase(self.root / "ws.sqlite3")
        self.transport = FixtureTransport(auto_publish=True)
        self.pub = PublicationService(self.db, self.clock, self.transport,
                                      stores=lambda book_id: self.store)

    def tearDown(self):
        self.db.close()
        self.store.close()
        self.tmp.cleanup()

    def _intent(self, version_id=None, *, mode="now", op_id="op"):
        version_id = version_id or self.store.chapter(self.chapter["chapterId"])["currentVersionId"]
        version = self.store.version(version_id)
        return self.pub.create_intent(
            book_id="bk_1", account_id="ac_1", remote_book_id="700001",
            remote_chapter_slot="1", version_id=version_id,
            body_sha256=version["bodySha256"], policy_rev=1, op_id=op_id, mode=mode,
        )

    def _new_version(self, text, op_id):
        current = self.store.chapter(self.chapter["chapterId"])["currentVersionId"]
        result = self.store.commit(self.chapter["chapterId"], expected_version_id=current,
                                   draft_epoch=1, text=text, op_id=op_id)
        QualityGate(self.store).review(result["versionId"])
        return result["versionId"]

    def test_concurrent_submit_calls_transport_once(self):
        intent = self._intent(op_id="op_submit_race")

        class GatedTransport(FixtureTransport):
            def __init__(self):
                super().__init__(auto_publish=True)
                self.started = threading.Event()
                self.release = threading.Event()
                self.calls = 0

            def submit(self, payload):
                self.calls += 1
                self.started.set()
                self.release.wait(5)
                return super().submit(payload)

        transport = GatedTransport()
        first = PublicationService(self.db, self.clock, transport)
        second_db = WorkspaceDatabase(self.root / "ws.sqlite3")
        second = PublicationService(second_db, self.clock, transport)
        errors = []

        def contender():
            try:
                second.submit(intent["intentId"])
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        thread = threading.Thread(target=contender)
        thread.start()
        self.assertTrue(transport.started.wait(5))
        main_error = None
        try:
            first.submit(intent["intentId"])
        except Exception as exc:  # noqa: BLE001 - the loser must be a Conflict
            main_error = exc
        transport.release.set()
        thread.join()
        second_db.close()
        self.assertEqual(1, transport.calls)
        self.assertIsInstance(main_error, Conflict)
        self.assertEqual([], errors)
        self.assertEqual("remote_pending", self.pub.intent(intent["intentId"])["state"])

    def test_rejected_intent_is_retryable(self):
        intent = self._intent(op_id="op_reject")
        self.transport.fail_next_submit = "rejected"
        rejected = self.pub.submit(intent["intentId"])
        self.assertEqual("rejected", rejected["state"])
        with self.assertRaises(Conflict):
            self.pub.submit(intent["intentId"])
        version_id = self._new_version("改稿。" * 200, "op_reject_v2")
        retry = self._intent(version_id=version_id, op_id="op_reject_retry")
        self.assertEqual(intent["intentId"], retry["intentId"])
        self.assertEqual("prepared", retry["state"])
        self.assertEqual("remote_pending", self.pub.submit(retry["intentId"])["state"])

    def test_edit_existing_is_blocked_while_remote_pending(self):
        intent = self._intent(op_id="op_pending_edit")
        self.pub.submit(intent["intentId"])
        version_id = self._new_version("改稿。" * 200, "op_pending_edit_v2")
        with self.assertRaises(Conflict):
            self._intent(version_id=version_id, mode="edit_existing", op_id="op_pending_edit_2")

    def test_edit_existing_moves_slot_to_corrected_version(self):
        intent = self._intent(op_id="op_edit_1")
        self.pub.submit(intent["intentId"])
        self.assertEqual("verified", self.pub.reconcile(intent["intentId"])["state"])
        version_id = self._new_version("改稿。" * 200, "op_edit_v2")
        edited = self._intent(version_id=version_id, mode="edit_existing", op_id="op_edit_2")
        self.assertEqual("prepared", edited["state"])
        self.assertEqual(version_id, edited["versionId"])
        self.pub.submit(edited["intentId"])
        self.assertEqual("verified", self.pub.reconcile(edited["intentId"])["state"])
        evidence = self.db.one(
            "SELECT evidence_json FROM publication_receipts WHERE intent_id=? AND remote_state='superseded'",
            (intent["intentId"],),
        )
        self.assertIn(intent["versionId"], evidence["evidence_json"])

    def test_platform_normalized_body_still_verifies(self):
        text = ("正文。" * 200) + "   \n\n\n"
        version_id = self._new_version(text, "op_normalized")
        raw_sha = self.store.version(version_id)["bodySha256"]
        normalized_sha = hashlib.sha256(normalize_body(text).encode("utf-8")).hexdigest()
        self.assertNotEqual(raw_sha, normalized_sha)

        class NormalizingTransport(FixtureTransport):
            def submit(self, payload):
                return {"state": "remote_pending", "remoteState": "reviewing"}

            def verify(self, payload):
                return {"remoteState": "published", "bodySha256": normalized_sha}

        service = PublicationService(self.db, self.clock, NormalizingTransport(),
                                      stores=lambda book_id: self.store)
        intent = service.create_intent(
            book_id="bk_1", account_id="ac_1", remote_book_id="700001",
            remote_chapter_slot="normalized", version_id=version_id,
            body_sha256=raw_sha, policy_rev=1, op_id="op_normalized_pub",
        )
        service.submit(intent["intentId"])
        self.assertEqual("verified", service.reconcile(intent["intentId"])["state"])

    def test_create_intent_fails_closed_without_a_book_store(self):
        service = PublicationService(self.db, self.clock, self.transport, stores=None)
        before = self.db.scalar("SELECT COUNT(*) FROM publication_intents")
        with self.assertRaises(CapabilityUnavailable):
            service.create_intent(
                book_id="bk_1", account_id="ac_1", remote_book_id="700001",
                remote_chapter_slot="1", version_id="ver_missing",
                body_sha256="0" * 64, policy_rev=1, op_id="op_no_store",
            )
        self.assertEqual(before, self.db.scalar("SELECT COUNT(*) FROM publication_intents"))

    def test_write_disabled_transport_raises_domain_error_and_keeps_intent(self):
        intent = self._intent(op_id="op_capability")
        service = PublicationService(self.db, self.clock, PlaywrightTransport("/tmp/profile", write_enabled=True))
        with self.assertRaises(CapabilityUnavailable):
            service.submit(intent["intentId"])
        self.assertEqual("prepared", self.pub.intent(intent["intentId"])["state"])

    def test_concurrent_create_intent_returns_one_row(self):
        self.db.execute("DELETE FROM publication_intents")
        other_store = BookStore(self.root / "book", self.clock, book_id="bk_1", title="测试书")
        second_db = WorkspaceDatabase(self.root / "ws.sqlite3")
        first = PublicationService(self.db, self.clock, self.transport,
                                   stores=lambda book_id: self.store)
        second = PublicationService(second_db, self.clock, self.transport,
                                    stores=lambda book_id: other_store)
        version = self.store.version(self.chapter["currentVersionId"])
        barrier = threading.Barrier(2)
        results, errors = [], []

        def create(service, op_id):
            barrier.wait()
            try:
                results.append(service.create_intent(
                    book_id="bk_1", account_id="ac_1", remote_book_id="700001",
                    remote_chapter_slot="race", version_id=self.chapter["currentVersionId"],
                    body_sha256=version["bodySha256"], policy_rev=1, op_id=op_id,
                ))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=create, args=(first, "op_race_1")),
                   threading.Thread(target=create, args=(second, "op_race_2"))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        second_db.close()
        other_store.close()
        self.assertEqual([], errors)
        self.assertEqual(1, len({item["intentId"] for item in results}))
        self.assertEqual(1, self.db.scalar("SELECT COUNT(*) FROM publication_intents"))


if __name__ == "__main__":
    unittest.main()
