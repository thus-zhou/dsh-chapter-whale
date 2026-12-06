import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_legacy import TAGS, build_fixture
from tests.migration.support import confirm_external_roots, shadow_counts, shadow_generation, tree_hashes

from cw_migrate import backup, inventory, restore, shadow, verify


class AllGenerationsTests(unittest.TestCase):
    def test_every_legacy_generation_inventories_backs_up_shadows_and_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            for tag in TAGS:
                with self.subTest(tag=tag):
                    built = build_fixture(tag, Path(tmp) / tag.replace(".", "_"))
                    confirm_external_roots(built)
                    before = tree_hashes(built.workspace)
                    external_before = tree_hashes(built.external_book.path) if built.external_book else {}

                    inv, plan = inventory.run_inventory(built.workspace)
                    self.assertEqual(tag, inv["fromFingerprint"].split(":", 1)[1])
                    self.assertEqual("inventory", inv["state"])
                    self.assertEqual(len(plan.books), len(inv["bookResults"]))

                    backup_dir = Path(tmp) / f"backup_{tag}"
                    backup_result, manifest = backup.run_backup(built.workspace, backup_dir)
                    self.assertEqual("backup-complete", backup_result["state"], backup_result["unresolved"])
                    self.assertEqual(len(plan.books), len(manifest["books"]))

                    verified_backup = verify.run_verify(built.workspace, backup_dir)
                    self.assertEqual("verified", verified_backup["state"], verified_backup["unresolved"][:3])

                    shadow_dir = Path(tmp) / f"shadow_{tag}"
                    shadow_result, _detail = shadow.run_shadow(built.workspace, shadow_dir)
                    self.assertEqual("shadow-complete", shadow_result["state"], shadow_result["unresolved"])
                    self.assertEqual(len(plan.books), len(shadow_result["bookResults"]))
                    self.assertEqual(inv["migrationId"], shadow_result["migrationId"])
                    self.assertEqual(backup_result["migrationId"], shadow_result["migrationId"])

                    verified_shadow = verify.run_verify(built.workspace, shadow_dir)
                    self.assertEqual("verified", verified_shadow["state"], verified_shadow["unresolved"][:3])
                    self.assertEqual(0, verified_shadow["verification"]["shadow"]["jobsRunnable"])

                    restore_dir = Path(tmp) / f"restore_{tag}"
                    restored, restore_map = restore.run_restore(backup_dir, restore_dir)
                    self.assertEqual("restore-verified", restored["state"], restored["restore"]["perFileDifferences"][:3])
                    self.assertEqual(len(plan.books), len(restore_map["books"]))

                    counts = shadow_counts(shadow_dir)
                    for book_id, row in counts["books"].items():
                        self.assertGreaterEqual(row["chapters"], 2, (tag, book_id))
                        self.assertGreaterEqual(row["resources"], 3, (tag, book_id))
                        self.assertGreater(row["facts"], 0, (tag, book_id))

                    self.assertEqual(before, tree_hashes(built.workspace))
                    if built.external_book:
                        self.assertEqual(external_before, tree_hashes(built.external_book.path))
                    built.close()

    def test_05_wal_row_is_visible_in_every_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = build_fixture("0.7.5", Path(tmp) / "fixture")
            confirm_external_roots(built)
            backup_dir = Path(tmp) / "backup"
            _result, manifest = backup.run_backup(built.workspace, backup_dir)
            costs = next(entry for entry in manifest["files"] if entry["archivePath"].endswith("integration_data/costs.sqlite3"))
            self.assertEqual(3, costs["sqlite"]["counts"]["usage_events"])
            shadow_dir = Path(tmp) / "shadow"
            shadow.run_shadow(built.workspace, shadow_dir)
            import sqlite3

            conn = sqlite3.connect(str(shadow_generation(shadow_dir) / "workspace.sqlite3"))
            try:
                payloads = [row[0] for row in conn.execute("SELECT payload_json FROM costs")]
            finally:
                conn.close()
            self.assertTrue(any("cost-wal-only" in payload for payload in payloads))
            built.close()


if __name__ == "__main__":
    unittest.main()
