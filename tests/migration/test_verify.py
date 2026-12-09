import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tests.migration.support import cli_json, fixture, find_entry, run_cli, shadow_generation

from cw_core.errors import Invalid
from cw_core.ports.clock import FixedClock
from cw_migrate import backup, inventory, shadow
from cw_migrate.cutover import GenerationManager, resolve_generation
from cw_migrate.verify import run_verify


class BackupVerificationTests(unittest.TestCase):
    def test_good_backup_verifies(self):
        with fixture("0.7.5") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                result = run_verify(built.workspace, backup_dir)
                self.assertEqual("verified", result["state"], result["unresolved"])
                self.assertEqual([], result["unresolved"])
                self.assertGreater(result["verification"]["backup"]["filesVerified"], 0)
                self.assertIn("workspace/integration_data/costs.sqlite3", result["verification"]["backup"]["sqlite"])

    def test_corrupt_backup_file_is_reported_per_file(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                _result, manifest = backup.run_backup(built.workspace, backup_dir)
                entry = find_entry(manifest, "正文/第1章 星门初开.md")
                stored = backup_dir / entry["storedPath"]
                original = stored.read_bytes()
                stored.write_bytes(original[:-1] + bytes([original[-1] ^ 0xFF]))
                result = run_verify(built.workspace, backup_dir)
                self.assertEqual("verify-failed", result["state"])
                self.assertIn("backup_file_corrupt", [row["code"] for row in result["unresolved"]])
                failures = [row for row in result["unresolved"] if row["code"] == "backup_file_corrupt"]
                self.assertEqual(1, len(failures))
                self.assertTrue(failures[0]["path"].endswith("正文/第1章 星门初开.md"))

    def test_source_change_is_detected(self):
        with fixture("0.7.2") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                chapter = built.books[0].path / "正文" / "第1章 星门初开.md"
                chapter.write_bytes(chapter.read_bytes() + "作者在备份后追加".encode("utf-8"))
                result = run_verify(built.workspace, backup_dir)
                self.assertEqual("verify-failed", result["state"])
                codes = [row["code"] for row in result["unresolved"]]
                self.assertIn("source_changed_since_backup", codes)
                self.assertIn("source_changed", codes)

    def test_sqlite_semantic_change_is_detected(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                manager = built.workspace / "integration_data" / "manager.sqlite3"
                conn = sqlite3.connect(manager)
                try:
                    conn.execute(
                        "INSERT INTO projects VALUES ('new-after-backup', ?)",
                        (str(built.workspace / "books" / "new"),),
                    )
                    conn.commit()
                finally:
                    conn.close()
                result = run_verify(built.workspace, backup_dir)
                codes = [row["code"] for row in result["unresolved"]]
                self.assertIn("sqlite_table_counts_differ", codes)
                failure = next(row for row in result["unresolved"] if row["code"] == "sqlite_table_counts_differ")
                self.assertIn("projects", failure["detail"])

    def test_backup_cli_verify_exit_code(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                process = run_cli(["verify", "--workspace", str(built.workspace), "--destination", str(backup_dir)])
                self.assertEqual(0, process.returncode, process.stderr)
                self.assertEqual("verified", cli_json(process)["state"])
                entry = find_entry(backup.load_manifest(backup_dir), "正文/第1章 星门初开.md")
                (backup_dir / entry["storedPath"]).write_bytes(b"tampered")
                process = run_cli(["verify", "--workspace", str(built.workspace), "--destination", str(backup_dir)])
                self.assertEqual(1, process.returncode)
                self.assertEqual("verify-failed", cli_json(process)["state"])


class ShadowVerificationTests(unittest.TestCase):
    def test_good_shadow_verifies_chapters_and_references(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                result = run_verify(built.workspace, destination)
                self.assertEqual("verified", result["state"], result["unresolved"][:5])
                self.assertEqual(0, result["verification"]["shadow"]["jobsRunnable"])
                self.assertGreater(result["verification"]["shadow"]["chapters"], 0)
                self.assertGreater(result["verification"]["shadow"]["facts"], 0)
                marker_path = shadow_generation(destination) / "verify.json"
                self.assertTrue(marker_path.is_file())
                marker = json.loads(marker_path.read_text(encoding="utf-8"))
                self.assertEqual("shadow-verified", marker["state"])
                self.assertEqual("G1", marker["generation"])
                self.assertEqual(64, len(marker["sourceSignature"]))
                self.assertEqual(64, len(marker["shadowManifestSha256"]))
                self.assertEqual(64, len(marker["workspaceDbSha256"]))
                self.assertTrue(marker["verifiedUtc"])
                manager = GenerationManager(destination, FixedClock())
                self.assertTrue(manager.verify_ready("G1")["ready"])
                self.assertEqual("G1", resolve_generation(destination).generation_id)
                switched = manager.switch("G1")
                self.assertEqual(1, switched["fence"])
                manager.assert_writable("G1", switched["fence"])
                self.assertEqual("G1", manager.current()["generation"])

    def test_allow_empty_generation_verifies_and_switches_when_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "empty"
            workspace.mkdir()
            destination = Path(tmp) / "shadow"
            result, _detail = shadow.run_shadow(workspace, destination, allow_empty=True)
            self.assertEqual("shadow-complete", result["state"], result["unresolved"])
            verified = run_verify(workspace, destination)
            self.assertEqual("verified", verified["state"], verified["unresolved"])
            marker = json.loads((shadow_generation(destination) / "verify.json").read_text(encoding="utf-8"))
            self.assertTrue(marker["allowEmpty"])
            manager = GenerationManager(destination, FixedClock())
            self.assertTrue(manager.verify_ready("G1")["ready"])
            self.assertEqual(1, manager.switch("G1")["fence"])

    def test_tampered_workspace_database_breaks_the_verify_binding(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                self.assertEqual("verified", run_verify(built.workspace, destination)["state"])
                database = shadow_generation(destination) / "workspace.sqlite3"
                database.write_bytes(database.read_bytes() + b"tamper")
                manager = GenerationManager(destination, FixedClock())
                with self.assertRaises(Invalid) as context:
                    manager.verify_ready("G1")
                self.assertIn(
                    "verify.json:workspaceDbSha256",
                    context.exception.details["missing"],
                )

    def test_tampered_shadow_manifest_breaks_the_verify_binding(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                self.assertEqual("verified", run_verify(built.workspace, destination)["state"])
                manifest = shadow_generation(destination) / "shadow-manifest.json"
                manifest.write_text(manifest.read_text(encoding="utf-8") + " ", encoding="utf-8")
                manager = GenerationManager(destination, FixedClock())
                with self.assertRaises(Invalid) as context:
                    manager.verify_ready("G1")
                self.assertIn(
                    "verify.json:shadowManifestSha256",
                    context.exception.details["missing"],
                )

    def test_runnable_job_is_rejected(self):
        with fixture("0.7.5") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                db = sqlite3.connect(str(shadow_generation(destination) / "workspace.sqlite3"))
                try:
                    db.execute("UPDATE jobs SET runnable=1")
                    db.commit()
                finally:
                    db.close()
                result = run_verify(built.workspace, destination)
                self.assertEqual("verify-failed", result["state"])
                self.assertIn("imported_job_runnable", [row["code"] for row in result["unresolved"]])

    def test_missing_chapter_object_is_rejected(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                workspace = sqlite3.connect(str(shadow_generation(destination) / "workspace.sqlite3"))
                try:
                    book_id = workspace.execute("SELECT book_id FROM books").fetchone()[0]
                finally:
                    workspace.close()
                db = sqlite3.connect(str(shadow_generation(destination) / "books" / book_id / "book.sqlite3"))
                try:
                    object_path = db.execute("SELECT object_path FROM chapters LIMIT 1").fetchone()[0]
                finally:
                    db.close()
                (shadow_generation(destination) / object_path).unlink()
                result = run_verify(built.workspace, destination)
                self.assertEqual("verify-failed", result["state"])
                self.assertIn("chapter_object_missing", [row["code"] for row in result["unresolved"]])

    def test_chapter_hash_tamper_is_rejected(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                workspace = sqlite3.connect(str(shadow_generation(destination) / "workspace.sqlite3"))
                try:
                    book_id = workspace.execute("SELECT book_id FROM books").fetchone()[0]
                finally:
                    workspace.close()
                db = sqlite3.connect(str(shadow_generation(destination) / "books" / book_id / "book.sqlite3"))
                try:
                    db.execute("UPDATE chapters SET sha256=?", ("0" * 64,))
                    db.commit()
                finally:
                    db.close()
                result = run_verify(built.workspace, destination)
                self.assertEqual("verify-failed", result["state"])
                self.assertIn("chapter_sha_mismatch", [row["code"] for row in result["unresolved"]])


if __name__ == "__main__":
    unittest.main()
