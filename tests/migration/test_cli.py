import json
import tempfile
import unittest
from pathlib import Path

from tests.migration.support import assert_contract_keys, cli_json, fixture, run_cli


class CliContractTests(unittest.TestCase):
    def test_inventory_backup_shadow_verify_restore_cli(self):
        with fixture("0.7.5") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                shadow_dir = Path(tmp) / "shadow"
                restore_dir = Path(tmp) / "restore"
                commands = [
                    (["inventory", "--workspace", str(built.workspace)], "inventory"),
                    (["backup", "--workspace", str(built.workspace), "--destination", str(backup_dir)], "backup-complete"),
                    (["shadow", "--workspace", str(built.workspace), "--destination", str(shadow_dir)], "shadow-complete"),
                    (["verify", "--workspace", str(built.workspace), "--destination", str(backup_dir)], "verified"),
                    (["verify", "--workspace", str(built.workspace), "--destination", str(shadow_dir)], "verified"),
                    (
                        [
                            "restore-drill",
                            "--workspace",
                            str(built.workspace),
                            "--destination",
                            str(restore_dir),
                            "--backup",
                            str(backup_dir),
                        ],
                        "restore-verified",
                    ),
                ]
                for argv, expected_state in commands:
                    process = run_cli(argv)
                    self.assertEqual(0, process.returncode, (argv, process.stderr))
                    self.assertEqual(1, len(process.stdout.strip().splitlines()), process.stdout)
                    payload = cli_json(process)
                    assert_contract_keys(self, payload)
                    self.assertEqual(expected_state, payload["state"], (argv, payload.get("unresolved")))

    def test_interrupted_shadow_exits_three_then_resumes(self):
        with fixture("0.7.4") as built:
            with tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / "shadow"
                process = run_cli(
                    ["shadow", "--workspace", str(built.workspace), "--destination", str(destination)],
                    env={"CW_MIGRATE_INTERRUPT_AT": "pointer_before"},
                )
                self.assertEqual(3, process.returncode, process.stderr)
                payload = cli_json(process)
                self.assertEqual("interrupted", payload["state"])
                self.assertIn("migration_interrupted", [row["code"] for row in payload["unresolved"]])
                process = run_cli(
                    ["shadow", "--workspace", str(built.workspace), "--destination", str(destination)]
                )
                self.assertEqual(0, process.returncode, process.stderr)
                self.assertEqual("shadow-complete", cli_json(process)["state"])

    def test_relative_workspace_fails_with_json(self):
        process = run_cli(["inventory", "--workspace", "relative/path"])
        self.assertEqual(1, process.returncode)
        payload = cli_json(process)
        assert_contract_keys(self, payload)
        self.assertEqual("failed", payload["state"])

    def test_verify_failure_exits_one(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                run_cli(["backup", "--workspace", str(built.workspace), "--destination", str(backup_dir)])
                manifest = json.loads((backup_dir / "backup-manifest.json").read_text(encoding="utf-8"))
                entry = next(row for row in manifest["files"] if row["archivePath"].endswith("正文/第1章 星门初开.md"))
                (backup_dir / entry["storedPath"]).write_bytes(b"corrupt")
                process = run_cli(["verify", "--workspace", str(built.workspace), "--destination", str(backup_dir)])
                self.assertEqual(1, process.returncode)
                self.assertEqual("verify-failed", cli_json(process)["state"])

    def test_shadow_refuses_empty_and_root_level_workspaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty"
            empty.mkdir()
            destination = Path(tmp) / "shadow-empty"
            process = run_cli(["shadow", "--workspace", str(empty), "--destination", str(destination)])
            self.assertEqual(1, process.returncode, process.stderr)
            payload = cli_json(process)
            self.assertEqual("failed", payload["state"])
            self.assertIn("no_books", [row["code"] for row in payload["unresolved"]])
            self.assertFalse((destination / ".chapterwhale" / "current.json").exists())

            process = run_cli(
                ["shadow", "--workspace", str(empty), "--destination", str(destination), "--allow-empty"]
            )
            self.assertEqual(0, process.returncode, process.stderr)
            self.assertEqual("shadow-complete", cli_json(process)["state"])

            root_layout = Path(tmp) / "root-layout"
            (root_layout / "正文").mkdir(parents=True)
            (root_layout / "正文" / "0001 第一章.md").write_text("# 第一章\n", encoding="utf-8")
            process = run_cli(
                ["shadow", "--workspace", str(root_layout), "--destination", str(Path(tmp) / "shadow-root")]
            )
            self.assertEqual(1, process.returncode, process.stderr)
            payload = cli_json(process)
            self.assertEqual("failed", payload["state"])
            self.assertIn("root_chapters_unsupported", [row["code"] for row in payload["unresolved"]])

    def test_restore_drill_workspace_mismatch_fails(self):
        with fixture("0.7.0") as built:
            with tempfile.TemporaryDirectory() as tmp:
                backup_dir = Path(tmp) / "backup"
                run_cli(["backup", "--workspace", str(built.workspace), "--destination", str(backup_dir)])
                process = run_cli(
                    [
                        "restore-drill",
                        "--workspace",
                        str(Path(tmp) / "wrong-workspace"),
                        "--destination",
                        str(Path(tmp) / "restore"),
                        "--backup",
                        str(backup_dir),
                    ]
                )
                self.assertEqual(1, process.returncode, process.stderr)
                self.assertEqual("failed", cli_json(process)["state"])

    def test_unknown_command_does_not_emit_json(self):
        process = run_cli(["nope"])
        self.assertNotEqual(0, process.returncode)
        self.assertEqual("", process.stdout.strip())


if __name__ == "__main__":
    unittest.main()
