import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_core.errors import Invalid  # noqa: E402
from cw_core.ports.model import Binding  # noqa: E402
from cw_domain.skills.novel.registry import NovelSkillRegistry, build_default_skills  # noqa: E402

BINDING = Binding("fake", "fake-1")


def registry():
    reg = NovelSkillRegistry()
    for skill in build_default_skills():
        reg.register(skill)
    return reg


class SkillTests(unittest.TestCase):
    def test_opening_needs_two_options(self):
        model = FakeModel([{"text": json.dumps({"options": [{"title": "一", "summary": "s"}]})}])
        with self.assertRaises(Invalid):
            registry().run("novel.opening", model, BINDING, {"genre": "都市"})

    def test_hook_requires_integer_expected_chapter(self):
        model = FakeModel([{"text": json.dumps({"hooks": [{"text": "敲门声", "source": "第3段",
                                                           "expectedChapter": "下一章"}]})}])
        with self.assertRaises(Invalid):
            registry().run("novel.hook", model, BINDING, {"chapterText": "正文", "openThreads": []})

    def test_natural_edit_rejects_hallucinated_quote(self):
        model = FakeModel([{"text": json.dumps({"edits": [{"expected": "不存在的句子", "replacement": "x",
                                                           "reason": ""}]})}])
        with self.assertRaises(Invalid):
            registry().run("novel.natural_edit", model, BINDING, {"selection": "真正的原句"})

    def test_natural_edit_protects_facts(self):
        payload = {"edits": [{"expected": "林晚握着信", "replacement": "她握着信", "reason": ""}]}
        model = FakeModel([{"text": json.dumps(payload, ensure_ascii=False)}])
        with self.assertRaises(Invalid):
            registry().run("novel.natural_edit", model, BINDING,
                           {"selection": "林晚握着信", "keepFacts": ["林晚"]})

    def test_continuity_cannot_cite_unknown_evidence(self):
        model = FakeModel([{"text": json.dumps({"issues": [{"rule": "time", "quote": "x",
                                                            "evidenceId": "fact_missing"}]})}])
        with self.assertRaises(Invalid):
            registry().run("novel.continuity", model, BINDING,
                           {"chapterText": "正文", "facts": [{"factId": "fact_1"}]})

    def test_valid_outputs_are_returned(self):
        model = FakeModel([{"text": json.dumps({"profile": {"narrativeDistance": "third",
                                                            "sentenceLength": "medium",
                                                            "dialogueRatio": 0.3}})}])
        result = registry().run("novel.style", model, BINDING, {"samples": ["样本文"]})
        self.assertEqual("third", result["profile"]["narrativeDistance"])


if __name__ == "__main__":
    unittest.main()
