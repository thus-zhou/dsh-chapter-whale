"""0.8.6：章节焦点选择（纯函数）与 FactStore 的焦点排序。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_domain.books.store import BookStore  # noqa: E402
from cw_domain.memory import focus  # noqa: E402
from cw_domain.memory.facts import FactStore  # noqa: E402


def item(identity, chapter, title, content):
    return {"id": identity, "chapter": chapter, "title": title, "content": content}


class FocusSelectTests(unittest.TestCase):
    def test_recent_first_then_rules_never_future(self):
        items = [item("old", 1, "码头", "林舟在码头等人"), item("rule", 2, "钥匙", "钥匙改由陆沉保管"),
                 item("n1", 9, "怀表", "怀表在抽屉里"), item("n2", 8, "雨", "雨停了"),
                 item("now", 10, "本章", "不能出现"), item("later", 12, "未来", "不能出现")]
        picked = focus.select(items, 10, outline="码头")
        self.assertEqual(["n1", "n2", "rule"], picked["ids"])
        self.assertNotIn("now", picked["ids"])
        self.assertIn("仍在生效", focus.render(picked))

    def test_budget_and_bad_input_never_raise(self):
        self.assertEqual([], focus.select([item("a", 1, "t", "c")], 1)["ids"])
        self.assertEqual([], focus.select([None, "x", item("a", "9", "t", "c")], 5)["ids"])
        self.assertEqual([], focus.select([item("a", 4, "t", "必须" * 200)], 5, budget=50)["ids"])
        self.assertEqual(0, focus.focus_budget("bad"))
        self.assertEqual(4000, focus.focus_budget(100000))
        self.assertEqual(350, focus.focus_budget(1000))

    def test_rule_words_cover_custody_and_codes(self):
        self.assertTrue(focus.is_rule({"title": "节拍", "content": "137 的节拍是三短一长七短"}))
        self.assertTrue(focus.is_rule({"title": "钥匙", "content": "钥匙交回，由陆沉保管"}))
        self.assertFalse(focus.is_rule({"title": "天气", "content": "下了一夜雨"}))


class FactStoreFocusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = BookStore(Path(self.tmp.name) / "book", FixedClock(), book_id="bk_1")
        self.facts = FactStore(self.store)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_focus_puts_last_chapter_before_the_limit(self):
        for index in range(5):
            self.facts.add(subject=f"路人{index}", predicate="身份", value="学生", valid_from_chapter=1)
        self.facts.add(subject="怀表", predicate="位置", value="值班室抽屉", valid_from_chapter=9)
        plain = self.facts.for_chapter(10, limit=2)
        focused = self.facts.for_chapter(10, limit=2, focus="")
        self.assertNotIn("值班室抽屉", [fact["value"] for fact in plain["facts"]])
        self.assertEqual("值班室抽屉", focused["facts"][0]["value"])
        self.assertEqual("partial", focused["contextManifest"]["coverage"])


if __name__ == "__main__":
    unittest.main()
