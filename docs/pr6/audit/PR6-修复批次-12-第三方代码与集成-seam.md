# PR#6 修复批次 12 —— 第三方代码与集成 seam（含前置决策门）

**最高定级**：P2　|　**finding 条数**：6　|　**独占文件数**：964

---

## 0. 批次目标 / 独占文件 / 前置条件 / 完成后如何验证

### 0.1 批次目标

| 编号 | 定级 | 标题 |
|---|---|---|
| **F201** | P3 | 遗留写作链路的本地写与 R2 外发不经过 cw 策略/审批卡/三态账本；集成仅做 sys.path 注入与 CONFIG_FILE 重定向 |
| **F200** | P3 | `.claude` 的 `tools:`/`allowed-tools:` 授权声明运行时不被解析（死配置），且与实际写库/RAG 出站/git 能力脱节 |
| **F202** | P3 | 遗留上下文组装未标注素材来源/可信度，RAG 召回与实体档案回流写作提示词不区分作者原文与提取内容 |
| **F220** | P3 | 实体库链接/越界 containment 检查仅覆盖章节抽取两条路径，卷纲建档、roster 兜底、主角档案、schema 回填四条写路径未复用 |
| **F221** | P3 | 实体 md/roster/状态表先落盘、`state.json` 同步失败后不回滚，导致 markdown 与 `state.json` 分裂 |
| **F222** | P3 | 实时状态表用子串匹配选行，AI 抽取的短名可误改无关表格行 |

### 0.2 本批次独占文件（**不得越界修改任何其它文件**）

共 **964** 个文件。完整清单：

