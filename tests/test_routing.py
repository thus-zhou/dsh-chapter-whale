import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_core.models.routing import EFFORTS, resolve_effort  # noqa: E402


class RoutingTests(unittest.TestCase):
    def test_explicit_author_value_wins(self):
        result = resolve_effort("draft", requested="high", book_scene={"effort": "low"},
                                global_scene={"effort": "off"}, default_effort="medium")
        self.assertEqual("high", result["effective"])

    def test_book_overrides_global_and_default(self):
        result = resolve_effort("draft", book_scene={"effort": "low"}, global_scene={"effort": "high"},
                                default_effort="max")
        self.assertEqual("low", result["effective"])
        self.assertIn("book scene", result["mappingReason"])

    def test_global_scene_overrides_default_effort(self):
        result = resolve_effort("draft", global_scene={"effort": "high"}, default_effort="low")
        self.assertEqual("high", result["effective"])
        self.assertIn("global scene", result["mappingReason"])

    def test_default_effort_is_honoured_before_scene_inference(self):
        proofread = resolve_effort("proofread", default_effort="high")
        self.assertEqual("high", proofread["effective"])
        self.assertEqual("global default", proofread["mappingReason"])
        draft = resolve_effort("draft", default_effort="max")
        self.assertEqual("max", draft["effective"])
        self.assertEqual("global default", draft["mappingReason"])

    def test_auto_inference_still_applies_when_default_is_auto(self):
        self.assertEqual("high", resolve_effort("outline", default_effort="auto")["effective"])
        self.assertEqual("medium", resolve_effort("draft")["effective"])
        self.assertEqual("low", resolve_effort("proofread", default_effort="auto")["effective"])
        self.assertEqual("low", resolve_effort("proofread", default_effort="")["effective"])

    def test_scene_effort_auto_falls_through_to_default(self):
        result = resolve_effort("proofread", book_scene={"effort": "auto"}, global_scene={"effort": "auto"},
                                default_effort="high")
        self.assertEqual("high", result["effective"])

    def test_unsupported_explicit_value_errors(self):
        with self.assertRaises(ValueError):
            resolve_effort("draft", requested="max", supported=("auto", "low", "medium"))

    def test_unsupported_auto_downgrades_with_reason(self):
        result = resolve_effort("outline", supported=("auto", "low", "medium"))
        self.assertEqual("medium", result["effective"])
        self.assertIn("downgraded", result["mappingReason"])

    def test_unsupported_default_downgrades_with_reason(self):
        result = resolve_effort("draft", default_effort="max", supported=("auto", "low", "medium"))
        self.assertEqual("medium", result["effective"])
        self.assertIn("downgraded", result["mappingReason"])

    def test_effort_enum_is_stable(self):
        self.assertEqual(("auto", "off", "minimal", "low", "medium", "high", "xhigh", "max"), EFFORTS)


if __name__ == "__main__":
    unittest.main()
