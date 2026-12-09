"""0.8.6：章节元叙述是可复核的单章机械错误；书内文件的“第三章”不算。"""
import unittest

from integration import style_rules, text_checks


class MetaNarrationTests(unittest.TestCase):
    def found(self, text):
        return [row["text"] for row in text_checks.meta_issues(text)]

    def test_chapter_markers_and_cross_references_are_flagged(self):
        text = ("他想起第36章自立的规矩。\n\n上一章末尾，何苗敲完了。\n\n"
                "这条在第5章就验证过。\n\n【第34章完】\n\n（本章完）")
        self.assertEqual(["第36章", "上一章", "第5章", "【第34章完】", "（本章完）"], self.found(text))
        self.assertTrue(any("元叙述" in row for row in text_checks.issues(None, text)))

    def test_headings_documents_and_story_words_are_not_flagged(self):
        text = ("# 第12章 三点零七\n第12章 三点零七\n\n他翻到守则第三章，又看《操作手册》第二章。\n\n"
                "首读者是唐柚，操作者是老周。章程第一条写着不许接。\n\n全书完")
        self.assertEqual([], self.found(text))
        self.assertEqual([], text_checks.issues(None, text))

    def test_offsets_point_into_the_original_text(self):
        text = "# 第1章\n\n上一章的事。"
        row = text_checks.meta_issues(text)[0]
        self.assertEqual("上一章", text[row["start"]:row["end"]])


class DensityRuleTests(unittest.TestCase):
    def ids(self, text):
        return {row["rule_id"] for row in style_rules.check(text, record=False)["findings"]}

    def test_cold_and_aphorism_chapter_is_flagged(self):
        rows = ["他死死盯着表盘，冰冷的指针精准地停住，疯狂的念头彻底压下来，脸色惨白。"] * 4
        rows += ["谁写，谁死。", "咔哒。", "那是自锁程序。", "物理感应区，彻底切断。"] * 3
        ids = self.ids("\n\n".join(rows))
        self.assertIn("style.cold_intensifier", ids)
        self.assertIn("style.aphorism_paragraphs", ids)

    def test_plain_chapter_is_not_flagged(self):
        rows = [f"老周把烟掐了，说今天的面有点咸，陆沉笑了笑，没接话，第{i}次去看墙上的钟。" for i in range(12)]
        rows += ["“你急什么呢，钟又不会跑。”", "“我不急啊，我就是看看嘛。”"] * 11
        ids = self.ids("\n\n".join(rows))
        self.assertFalse(ids & {"style.cold_intensifier", "style.aphorism_paragraphs", "style.engineering_jargon",
                                "style.simile_stack", "style.flat_dialogue"})

    def test_flat_dialogue_and_simile_stack(self):
        rows = ["空气像凝固的油脂，秒针像焊死的铁丝。"] + ["“收到。三号位不动。”"] * 25 + ["他走过去。"] * 8
        ids = self.ids("\n\n".join(rows))
        self.assertIn("style.flat_dialogue", ids)
        self.assertIn("style.simile_stack", ids)


if __name__ == "__main__":
    unittest.main()
