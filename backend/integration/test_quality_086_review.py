"""0.8.6：审稿分级熔断、网文意见维度、作者样本正向示例。"""
import hashlib
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from integration import continuity_hold as ch
from integration.failure_info import details


def review(issues, sha="a" * 64):
    return {"review_decision": "needs_human_review", "human_review_required": True, "body_sha256": sha,
            "quality": {"issues": issues}}


SEVERE = {"dimension": "character", "severity": "critical", "issue": "把路遥写成顾见微的父亲",
          "evidence": "人物档案：路遥是顾见微的同事"}


class SeverityTests(unittest.TestCase):
    def test_only_evidenced_critical_canon_conflicts_count(self):
        self.assertEqual(1, len(ch.severe_issues(review([SEVERE]))))
        prose = {"dimension": "prose", "severity": "critical", "issue": "章末出现全书完", "evidence": "原文末行"}
        unproven = dict(SEVERE, evidence="")
        high = dict(SEVERE, severity="high")
        self.assertEqual([], ch.severe_issues(review([prose, unproven, high])))
        timeline = {"dimension": "plot", "severity": "critical", "issue": "座钟停点与第44章矛盾", "evidence": "第44章原文"}
        self.assertEqual(1, len(ch.severe_issues(review([timeline]))))


class HoldLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".webnovel").mkdir()
        self.body = self.root / "正文.md"
        self.body.write_text("正文", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def receipts(self, review_doc):
        doc = {"5": {"destination": str(self.body), "sha256": hashlib.sha256(self.body.read_bytes()).hexdigest(),
                     "review": review_doc}}
        (self.root / ".webnovel" / "writer_receipts.json").write_text(json.dumps(doc), encoding="utf-8")

    def test_hold_blocks_later_chapters_until_approved(self):
        handoff = review([SEVERE])
        self.receipts(handoff)
        self.assertIsNotNone(ch.record(self.root, 5, handoff, handoff["body_sha256"]))
        ch.require_clear(self.root, 5)  # the held chapter itself may be reworked
        with self.assertRaises(ch.ContinuityHold) as caught:
            ch.require_clear(self.root, 6)
        self.assertEqual({"failure_kind": "continuity_hold", "retryable": False, "held_chapter": 5},
                         details(caught.exception))
        self.receipts(dict(handoff, review_decision="human_approved", human_review_required=False))
        ch.require_clear(self.root, 6)
        self.assertIsNone(ch.read(self.root))

    def test_editing_the_body_lifts_the_hold(self):
        handoff = review([SEVERE])
        self.receipts(handoff)
        ch.record(self.root, 5, handoff, handoff["body_sha256"])
        self.body.write_text("改过的正文", encoding="utf-8")
        ch.require_clear(self.root, 6)

    def test_style_only_handoff_does_not_hold(self):
        self.assertIsNone(ch.record(self.root, 5, review([{"dimension": "dialogue", "severity": "high",
                                                           "issue": "对白像汇报", "evidence": "第3段"}]), "a" * 64))
        ch.require_clear(self.root, 6)


if __name__ == "__main__":
    unittest.main()


class WebnovelOpinionTests(unittest.TestCase):
    def test_hook_and_pacing_are_kept_as_advisory_issues(self):
        from integration import quality_score
        parsed = quality_score.extract(json.dumps({"verdict": "pass", "scores": {"文笔": 80}, "issues": [
            {"dimension": "章末钩子", "severity": "critical", "issue": "章末平收", "evidence": "末段"},
            {"dimension": "节奏与注水", "severity": "high", "issue": "复述前情两段", "evidence": "第4段"}]},
            ensure_ascii=False))
        self.assertEqual([("hook", "advisory"), ("pacing", "advisory")],
                         [(row["dimension"], row["severity"]) for row in parsed["issues"]])
        self.assertNotIn("hook", parsed["scores"])


class AuthorSampleTests(unittest.TestCase):
    def test_dialogue_paragraphs_are_preferred_and_profile_switch_respected(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webnovel-writer" / "backend"))
        from services.creative_brief import sample_excerpt
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual("", sample_excerpt(root))
            samples = root / ".webnovel" / "samples"
            samples.mkdir(parents=True)
            narration = "街上的灯一盏一盏亮起来，卖烤红薯的老头把炉子往墙根挪了挪，风还是往脖子里钻。"
            talk = "“你又来了？”老头头也不抬，“今天可没剩几个了啊。”“那我全要了呗。”"
            (samples / ("a" * 32 + ".txt")).write_text(narration + "\n" + talk + "\n", encoding="utf-8")
            self.assertEqual(talk, sample_excerpt(root, max_chars=len(talk) + 5))
            (root / ".webnovel" / "style_profile.json").write_text('{"enabled": false}', encoding="utf-8")
            self.assertEqual("", sample_excerpt(root))


class GateOverrideTests(unittest.TestCase):
    """D says pass but the gate does not: revise or hand off, never crash."""

    def setUp(self):
        from integration import quality_gate
        patcher = mock.patch.object(quality_gate, "_config", return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pass_without_scores_becomes_revision_brief(self):
        from integration.writer_runner import _gate_override
        review = {"success": True, "review_decision": "pass", "needs_revision": False,
                  "raw_review": "结论：无需修改"}
        out = _gate_override(review)
        self.assertEqual(out["review_decision"], "needs_revision")
        self.assertTrue(out["needs_revision"])
        self.assertEqual(out["gate_override"]["model_verdict"], "pass")
        self.assertIn("程序质量门槛未通过", out["raw_review"])
        self.assertEqual(review["review_decision"], "pass")

    def test_low_dimension_is_named_in_brief(self):
        from integration.writer_runner import _gate_override
        scores = {name: 90 for name in ("setting", "plot", "character", "prose", "dialogue", "style")}
        scores["dialogue"] = 50
        review = {"success": True, "review_decision": "pass", "needs_revision": False,
                  "quality": {"scores": scores, "issues": [], "verdict": "pass"}}
        out = _gate_override(review)
        self.assertEqual(out["review_decision"], "needs_revision")
        self.assertIn("50", out["raw_review"])

    def test_real_pass_is_untouched(self):
        from integration.writer_runner import _gate_override
        scores = {name: 90 for name in ("setting", "plot", "character", "prose", "dialogue", "style")}
        review = {"success": True, "review_decision": "pass", "needs_revision": False,
                  "quality": {"scores": scores, "issues": [], "verdict": "pass"}}
        self.assertIs(_gate_override(review), review)

    def test_failed_review_is_untouched(self):
        from integration.writer_runner import _gate_override
        review = {"success": False, "review_decision": "unknown"}
        self.assertIs(_gate_override(review), review)


class TargetedFixEmptyRetryTests(unittest.TestCase):
    """Empty content (thinking ate the budget) moves to the larger budget."""

    def test_empty_first_budget_retries_with_larger_one(self):
        import asyncio
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webnovel-writer" / "backend"))
        from services import skill_executor as se
        from services.ai_service import AIOutputError

        budgets = []

        class Service:
            last_response_meta = {"finish_reason": "stop"}

            async def chat(self, messages, temperature=0.7, max_tokens=4000, response_format=None):
                budgets.append(max_tokens)
                if len(budgets) == 1:
                    raise AIOutputError("provider returned empty content")
                return '{"edits": []}'

        executor = se.SkillExecutor.__new__(se.SkillExecutor)
        executor.ai_service = Service()
        executor._build_targeted_fix_patch_prompt = lambda chapter, content, suggestions: "prompt"
        executor._apply_targeted_fix_edits = lambda content, edits: (content, {})
        updated, report = asyncio.run(executor._run_targeted_fix_edit_pass(1, "正文", "意见"))
        self.assertEqual(updated, "正文")
        self.assertEqual(budgets, list(se.TARGETED_FIX_BUDGETS))


class LeanWritingModeTests(unittest.TestCase):
    def _executor(self, root):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webnovel-writer" / "backend"))
        from services import skill_executor as se
        executor = se.SkillExecutor.__new__(se.SkillExecutor)
        executor.webnovel_dir = Path(root) / ".webnovel"
        executor.webnovel_dir.mkdir(parents=True, exist_ok=True)
        executor._find_chapter_outline = lambda chapter: "主角拿到钥匙"
        return executor

    def test_mode_defaults_to_classic_and_reads_project_file(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"CW_WRITING_MODE": ""}):
            executor = self._executor(tmp)
            self.assertEqual(executor.writing_mode(), "classic")
            (executor.webnovel_dir / "writing_mode.json").write_text('{"mode": "lean"}', encoding="utf-8")
            self.assertEqual(executor.writing_mode(), "lean")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"CW_WRITING_MODE": "lean"}):
            self.assertEqual(self._executor(tmp).writing_mode(), "lean")

    def test_cut_prompt_keeps_outline_and_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            executor = self._executor(tmp)
            executor._world_state_prompt_block = lambda: ""
            prompt = executor._build_polish_prompt(3, "# 第3章 钥匙\n正文", "", mode="cut")
            self.assertIn("删改", prompt)
            self.assertIn("主角拿到钥匙", prompt)
            self.assertIn("正文", prompt)


