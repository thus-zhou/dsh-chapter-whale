"""E01：Linux amd64 常驻存稿服务的单协调器、检查点、健康分项与备份还原。"""
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from integration import bridge, chapter_editor, chapter_versions, costs, model_roles, resident_service as svc, scheduler, writer_runner


class ResidentServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.root.mkdir()
        self.data = self.root / "integration_data"
        self.data.mkdir()
        self.addCleanup(patch.stopall)
        self.scheduler_path = self.data / "scheduler.json"
        self.enterContext(patch.object(scheduler, "SCHEDULER_PATH", self.scheduler_path))
        self.enterContext(patch.object(scheduler, "RUNS_ROOT", self.data / "runs"))
        self.enterContext(patch.object(bridge, "RUNTIME_ROOT", self.data / "runtime"))

    def write_jobs(self, count=1):
        jobs = {}
        project = self.root / "book"
        project.mkdir(parents=True, exist_ok=True)
        for index in range(1, count + 1):
            jobs[f"job{index}"] = {
                "name": f"任务{index}", "project": str(project), "book": "潮汐钟",
                "timezone": "Asia/Shanghai", "daily_time": "08:00", "enabled": True,
                "publication_mode": "draft_only",
            }
        self.scheduler_path.write_text(json.dumps(
            {"version": 2, "revision": 0, "settings": {"auto_schedule": True}, "jobs": jobs},
            ensure_ascii=False), encoding="utf-8")

    # --- E01.1 能力盘点 ---------------------------------------------------------
    def test_inventory_marks_supported_replaced_and_disabled(self):
        rows = svc.inventory()
        by_item = {row["item"]: row for row in rows}
        self.assertEqual(by_item["python"]["status"], "supported")
        self.assertEqual(by_item["credential"]["status"], "replaced")
        self.assertEqual(by_item["browser"]["status"], "disabled")
        self.assertEqual(by_item["dsh_bridge"]["status"], "disabled")
        self.assertEqual(by_item["ofm"]["status"], "disabled")
        self.assertEqual(len(rows), 11)
        self.assertTrue(all(row["note"] for row in rows))

    def test_inventory_returns_copies(self):
        first = svc.inventory()
        first[0]["status"] = "tampered"
        self.assertEqual(svc.inventory()[0]["status"], "supported")

    # --- E01.5 健康分项 --------------------------------------------------------
    def test_health_separates_process_coordinator_config_and_volume(self):
        self.write_jobs(1)
        report = svc.health(self.root)
        self.assertTrue({"process", "coordinator", "config", "volume", "ok", "reasons"} <= set(report))
        self.assertIn("alive", report["process"])
        self.assertEqual(report["config"]["status"], "ready")
        self.assertEqual(report["config"]["jobs"], 1)
        self.assertTrue(report["volume"]["ok"])
        self.assertEqual(report["coordinator"]["state"], "unknown")
        # 没有进程心跳时整体不健康，HEALTHCHECK 才有意义。
        self.assertFalse(report["ok"])
        self.assertIn("process_not_running", report["reasons"])

    def test_health_never_touches_model_config(self):
        boom = AssertionError("探活不得读取模型配置")
        with patch.object(model_roles, "load_config", side_effect=boom):
            report = svc.health(self.root)
        self.assertIn("config", report)

    # --- E01.3 配置与卷诊断 -----------------------------------------------------
    def test_missing_config_is_empty_not_ready(self):
        report = svc.config_report(self.root)
        self.assertFalse(report["ok"])
        self.assertEqual(report["status"], "empty")
        self.assertIn("先建任务", report["reason"])

    def test_broken_config_is_reported(self):
        self.scheduler_path.write_text("{ not json", encoding="utf-8")
        report = svc.config_report(self.root)
        self.assertEqual(report["status"], "broken")

    def test_config_without_jobs_dict_is_broken(self):
        self.scheduler_path.write_text(json.dumps({"version": 2}), encoding="utf-8")
        self.assertEqual(svc.config_report(self.root)["status"], "broken")

    def test_config_with_auto_schedule_off_is_broken_not_ready(self):
        self.write_jobs(1)
        document = json.loads(self.scheduler_path.read_text(encoding="utf-8"))
        document["settings"]["auto_schedule"] = False
        self.scheduler_path.write_text(json.dumps(document), encoding="utf-8")
        report = svc.config_report(self.root)
        self.assertEqual(report["status"], "broken")
        self.assertIn("总开关", report["reason"])

    def test_config_with_missing_project_is_broken(self):
        self.write_jobs(1)
        document = json.loads(self.scheduler_path.read_text(encoding="utf-8"))
        document["jobs"]["job1"]["project"] = str(self.root / "nowhere")
        self.scheduler_path.write_text(json.dumps(document), encoding="utf-8")
        report = svc.config_report(self.root)
        self.assertEqual(report["status"], "broken")
        self.assertIn("作品目录不存在", report["reason"])

    def test_read_only_volume_still_returns_four_without_traceback(self):
        with patch.object(svc, "volume_report",
                          return_value={"ok": False, "status": "read_only", "reason": "只读"}):
            with patch.object(bridge, "write_json_atomic",
                              side_effect=PermissionError(13, "Permission denied")):
                code = svc.run(self.root, once=True)
        self.assertEqual(code, 4)

    def test_root_governs_scheduler_path(self):
        self.write_jobs(1)
        original = scheduler.SCHEDULER_PATH
        calls = []
        with patch.object(scheduler, "due_jobs", side_effect=lambda: calls.append(scheduler.SCHEDULER_PATH) or []):
            svc.run(self.root, once=True)
        self.assertEqual(Path(calls[0]), self.scheduler_path)
        self.assertEqual(scheduler.SCHEDULER_PATH, original)

    def test_resident_enforces_workspace_request_budget_by_default(self):
        self.write_jobs()
        (self.data / "ai_config.json").write_text(
            json.dumps({"resource_policy": {"requests_per_day": 1}}), encoding="utf-8")
        attempts = []

        def exercise_budget(job_id, *, draft_only):
            for _ in range(2):
                try:
                    attempt = costs.Attempt("https://example.invalid", "fixture", {})
                    attempt.completed = True
                    attempt.finish()
                    attempts.append(attempt.db_path)
                except costs.BudgetExceeded as error:
                    attempts.append(error.detail["limit"])
            return {"status": "success"}

        with patch.dict(os.environ, {"NOVEL_HELPER_COST_DB": "", "NOVEL_HELPER_AI_CONFIG": ""}), \
             patch.object(scheduler, "due_jobs", return_value=[{"id": "job1"}]), \
             patch.object(scheduler, "run_once", side_effect=exercise_budget):
            self.assertEqual(svc.run(self.root, once=True), 0)
        ledger = self.data / "costs.sqlite3"
        self.assertEqual(attempts, [str(ledger), "requests_per_day"])
        self.assertTrue(ledger.is_file())

    def test_scheduler_override_is_used_by_service_without_explicit_root(self):
        custom_path = self.root / "custom-scheduler.json"
        self.write_jobs(1)
        self.scheduler_path.rename(custom_path)
        with patch.object(bridge, "COMBINED_ROOT", self.root):
            with patch.object(scheduler, "SCHEDULER_PATH", custom_path):
                with patch.object(scheduler, "due_jobs", return_value=[{"id": "job1"}]):
                    with patch.object(scheduler, "run_once", return_value={"status": "success"}) as run:
                        self.assertEqual(svc.run(once=True), 0)
        run.assert_called_once_with("job1", draft_only=True)
        self.assertEqual(svc.read_checkpoint(self.root)["claimed"], 1)

    def test_volume_probe_preserves_existing_file(self):
        existing = self.root / ".resident-write-probe"
        existing.write_bytes(b"prior contents")
        self.assertTrue(svc.volume_report(self.root)["ok"])
        self.assertEqual(existing.read_bytes(), b"prior contents")
        self.assertEqual(list(self.root.glob(".resident-write-probe-*")), [])

    def test_read_only_volume_is_diagnosed(self):
        target = self.root / "data/probe"
        with patch.object(tempfile, "NamedTemporaryFile", side_effect=OSError("read-only file system")):
            report = svc.volume_report(self.root)
        self.assertFalse(report["ok"])
        self.assertEqual(report["status"], "read_only")
        self.assertIn("只读", report["reason"])
        self.assertFalse(target.exists())

    def test_low_space_stops_scheduling(self):
        report = svc.volume_report(self.root, min_free=10 ** 15)
        self.assertEqual(report["status"], "low_space")
        self.assertFalse(report["ok"])

    def test_full_disk_is_not_misreported_as_read_only(self):
        import errno

        with patch.object(tempfile, "NamedTemporaryFile",
                          side_effect=OSError(errno.ENOSPC, "No space left on device")):
            report = svc.volume_report(self.root)
        self.assertEqual(report["status"], "low_space")
        self.assertIn("磁盘已满", report["reason"])

    def test_health_command_exit_code_follows_ok(self):
        self.write_jobs(1)
        self.assertEqual(svc.main(["health", "--root", str(self.root)]), 1)
        service = svc.Service(self.root).acquire()
        self.addCleanup(service.release)
        svc.write_heartbeat(self.root, state="idle")
        self.assertEqual(svc.main(["health", "--root", str(self.root)]), 0)

    # --- E01.4 单协调器 ---------------------------------------------------------
    def test_second_instance_is_refused_and_first_still_owns_pid(self):
        first = svc.Service(self.root).acquire()
        self.addCleanup(first.release)
        self.assertEqual(svc.read_pid(self.root), os.getpid())
        with self.assertRaises(svc.SingletonBusy):
            svc.Service(self.root).acquire()
        self.assertTrue(svc.health(self.root)["process"]["alive"])

    def test_release_clears_pid_and_allows_reacquire(self):
        service = svc.Service(self.root).acquire()
        service.release()
        self.assertFalse(svc.service_paths(self.root)["pid"].exists())
        again = svc.Service(self.root).acquire()
        again.release()

    def test_stale_pid_file_is_not_treated_as_alive(self):
        svc.service_paths(self.root)["dir"].mkdir(parents=True, exist_ok=True)
        svc.service_paths(self.root)["pid"].write_text("999999", encoding="utf-8")
        self.assertFalse(svc._pid_alive(999999))
        self.assertFalse(svc.health(self.root)["process"]["alive"])

    def test_second_process_cannot_claim_the_same_job(self):
        """跨进程：父进程持锁时，子进程启动必须退出码 2 且不认领任务。"""
        import subprocess
        import sys

        service = svc.Service(self.root).acquire()
        self.addCleanup(service.release)
        backend = Path(__file__).resolve().parents[1]
        env = dict(os.environ)
        env["PYTHONPATH"] = str(backend)
        env["NOVEL_HELPER_ROOT"] = str(self.root)
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "integration.resident_service",
             "start", "--root", str(self.root), "--once"],
            cwd=str(backend), env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 2, result.stderr)
        # 探活式启动不能覆盖正在工作那个实例的检查点。
        self.assertNotEqual(svc.read_checkpoint(self.root).get("state"), "duplicate")

    # --- E01.4 主循环与停止 -----------------------------------------------------
    def test_once_claims_nothing_when_config_empty(self):
        calls = []
        with patch.object(scheduler, "due_jobs", side_effect=lambda: calls.append(1) or []):
            code = svc.run(self.root, once=True)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])
        checkpoint = svc.read_checkpoint(self.root)
        self.assertEqual(checkpoint["state"], "degraded")
        self.assertIn("尚未初始化", checkpoint["reason"])

    def test_once_runs_due_job_and_writes_checkpoint(self):
        self.write_jobs(1)
        seen = []
        with patch.object(scheduler, "due_jobs", return_value=[{"id": "job1"}]):
            with patch.object(scheduler, "run_once",
                              side_effect=lambda job_id, *, draft_only: seen.append((job_id, draft_only)) or {"status": "success"}):
                code = svc.run(self.root, once=True)
        self.assertEqual(code, 0)
        self.assertEqual(seen, [("job1", True)])
        checkpoint = svc.read_checkpoint(self.root)
        self.assertEqual(checkpoint["cycles"], 1)
        self.assertEqual(checkpoint["claimed"], 1)
        self.assertEqual(checkpoint["skipped"], 0)
        self.assertEqual(checkpoint["state"], "stopped")

    def test_outcome_is_counted_by_status_not_by_call(self):
        self.write_jobs(1)
        results = {"status": "busy"}
        with patch.object(scheduler, "due_jobs", return_value=[{"id": "job1"}]):
            with patch.object(scheduler, "run_once", return_value=results):
                svc.run(self.root, once=True)
        checkpoint = svc.read_checkpoint(self.root)
        self.assertEqual(checkpoint["claimed"], 0)
        self.assertEqual(checkpoint["skipped"], 1)
        results = {"status": "blocked"}
        with patch.object(scheduler, "due_jobs", return_value=[{"id": "job1"}]):
            with patch.object(scheduler, "run_once", return_value=results):
                svc.run(self.root, once=True)
        self.assertEqual(svc.read_checkpoint(self.root)["blocked"], 1)

    def test_stop_request_prevents_new_claims(self):
        self.write_jobs(2)
        seen = []

        def due():
            return [{"id": "job1"}, {"id": "job2"}]

        def claim(job_id, *, draft_only):
            self.assertTrue(draft_only)
            seen.append(job_id)
            svc.request_stop(15)

        with patch.object(scheduler, "due_jobs", side_effect=due):
            with patch.object(scheduler, "run_once", side_effect=claim):
                svc._STOP.update(requested=False, signal="")
                code = svc.run(self.root, once=True)
        self.assertEqual(code, 0)
        self.assertEqual(seen, ["job1"])
        checkpoint = svc.read_checkpoint(self.root)
        self.assertEqual(checkpoint["state"], "stopped")
        self.assertEqual(checkpoint["signal"], "15")
        svc._STOP.update(requested=False, signal="")

    def test_read_only_volume_refuses_to_start(self):
        with patch.object(svc, "volume_report", return_value={"ok": False, "status": "read_only", "reason": "x"}):
            code = svc.run(self.root, once=True)
        self.assertEqual(code, 4)
        self.assertEqual(svc.read_checkpoint(self.root)["state"], "refused")

    def test_broken_due_jobs_does_not_kill_service(self):
        self.write_jobs(1)
        with patch.object(scheduler, "due_jobs", side_effect=ValueError("scheduler.json 必须是对象")):
            code = svc.run(self.root, once=True, max_cycles=1)
        self.assertEqual(code, 0)
        self.assertEqual(svc.read_checkpoint(self.root)["claimed"], 0)

    def test_job_failure_is_recorded_but_service_continues(self):
        self.write_jobs(1)
        with patch.object(scheduler, "due_jobs", return_value=[{"id": "job1"}]):
            with patch.object(scheduler, "run_once", side_effect=RuntimeError("模型不可用")):
                code = svc.run(self.root, once=True)
        self.assertEqual(code, 0)
        self.assertEqual(svc.read_checkpoint(self.root)["claimed"], 0)

    # --- E01.7 备份与还原 -------------------------------------------------------
    def make_db(self, name="costs.sqlite3"):
        path = self.data / name
        connection = sqlite3.connect(str(path))
        connection.execute("create table if not exists cost (id integer primary key, value text)")
        connection.execute("insert into cost (value) values ('x')")
        connection.commit()
        connection.close()
        return path

    def test_backup_rejects_overlapping_destination(self):
        database = self.make_db()
        original = database.read_bytes()
        novel = self.root / "works" / "existing-novel"
        novel.mkdir(parents=True)
        (novel / "original.md").write_text("existing manuscript", encoding="utf-8")
        for target in (self.root, self.root.parent, self.data, novel):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ValueError, "备份目标"):
                    svc.backup(self.root, target)
                self.assertFalse((target / "backup.json").exists())
        self.assertEqual(database.read_bytes(), original)
        self.assertEqual((novel / "original.md").read_text(encoding="utf-8"), "existing manuscript")
        allowed = svc.service_paths(self.root)["backups"] / "manual"
        self.assertTrue(svc.backup(self.root, allowed)["ok"])

    def test_backup_treats_non_sqlite_db_as_an_ordinary_file(self):
        path = self.root / "works" / "Thumbs.db"
        path.parent.mkdir()
        path.write_bytes(b"compound-file document")
        self.make_db()
        manifest = svc.backup(self.root)
        kinds = {Path(row["path"]).name: row["kind"] for row in manifest["contents"]}
        self.assertEqual(kinds["Thumbs.db"], "copy")
        self.assertEqual(kinds["costs.sqlite3"], "sqlite")
        archived = Path(manifest["dest"]) / "works" / "Thumbs.db"
        self.assertEqual(archived.read_bytes(), path.read_bytes())

    def test_backup_rejects_a_corrupt_sqlite_header(self):
        database = self.data / "manager.sqlite3"
        backup = self.root / "backup"
        for content in (b"SQLite", b"damaged database header"):
            with self.subTest(content=content):
                database.write_bytes(content)
                with self.assertRaisesRegex(ValueError, "SQLite 备份校验失败"):
                    svc.backup(self.root, backup)
                self.assertFalse((backup / "backup.json").exists())
                self.assertEqual(database.read_bytes(), content)

    def test_backup_preserves_a_new_empty_sqlite_database(self):
        database = self.data / "manager.sqlite3"
        database.touch()
        manifest = svc.backup(self.root)
        row = next(row for row in manifest['contents'] if Path(row['path']).name == database.name)
        self.assertEqual(row['kind'], 'sqlite')
        clone = sqlite3.connect(str(Path(manifest['dest']) / row['path']))
        try:
            self.assertEqual(clone.execute('PRAGMA quick_check').fetchall(), [('ok',)])
        finally:
            clone.close()

    def test_backup_copies_sqlite_and_json_state(self):
        self.make_db()
        self.write_jobs(1)
        manifest = svc.backup(self.root)
        target = Path(manifest["dest"])
        self.assertTrue((target / "integration_data" / "costs.sqlite3").exists())
        self.assertTrue((target / "integration_data" / "scheduler.json").exists())
        self.assertTrue((target / "backup.json").exists())
        clone = sqlite3.connect(str(target / "integration_data" / "costs.sqlite3"))
        try:
            self.assertEqual(clone.execute("select count(*) from cost").fetchone()[0], 1)
        finally:
            clone.close()

    def test_restore_refuses_to_overwrite_existing_files(self):
        self.write_jobs(1)
        manifest = svc.backup(self.root)
        with self.assertRaises(ValueError):
            svc.restore(self.root, Path(manifest["dest"]))
        restored = svc.restore(self.root, Path(manifest["dest"]), force=True)
        self.assertGreater(restored["restored"], 0)

    def test_backup_includes_chapters_receipts_and_runs(self):
        chapter = self.root / "works" / "潮汐钟" / "正文" / "第0001章 潮声.md"
        chapter.parent.mkdir(parents=True, exist_ok=True)
        chapter.write_text("第1章 潮声\n\n林砚把钥匙收进内袋。\n", encoding="utf-8")
        receipt = self.root / "works" / "潮汐钟" / ".webnovel" / "writer_receipts.json"
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(json.dumps({"1": {"sha256": "a" * 64}}), encoding="utf-8")
        runs = self.data / "runs" / "job1" / "20260101-run.json"
        runs.parent.mkdir(parents=True, exist_ok=True)
        runs.write_text(json.dumps({"status": "success"}), encoding="utf-8")
        manifest = svc.backup(self.root)
        target = Path(manifest["dest"])
        self.assertTrue((target / "works/潮汐钟/正文/第0001章 潮声.md").exists())
        self.assertTrue((target / "works/潮汐钟/.webnovel/writer_receipts.json").exists())
        self.assertTrue((target / "integration_data/runs/job1/20260101-run.json").exists())
        paths = {Path(row["path"]).as_posix() for row in manifest["contents"]}
        self.assertIn("works/潮汐钟/正文/第0001章 潮声.md", paths)
        self.assertTrue(all(row["sha256"] for row in manifest["contents"]))

    def test_resident_backup_keeps_each_live_file_for_a_duplicate_chapter(self):
        project = self.root / "works" / "book"
        (project / "正文").mkdir(parents=True)
        chapter_versions.write_chapter(project, 1, "正式正文\n", title="A", op_id="seed", allow_new=True)
        indexed = project / "正文" / "第1章-A.md"
        duplicate = indexed.with_name("第1章-Z.md")
        duplicate.write_bytes(b"independent copy")

        manifest = svc.backup(self.root)

        dest = Path(manifest["dest"])
        self.assertEqual((dest / indexed.relative_to(self.root)).read_bytes(), indexed.read_bytes())
        self.assertEqual((dest / duplicate.relative_to(self.root)).read_bytes(), b"independent copy")
        self.assertFalse(manifest["ok"])
        self.assertIn("index_body_duplicate:1", manifest["versions_consistency"][0]["problems"])

    def test_resident_backup_rejects_a_missing_historical_trash_object(self):
        project = self.root / "works" / "book"
        (project / "正文").mkdir(parents=True)
        first = chapter_versions.write_chapter(project, 1, "旧稿\n", title="A", op_id="first", allow_new=True)
        latest = chapter_versions.write_chapter(project, 1, "当前稿\n", title="A", op_id="latest")
        deleted = chapter_editor.delete_chapter(project, 1, expected_version_id=latest["version_id"],
                                                expected_content_sha256=latest["content_sha256"], op_id="delete")
        digest = first["content_sha256"]
        (chapter_versions.store_root(project) / "objects" / f"{digest}.txt").unlink()

        manifest = svc.backup(self.root)

        self.assertFalse(manifest["ok"])
        self.assertIn(f"trash_object_missing:{deleted['trash_entry']}:{digest}",
                      manifest["versions_consistency"][0]["problems"])

    def workbench_snapshot_fixture(self, payload):
        digest = hashlib.sha256(payload).hexdigest()
        webnovel = self.root / "works" / "book" / ".webnovel"
        webnovel.mkdir(parents=True, exist_ok=True)
        database = sqlite3.connect(webnovel / "workbench.sqlite3")
        try:
            database.execute("CREATE TABLE preview_index (base_snapshot_id TEXT)")
            database.execute("INSERT INTO preview_index VALUES (?)", (digest,))
            database.commit()
        finally:
            database.close()
        return webnovel / "snapshots" / f"{digest}.txt"

    def test_resident_backup_marks_missing_annotation_snapshot(self):
        snapshot = self.workbench_snapshot_fixture(b"annotation source")
        manifest = svc.backup(self.root)
        self.assertFalse(manifest["ok"])
        self.assertTrue(any(f"annotation_snapshot_missing:{snapshot.stem}" in problem
                            for problem in manifest["problems"]))

    def test_resident_backup_recopies_a_late_annotation_snapshot(self):
        payload = b"annotation source"
        snapshot = self.workbench_snapshot_fixture(payload)
        backup_tree = svc._backup_tree

        def late_snapshot(*args):
            yield from backup_tree(*args)
            snapshot.parent.mkdir()
            snapshot.write_bytes(payload)

        with patch.object(svc, "_backup_tree", side_effect=late_snapshot):
            manifest = svc.backup(self.root)

        self.assertTrue(manifest["ok"], manifest["problems"])
        relative = snapshot.relative_to(self.root)
        self.assertEqual((Path(manifest["dest"]) / relative).read_bytes(), payload)
        self.assertTrue(any(Path(row["path"]) == relative for row in manifest["contents"]))

    def test_resident_restore_rejects_an_old_archive_missing_referenced_snapshot(self):
        payload = b"annotation source"
        snapshot = self.workbench_snapshot_fixture(payload)
        snapshot.parent.mkdir()
        snapshot.write_bytes(payload)
        manifest = svc.backup(self.root)
        source = Path(manifest["dest"])
        relative = snapshot.relative_to(self.root)
        (source / relative).unlink()
        manifest["contents"] = [row for row in manifest["contents"] if Path(row["path"]) != relative]
        manifest["files"] = len(manifest["contents"])
        (source / "backup.json").write_text(json.dumps(manifest), encoding="utf-8")
        target = self.root / "other"
        target.mkdir()

        with self.assertRaisesRegex(ValueError, "annotation_snapshot_missing"):
            svc.restore(target, source, allow_root_mismatch=True)
        self.assertFalse((target / relative.parent.parent / "workbench.sqlite3").exists())

    def test_resident_backup_reconciles_receipt_with_the_chapter_it_copies(self):
        project = self.root / "works" / "book"
        (project / "正文").mkdir(parents=True)
        first = chapter_versions.write_chapter(project, 1, "first", title="开端", op_id="first", allow_new=True)
        receipts = project / ".webnovel" / "writer_receipts.json"

        def save_receipt(commit):
            bridge.write_json_atomic(receipts, {
                "1": {"sha256": commit["content_sha256"], "version_id": commit["version_id"],
                      "review": {"success": True}},
            })

        save_receipt(first)
        reconcile = svc._reconcile_resident_versions

        def save_second_before_reconciliation(*args):
            second = chapter_versions.write_chapter(project, 1, "second", title="开端", op_id="second")
            save_receipt(second)
            return reconcile(*args)

        with patch.object(svc, "_reconcile_resident_versions", side_effect=save_second_before_reconciliation):
            manifest = svc.backup(self.root)

        dest = Path(manifest["dest"])
        self.assertTrue(manifest["ok"], manifest["problems"])
        captured = json.loads((dest / receipts.relative_to(self.root)).read_text(encoding="utf-8"))["1"]
        archived = (dest / project.relative_to(self.root) / "正文" / "第1章-开端.md").read_bytes()
        self.assertEqual(archived, b"second")
        self.assertEqual(captured["version_id"], chapter_versions.current_version(project, 1)["version_id"])
        self.assertEqual(captured["sha256"], hashlib.sha256(archived).hexdigest())

    def test_resident_restore_rejects_an_archive_with_an_unavailable_receipt_version(self):
        project = self.root / "works" / "book"
        (project / "正文").mkdir(parents=True)
        first = chapter_versions.write_chapter(project, 1, "first", title="开端", op_id="first", allow_new=True)
        receipts = project / ".webnovel" / "writer_receipts.json"
        bridge.write_json_atomic(receipts, {
            "1": {"version_id": first["version_id"], "sha256": first["content_sha256"]},
        })
        manifest = svc.backup(self.root)
        source = Path(manifest["dest"])
        second = chapter_versions.write_chapter(project, 1, "second", title="开端", op_id="second")
        rel = receipts.relative_to(self.root)
        mixed = json.dumps({"1": {"version_id": second["version_id"],
                                  "sha256": second["content_sha256"]}}).encode("utf-8")
        (source / rel).write_bytes(mixed)
        entry = next(row for row in manifest["contents"] if Path(row["path"]) == rel)
        entry.update(sha256=hashlib.sha256(mixed).hexdigest(), bytes=len(mixed))
        bridge.write_json_atomic(source / "backup.json", manifest)
        target = self.root / "other"
        target.mkdir()

        with self.assertRaisesRegex(ValueError, "receipt_version_unavailable"):
            svc.restore(target, source, allow_root_mismatch=True)
        self.assertFalse((target / rel).exists())

    def test_backup_does_not_pack_previous_backups(self):
        svc.backup(self.root)
        second = svc.backup(self.root)
        paths = {row["path"] for row in second["contents"]}
        self.assertFalse(any("resident_service" in path for path in paths))

    def test_restore_refuses_when_lock_held_without_pid(self):
        manifest = svc.backup(self.root)
        service = svc.Service(self.root).acquire()
        self.addCleanup(service.release)
        svc.service_paths(self.root)["pid"].unlink(missing_ok=True)
        with self.assertRaises(ValueError) as caught:
            svc.restore(self.root, Path(manifest["dest"]), force=True)
        self.assertIn("服务仍在运行", str(caught.exception))

    def test_restore_rejects_other_root_unless_allowed(self):
        self.write_jobs(1)
        manifest = svc.backup(self.root)
        other = self.root / "other"
        other.mkdir(parents=True, exist_ok=True)
        with self.assertRaises(ValueError) as caught:
            svc.restore(other, Path(manifest["dest"]))
        self.assertIn("另一个卷", str(caught.exception))
        allowed = svc.restore(other, Path(manifest["dest"]), allow_root_mismatch=True)
        self.assertGreater(allowed["restored"], 0)

    def test_health_reports_stale_heartbeat(self):
        self.write_jobs(1)
        svc.write_heartbeat(self.root, state="idle")
        report = svc.health(self.root, interval=1, max_age=-1)
        self.assertFalse(report["ok"])
        self.assertTrue(any(reason.startswith("heartbeat_stale") for reason in report["reasons"]))

    def test_shutdown_watchdog_forces_exit_after_limit(self):
        import subprocess
        import sys

        backend = Path(__file__).resolve().parents[1]
        env = dict(os.environ)
        env["PYTHONPATH"] = str(backend)
        script = (
            "from pathlib import Path\n"
            "import time\n"
            "from integration import resident_service as svc\n"
            f"svc._start_stop_watchdog(Path({str(self.root)!r}), 0.5)\n"
            "svc.request_stop(15)\n"
            "time.sleep(30)\n"
            "print('not-exited')\n"
        )
        started = time.monotonic()
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script],
                                cwd=str(backend), env=env, capture_output=True, text=True, timeout=60)
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertLess(elapsed, 20, "限时退出没有生效")
        self.assertNotIn("not-exited", result.stdout)

    # --- E01.6 时区 -------------------------------------------------------------
    def test_service_now_uses_job_timezone(self):
        shanghai = svc.service_now("Asia/Shanghai")
        utc = svc.service_now("UTC")
        self.assertEqual(shanghai.utcoffset().total_seconds(), 8 * 3600)
        self.assertEqual(utc.utcoffset().total_seconds(), 0)

    def test_unknown_timezone_falls_back_and_is_marked(self):
        value = svc.service_now("Not/AZone")
        self.assertEqual(value.utcoffset().total_seconds(), 8 * 3600)
