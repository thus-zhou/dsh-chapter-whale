import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cw_migrate import backup, shadow
from cw_migrate.restore import run_restore
from cw_migrate.verify import run_verify
from tests.migration.support import fixture, shadow_generation


class MigrationIntegrityTests(unittest.TestCase):
    def test_partial_inventory_survives_detached_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "backup"
            with fixture("0.8.0") as old:
                # Even when every planned byte copies successfully, an inventory gap matters.
                plan = backup.inventory.build_plan(old.workspace)
                plan.unresolved.append({"code": "unreadable_directory", "path": "missing", "detail": "fixture"})
                with patch.object(backup.inventory, "build_plan", return_value=plan):
                    result, manifest = backup.run_backup(old.workspace, destination)
                self.assertEqual("backup-partial", result["state"])
                self.assertEqual(result["unresolved"], manifest["unresolved"])
            restored, _ = run_restore(destination, Path(tmp) / "restored")
            self.assertEqual("restore-failed", restored["state"])
            self.assertIn("unreadable_directory", [i["code"] for i in restored["unresolved"]])

    def test_invalid_report_blocks_shadow_pointer(self):
        with fixture("0.8.0") as old, tempfile.TemporaryDirectory() as tmp:
            report = next((old.workspace / ".publication" / "reports").glob("*.json"))
            report.write_bytes(b"\xff")
            result, _ = shadow.run_shadow(old.workspace, Path(tmp))
            self.assertEqual("shadow-partial", result["state"])
            self.assertIn("invalid_publication_receipt", [i["code"] for i in result["unresolved"]])
            self.assertIsNone(shadow.read_current(Path(tmp)))

    def test_reverse_verify_detects_deleted_report(self):
        with fixture("0.8.0") as old, tempfile.TemporaryDirectory() as tmp:
            result, _ = shadow.run_shadow(old.workspace, Path(tmp))
            self.assertEqual("shadow-complete", result["state"])
            with closing(sqlite3.connect(shadow_generation(tmp) / "workspace.sqlite3")) as conn:
                self.assertGreater(conn.execute("DELETE FROM publication_receipts WHERE kind='report'").rowcount, 0)
                conn.commit()
            result = run_verify(old.workspace, tmp)
            self.assertEqual("verify-failed", result["state"])
            self.assertIn("receipt_not_migrated", [i["code"] for i in result["unresolved"]])