```
backend/integration/writer_runner.py
backend/webnovel-writer/.claude/agents/anti-ai-detector.md
backend/webnovel-writer/.claude/agents/consistency-checker.md
backend/webnovel-writer/.claude/agents/context-agent.md
backend/webnovel-writer/.claude/agents/continuity-checker.md
backend/webnovel-writer/.claude/agents/data-agent.md
backend/webnovel-writer/.claude/agents/dialogue-reality-enforcer.md
backend/webnovel-writer/.claude/agents/high-point-checker.md
backend/webnovel-writer/.claude/agents/ooc-checker.md
backend/webnovel-writer/.claude/agents/pacing-checker.md
backend/webnovel-writer/.claude/genres/dark/dark-plot-patterns.md
backend/webnovel-writer/.claude/genres/dark/power-struggle.md
backend/webnovel-writer/.claude/genres/dark/survival-cost.md
backend/webnovel-writer/.claude/genres/dog-blood-romance/character-archetypes.md
backend/webnovel-writer/.claude/genres/dog-blood-romance/emotional-tension.md
backend/webnovel-writer/.claude/genres/dog-blood-romance/plot-templates.md
backend/webnovel-writer/.claude/genres/dog-blood-romance/romance-pacing.md
backend/webnovel-writer/.claude/genres/dog-blood-romance/romance-tropes.md
backend/webnovel-writer/.claude/genres/dog-blood-romance/sweet-moments.md
backend/webnovel-writer/.claude/genres/dog-blood-romance/torture-points.md
backend/webnovel-writer/.claude/genres/period-drama/ancient-dialogue.md
backend/webnovel-writer/.claude/genres/period-drama/character-design.md
backend/webnovel-writer/.claude/genres/period-drama/historical-setting.md
backend/webnovel-writer/.claude/genres/period-drama/palace-intrigue.md
backend/webnovel-writer/.claude/genres/period-drama/plot-patterns.md
backend/webnovel-writer/.claude/genres/realistic/character-depth.md
backend/webnovel-writer/.claude/genres/realistic/dialogue-authenticity.md
backend/webnovel-writer/.claude/genres/realistic/plot-logic.md
backend/webnovel-writer/.claude/genres/realistic/reality-anchoring.md
backend/webnovel-writer/.claude/genres/realistic/social-issues.md
backend/webnovel-writer/.claude/genres/rules-mystery/clue-design.md
backend/webnovel-writer/.claude/genres/rules-mystery/core-elements.md
backend/webnovel-writer/.claude/genres/rules-mystery/detective-design.md
backend/webnovel-writer/.claude/genres/rules-mystery/revelation-design.md
backend/webnovel-writer/.claude/genres/rules-mystery/structure-pacing.md
backend/webnovel-writer/.claude/genres/rules-mystery/suspect-management.md
backend/webnovel-writer/.claude/genres/rules-mystery/trick-design.md
backend/webnovel-writer/.claude/genres/xuanhuan/cultivation-levels.md
backend/webnovel-writer/.claude/genres/xuanhuan/power-systems.md
backend/webnovel-writer/.claude/genres/xuanhuan/xuanhuan-cool-points.md
backend/webnovel-writer/.claude/genres/xuanhuan/xuanhuan-plot-patterns.md
backend/webnovel-writer/.claude/genres/zhihu-short/character-quick-build.md
backend/webnovel-writer/.claude/genres/zhihu-short/emotional-peaks.md
backend/webnovel-writer/.claude/genres/zhihu-short/ending-patterns.md
backend/webnovel-writer/.claude/genres/zhihu-short/genre-templates.md
backend/webnovel-writer/.claude/genres/zhihu-short/hook-techniques.md
backend/webnovel-writer/.claude/genres/zhihu-short/pacing-rhythm.md
backend/webnovel-writer/.claude/genres/zhihu-short/plot-compression.md
backend/webnovel-writer/.claude/references/entity-management-spec.md
backend/webnovel-writer/.claude/scripts/__init__.py
backend/webnovel-writer/.claude/scripts/archive_manager.py
backend/webnovel-writer/.claude/scripts/backup_manager.py
backend/webnovel-writer/.claude/scripts/chapter_paths.py
backend/webnovel-writer/.claude/scripts/context_pack_builder.py
backend/webnovel-writer/.claude/scripts/data_modules/__init__.py
backend/webnovel-writer/.claude/scripts/data_modules/api_client.py
backend/webnovel-writer/.claude/scripts/data_modules/config.py
backend/webnovel-writer/.claude/scripts/data_modules/entity_linker.py
backend/webnovel-writer/.claude/scripts/data_modules/index_manager.py
backend/webnovel-writer/.claude/scripts/data_modules/migrate_state_to_sqlite.py
backend/webnovel-writer/.claude/scripts/data_modules/rag_adapter.py
backend/webnovel-writer/.claude/scripts/data_modules/sql_state_manager.py
backend/webnovel-writer/.claude/scripts/data_modules/state_manager.py
backend/webnovel-writer/.claude/scripts/data_modules/style_sampler.py
backend/webnovel-writer/.claude/scripts/data_modules/tests/__init__.py
backend/webnovel-writer/.claude/scripts/extract_chapter_context.py
backend/webnovel-writer/.claude/scripts/golden_three_checker.py
backend/webnovel-writer/.claude/scripts/init_project.py
backend/webnovel-writer/.claude/scripts/project_locator.py
backend/webnovel-writer/.claude/scripts/requirements.txt
backend/webnovel-writer/.claude/scripts/security_utils.py
backend/webnovel-writer/.claude/scripts/status_reporter.py
backend/webnovel-writer/.claude/scripts/token_budget_report.md
backend/webnovel-writer/.claude/scripts/update_state.py
backend/webnovel-writer/.claude/scripts/workflow_manager.py
backend/webnovel-writer/.claude/skills/webnovel-init/SKILL.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/creativity/creative-combination.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/creativity/inspiration-collection.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/creativity/market-positioning.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/creativity/selling-points.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/genre-tropes.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/system-data-flow.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/worldbuilding/character-design.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/worldbuilding/faction-systems.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/worldbuilding/power-systems.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/worldbuilding/setting-consistency.md
backend/webnovel-writer/.claude/skills/webnovel-init/references/worldbuilding/world-rules.md
backend/webnovel-writer/.claude/skills/webnovel-plan/SKILL.md
backend/webnovel-writer/.claude/skills/webnovel-plan/references/cool-points-guide.md
backend/webnovel-writer/.claude/skills/webnovel-plan/references/outlining/chapter-planning.md
backend/webnovel-writer/.claude/skills/webnovel-plan/references/outlining/conflict-design.md
backend/webnovel-writer/.claude/skills/webnovel-plan/references/outlining/outline-structure.md
backend/webnovel-writer/.claude/skills/webnovel-plan/references/outlining/plot-frameworks.md
backend/webnovel-writer/.claude/skills/webnovel-plan/references/strand-weave-pattern.md
backend/webnovel-writer/.claude/skills/webnovel-query/SKILL.md
backend/webnovel-writer/.claude/skills/webnovel-query/references/advanced/foreshadowing.md
backend/webnovel-writer/.claude/skills/webnovel-query/references/system-data-flow.md
backend/webnovel-writer/.claude/skills/webnovel-query/references/tag-specification.md
backend/webnovel-writer/.claude/skills/webnovel-resume/SKILL.md
backend/webnovel-writer/.claude/skills/webnovel-resume/references/system-data-flow.md
backend/webnovel-writer/.claude/skills/webnovel-resume/references/workflow-resume.md
backend/webnovel-writer/.claude/skills/webnovel-review/SKILL.md
backend/webnovel-writer/.claude/skills/webnovel-review/references/common-mistakes.md
backend/webnovel-writer/.claude/skills/webnovel-review/references/cool-points-guide.md
backend/webnovel-writer/.claude/skills/webnovel-review/references/core-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-review/references/pacing-control.md
backend/webnovel-writer/.claude/skills/webnovel-review/references/strand-weave-pattern.md
backend/webnovel-writer/.claude/skills/webnovel-write/SKILL.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/争霸流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/朝堂权谋流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/alt-history/种田流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/丧尸求生流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/囤货流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/apocalypse/天灾求生流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/末路求生/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/权谋倾轧/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dark/黑暗修仙/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/豪门修罗场/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/追妻火葬场/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/dog-blood-romance/高甜拉扯/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/乡野禁忌流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/白事手艺流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/folk-horror/驱邪世家流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/克系生存流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/神秘学调查流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/mystic-sequence/途径晋升流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宅斗逆袭/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/宫斗权谋/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/period-drama/朝堂联姻/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/职场逆袭/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市异能/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/realistic/都市成长/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/密室调查流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/规则生存流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/rules-mystery/诡局推演流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/废土改造流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/星际文明流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/scifi/机甲战争流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/凡人流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/宗门成长流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/热血升级流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/xuanhuan/苟道流/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/悬念揭秘/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/情感反杀/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/chapter-hard-constraints.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/combat-scenes.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/continuity-summary.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/desire-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/dialogue-writing.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/emotion-psychology.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/examples.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/extract-state.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/genre-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/opening-three.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/outline-master.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/outline-polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/outline-rewrite.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/outline-volume.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/polish-guide.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/polish.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/review.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/scene-description.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/substyle-writer.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/typesetting.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/writer-base.md
backend/webnovel-writer/.claude/skills/webnovel-write/prompts/genres/zhihu-short/高能反转/writing-user-prompt.md
backend/webnovel-writer/.claude/skills/webnovel-write/references/core-constraints.md
backend/webnovel-writer/.claude/templates/genres/修仙.md
backend/webnovel-writer/.claude/templates/genres/古言.md
backend/webnovel-writer/.claude/templates/genres/多子多福.md
backend/webnovel-writer/.claude/templates/genres/替身文.md
backend/webnovel-writer/.claude/templates/genres/狗血言情.md
backend/webnovel-writer/.claude/templates/genres/现实题材.md
backend/webnovel-writer/.claude/templates/genres/知乎短篇.md
backend/webnovel-writer/.claude/templates/genres/系统流.md
backend/webnovel-writer/.claude/templates/genres/规则怪谈.md
backend/webnovel-writer/.claude/templates/genres/都市异能.md
backend/webnovel-writer/.claude/templates/genres/黑暗题材.md
backend/webnovel-writer/.claude/templates/golden-finger-templates.md
backend/webnovel-writer/LICENSE
backend/webnovel-writer/README.md
backend/webnovel-writer/backend/dependencies.py
backend/webnovel-writer/backend/main.py
backend/webnovel-writer/backend/requirements.txt
backend/webnovel-writer/backend/routers/__init__.py
backend/webnovel-writer/backend/routers/ai.py
backend/webnovel-writer/backend/routers/chapters.py
backend/webnovel-writer/backend/routers/characters.py
backend/webnovel-writer/backend/routers/entities.py
backend/webnovel-writer/backend/routers/fanqie.py
backend/webnovel-writer/backend/routers/outlines.py
backend/webnovel-writer/backend/routers/projects.py
backend/webnovel-writer/backend/routers/rag.py
backend/webnovel-writer/backend/services/__init__.py
backend/webnovel-writer/backend/services/activity_logger.py
backend/webnovel-writer/backend/services/ai_service.py
backend/webnovel-writer/backend/services/creative_brief.py
backend/webnovel-writer/backend/services/fanqie_publisher.py
backend/webnovel-writer/backend/services/genre_catalog.py
backend/webnovel-writer/backend/services/genre_writer_agent.py
backend/webnovel-writer/backend/services/project_prompt_store.py
backend/webnovel-writer/backend/services/projects_manager.py
backend/webnovel-writer/backend/services/prompt_fallbacks.py
backend/webnovel-writer/backend/services/reset_derived_data.py
backend/webnovel-writer/backend/services/skill_executor.py
backend/webnovel-writer/backend/services/usage_meter.py
backend/webnovel-writer/backend/services/writer_tools.py
backend/webnovel-writer/backend/utils.py
```

