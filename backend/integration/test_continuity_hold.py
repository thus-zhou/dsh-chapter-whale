"""0.8.6 审稿分级熔断：有依据的设定/人物/时间线严重冲突才暂停后续写作。"""
import hashlib
import json
import tempfile
import unittest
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
