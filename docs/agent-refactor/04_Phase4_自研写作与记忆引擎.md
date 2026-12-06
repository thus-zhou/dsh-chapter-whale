# Phase 4　用自研技能替换旧写作器，接通长篇记忆和作者改稿

**给 Codex 的指令**　在已有 Agent Loop 上实现新的小说领域能力。以真实工具结果驱动写作、审查和局部返工。旧文档格式用独立 reader 兼容，旧运行器、角色分工和上游提示资产不能成为新实现的运行依赖。P4 先在候选工作区打通全链，公共发行切换在 P6。

**前置输入**　P1 的影子书库、备份和恢复，P2 的 ModelPort/计费，P3 的注册表、Grant 和 Run/Step。保留作者硬约束、事实来源、多书隔离、无损编辑与发布门禁。作者只写本地存稿时允许把待人审状态带到下一章；平台发布必须绑定通过门槛的具体正文版本。

## 文件与去留

- 新增 `backend/cw_domain/books/{versions,outline,patches}.py`、`writing/{skills,draft,revision,style}.py`、`memory/{facts,extraction,retrieval,impact}.py`、`quality/{checks,gates}.py`、`skills/novel/{opening,hook,pacing,style,natural_edit,continuity}/`。自研版本化说明、提示、输入输出和评价夹具；各个技能单独注册/禁用。
- 迁入或包裹经过权属确认的 `backend/integration/{chapter_editor,chapter_versions,text_merge,annotations,outline_editor,workbench_db,transaction_journal,world_state,memory_library,character_state,entity_state,continuity,invalidation,style_stats,style_rules,quality_gate}.py`。先建立契约，再抽离对 bridge 全局变量、writer_runner 工具函数和旧存储的依赖。
- 替换 `backend/integration/{writer_runner,studio,scene_writer,revision_workflow,model_roles}.py` 中写作业务，`backend/manager/{worker,ai_tools,app}.py` 的 CLI、批处理、改稿、学习、规划及 API 改为委托新命令；逐条核对 `scheduler,draft_delivery,serial_delivery,scheduled_delivery,local_completion` 的实际调用。所有生产入口不得兜回旧 SkillExecutor。
- 去除新候选发行对 `backend/webnovel-writer/backend/services/*` 和 `backend/webnovel-writer/.claude/{skills,agents,templates,scripts,genres,references}` 的引用。候选构建使用 P1 的独立代码树/指纹规则，立即去掉候选清单对旧 writer 的必需断言；旧公开包的校验规则依然按旧 tag 运行。旧版数据迁移器可以识别作者写在 `.webnovel/` 的资料名。删除第三方文件和更换发行声明必须按 P6 清单执行，避免误删作者作品及尚需保留的许可证。

## 领域接口与约束

1. `ChapterRef={bookId,chapterId,versionId,bodySha256}`；`Patch={baseVersionId,anchor:{before,selection,after,offsetUnit},hunks[],opId}`。内部选择一个坐标规范（建议 Unicode 码点），前端 UTF-16 selectionStart/End 在边界显式转换。落地时校验上下文，重复句或跨段模糊命中只返回候选。三方合并以作者基线、现稿、AI 候选为输入；冲突段显示双方差异，未解决前只存候选。作者外部编辑文件也触发版本变化。
2. `BookStore.commit(expectedVersionId,draftEpoch,patchOrText,opId)` 将本地正文和版本记录写入同一可恢复 journal。短锁遵守现有 config→book_meta→volume_plan→chapter_text→derived_index→publication→agent_room→diagnostics 顺序；推理、网络和长时间查询必须在临界区外。多人/多任务保存同章只允许一方用旧 rev 成功，其余返回 409 带当前版本。
3. `Fact={factId,bookId,subject,predicate,value,sourceVersion,quoteSpan,storyTime,validFrom,validTo,authority,status}`。人物身份/知情、物品归属、时间线、世界规则、伏笔及兑现均有证据。检索每次生成 context_manifest，至少记 bookId、目标章、有效截止、证据 ID、出处与遗漏原因。按权威和时序过滤，再按相关度；禁止同名人物跨书召回和把未来剧情泄给过去。失败降级到本书核心卡/文本检索，记录 coverage，不凭空确认事实。
4. commit 写 outbox `chapter.changed/outline.changed` 和事务号。幂等消费者以 sourceVersion/indexVersion 失效受影响事实、审稿和发布意图；重复投递只处理一次。作者修正及已发布事实优先，突发“死亡/身份揭示”等高风险变化进候选。小改只重提取受影响证据并检查下游章节；不自动重写已发布正文。索引落后时工具显示“待同步”，涉及该证据的自动发布守卫等待或人工处理。
5. `quality.check` 输出 `{versionId,contractHash,issues:[rule,severity,quote,remediation],decision}`；作者可限定审查次数与预算。继承旧默认“自动审查至多 2 次，耗尽转人工”的行为作为可见规则，保留用户的 0 次配置。审查、作者定稿、作者许可出站、平台实际确认分成独立证据。修改正文使旧质量回执失效，调预算或改令不可绕开发布预检。