**越界后果**：修改上表之外的文件会与其它批次冲突，导致合并失败。跨批次需求一律写成 §5 的接口约定，由对方批次实现。

### 0.3 前置条件

**⚠ 前置决策门（必须先过）**

本批次涉及 `backend/webnovel-writer/**`（964 个文件），这是 **GPL-3.0-only 第三方代码树**，PR#6 对该树 diff = 0 文件。**修改该树会形成第三方 fork**，动手前必须先做以下决策之一：

| 选项 | 说明 | 代价 |
|---|---|---|
| **A. 上游 PR** | 把 F200/F202/F220/F221/F222 的修复提交给上游 `webnovel-writer` | 周期长，但无 fork 维护负担 |
| **B. 记录本地补丁** | 在仓内建立类似 `ofm-source-lock.json` 的锁定清单，把修改落成可复核的 `.patch` | 需新建锁定机制（B10 可配合） |
| **C. 只改集成 seam** | 只改 `backend/integration/writer_runner.py`（本仓代码），不动第三方树 | **推荐** —— F201 的核心是集成侧绕过策略，改 seam 即可显著降低风险 |

**若选 C**：本批次实际范围收缩为 `backend/integration/writer_runner.py` 一个文件，F200/F202/F220/F221/F222 转为「上游 issue 跟踪」。

