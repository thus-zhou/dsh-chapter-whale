import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from integration import ofm_runtime
from manager import runtime_health

BACKEND = Path(__file__).resolve().parents[1] / "backend"


class DistributionTests(unittest.TestCase):
    def test_each_vendor_license_is_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(BACKEND / "vendor", root / "vendor")
            source = root / "vendor" / "our-free-model-source"
            licenses = sorted(source.rglob("LICENSE"))
            self.assertEqual(3, len(licenses))
            with patch.object(ofm_runtime, "ROOT", root):
                ofm_runtime.verify_source()
                for license_file in licenses:
                    with self.subTest(path=license_file.relative_to(source)):
                        original = license_file.read_bytes()
                        license_file.write_bytes(original + b"changed")
                        with self.assertRaises(ValueError):
                            ofm_runtime.verify_source()
                        license_file.write_bytes(original)

    def test_manager_identity_changes_for_each_agent_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(runtime_health, "__file__", str(root / "manager/runtime_health.py")):
                previous = runtime_health.release_id()
                for name in ("cw_core", "cw_adapters", "cw_domain", "cw_app", "cw_migrate"):
                    directory = root / name / "nested"
                    directory.mkdir(parents=True)
                    (directory / "module.py").write_text("changed", encoding="utf-8")
                    actual = runtime_health.release_id()
                    self.assertNotEqual(previous, actual)
                    previous = actual

    def test_status_edits_match_the_identifier_cell(self):
        from integration import writer_runner  # sets up the vendored writer's import root
        from services.skill_executor import _matches_status_row
        rows = ["| **大铁** | 铁 |", "| **铁** | 缺货 |", "| 铜 | **铁** |"]
        self.assertEqual([rows[1]], [row for row in rows if _matches_status_row(row, "铁")])
        self.assertTrue(_matches_status_row("| 铜 | 1 |", "铜"))

    def test_windows_acl_identity_comes_from_the_process_token(self):
        from integration.credential_codec import windows_acl_principal
        with patch.dict(os.environ, {"SystemRoot": "C:/Windows", "USERNAME": "unrelated"}), \
                patch("subprocess.check_output") as whoami:
            whoami.return_value = b'"service","S-1-5-21-101"'
            self.assertEqual("*S-1-5-21-101", windows_acl_principal.__wrapped__())
            whoami.return_value = b'"unverified-name"'
            with self.assertRaises(OSError):
                windows_acl_principal.__wrapped__()

    def test_baseline_index_requires_matching_git_bytes_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c",
                                                "user.email=fixture@example.invalid", "-c",
                                                "core.autocrlf=false", *args], cwd=root).decode().strip()

            git("init", "-q")
            (root / "story.txt").write_bytes(b"draft\n")
            git("add", "story.txt")
            git("commit", "-qm", "snapshot")
            snapshot = git("rev-parse", "HEAD")
            blob = git("rev-parse", "HEAD:story.txt")
            evidence = root / "docs/agent-refactor/证据"
            evidence.mkdir(parents=True)
            index = evidence / "版本基线全文件索引.tsv"
            data = f"path\tarea\tmethod\tblob\tbytes\tlines\ttitle\trefs\nstory.txt\tbook\ttext\t{blob}\t6\t1\t\t\n"
            index.write_bytes(data.encode())
            git("add", "docs")
            git("commit", "-qm", "original annotations")
            spec = evidence / "版本基线快照.json"
            spec.write_text(json.dumps({"snapshotCommit": snapshot, "annotationCommit": git("rev-parse", "HEAD")}))
            script = root / "scripts/check-baseline-index.py"
            script.parent.mkdir()
            shutil.copyfile(BACKEND.parent / "scripts" / script.name, script)
            def verify():
                return subprocess.run([sys.executable, "-X", "utf8", str(script)], cwd=root,
                                      capture_output=True).returncode

            self.assertEqual(verify(), 0)
            index.write_bytes(data.replace("6\t1", "7\t1").encode())
            self.assertNotEqual(verify(), 0)
            index.write_bytes(data.encode())
            spec.rename(spec.with_suffix(".missing"))
            self.assertNotEqual(verify(), 0)
            spec.with_suffix(".missing").rename(spec)
            script.rename(script.with_suffix(".missing"))
            self.assertNotEqual(verify(), 0)
