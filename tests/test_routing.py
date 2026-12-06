import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_core.models.routing import resolve_effort  # noqa: E402


class RoutingTests(unittest.TestCase):
    def test_explicit_author_value_wins(self):
        result = resolve_effort("draft", requested="high", book_scene={"effort": "low"},
                                global_scene={"effort": "off"})
        self.assertEqual("high", result["effective"])

    def test_book_overrides_global(self):
        result = resolve_effort("draft", book_scene={"effort": "low"}, global_scene={"effort": "high"})
        self.assertEqual("low", result["effective"])
        self.assertIn("book scene", result["mappingReason"])

    def test_auto_inference_per_scene(self):
        self.assertEqual("high", resolve_effort("outline")["effective"])
        self.assertEqual("medium", resolve_effort("draft")["effective"])
        self.assertEqual("low", resolve_effort("proofread")["effective"])

    def test_unsupported_explicit_value_errors(self):
        with self.assertRaises(ValueError):
            resolve_effort("draft", requested="max", supported=("auto", "low", "medium"))

    def test_unsupported_auto_downgrades_with_reason(self):
        result = resolve_effort("outline", supported=("auto", "low", "medium"))
        self.assertEqual("medium", result["effective"])
        self.assertIn("downgraded", result["mappingReason"])


if __name__ == "__main__":
    unittest.main()