**决策人**：项目维护者。未决策前不得修改 `backend/webnovel-writer/**`。


### 0.4 完成后如何验证

**必须全部通过**：

```bash
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -t .
PYTHONPATH=backend python3 -B -m cw_app.acceptance --phase all
```

**基线参考**（修复前应全部通过，修复后不得回归）：

| 命令 | 修复前基线 |
|---|---|
| `PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -t .` | 331 pass |
| `npm test` | 227 项 211 pass / 16 skip |
| `PYTHONPATH=backend python3 -B -m cw_app.acceptance --phase all` | `status: pass` |
| `node --test tests/workbench/node/*.test.mjs` | 25 pass |
| `node scripts/check-release.mjs --local` | exit 0，1,303 文件，buildId `cfcbcfc1…` |
| `PYTHONPATH=backend python3 -B -X utf8 -m unittest integration.test_workbench_db_adversarial` | Ran 27 tests, OK |

**环境注记**：沙箱 `/usr/share/zoneinfo/Etc/UTC` 与 `Asia/Shanghai` 的 md5 相同，导致 `test_service_now_uses_job_timezone` 在本机失败 —— **非 PR 缺陷**，不要误判为回归。

---

## 1. 待修复问题全文

#### F201〔P3〕遗留写作链路的本地写与 R2 外发不经过 cw 策略/审批卡/三态账本；集成仅做 sys.path 注入与 CONFIG_FILE 重定向

