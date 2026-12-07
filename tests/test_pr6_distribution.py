import shutil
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
