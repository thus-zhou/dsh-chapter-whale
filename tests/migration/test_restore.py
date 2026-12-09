import hashlib
import os
import stat
import tempfile
import unittest
from pathlib import Path

from tests.migration.support import assert_owner_only
from tests.migration.support import database_counts, fixture, find_entry

from cw_migrate import backup
from cw_migrate.backup import BackupError, DestinationInvalid
from cw_migrate.restore import RestoreError, run_restore


class RestoreDrillTests(unittest.TestCase):
    def test_restore_is_byte_identical_and_standalone(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                _result, manifest = backup.run_backup(built.workspace, backup_dir)
                destination = Path(tmp) / "restore"
                result, restore_map = run_restore(backup_dir, destination)
                self.assertEqual("restore-verified", result["state"], result["restore"]["perFileDifferences"][:3])
                self.assertEqual(len(manifest["files"]) - len(
                    [entry for entry in manifest["files"] if entry["type"] == "symlink" or entry.get("excludedReason")]
                ), result["restore"]["filesExpected"])
                for entry in manifest["files"]:
                    if entry["type"] == "symlink" or entry.get("excludedReason"):
                        continue
                    rel = entry["restorePath"]
                    if entry["type"] in {"sqlite-wal", "sqlite-shm", "sqlite-journal"}:
                        rel = "sidecars/" + rel
                    restored = destination / rel
                    self.assertTrue(restored.is_file(), rel)
                    self.assertEqual(entry["sha256"], hashlib.sha256(restored.read_bytes()).hexdigest(), rel)
                source_chapter = built.books[0].chapters[1]
                restored_chapters = list(destination.rglob(source_chapter.name))
                self.assertTrue(restored_chapters)
                self.assertIn(source_chapter.read_bytes(), [path.read_bytes() for path in restored_chapters])
                self.assertTrue((destination / "restore-map.json").is_file())
                self.assertEqual(len(built.books), len(restore_map["books"]))

    def test_sqlite_table_counts_match_after_restore(self):
        with fixture("0.7.5") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                _result, manifest = backup.run_backup(built.workspace, backup_dir)
                destination = Path(tmp) / "restore"
                result, _map = run_restore(backup_dir, destination)
                self.assertEqual("restore-verified", result["state"])
                for entry in manifest["files"]:
                    if entry["type"] != "sqlite":
                        continue
                    rel = entry["restorePath"]
                    restored = destination / rel
                    self.assertEqual(entry["sqlite"]["counts"], database_counts(restored), rel)
                self.assertTrue(result["restore"]["sqliteChecks"])

    def test_restore_destination_must_be_empty(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                occupied = Path(tmp) / "occupied"
                occupied.mkdir()
                (occupied / "keep.txt").write_text("keep", encoding="utf-8")
                with self.assertRaises(DestinationInvalid):
                    run_restore(backup_dir, occupied)

    def test_restore_destination_must_not_be_nested_in_source(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                with self.assertRaises(DestinationInvalid):
                    run_restore(backup_dir, built.workspace / "restore")

    def test_corrupt_backup_payload_is_reported_per_file(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                _result, manifest = backup.run_backup(built.workspace, backup_dir)
                entry = find_entry(manifest, "正文/第1章 星门初开.md")
                stored = backup_dir / entry["storedPath"]
                stored.write_bytes(stored.read_bytes() + b"tamper")
                result, _map = run_restore(backup_dir, Path(tmp) / "restore")
                self.assertEqual("restore-failed", result["state"])
                kinds = {row["kind"] for row in result["restore"]["perFileDifferences"]}
                self.assertIn("backup_plaintext_sha_mismatch", kinds)

    def test_passphrase_backup_requires_the_passphrase_for_restore(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                passphrase = Path(tmp) / "passphrase.txt"
                passphrase.write_bytes(b"a passphrase")
                backup_dir = Path(tmp) / "backup"
                result, manifest = backup.run_backup(built.workspace, backup_dir, passphrase_file=passphrase)
                self.assertEqual("passphrase-file", result["backup"]["passphraseSource"])
                self.assertFalse((backup_dir / "backup.key").exists())
                with self.assertRaises(BackupError):
                    run_restore(backup_dir, Path(tmp) / "restore-without-passphrase")
                restored, _map = run_restore(
                    backup_dir, Path(tmp) / "restore-with-passphrase", passphrase_file=passphrase
                )
                self.assertEqual("restore-verified", restored["state"])

    def test_restore_workspace_must_match_the_backup_manifest(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                verified, _map = run_restore(
                    backup_dir, Path(tmp) / "restore-ok", workspace=built.workspace
                )
                self.assertEqual("restore-verified", verified["state"])
                with self.assertRaises(RestoreError):
                    run_restore(
                        backup_dir,
                        Path(tmp) / "restore-wrong",
                        workspace=Path(tmp) / "another-workspace",
                    )

    def test_restored_credential_is_owner_only(self):
        with fixture("0.8.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                backup.run_backup(built.workspace, backup_dir)
                result, _map = run_restore(backup_dir, Path(tmp) / "restore")
                self.assertEqual("restore-verified", result["state"])
                account = next((Path(tmp) / "restore").rglob("accounts/acc-main/state.json"))
                assert_owner_only(self, account)
                self.assertEqual(
                    (built.workspace / "accounts" / "acc-main" / "state.json").read_bytes(),
                    account.read_bytes(),
                )


if __name__ == "__main__":
    unittest.main()
