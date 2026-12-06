import collections
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.migration.support import fixture, find_entry, tree_hashes

from cw_migrate import backup, legacy
from cw_migrate.backup import BackupError, DestinationInvalid, run_backup


class BackupTests(unittest.TestCase):
    def test_manifest_records_lengths_hashes_modes_and_types(self):
        with fixture("0.7.4") as built:
            with tempfile.TemporaryDirectory() as tmp:
                result, manifest = run_backup(built.workspace, Path(tmp) / "backup")
                self.assertEqual("backup-complete", result["state"], result["unresolved"])
                self.assertEqual(64, len(result["manifestHash"]))
                chapter = next(
                    entry
                    for entry in manifest["files"]
                    if entry["archivePath"].endswith("正文/第1章 星门初开.md")
                    and entry["sourcePath"].startswith(str(built.books[0].path))
                )
                source = built.books[0].chapters[0]
                self.assertEqual(len(source.read_bytes()), chapter["length"])
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), chapter["sourceSha256"])
                self.assertEqual(stat_mode(source), chapter["mode"] & 0o777)
                self.assertEqual("file", chapter["type"])
                self.assertTrue((Path(tmp) / "backup" / chapter["storedPath"]).is_file())
                manager = find_entry(manifest, "integration_data/manager.sqlite3")
                self.assertEqual("sqlite", manager["type"])
                self.assertTrue(manager["sqlite"]["ok"])
                self.assertEqual("ok", manager["sqlite"]["integrity"])
                self.assertEqual(0, manager["sqlite"]["foreignKeyViolations"])
                self.assertEqual(len(built.books), manager["sqlite"]["counts"]["projects"])

    def test_external_book_is_backed_up(self):
        with fixture("0.7.4") as built:
            with tempfile.TemporaryDirectory() as tmp:
                result, manifest = run_backup(built.workspace, Path(tmp) / "backup")
                external = [entry for entry in manifest["files"] if entry["archivePath"].startswith("books/")]
                self.assertTrue(any(str(built.external_book.path) in entry["sourcePath"] for entry in external))
                external_chapter = [
                    entry
                    for entry in manifest["files"]
                    if entry["kind"] == "chapter" and entry["sourcePath"].startswith(str(built.external_book.path))
                ]
                self.assertTrue(external_chapter)

    def test_wal_only_committed_row_and_sidecars_are_preserved(self):
        with fixture("0.7.5") as built:
            costs_path = built.workspace / "integration_data" / "costs.sqlite3"
            self.assertTrue(Path(str(costs_path) + "-wal").is_file())
            with tempfile.TemporaryDirectory() as tmp:
                result, manifest = run_backup(built.workspace, Path(tmp) / "backup")
                self.assertEqual("backup-complete", result["state"])
                entry = find_entry(manifest, "integration_data/costs.sqlite3")
                self.assertEqual(3, entry["sqlite"]["counts"]["usage_events"])
                wal_entry = find_entry(manifest, "integration_data/costs.sqlite3-wal")
                self.assertEqual("sqlite-wal", wal_entry["type"])
                self.assertTrue(wal_entry["storedPath"].startswith("sidecars/"))
                self.assertEqual(
                    hashlib.sha256(Path(str(costs_path) + "-wal").read_bytes()).hexdigest(),
                    wal_entry["sourceSha256"],
                )
                stored_db = Path(tmp) / "backup" / entry["storedPath"]
                conn = sqlite3.connect(str(stored_db))
                try:
                    rows = [row[0] for row in conn.execute("SELECT id FROM usage_events ORDER BY id")]
                finally:
                    conn.close()
                self.assertIn("cost-wal-only", rows)

    def test_credentials_are_encrypted_and_never_stored_plaintext(self):
        with fixture("0.8.0") as built:
            source = built.workspace / "accounts" / "acc-main" / "state.json"
            plaintext = source.read_bytes()
            with tempfile.TemporaryDirectory() as tmp:
                result, manifest = run_backup(built.workspace, Path(tmp) / "backup", passphrase_file=write_passphrase(Path(tmp)))
                entry = find_entry(manifest, "accounts/acc-main/state.json")
                self.assertTrue(entry["encrypted"])
                self.assertTrue(entry["storedPath"].endswith(".cwenc"))
                stored = Path(tmp) / "backup" / entry["storedPath"]
                self.assertNotIn(plaintext, stored.read_bytes())
                self.assertEqual(2, result["backup"]["encryptedFiles"])
                key = backup.key_from_manifest(
                    manifest, Path(tmp) / "backup", passphrase_file=Path(tmp) / "passphrase.txt"
                )
                self.assertEqual(plaintext, backup.decrypt_bytes(stored.read_bytes(), key.enc_key, key.mac_key))
                ai_entry = find_entry(manifest, "integration_data/ai_config.json")
                self.assertTrue(ai_entry["encrypted"])
                self.assertNotIn(b"fixture-provider", (Path(tmp) / "backup" / ai_entry["storedPath"]).read_bytes())

    def test_destination_equal_nested_or_containing_source_is_refused(self):
        with fixture("0.7.0") as built:
            with self.assertRaises(DestinationInvalid):
                run_backup(built.workspace, built.workspace)
            with self.assertRaises(DestinationInvalid):
                run_backup(built.workspace, built.workspace / "backup")
            with self.assertRaises(DestinationInvalid):
                run_backup(built.workspace, built.workspace.parent)

    def test_insufficient_free_space_is_refused(self):
        usage = collections.namedtuple("usage", "total used free")
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                with mock.patch("cw_migrate.backup.shutil.disk_usage", return_value=usage(10, 10, 10)):
                    with self.assertRaises(BackupError) as context:
                        run_backup(built.workspace, Path(tmp) / "backup")
                    self.assertIn("insufficient free space", str(context.exception))

    def test_symlinks_are_recorded_and_skipped(self):
        with fixture("0.7.0") as built:
            outside = built.root / "outside.txt"
            outside.write_text("outside", encoding="utf-8")
            esc = built.workspace / "escape-link"
            inside = built.workspace / "inside-link.md"
            try:
                esc.symlink_to(outside)
                inside.symlink_to(built.workspace / "integration_data" / "manifest.json")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable on this platform")
            with tempfile.TemporaryDirectory() as tmp:
                result, manifest = run_backup(built.workspace, Path(tmp) / "backup")
                escape_entry = find_entry(manifest, "escape-link")
                self.assertEqual("symlink", escape_entry["type"])
                self.assertEqual("symlink_escapes_scope", escape_entry["excludedReason"])
                inside_entry = find_entry(manifest, "inside-link.md")
                self.assertEqual("symlink", inside_entry["excludedReason"])
                self.assertIn("symlink_escapes_scope", result["excludedByReason"])
                self.assertIn("symlink", result["excludedByReason"])
                self.assertFalse((Path(tmp) / "backup" / "files" / "workspace" / "escape-link").exists())

    def test_source_is_unchanged_by_backup(self):
        with fixture("0.8.0") as built:
            before = tree_hashes(built.workspace)
            external_before = tree_hashes(built.external_book.path)
            with tempfile.TemporaryDirectory() as tmp:
                run_backup(built.workspace, Path(tmp) / "backup")
            self.assertEqual(before, tree_hashes(built.workspace))
            self.assertEqual(external_before, tree_hashes(built.external_book.path))

    def test_manifest_hash_is_deterministic_for_the_same_key(self):
        with fixture("0.7.2") as built:
            with tempfile.TemporaryDirectory() as tmp:
                passphrase = Path(tmp) / "pass.txt"
                passphrase.write_bytes(b"correct horse battery staple")
                first, _ = run_backup(built.workspace, Path(tmp) / "backup-a", passphrase_file=passphrase)
                second, _ = run_backup(built.workspace, Path(tmp) / "backup-b", passphrase_file=passphrase)
                self.assertEqual(first["manifestHash"], second["manifestHash"])


def stat_mode(path: Path) -> int:
    import stat

    return stat.S_IMODE(path.stat().st_mode)


def write_passphrase(root: Path) -> Path:
    path = root / "passphrase.txt"
    path.write_bytes(b"correct horse battery staple")
    return path


if __name__ == "__main__":
    unittest.main()