## 小说技能及独立交付条件

| 技能 | 输入 → 产出 | 确认方式 |
| --- | --- | --- |
| 黄金开篇 | 题材、目标读者、人物目标/阻力和禁写项 → 至少两个开篇选项与差异理由 | 作者选用后才写入大纲或正文 |
| 章尾钩子 | 本章已确认正文、未收伏笔与下一章约束 → 可兑现的悬念、来源、预计章段 | 不新增与已确认时间线冲突的人物知识 |
| 爽点与节奏 | 场景/章段、作者偏好 → 铺垫/压迫/兑现节奏图、低密度段及改法 | 可调密度；作者可拒绝建议、保持慢节奏 |
| 文风学习 | 作者选定样本与使用范围 → 叙述视角、句长/对白、措辞与禁例的版本化档案 | 样本来源及作者修正可查；长段近似复写检测转修改 |
| 自然化润色 | 目标选区、文风档案、保留事实 → 重复解释/模板句的标注和局部 diff | 只改授权段；人名、事实、视角与作者保留句有回归 |
| 连续性/因果及长篇记忆 | 本章版本、有效事实、上游来源、作者改纲 → 事实候选、受影响章节、待确认项 | 正文/大纲更新后检索能解释“为什么这条旧事实失效” |
| 动态组合 | 同一句“写一章”可因缺细纲先询问，因冲突先查证，因已有材料直接草拟；“只改尾句”只选局部技能 | 工具轨迹按实际输入分支；没有要求每章执行六项的固定序列 |

## 验收、许可及回退

- **兼容入口**：UI、CLI、worker、定时存稿、修订、参考学习、创作沟通与审批恢复逐项验证。测试在隔离的发行候选构建中**完全不提供**旧 writer 树、上游动态 imports、技能模板和用户全局上游配置。从空书建纲、写章、局部重写、审查、保存、索引、生成待发布意图都能结束。以 import trace、打包清单及测试证明。
- **长篇夹具**：两本 100 章合成作品，同名角色一人在甲书去世、乙书存活。覆盖死亡时间、迟揭身份、物品转移、刻意误导、埋伏笔/兑现。分别查询第 10/55/100 章，预期事实全部在正确书/章段；跨书事实泄漏为 0。作者把第 8 章赠物改为归还，旧证据被标记、下游有影响列表，已发布章节字节保持原样。人工锁定事实和未来计划不能被弱模型覆盖。
- **改稿实测**：分别在 DSH 兼容入口或临时作者工具中演示中断生成、局部改写、重复句上下文漂移、跨端冲突、emoji 偏移、无损保存、回滚再生成。对同 opId 保存两次只出现一个新版本，写后中断能从 journal 恢复。
- **创作质量**：人工评审用至少 12 个作者许可/合成样例，覆盖开篇、章末、慢热、高潮、对话、整本资料。盲评事实一致、作者约束、可读性、原创表达、是否只修指定范围；公开评分规则及未通过样例。硬指标为有证据的事实/边界断言全过，主观质量需作者评审签字，不自动用模型分数放行。
- **权利证据**：新提示资源、引擎和夹具保留作者、来源、许可和重写说明；对比 tarball、动态导入、资源查找以及公开包实际内容。引用上游术语或读取作者格式与复制提示文本分别审查。输出 P6 的清退清单，由维护者决定最终声明。
- **回退**：未切换工作区时可关候选引擎；切换后的回滚只能走带新正文及投递屏障的迁移流程。任何模型依赖仍暗中加载旧 writer、跨书污染、已发布章节自动被覆写或候选被当定稿，均不进入默认启用。
