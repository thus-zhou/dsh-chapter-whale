import sqlite3
import tempfile
import unittest
from pathlib import Path

from tests.migration.support import cli_json, fixture, find_entry, run_cli

from cw_migrate import backup, inventory, shadow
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

    def test_runnable_job_is_rejected(self):
        with fixture("0.7.5") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                db = sqlite3.connect(str(destination / "generations" / "G1" / "workspace.sqlite3"))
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
                workspace = sqlite3.connect(str(destination / "generations" / "G1" / "workspace.sqlite3"))
                try:
                    book_id = workspace.execute("SELECT book_id FROM books").fetchone()[0]
                finally:
                    workspace.close()
                db = sqlite3.connect(str(destination / "generations" / "G1" / "books" / book_id / "book.sqlite3"))
                try:
                    object_path = db.execute("SELECT object_path FROM chapters LIMIT 1").fetchone()[0]
                finally:
                    db.close()
                (destination / "generations" / "G1" / object_path).unlink()
                result = run_verify(built.workspace, destination)
                self.assertEqual("verify-failed", result["state"])
                self.assertIn("chapter_object_missing", [row["code"] for row in result["unresolved"]])

    def test_chapter_hash_tamper_is_rejected(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                shadow.run_shadow(built.workspace, destination)
                workspace = sqlite3.connect(str(destination / "generations" / "G1" / "workspace.sqlite3"))
                try:
                    book_id = workspace.execute("SELECT book_id FROM books").fetchone()[0]
                finally:
                    workspace.close()
                db = sqlite3.connect(str(destination / "generations" / "G1" / "books" / book_id / "book.sqlite3"))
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
