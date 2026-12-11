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


class EndMarkTests(unittest.TestCase):
    def test_trailing_end_marks_are_stripped(self):
        body = "他推开门。\n\n门外没人。\n"
        for tail in ("全书完", "（全书完）", "【本章完】", "END", "（完）", "第3章完"):
            self.assertEqual(body, text_checks.strip_end_marks(body + "\n" + tail + "\n\n"))

    def test_story_text_is_left_alone(self):
        for text in ("他说：“完了。”\n", "全书完成了一半。\n", "门外没人。"):
            self.assertEqual(text, text_checks.strip_end_marks(text))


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


class PlanCheckpointHashTests(unittest.TestCase):
    def test_other_chapters_and_bookkeeping_do_not_change_the_key(self):
        import json, tempfile
        from pathlib import Path
        from integration import writer_runner
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "story_plan.json"
            plan.write_text(json.dumps({"chapters": [{"id": 3, "title": "答话", "outline": "老周 拦人"},
                                                     {"id": 4, "title": "四", "outline": "旧"}]}, ensure_ascii=False), encoding="utf-8")
            first = writer_runner._plan_checkpoint_hash(plan, 3)
            plan.write_text(json.dumps({"updated_at": "x", "chapters": {
                "3": {"id": 3, "title": "答话", "outline": "老周拦人", "outline_sha256": "abc", "legacy": True},
                "4": {"id": 4, "title": "四", "outline": "改过"}}}, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(first, writer_runner._plan_checkpoint_hash(plan, 3))
            plan.write_text(json.dumps({"chapters": [{"id": 3, "title": "答话", "outline": "老周放人"}]}, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(first, writer_runner._plan_checkpoint_hash(plan, 3))


class LiteralIdiomTests(unittest.TestCase):
    def test_idiom_after_quote_is_not_a_count(self):
        from integration.text_checks import literal_issues
        for text in ("她念出『用什么换，换回谁。』一字一顿。", "“别回头”一字不差地写在墙上。", "「走」一字一句都清楚。"):
            self.assertEqual(literal_issues(text), [], text)

    def test_real_count_still_checked(self):
        from integration.text_checks import literal_issues
        self.assertEqual(len(literal_issues("门上写着“别接第三次”四个字。")), 1)
        self.assertEqual(len(literal_issues("“别接”一字。")), 1)
        self.assertEqual(literal_issues("“别接第三次”五个字一出口，他就愣了。"), [])
