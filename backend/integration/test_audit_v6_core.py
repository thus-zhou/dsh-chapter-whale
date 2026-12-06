"""v6 分区 1 核心存储、并发、锁、合并与只读架构修复回归测试。"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from integration import (
    annotations,
    chapter_editor as ce,
    chapter_versions as cv,
    concurrent_engine as eng,
    continuity,
    lock_manager as lm,
    maintenance,
    memory_library as mem,
    outline_editor as oe,
    revision_plan as rp,
    text_merge as tm,
    transaction_journal as tj,
    workbench_db as wb,
    world_state as ws,
)


def _make_project(root: str) -> Path:
    project = Path(root) / "book"
    (project / "正文").mkdir(parents=True, exist_ok=True)
    (project / "大纲").mkdir(parents=True, exist_ok=True)
    (project / ".webnovel").mkdir(parents=True, exist_ok=True)
    return project


class AuditV6CoreTests(unittest.TestCase):
    # ------------------------------------------------------------------ P1-A02
    def test_p1_a02_outline_manual_write_preserves_full_text(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            manual = project / "大纲" / "总纲.md"
            manual.write_text("初始总纲内容\n第二行\n", encoding="utf-8", newline="\n")

            updated = "# 全书总纲\n\n主角从零开始，不带任何章节标题。\n"
            res = oe.write_file(project, "总纲.md", content=updated)
            self.assertEqual(res["status"], "saved")
            on_disk = manual.read_text(encoding="utf-8")
            self.assertEqual(on_disk, updated)
            self.assertNotIn("<!-- novel-plan:", on_disk)

            # AI规划-*.md 应保留首个 ## 第N章 之前的前言
            ai_file = project / "大纲" / "AI规划-0001-0002.md"
            ai_file.write_text("## 第1章 起航\n旧内容\n", encoding="utf-8", newline="\n")
            ai_content = "# 卷一前言\n核心主线说明。\n\n## 第1章 起航\n新内容\n"
            oe.write_file(project, "AI规划-0001-0002.md", content=ai_content)
            read_back = oe.read_file(project, "AI规划-0001-0002.md")["content"]
            self.assertIn("# 卷一前言", read_back)
            self.assertIn("核心主线说明。", read_back)
            self.assertIn("## 第1章 起航", read_back)

    # ------------------------------------------------------------------ P1-A01
    def test_p1_a01_corrupt_receipts_fail_closed_on_destructive_ops(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            ch1 = ce.new_chapter(project, {"title": "第一章", "content": "第一段正文。\n\n第二段正文。\n"})
            ch2 = ce.new_chapter(project, {"title": "第二章", "content": "第三段正文。\n\n第四段正文。\n"})
            receipts_path = project / ".webnovel" / "writer_receipts.json"

            # 1) 损坏 JSON
            receipts_path.write_text("{corrupt json", encoding="utf-8")
            self.assertEqual(ce._published_state(project, 2)["status"], "unknown_receipts_corrupt")
            with self.assertRaises(ce.ChapterError) as ctx:
                ce.delete_chapter(project, 2, expected_content_sha256=(ch2.get("content_sha256") or ch2["sha256"]))
            self.assertEqual(ctx.exception.code, "receipts_corrupt")
            self.assertEqual(ctx.exception.status, 409)

            with self.assertRaises(ce.ChapterError) as ctx:
                ce.split_chapter(project, 2, offset=4, expected_content_sha256=(ch2.get("content_sha256") or ch2["sha256"]))
            self.assertEqual(ctx.exception.code, "receipts_corrupt")

            with self.assertRaises(ce.ChapterError) as ctx:
                ce.merge_tail(project)
            self.assertEqual(ctx.exception.code, "receipts_corrupt")

            # 2) 非 dict JSON（如列表）同样 fail-closed
            receipts_path.write_text("[]", encoding="utf-8")
            with self.assertRaises(ce.ChapterError) as ctx:
                ce.delete_chapter(project, 2, expected_content_sha256=(ch2.get("content_sha256") or ch2["sha256"]))
            self.assertEqual(ctx.exception.code, "receipts_corrupt")
            self.assertTrue(cv.chapter_path(project, 1).is_file())
            self.assertTrue(cv.chapter_path(project, 2).is_file())

    # ------------------------------------------------------------------ P1-A04
    def test_p1_a04_lock_manager_ordered_key_sort_and_exitstack(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            # 同级逆序嵌套必须报错
            with lm.hold(project, "chapter_text", "ch2"):
                with self.assertRaises(lm.LockOrderError):
                    with lm.hold(project, "chapter_text", "ch1"):
                        pass

            # ordered() 自动按 (level, key) 排序并去重，不会触发违例或死锁
            with lm.ordered(project, [("chapter_text", "ch2"), ("chapter_text", "ch1"), ("chapter_text", "ch1")]):
                self.assertEqual(lm.held_levels(), [4, 4])

            # _ExitStack 不吞释放异常
            class BadExit:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    raise RuntimeError("release_failed")

            with self.assertRaises(RuntimeError) as ctx:
                with lm._ExitStack() as stack:
                    stack.enter_context(BadExit())
            self.assertIn("release_failed", str(ctx.exception))

    # ------------------------------------------------------------------ P1-A05
    def test_p1_a05_restore_trash_uses_expect_absent_and_renumbers_on_race(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            created = ce.new_chapter(project, {"title": "原一章", "content": "旧正文内容。\n"})
            deleted = ce.delete_chapter(project, 1, expected_content_sha256=(created.get("content_sha256") or created["sha256"]))
            entry = deleted["trash_entry"]

            # 模拟并发竞态：在 commit_raw_bytes 首次被调用前，有并发请求抢先创建了第 1 章
            real_commit = cv.commit_raw_bytes
            injected = {"done": False}

            def racing_commit(proj, chapter, data, **kwargs):
                self.assertTrue(kwargs.get("expect_absent"), "restore_trash 必须启用 expect_absent=True")
                if not injected["done"] and chapter == 1:
                    injected["done"] = True
                    ce.new_chapter(proj, {"title": "并发新章", "content": "并发写入的新正文。\n"})
                return real_commit(proj, chapter, data, **kwargs)

            with mock.patch.object(cv, "commit_raw_bytes", side_effect=racing_commit):
                restored = ce.restore_trash(project, entry)

            self.assertEqual(restored["chapter_id"], 2)
            self.assertTrue(restored["renumbered"])
            self.assertIn("并发写入的新正文", cv.chapter_path(project, 1).read_text(encoding="utf-8"))
            self.assertIn("旧正文内容", cv.chapter_path(project, 2).read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ P1-A06
    def test_p1_a06_author_confirm_preserves_publish_and_cleans_op_id_on_error(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            ch = ce.new_chapter(project, {"title": "测试章", "content": "测试正文。\n"})

            # 1) 失败时必须清理 op_id，相同 op_id + 相同参数立即重试不应被 409 op_in_progress 阻塞
            req = {
                "expected_version_id": ch["version_id"],
                "expected_content_sha256": (ch.get("content_sha256") or ch["sha256"]),
                "op_id": "confirm-op-1",
            }
            with mock.patch.object(ce, "_update_receipts", side_effect=OSError("transient_io")):
                with self.assertRaises(OSError):
                    ce.author_confirm(project, 1, req)

            # 用相同 op_id 和相同参数重试应立即成功
            ok = ce.author_confirm(project, 1, req)
            self.assertEqual(ok["status"], "confirmed")

            # 2) revoke_author_confirm 保留已有 publish/staged_at 字段
            ce._update_receipts(project, lambda d: d["1"].update({"staged_at": "2026-01-01T00:00:00Z"}))
            revoked = ce.revoke_author_confirm(project, 1, op_id="revoke-op-1")
            self.assertTrue(revoked["changed"])
            saved = ce._read_receipts(project)["1"]
            self.assertEqual(saved.get("staged_at"), "2026-01-01T00:00:00Z")
            self.assertFalse(saved["review"]["author_confirmed"])

    # ------------------------------------------------------------------ P1-A07
    def test_p1_a07_text_merge_u_coordinates_and_zero_length_overlap(self):
        # _overlaps 零长点严格落在区间内部必须判 True
        self.assertTrue(tm._overlaps(5, 10, [(7, 7)]))
        self.assertTrue(tm._overlaps(5, 10, [(5, 5)]))
        self.assertFalse(tm._overlaps(5, 10, [(10, 10)]))

        # 作者在前文删除大段文字后，后文未动区域的 hunk 必须正常应用，不能因 B'/U 坐标错位误报冲突
        base = "第一段很长很长很长的前言内容需要被作者删掉。\n第二段保持原样：旧词在这里。\n"
        current = "短前言。\n第二段保持原样：旧词在这里。\n"
        idx = base.index("旧词")
        hunk = {
            "id": "hk_1",
            "char_start": idx,
            "char_end": idx + 2,
            "before_text": "旧词",
            "after_text": "新词",
        }
        res = tm.apply_hunks(base, current, [hunk])
        self.assertTrue(res["clean"], f"不应误报冲突: {res}")
        self.assertIn("新词在这里", res["text"])

        # relocate_anchor 不得原地修改入参 anchor 字典 (P1-A34)
        anchor = {"quote": "旧词", "char_start": idx, "char_end": idx + 2}
        before_keys = set(anchor.keys())
        tm.relocate_anchor(base, current, anchor)
        self.assertEqual(set(anchor.keys()), before_keys)

    # ------------------------------------------------------------------ P1-A08
    def test_p1_a08_annotations_superseded_uses_base_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            base_text = "前半段原文内容。\n目标句：甲乙丙丁。\n尾段。\n"
            ch = ce.new_chapter(project, {"title": "批注章", "content": base_text})
            start = base_text.index("甲乙丙丁")
            end = start + 4
            ann = annotations.create_annotation(project, 1, {
                "scope": "selection",
                "instruction": "改写目标句",
                "anchor": {"quote": "甲乙丙丁", "char_start": start, "char_end": end},
                "op_id": "ann-1",
            })

            # 创建同组两个互相重叠的 A/B 预览变体（在 base 坐标 [start, end)）
            snap = annotations.save_snapshot(project, base_text)
            stamp = wb.now_iso()
            group_id = "grp_test_1"
            with wb.write_tx(project) as db:
                for idx, (pid, hid, after) in enumerate([("prv_a", "hk_a", "戊己庚辛"), ("prv_b", "hk_b", "壬癸子丑")]):
                    db.execute(
                        "INSERT INTO preview_index(preview_id, chapter_id, chapter_uid, group_id, annotation_id, "
                        "status, base_snapshot_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                        (pid, 1, wb.chapter_uid(project, 1), group_id, ann["id"],
                         "pending", snap, stamp, stamp),
                    )
                    db.execute(
                        "INSERT INTO annotation_hunks(id, preview_id, group_id, chapter_id, chapter_uid, annotation_id, "
                        "char_start, char_end, before_text, after_text, "
                        "status, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (hid, pid, group_id, 1, wb.chapter_uid(project, 1), ann["id"], start, end, "甲乙丙丁", after,
                         "pending", stamp, stamp),
                    )

            # 作者在选区前插入很长一段文字，使 current 坐标相对 base 坐标大幅右移
            shifted = "作者在最前面新插入了很长很长很长的一段铺垫文字用来制造坐标偏移！\n" + base_text
            draft = wb.save_draft(project, 1, title="批注章", content=shifted,
                                  base_version_id=ch["version_id"], base_content_sha256=(ch.get("content_sha256") or ch["sha256"]))

            res = annotations.apply_hunks(project, 1, {
                "hunk_ids": ["hk_a"], "op_id": "apply-a",
                "expected_draft_id": draft["draft_id"],
                "expected_draft_epoch": draft["draft_epoch"],
                "expected_draft_revision": draft["draft_revision"],
            })
            self.assertEqual(res["status"], "applied")

            with wb.connect(project, readonly=True) as db:
                row_b = db.execute("SELECT status FROM annotation_hunks WHERE id='hk_b'").fetchone()
            self.assertEqual(row_b["status"], "superseded")

    # ------------------------------------------------------------------ P1-A09
    def test_p1_a09_path_traversal_blocked_in_annotations_and_revision_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            with self.assertRaises(annotations.AnnotationError) as ctx:
                annotations.read_snapshot(project, "../../etc/passwd")
            self.assertEqual(ctx.exception.code, "invalid_snapshot_id")

            with self.assertRaises(cv.VersionConflict) as ctx:
                rp._preview_path(project, 1, "../../settings")
            self.assertEqual(str(ctx.exception), "invalid_preview_id")

    # ------------------------------------------------------------------ P1-A10 / A14 / A16
    def test_p1_a10_a14_a16_readonly_db_and_health_no_ddl_and_fk_rebuild(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            # 1) readonly=True 不得创建目录或数据库文件
            empty_proj = Path(folder) / "nonexistent_book"
            with self.assertRaises(sqlite3.OperationalError):
                with wb.connect(empty_proj, readonly=True):
                    pass
            self.assertFalse(empty_proj.exists())

            # 2) 初始化并写入世界状态和任务
            wb.initialize(project)
            ws.set_card(project, {"entity_id": "e1", "name": "林溪", "domain": "character"})
            ws.upsert_fact(project, {"domain": "character", "entity_id": "e1",
                                     "subject": "林溪", "predicate": "身份", "object": "档案员"})
            eng.submit(project, {"job": "write"}, task_id="task-ro-1")
            wb.checkpoint(project, truncate=True)

            # 将数据库与 .webnovel 目录设为只读（仅在非 root POSIX 下测试 chmod，或验证 readonly 读取）
            db_file = wb.db_path(project)
            webnovel_dir = db_file.parent
            try:
                os.chmod(db_file, 0o444)
                os.chmod(webnovel_dir, 0o555)
                # 只读库上 world_state 和 concurrent_engine 必须正常读取已有数据而非误降级为空
                self.assertEqual(len(ws.list_cards(project)), 1)
                self.assertEqual(len(ws.facts_for_chapter(project, 1)), 1)
                self.assertEqual(len(eng.list_tasks(project)), 1)
                self.assertEqual(eng.get(project, "task-ro-1")["task_id"], "task-ro-1")
                # health() 只读运行也不应失败
                h = maintenance.health(project)
                self.assertIn(h["status"], {"ok", "degraded"})
            finally:
                os.chmod(webnovel_dir, 0o755)
                os.chmod(db_file, 0o644)

            # 3) maintenance.health() 不得隐式执行 DDL
            with wb.write_tx(project) as db:
                db.execute("DROP TABLE task_pauses")
            h1 = maintenance.health(project)
            self.assertIn("schema_incomplete", [item["code"] for item in h1["issues"]])
            self.assertFalse(h1["schema"]["current"])
            # 表仍处于缺失状态（health 未隐式修表）
            self.assertIn("task_pauses", maintenance.schema_report(project)["missing_tables"])

            # 4) ensure_schema 重建主键不一致的表时安全开关 foreign_keys 并恢复
            with wb.write_tx(project) as db:
                db.execute("CREATE TABLE task_pauses (scope TEXT, reason TEXT, created_at TEXT)")
            healed = maintenance.ensure_schema(project)
            self.assertTrue(healed["current"])
            self.assertEqual(healed["constraint_mismatches"], {})

    # ------------------------------------------------------------------ P1-A11 / A12 / A13 / A15
    def test_p1_a11_a12_a13_a15_lease_pause_world_state_and_continuity_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)
            # P1-A11: fail() 拒绝空 owner
            task = eng.submit(project, {"job": "draft"})
            claimed = eng.claim(project, "worker-1")
            self.assertEqual(claimed["task_id"], task["task_id"])
            with self.assertRaises(eng.SchedulerError) as ctx:
                eng.fail(project, task["task_id"], owner="", error="sneak")
            self.assertEqual(ctx.exception.code, "lease_owner_mismatch")

            # P1-A12: set_global_pause 原子写且 project_paused 感知全局急停文件
            pause_file = Path(folder) / "global_pause.json"
            eng.set_global_pause(True, "维护", path=pause_file)
            self.assertTrue(eng.global_paused(pause_file))
            self.assertTrue(eng.project_paused(project, pause_path=pause_file))
            self.assertFalse(pause_file.with_name(pause_file.name + ".tmp").exists())
            eng.set_global_pause(False, "恢复", path=pause_file)
            self.assertFalse(eng.project_paused(project, pause_path=pause_file))

            # P1-A13: set_fact_status 补齐初始化并禁止从 pending_confirm 直接置 active 绕过 confirm_fact
            fresh_proj = Path(folder) / "fresh_ws"
            fresh_proj.mkdir()
            with self.assertRaises(ws.WorldStateError) as ctx:
                ws.set_fact_status(fresh_proj, "no-such-fact", "archived")
            self.assertEqual(ctx.exception.code, "fact_missing")

            pending = ws.upsert_fact(project, {
                "domain": "character", "subject": "林溪", "predicate": "状态",
                "object": "受伤", "status": "pending_confirm", "authority_level": "ai_inferred",
            })["fact"]
            with self.assertRaises(ws.WorldStateError) as ctx:
                ws.set_fact_status(project, pending["fact_id"], "active")
            self.assertEqual(ctx.exception.code, "use_confirm_fact")

            # P1-A15: continuity.transition() 持 memory.lock
            ch = ce.new_chapter(project, {"title": "伏笔章", "content": "桌上留着一枚青铜钥匙。\n"})
            saved_mem = mem.save_item(project, {
                "category": "foreshadow", "title": "青铜钥匙", "content": "重要伏笔",
                "clue_state": "planned",
            }, mem.read(project)["revision"])
            lock_calls = []
            orig_file_lock = continuity.writer.file_lock

            def spy_lock(path, *args, **kwargs):
                lock_calls.append(Path(path).name)
                return orig_file_lock(path, *args, **kwargs)

            with mock.patch.object(continuity.writer, "file_lock", side_effect=spy_lock):
                mem_doc = mem.read(project)
                clue_id = mem_doc["items"][0]["id"]
                tr = continuity.transition(
                    project, clue_id, mem_doc["revision"], "planted",
                    chapter=1, quote="青铜钥匙", sha256=(ch.get("content_sha256") or ch["sha256"]),
                )
            self.assertEqual(tr["state"], "planted")
            self.assertIn("memory.lock", lock_calls)

    # ------------------------------------------------------------------ P2 high-value items
    def test_p2_windows_filename_zip_bomb_wal_cleanup_and_idempotency_expiry(self):
        with tempfile.TemporaryDirectory() as folder:
            project = _make_project(folder)

            # P1-A18: Windows 非法字符在 validate_chapter_filename / reconcile_title / restore_version 均被拒绝
            with self.assertRaises(cv.VersionConflict) as ctx:
                cv.validate_chapter_filename(1, "非法:标题")
            self.assertEqual(str(ctx.exception), "invalid_chapter_title")
            with self.assertRaises(cv.VersionConflict) as ctx:
                cv.validate_chapter_filename(1, "尾点.")
            self.assertEqual(str(ctx.exception), "invalid_chapter_title")

            # P1-A20: ZIP 炸弹拦截（高压缩比 1MB 成员）+ .db/-wal/-shm 清理
            bomb_zip = Path(folder) / "bomb.zip"
            with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("zeros.bin", b"\x00" * (512 * 1024))
            inspected = tj.inspect_backup(bomb_zip, max_ratio=100)
            self.assertFalse(inspected["valid"])
            self.assertTrue(any("zip_bomb" in p for p in inspected["problems"]))

            # P1-A20: restore_backup 清理 .db 的 -wal/-shm 并校验 allowed_outside_roots
            outside_dir = Path(folder) / "ext_db"
            outside_dir.mkdir()
            ext_db = outside_dir / "legacy.db"
            conn = sqlite3.connect(str(ext_db))
            conn.execute("CREATE TABLE t(x INT)")
            conn.commit()
            conn.close()
            ext_bytes = ext_db.read_bytes()
            ext_sha = tj._sha256(ext_bytes)
            backup_dir = Path(folder) / "bkp"
            (backup_dir / "db").mkdir(parents=True)
            (backup_dir / "db" / "legacy.db").write_bytes(ext_bytes)
            manifest = {
                "format": tj.BACKUP_FORMAT,
                "stamp": "2026-01-01T00:00:00Z",
                "generation": 1,
                "files": [{
                    "path": "db/legacy.db",
                    "kind": "sqlite",
                    "source": str(ext_db),
                    "sha256": ext_sha,
                    "size": len(ext_bytes),
                }],
            }
            (backup_dir / "backup_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            Path(str(ext_db) + "-wal").write_bytes(b"stale-wal")
            Path(str(ext_db) + "-shm").write_bytes(b"stale-shm")

            # 不在白名单内被拒绝
            with self.assertRaises(tj.UnsafePath):
                tj.restore_backup(project, backup_dir, confirmed=True,
                                  allowed_outside_roots=[Path(folder) / "other_root"])
            # 在白名单内成功恢复并清理 -wal/-shm
            restored = tj.restore_backup(project, backup_dir, confirmed=True,
                                         allowed_outside_roots=[outside_dir])
            self.assertTrue(restored["confirmed"])
            self.assertFalse(Path(str(ext_db) + "-wal").exists())
            self.assertFalse(Path(str(ext_db) + "-shm").exists())

            # P1-A21: prepare 序列化失败时清理暂存目录
            with self.assertRaises(tj.TransactionConflict) as ctx:
                tj.prepare(project, [{"kind": "write", "path": "a.txt", "data": b"hi"}],
                           meta={"bad": object()}, tx_id="tx_bad_meta")
            self.assertEqual(ctx.exception.code, "meta_not_serializable")
            self.assertFalse(tj._staging_dir(project, "tx_bad_meta").exists())

            # P1-A22: idempotency_begin 过期 completed 记录允许重新执行
            wb.initialize(project)
            first = wb.idempotency_begin(project, actor="a", project_id="p", action="act",
                                         op_id="exp-1", params={"x": 1}, ttl_hours=1)
            self.assertEqual(first["status"], "new")
            wb.idempotency_complete(project, actor="a", project_id="p", action="act",
                                    op_id="exp-1", response={"ok": True})
            with wb.write_tx(project) as db:
                db.execute("UPDATE idempotency_keys SET expires_at='2000-01-01T00:00:00+00:00' WHERE op_id='exp-1'")
            reused = wb.idempotency_begin(project, actor="a", project_id="p", action="act",
                                          op_id="exp-1", params={"x": 2}, ttl_hours=1)
            self.assertEqual(reused["status"], "new")

            # P1-A26: revision_plan.check_scope(edits=...) 不再抛 AttributeError
            scope_res = rp.check_scope("甲段原文。\n\n乙段原文。\n", "甲段改写。\n\n乙段原文。\n",
                                       None, edits=[{"original": "甲段原文。", "replacement": "甲段改写。"}])
            self.assertTrue(scope_res["ok"])

            # P1-A23: quick_check 缺章抛 404 ChapterError
            with self.assertRaises(ce.ChapterError) as ctx:
                ce.quick_check(project, 999)
            self.assertEqual(ctx.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
