import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "backend" / "webnovel-writer" / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from integration import costs as legacy_costs  # noqa: E402
from integration import writer_runner  # noqa: E402
from services.skill_executor import (  # noqa: E402
    SkillExecutor,
    enforce_claude_tool_policy,
    parse_claude_frontmatter,
)


class B12LegacySeamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / "book_proj"
        (self.project / "正文").mkdir(parents=True)
        (self.project / "大纲").mkdir(parents=True)
        (self.project / "设定集" / "角色库").mkdir(parents=True)
        (self.project / ".webnovel").mkdir(parents=True)

    def test_f201_writer_runner_policy_and_ledger_seam(self):
        app = Application(Path(self.tmp.name) / "ws", model=FakeModel([{"text": "ok"}]))
        self.addCleanup(app.close)

        class FakePolicy:
            def __init__(self, allow: bool) -> None:
                self.allow = allow
                self.calls = []

            def check(self, *, subject, tool_id, risk, args, scope):
                self.calls.append((subject, tool_id, risk, scope))
                return {"decision": "allow" if self.allow else "deny"}

        legacy_db = Path(self.tmp.name) / "legacy.db"
        conn = legacy_costs.connection(legacy_db)
        conn.close()

        # 1. Bypass warning when no policy engine is injected.
        with self.assertLogs("integration.writer_runner", level="WARNING") as logs:
            res = writer_runner._enforce_cw_policy("legacy.writer.invoke", 2, {"chapterId": 1})
        self.assertTrue(res["bypassed"])
        self.assertTrue(any("bypassing cw policy engine" in msg for msg in logs.output))

        # 2. Denied policy blocks execution.
        deny_policy = FakePolicy(allow=False)
        with writer_runner.cw_bridge_scope(policy_engine=deny_policy, ledger=app.ledger):
            with self.assertRaises(PermissionError):
                writer_runner._enforce_cw_policy("legacy.writer.invoke", 2, {"chapterId": 1})
        self.assertEqual(1, len(deny_policy.calls))

        # 3. Allowed policy + ledger attempt records in UsageLedger and skips legacy costs.db.
        allow_policy = FakePolicy(allow=True)
        with writer_runner.cw_bridge_scope(policy_engine=allow_policy, ledger=app.ledger, book_id="bk_1") as state:
            writer_runner._enforce_cw_policy("legacy.writer.invoke", 2, {"chapterId": 1})
            with writer_runner._cw_ledger_attempt("draft", chapter_id=1) as attempt_id:
                self.assertIsNotNone(attempt_id)
                with legacy_costs.scope(db=str(legacy_db), project=str(self.project), chapter=1):
                    att = legacy_costs.Attempt("https://api.example.com/v1", "m1", {"messages": []})
                    att.completed = True
                    att.finish()
            writer_runner._enforce_cw_policy("legacy.chapter.write", 1, {"chapterId": 1})
        self.assertEqual(2, len(allow_policy.calls))
        self.assertIsNotNone(state["attempt_id"])
        self.assertEqual("unknown_charge", app.ledger.attempt(state["attempt_id"])["status"])
        lconn = legacy_costs.connection(legacy_db)
        try:
            self.assertEqual(0, lconn.execute("SELECT COUNT(*) FROM request_budget").fetchone()[0])
            self.assertEqual(0, lconn.execute("SELECT COUNT(*) FROM usage_events").fetchone()[0])
        finally:
            lconn.close()

    def test_f200_frontmatter_policy_enforced_and_pacing_checker_aligned(self):
        pacing_md = REPO_ROOT / "backend" / "webnovel-writer" / ".claude" / "agents" / "pacing-checker.md"
        text = pacing_md.read_text(encoding="utf-8")
        meta = parse_claude_frontmatter(text)
        self.assertEqual(["Read", "Grep"], meta.get("allowed_tools"))
        self.assertNotIn("```bash", text)
        enforce_claude_tool_policy(pacing_md, "Read")
        enforce_claude_tool_policy(pacing_md, "Grep")
        with self.assertRaises(PermissionError):
            enforce_claude_tool_policy(pacing_md, "Bash")

    def test_f202_legacy_context_tags_distinguish_sources_and_trust(self):
        treasure_dir = self.project / "设定集" / "宝物库"
        treasure_dir.mkdir(parents=True)
        (treasure_dir / "青莲剑.md").write_text("# 青莲剑\n\n## 效果/用途\n破邪剑意\n", encoding="utf-8")
        executor = SkillExecutor(project_root=self.project)
        entity_summary = executor._load_entity_libraries_summary()
        self.assertIn("[CONTEXT_SOURCE: ai_extracted_entity | TRUST: extracted]", entity_summary)
        self.assertIn("青莲剑", entity_summary)

        rag_text = executor._format_rag_related_scenes(
            [{"chapter": 3, "scene": 1, "score": 0.91, "content": "客栈对峙"}],
            max_chars=400,
        )
        self.assertIn("[CONTEXT_SOURCE: rag_recall | TRUST: untrusted_reference]", rag_text)
        self.assertIn("客栈对峙", rag_text)

    def test_f220_four_entity_write_paths_enforce_containment(self):
        executor = SkillExecutor(project_root=self.project)
        roster_file = self.project / "设定集" / "角色库" / "活跃角色.md"
        roster_file.write_text("- **林风**｜散修｜第1章登场\n", encoding="utf-8")

        def fake_is_symlink(p: Path) -> bool:
            return p.name == "主要角色" or p.name == "活跃角色.md" or p.name == "设定集"

        # 1. Roster backfill path
        with patch.object(Path, "is_symlink", fake_is_symlink):
            with self.assertRaises(ValueError):
                executor._ensure_character_profiles_from_roster(chapter_hint=1)

        # 2. Protagonist profile path
        with patch.object(Path, "is_symlink", fake_is_symlink):
            with self.assertRaises(ValueError):
                executor._ensure_protagonist_profile("林风", 1, [])

        # 3. Schema backfill path
        main_dir = self.project / "设定集" / "角色库" / "主要角色"
        main_dir.mkdir(parents=True, exist_ok=True)
        (main_dir / "林风.md").write_text("# 林风\n\n## 基本信息\n- **身份**：主角\n", encoding="utf-8")
        with patch.object(Path, "is_symlink", fake_is_symlink):
            with self.assertRaises(ValueError):
                executor._ensure_character_schema(chapter_hint=2)

        # 4. Volume outline entity creation & roster update path
        executor.ai_service = object()
        async def fake_chat_json(*args, **kwargs):
            return {"characters": [{"name": "苏婉", "identity": "同伴", "importance": "minor", "first_chapter": 1}]}

        with patch.object(executor, "_chat_json_with_retry", side_effect=fake_chat_json), \
                patch.object(Path, "is_symlink", fake_is_symlink):
            with self.assertRaises(ValueError):
                asyncio.run(executor._create_character_files_from_outline(1, "第一卷大纲"))

    def test_f221_entity_writes_roll_back_when_state_sync_fails(self):
        roster_file = self.project / "设定集" / "角色库" / "活跃角色.md"
        original_roster = "# 活跃角色表\n\n- **林风**｜主角｜第1章登场\n"
        roster_file.write_text(original_roster, encoding="utf-8")
        status_file = self.project / "设定集" / "实时状态.md"
        original_status = "| 角色 | 当前状态 | 境界 | 地点 | 更新 |\n|---|---|---|---|---|\n| **林风** | 存活 | 练气 | 青云镇 | 第1章 |\n"
        status_file.write_text(original_status, encoding="utf-8")

        executor = SkillExecutor(project_root=self.project)
        extraction = {
            "new_characters": [
                {"name": "新角色甲", "identity": "盟友", "importance": "minor", "realm": "筑基"}
            ],
            "new_treasures": [
                {"name": "玄铁剑", "tier": "灵器", "effect": "破甲"}
            ],
            "status_changes": [
                {"name": "林风", "status": "重伤", "realm": "练气三层", "location": "黑风谷", "change": "遭遇伏击"}
            ],
        }
        with patch.object(executor, "_sync_state_from_extraction", side_effect=RuntimeError("disk full")):
            res = asyncio.run(executor._apply_extraction_results(2, "正文内容", extraction))

        self.assertFalse(res["success"])
        self.assertTrue(res["rolled_back"])
        self.assertFalse((self.project / "设定集" / "角色库" / "次要角色" / "新角色甲.md").exists())
        self.assertFalse((self.project / "设定集" / "宝物库" / "玄铁剑.md").exists())
        self.assertEqual(original_roster, roster_file.read_text(encoding="utf-8"))
        self.assertEqual(original_status, status_file.read_text(encoding="utf-8"))

    def test_f222_status_table_matches_exact_row_without_substring_clobber(self):
        status_file = self.project / "设定集" / "实时状态.md"
        status_file.write_text(
            "# 实时状态\n\n"
            "| 角色 | 当前状态 | 境界 | 地点 | 更新 |\n"
            "|---|---|---|---|---|\n"
            "| **林天** | 完好 | 筑基 | 宗门 | 第1章 |\n"
            "| **林** | 完好 | 练气 | 山脚 | 第1章 |\n\n"
            "| 资源 | 数量 | 说明 |\n"
            "|---|---|---|\n"
            "| **极品灵石** | 50 | 储备 |\n"
            "| **灵石** | 10 | 日常 |\n",
            encoding="utf-8",
        )
        (self.project / ".webnovel" / "state.json").write_text(
            json.dumps({"protagonist_state": {"name": "林"}, "progress": {"current_chapter": 1}}, ensure_ascii=False),
            encoding="utf-8",
        )
        executor = SkillExecutor(project_root=self.project)
        res = asyncio.run(
            executor._apply_extraction_results(
                2,
                "正文",
                {
                    "status_file_updates": {
                        "character_updates": [
                            {"name": "林", "current_status": "突破", "location": "灵脉", "change": "晋级"}
                        ],
                        "resource_updates": [
                            {"resource_name": "灵石", "new_value": "25", "reason": "获赏"}
                        ],
                    }
                },
            )
        )
        self.assertTrue(res["success"])
        updated = status_file.read_text(encoding="utf-8")
        self.assertIn("| **林天** | 完好 | 筑基 | 宗门 | 第1章 |", updated)
        self.assertIn("| **林** | 完好 | **突破** |", updated)
        self.assertIn("| **极品灵石** | 50 | 储备 |", updated)
        self.assertIn("| **灵石** | **25** | **第2章（获赏）** |", updated)


if __name__ == "__main__":
    unittest.main()
