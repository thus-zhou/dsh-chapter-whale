"""0.8.6: safe auto thinking levels per role/model and output headroom for thinking."""
import sys
import unittest
from pathlib import Path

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


class HeadroomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "webnovel-writer" / "backend"))
        from services.ai_service import AIService
        cls.AIService = AIService

    def client(self, model="deepseek-flash"):
        return self.AIService(base_url="https://api.deepseek.com/v1", model=model, api_key="sk-x")

    def test_thinking_levels_add_room_and_off_adds_none(self):
        headroom = self.AIService.thinking_headroom
        self.assertEqual(0, headroom({}))
        self.assertEqual(0, headroom({"thinking": {"type": "disabled"}}))
        self.assertEqual(4000, headroom({"thinking": {"type": "enabled"}, "reasoning_effort": "low"}))
        self.assertEqual(12000, headroom({"thinking": {"type": "enabled"}, "reasoning_effort": "high"}))
        self.assertEqual(8192, headroom({"enable_thinking": True, "thinking_budget": 8192}))
        self.assertEqual(0, headroom({"enable_thinking": False}))
        self.assertEqual(0, headroom({"reasoning_effort": "none"}))

    def test_payload_budget_is_raised_but_capped(self):
        client = self.client()
        options = {"thinking": {"type": "enabled"}, "reasoning_effort": "high"}
        self.assertEqual(18000, client._apply_headroom({"max_tokens": 6000}, options)["max_tokens"])
        self.assertEqual(32000, client._apply_headroom({"max_tokens": 24000}, options)["max_tokens"])
        self.assertEqual(40000, client._apply_headroom({"max_tokens": 40000}, options)["max_tokens"])
        self.assertEqual(6000, client._apply_headroom({"max_tokens": 6000}, {})["max_tokens"])


if __name__ == "__main__":
    unittest.main()