class LeanBeatPlanTests(unittest.TestCase):
    def test_plan_failure_returns_empty_and_success_is_truncated(self):
        import asyncio
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webnovel-writer" / "backend"))
        from services import skill_executor as se

        class Broken:
            last_response_meta = {}

            async def chat(self, *args, **kwargs):
                raise RuntimeError("network")

        class Good:
            last_response_meta = {"finish_reason": "stop"}

            async def chat(self, *args, **kwargs):
                return "【节拍】\n1. 主角想拿钥匙\n【必守事实】\n1. 钥匙在门卫手里"

        executor = se.SkillExecutor.__new__(se.SkillExecutor)
        executor._debug = lambda *a, **k: None
        executor.ai_service = Broken()
        self.assertEqual(asyncio.run(executor._lean_beat_plan("sys", "ctx")), "")
        executor.ai_service = Good()
        self.assertIn("钥匙", asyncio.run(executor._lean_beat_plan("sys", "ctx")))


class LeanBeatPlanFormatTests(unittest.TestCase):
    def test_prose_instead_of_plan_is_dropped(self):
        import asyncio
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webnovel-writer" / "backend"))
        from services import skill_executor as se

        class Prose:
            last_response_meta = {"finish_reason": "stop"}

            async def chat(self, *args, **kwargs):
                return "# 第2章\n" + "他欠表哥一万五。" * 400

        executor = se.SkillExecutor.__new__(se.SkillExecutor)
        executor._debug = lambda *a, **k: None
        executor.ai_service = Prose()
        self.assertEqual(asyncio.run(executor._lean_beat_plan("sys", "ctx")), "")


class LeanBeatPlanHeadingTests(unittest.TestCase):
    def test_markdown_headings_are_accepted(self):
        import asyncio
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webnovel-writer" / "backend"))
        from services import skill_executor as se

        class Md:
            last_response_meta = {"finish_reason": "stop"}

            async def chat(self, *args, **kwargs):
                return "## 节拍\n1. 想拿钥匙\n## 必守事实\n1. 钥匙在门卫手里"

        executor = se.SkillExecutor.__new__(se.SkillExecutor)
        executor._debug = lambda *a, **k: None
        executor.ai_service = Md()
        self.assertIn("钥匙", asyncio.run(executor._lean_beat_plan("sys", "ctx")))
