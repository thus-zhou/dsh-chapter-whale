import json
import tempfile
import unittest
from pathlib import Path

from tests.migration.support import assert_contract_keys, cli_json, fixture, run_cli, tree_hashes

from cw_migrate import inventory


class InventoryTests(unittest.TestCase):
    def test_inventory_manifest_and_contract(self):
        with fixture("0.7.4") as built:
            result, plan = inventory.run_inventory(built.workspace)
            assert_contract_keys(self, result)
            self.assertEqual("inventory", result["state"])
            self.assertEqual(str(plan.fingerprint), result["fromFingerprint"])
            self.assertEqual(64, len(result["manifestHash"]))
            self.assertTrue(result["migrationId"].startswith("migrate_"))
            self.assertTrue(result["bookResults"])
            self.assertEqual(2, len(result["bookResults"]))
            self.assertTrue(any(row["external"] for row in result["bookResults"]))

    def test_inventory_is_read_only_and_creates_no_database(self):
        with fixture("0.8.0") as built:
            before_paths = {path.relative_to(built.workspace).as_posix() for path in built.workspace.rglob("*")}
            before = tree_hashes(built.workspace)
            result, plan = inventory.run_inventory(built.workspace)
            after_paths = {path.relative_to(built.workspace).as_posix() for path in built.workspace.rglob("*")}
            after = tree_hashes(built.workspace)
            self.assertEqual(before_paths, after_paths)
            self.assertEqual(before, after)
            self.assertFalse(any(path.endswith("-wal") for path in after_paths - before_paths))
            self.assertTrue(plan.files)
            self.assertIn("workspace/integration_data/manager.sqlite3", {item.archive_path for item in plan.files})

    def test_inventory_cli_stdout_is_one_json_object(self):
        with fixture("0.7.0") as built:
            process = run_cli(["inventory", "--workspace", str(built.workspace)])
            self.assertEqual(0, process.returncode, process.stderr)
            payload = cli_json(process)
            assert_contract_keys(self, payload)
            self.assertEqual("inventory", payload["state"])
            self.assertEqual(1, len(process.stdout.strip().splitlines()))
            self.assertEqual("", process.stderr.strip())

    def test_inventory_reports_missing_book_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            workspace.mkdir()
            import sqlite3

            db = workspace / "integration_data" / "manager.sqlite3"
            db.parent.mkdir()
            conn = sqlite3.connect(db)
            conn.executescript("CREATE TABLE projects (id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL);")
            conn.execute("INSERT INTO projects VALUES ('gone', ?)", (str(Path(tmp) / "missing"),))
            conn.commit()
            conn.close()
            result, plan = inventory.run_inventory(workspace)
            self.assertTrue(plan.hard_problems)
            self.assertIn("book_root_missing", [row["code"] for row in result["unresolved"]])


if __name__ == "__main__":
    unittest.main()
