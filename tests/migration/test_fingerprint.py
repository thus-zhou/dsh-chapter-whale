import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_legacy import TAGS, build_fixture
from tests.migration.support import fixture

from cw_migrate import discover, inventory


class FingerprintTests(unittest.TestCase):
    def test_all_seven_fixtures_are_recognized(self):
        with tempfile.TemporaryDirectory() as tmp:
            for tag in TAGS:
                built = build_fixture(tag, Path(tmp) / tag.replace(".", "_"))
                plan = inventory.build_plan(built.workspace)
                fingerprint = plan.fingerprint
                self.assertEqual(tag, fingerprint.legacy_tag, (tag, fingerprint.to_dict()))
                self.assertEqual("0.8" if tag == "0.8.0" else "0.7", fingerprint.generation)
                self.assertIn(tag, fingerprint.recognized_tags)
                self.assertTrue(fingerprint.evidence)

    def test_shape_alone_limits_the_candidate_range(self):
        with fixture("0.7.2") as built:
            (built.workspace / ".chapter-whale-release.json").unlink()
            plan = inventory.build_plan(built.workspace)
            self.assertEqual("0.7", plan.fingerprint.generation)
            self.assertIn("0.7.2", plan.fingerprint.recognized_tags)
            self.assertIsNone(plan.fingerprint.legacy_tag)
            self.assertEqual(str(plan.fingerprint), "legacy:0.7:ambiguous[" + ",".join(plan.fingerprint.recognized_tags) + "]")

    def test_a_version_string_cannot_override_the_data_shape(self):
        with fixture("0.7.0") as built:
            record = built.workspace / ".chapter-whale-release.json"
            doc = json.loads(record.read_text(encoding="utf-8"))
            doc["appVersion"] = "0.8.0"
            doc["runtimeKind"] = "macos-venv"
            record.write_text(json.dumps(doc), encoding="utf-8")
            plan = inventory.build_plan(built.workspace)
            self.assertEqual("0.7", plan.fingerprint.generation)
            self.assertNotEqual("0.8.0", plan.fingerprint.legacy_tag)
            self.assertIn("0.7.0", plan.fingerprint.recognized_tags)

    def test_workbench_database_forces_the_08_generation(self):
        with fixture("0.8.0") as built:
            plan = inventory.build_plan(built.workspace)
            self.assertTrue(plan.fingerprint.recognized_tags == ["0.8.0"])
            self.assertEqual("0.8.0", plan.fingerprint.legacy_tag)
            self.assertIn("workbench.sqlite3", " ".join(plan.fingerprint.evidence))

    def test_070_and_071_are_ambiguous_without_runtime_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            for tag, runtime in (("0.7.0", "bundled"), ("0.7.1", "macos-venv")):
                built = build_fixture(tag, Path(tmp) / tag.replace(".", "_"))
                record = built.workspace / ".chapter-whale-release.json"
                doc = json.loads(record.read_text(encoding="utf-8"))
                doc.pop("appVersion", None)
                record.write_text(json.dumps(doc), encoding="utf-8")
                fingerprint = inventory.build_plan(built.workspace).fingerprint
                self.assertEqual("0.7", fingerprint.generation)
                self.assertIn(tag, fingerprint.recognized_tags)
                self.assertIn("0.7.0", fingerprint.recognized_tags)
                self.assertIn("0.7.1", fingerprint.recognized_tags)

    def test_no_version_fields_at_all_still_detects_generation(self):
        with fixture("0.7.5") as built:
            record = built.workspace / ".chapter-whale-release.json"
            record.unlink()
            for path in built.workspace.rglob("*.json"):
                if path.name in {"scheduler.json", "manifest.json"} or "accounts" in path.parts:
                    continue
                try:
                    doc = json.loads(path.read_text(encoding="utf-8-sig"))
                except (UnicodeDecodeError, ValueError):
                    continue
                if isinstance(doc, dict):
                    doc.pop("version", None)
                    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            fingerprint = inventory.build_plan(built.workspace).fingerprint
            self.assertEqual("0.7", fingerprint.generation)
            self.assertEqual("0.7.5", fingerprint.legacy_tag)


if __name__ == "__main__":
    unittest.main()
