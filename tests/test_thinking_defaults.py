"""0.8.6: safe auto thinking levels per role/model (headroom itself is covered by the 0.8.5 tests)."""
import unittest

from integration import reasoning


class AutoLevelTests(unittest.TestCase):
    def test_flash_review_thinks_lightly_and_planning_hard(self):
        self.assertEqual("high", reasoning.auto_level("A", "deepseek-flash"))
        self.assertEqual("low", reasoning.auto_level("D", "deepseek-flash"))
        self.assertEqual("low", reasoning.auto_level("D", "DeepSeek-V4.1-Flash"))
        self.assertEqual("high", reasoning.auto_level("D", "deepseek-v4.1-pro"))
        for role in "BCE":
            self.assertEqual("low", reasoning.auto_level(role, "deepseek-flash"))

    def test_other_models_keep_provider_default(self):
        self.assertIsNone(reasoning.auto_level("D", "gpt-5.2"))
        self.assertIsNone(reasoning.auto_level("A", "qwen3.8-plus"))


if __name__ == "__main__":
    unittest.main()
