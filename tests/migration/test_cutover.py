import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from cw_core.errors import Conflict  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_migrate.cutover import GenerationManager, export_legacy_copy  # noqa: E402


class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.clock = FixedClock()
        self.manager = GenerationManager(self.ws, self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def _generation(self, name: str, chapter: str = "正文"):
        gen = self.manager.prepare(name)
        (gen.root / "workspace.sqlite3").write_bytes(b"sqlite-placeholder")
        (gen.root / "books" / "bk_1" / "正文").mkdir(parents=True)
        (gen.root / "books" / "bk_1" / "正文" / "0001.md").write_text(chapter, encoding="utf-8")
        (gen.root / "verify.json").write_text(json.dumps({"state": "verified"}), encoding="utf-8")
        return gen

    def test_atomic_switch_and_fence(self):
        self._generation("G1")
        self._generation("G2")
        first = self.manager.switch("G1")
        self.assertEqual(1, first["fence"])
        second = self.manager.switch("G2", expected_fence=1)
        self.assertEqual(2, second["fence"])
        self.assertEqual("G1", second["previous"])
        with self.assertRaises(Conflict):
            self.manager.switch("G1", expected_fence=1)
        with self.assertRaises(Conflict):
            self.manager.assert_writable("G1", 2)
        self.manager.assert_writable("G2", 2)

    def test_unverified_generation_cannot_switch(self):
        gen = self.manager.prepare("G1")
        (gen.root / "workspace.sqlite3").write_bytes(b"x")
        (gen.root / "books").mkdir()
        with self.assertRaises(Exception):
            self.manager.switch("G1")

    def test_rollback_returns_previous_generation(self):
        self._generation("G1")
        self._generation("G2")
        self.manager.switch("G1")
        self.manager.switch("G2")
        rolled = self.manager.rollback()
        self.assertEqual("G1", rolled["generation"])
        self.assertEqual("G2", rolled["previous"])
        self.assertEqual(3, rolled["fence"])

    def test_export_legacy_copy_preserves_chapter_bytes(self):
        gen = self._generation("G1", chapter="第一稿\r\n第二行")
        out = Path(self.tmp.name) / "legacy-export"
        report = export_legacy_copy(gen.root, out, clock=self.clock)
        self.assertIn("bk_1/正文", report["copied"])
        exported = (out / "bk_1" / "正文" / "0001.md").read_bytes()
        self.assertEqual("第一稿\r\n第二行".encode("utf-8"), exported)


if __name__ == "__main__":
    unittest.main()