**位置**

`backend/integration/writer_runner.py:25-27,88-100`；`skill_executor.py:52,120-121`；`data_modules/api_client.py:187-188,436-437`

**完整问题描述**

`writer_runner.py:25-27,88-100` 仅做 `sys.path` 注入与 `CONFIG_FILE` 重定向，**遗留写作链路的本地写与 R2 外发完全不经过 cw 策略引擎 / 审批卡 / 三态账本**。这与 PR6 的核心设计（「所有副作用经策略引擎 + 作者审批卡 + 账本」）直接冲突。

**修复方向**

在 `backend/integration/writer_runner.py` 侧为遗留链路补上 cw 策略入口：把本地写与 R2 外发改为经 `cw_core/policy/engine.py` 的 `check()`，并把模型调用计入三态账本。**注意**：这需要 B01 提供可注入的策略入口、B03 提供账本桥接（见 §5 接口约定）。若暂不接入，至少在 `writer_runner.py` 顶部加显式注释与运行时 warning，说明该链路绕过策略引擎。

**验收标准**

新增测试：经 `writer_runner` 触发一次 R2 外发，必须产生一条 `policy.check()` 调用记录与一条账本预留；或确认 warning 已生效。

---

#### F200〔P3〕`.claude` 的 `tools:`/`allowed-tools:` 授权声明运行时不被解析（死配置），且与实际写库/RAG 出站/git 能力脱节

**位置**

`.claude/agents/*.md`、`skills/*/SKILL.md`；`services/skill_executor.py`；`routers/ai.py:461-462`

**完整问题描述**

`.claude` 的 `tools:`/`allowed-tools:` frontmatter **在 Python 运行时不被解析**（`AGENTS_DIR` 常量无引用；`SKILL.md` 仅取前 500 字符做列表预览），产品内无 Claude Code CLI 派生 → **死配置**。但声明与指令面不一致：`pacing-checker` 声明 `Read`/`Grep` 却指示 Bash 查询（观察项 U1）。审计已确认 `.claude` markdown **不读凭据**、无「忽略指令/system prompt」原语、无外部 URL/素材导入 → 协议范围内未发现活跃注入源。**PR6 v1 代码不加载这些 agent/skill**，`acceptance.py` phase4 反而禁止 cw 核心 import 遗留 writer。

**修复方向**

把 `tools:`/`allowed-tools:` frontmatter 真正接入运行时（在 `skill_executor.py` 加载 agent/skill 时解析并强制执行），或删除这些死配置以消除「声明与实现不一致」的误导；若选前者，需同步修正 `pacing-checker` 的 `Read`/`Grep` 与实际 Bash 指令的偏差。

**验收标准**

新增测试：加载 `pacing-checker` 后尝试调用未在 frontmatter 声明的工具必须被拒绝；或确认 frontmatter 已全部删除且无残留引用。

---

#### F202〔P3〕遗留上下文组装未标注素材来源/可信度，RAG 召回与实体档案回流写作提示词不区分作者原文与提取内容

**位置**

`.claude/agents/context-agent.md:78-91`；`agents/data-agent.md:436`；`references/entity-management-spec.md:102-132`

**完整问题描述**

`context-agent.md:78-91`、`data-agent.md:436`、`entity-management-spec.md:102-132` 组装上下文时**不标注素材来源/可信度**，RAG 召回与实体档案回流写作提示词时**不区分作者原文与 AI 提取内容**。审计已确认：**F202 是 F7 的同类独立上游残留，不是 F7 的放大因素**（上下文链与代码路径隔离、v1 路径不可达）；与 F15 无令牌/端点链路重叠。

**修复方向**

在 `context-agent.md` / `data-agent.md` / `entity-management-spec.md` 的上下文组装处为每段素材加来源与可信度标注（作者原文 / AI 提取 / RAG 召回），并在提示词中显式区分。

**验收标准**

新增测试：构造一段含 AI 提取内容的上下文，断言提示词中该段带可信度标记。

---

#### F220〔P3〕实体库链接/越界 containment 检查仅覆盖章节抽取两条路径，卷纲建档、roster 兜底、主角档案、schema 回填四条写路径未复用

**位置**

`skill_executor.py:6256-6258,6450-6452` 对照 `:2308-2363,2465-2492,7269-7328,7544-7701`

**完整问题描述**

实体库链接/越界 containment 检查只在章节抽取的两条路径实现（`skill_executor.py:2308-2363,2465-2492`），而**卷纲建档、roster 兜底、主角档案、schema 回填四条写路径未复用**（`:7269-7328,7544-7701`）。审计已确认：路径穿越已被实体名归一阻断，残余 containment 问题即本条。该文件（7,756 行）**不读/不落盘/不外发凭据**；无直接网络调用，出站仅委托 `ai_service` 与 `RAGAdapter`。

**修复方向**

把 `:2308-2363,2465-2492` 的 containment 检查抽成公共函数，在 `:7269-7328,7544-7701` 四条写路径（卷纲建档、roster 兜底、主角档案、schema 回填）复用。

**验收标准**

新增测试：对四条写路径各构造一个越界实体名，断言全部被 containment 拒绝。

---

#### F221〔P3〕实体 md/roster/状态表先落盘、`state.json` 同步失败后不回滚，导致 markdown 与 `state.json` 分裂

**位置**

`skill_executor.py:6501-6985 → 7143-7150,7330-7339`

**完整问题描述**

`skill_executor.py:6501-6985` 先把实体 md / roster / 状态表落盘，随后 `:7143-7150,7330-7339` 同步 `state.json`；**同步失败后不回滚**，导致 markdown 与 `state.json` 分裂。`cw_migrate` 读取其产出的 `state.json`/正文/大纲/设定集但仅校验存在性与 JSON 形态，**未见 schema 漂移误读** —— 即当前无下游消费者受害，但分裂状态会持续累积。

**修复方向**

把 `:6501-6985` 的落盘与 `:7143-7150,7330-7339` 的 `state.json` 同步改为同一事务或「先同步后落盘 + 失败回滚」；至少在同步失败时回滚已落盘的 markdown。

**验收标准**

新增测试：注入 `state.json` 写入失败，断言 markdown 未残留或已回滚。

---

#### F222〔P3〕实时状态表用子串匹配选行，AI 抽取的短名可误改无关表格行

**位置**

`skill_executor.py:7009,7064,7083`

**完整问题描述**

`skill_executor.py:7009,7064,7083` 的实时状态表用**子串匹配**选行，AI 抽取的短名可误改无关表格行。

**修复方向**

把 `:7009,7064,7083` 的子串匹配改为精确匹配（按行首标识符或唯一键），避免短名误命中。

**验收标准**

新增测试：构造两个名字互为子串的实体，断言只修改目标行。

---

## 5. 与其它批次的接口约定

**规则**：接口约定只声明「对方需要满足什么行为」，**不要求对方改代码**。本批次**不得**修改下列文件。

| # | 对方文件 | 归属批次 | 约定内容 |
|---|---|---|---|
| 1 | `backend/cw_core/policy/engine.py` | B01 | F201 若要遗留链路走 cw 策略，需 engine 侧提供可注入的策略入口 → 由批次 01 实现 |
| 2 | `backend/cw_core/models/ledger.py` | B03 | F201 若要遗留链路计入三态账本，需 ledger 侧提供桥接 → 由批次 03 实现 |
| 3 | `backend/cw_adapters/api/server.py` | B06 | F200 的授权声明若要在运行时生效，需 server 侧解析 frontmatter → 由批次 06 实现 |

---

## 6. 冲突矩阵核验

本批次独占 **964** 个文件。已机械核验：**与其它 11 个批次的文件集合交集全部为空**（方法：把每个批次声明的 glob 展开到 `git -c core.quotePath=false ls-files` 的真实跟踪文件列表，两两求交集）。

完整矩阵见 `PR6-修复批次-00-总索引.md` §4。

---

**批次 12 文档完。**

> （注：部分内容由豆包 AI 生成）