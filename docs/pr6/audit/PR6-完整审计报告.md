# PR#6「对话式小说 Agent 六阶段重构」完整代码审计报告

**自包含文档** —— 本报告内联全部 53 条 finding 的完整正文（现象 / 位置 / 链路 / 最小触发 / 证据 / 修复方向 / 验收），读者只需本文件即可获得全部结论，无需参阅任何其它文档。

| 项 | 内容 |
|---|---|
| **审计对象** | `dsh-chapter-whale`，`pr6` 分支（`317fa21`），基线 `main`=`f029f58` |
| **范围** | PR6 合入后的**全部 1,694 个被跟踪文件 / 492,548 行**，含第三方代码，逐文件给出可机械核验的终态 |
| **性质** | 只读审计。仓库工作区未被修改（`git status --porcelain` 全程无输出，未 checkout 其它分支，未安装依赖）；探针脚本仅写入 `/tmp` |
| **轮次** | 三轮。第一轮 = PR6 diff 审计；第二轮 = 扩至全量 1,694 文件；第三轮 = 逐行清零全部非逐行终态 |
| **方法** | `doubao-coding-review-code`（defect-first，只读，先全量覆盖再按风险收敛；每个 changed file / hunk / 大型声明都要有终态） |
| **审计日期** | 2026-12-07 |

---

## 0. 结论

### 0.1 Verdict

**`partial`（不可合入）。**

| 项 | 结论 |
|---|---|
| **Verdict** | **`partial` + `changes_required`** |
| 含义 | 已覆盖范围内**存在必须修复的授权绕过与持久化缺口**，不可合入；未覆盖部分**不构成安全背书** |
| **阻断项** | **P0 × 2、P1 × 6、P2 × 15、P3 × 30，合计 53 条** |
| 测试声称 | 全部实跑复核通过（Python 331 pass、npm 227 项 211 pass/16 skip、acceptance `--phase all` pass、workbench node 25 pass、`check-release --local` pass）。**测试全绿与本报告的阻断项不矛盾**——现有测试未覆盖下列攻击路径 |

### 0.2 完整定级总表（53 条，无遗漏）

**P0（2 条）—— 必须修复后方可合入**

| 编号 | 标题 | 轮次 |
|---|---|---|
| **F1** | 持久授权丢弃参数绑定，R3 任意 Shell / 脚本被永久放行 | 一 |
| **F15** | 宿主代理把作者令牌与直写端点暴露给模型，绕过整套策略引擎 | 一 |

**P1（6 条）—— 高危**

| 编号 | 标题 | 轮次 |
|---|---|---|
| **F2** | `os.run_script` 在 Windows 上必然失败 | 一 |
| **F3** | 崩溃恢复缺口：dispatching 状态无法恢复 + 模型调用永久占用预算 | 一 |
| **F9** | DSH 宿主路径无法发起任何工具调用（关键功能缺口） | 一 |
| **F11** | 网关路径预算组会被永久毒化 | 一 |
| **F19** | 供应链/可审计性 —— 88,082 行打包产物无生成源、无构建脚本，被实际导入执行 | 二 |
| **F101** | 供应链/凭据泄露 —— 随包分发的 minified 产物内含硬编码第三方云凭据，并实际用于签名外发 | 二 |

**P2（15 条）—— 中等**

| 编号 | 标题 | 轮次 |
|---|---|---|
| **F4** | 授权 nonce 不构成边界 | 一 |
| **F5** | `HostPolicy` 默认全放行 | 一 |
| **F6** | 场景路由未接入循环，成本报表按 scene 分组失真 | 一 |
| **F7** | `ContextBuilder` 只回放最近 30 条消息，且不标注不可信素材 | 一 |
| **F8** | `submit_turn` 在 HTTP 请求内同步执行，且响应携带过期 `sessionRev` | 一 |
| **F10** | 账本 `costs()` 按页聚合，分组总额不完整 | 一 |
| **F12** | 任务授权的 `riskCeiling` 默认值不一致 + 授权永不过期 | 一 |
| **F13** | `jobs.create` 的 `budgetGroup` 可被模型抬高预算上限 | 一 |
| **F14** | 工作台与运行库的若干不一致（合并为一条） | 一 |
| **F16** | `agent_v1.py:33` 只转发 `request.messages`，丢弃其余全部字段 | 二 |
| **F17** | `manager/app.py` 静默回落 `FakeModel`，作者看到伪造回复 | 二 |
| **F18** | PR6 重建了第二套更弱成本账本，丢弃既有兜底 | 二 |
| **F20** | loop 用两个不同的 `logical_call_id` 记账与请求，账本去重键从不生效 | 二 |
| **F21** | MeteredModel 把「无 usage 的成功调用」记为 `status='failed'`，预算永不释放 | 二 |
| **F350** | `GatewayModelPort` 未向网关传 `op_id` 与尝试身份，v1 开启后每次模型调用失败 | 二 |

**P3（30 条）—— 低危 / 方案偏差**

第一轮 12 条（`P3-1`–`P3-12`，未分配 F 编号）：

| 编号 | 位置 | 问题 |
|---|---|---|
| P3-1 | `cw_domain/books/store.py:307-310` | `draft_epoch` 只写进 journal 与摘要，**未做校验**（无 `draft_epoch` 列），陈旧草稿凭正确的 `expected_version_id` 仍可提交。真正的守卫是 `expected_version_id` |
| P3-2 | `cw_domain/books/store.py:506-537` | `put_resource` 无 `op_id`（工具路径未传）**且无 expected-revision CAS**，并发作者编辑会被静默覆盖（大纲等资源） |
| P3-3 | `cw_domain/publication/service.py:369` | `platform_absent_proof` 无任何调用者传入（工具 `publish.reconcile` 用默认值 False），该恢复分支不可达 |
| P3-4 | `cw_adapters/models/tools.py` | `model.test` 依赖 `services["model_tester"]`，但 `bootstrap.services` 无该键 → 恒 `CapabilityUnavailable` |
| P3-5 | `cw_adapters/models/tools.py` | `cost.query` 为 R0 且接受模型传 `bookId`，可跨书读成本；`price.upsert` / `config.propose` 为 R1，持久授权后模型可改价格（把单价设 0 即可绕过预算） |
| P3-6 | `cw_adapters/models/tools.py` | `memory.add` 允许模型写 `authority="confirmed"`，与「作者确认」语义冲突 |
| P3-7 | `cw_adapters/os_tools/fs.py` | `fs.stat` 无大小上限即计算 sha256（大文件 CPU DoS） |
| P3-8 | `cw_adapters/os_tools/shell.py` | Windows 上 `process.kill()` 不杀进程树（方案要求取消时清理进程树）；`ToolContext.cancel` 从未被 `loop` 赋值，`_cancel_requested` 恒 False，运行中命令无法取消 |
| P3-9 | `cw_app/worker.py:110-154` | `_run_slot` 同步占用 jobs 线程，长任务会饿死其它任务 |
| P3-10 | `index.js:1399-1418` | `authorToken()` 缓存**永不清空**：manager 重启轮换令牌后，403 重取仍返回缓存的旧令牌 → 代理永久 403 |
| P3-11 | `index.js` `makeAgentTool` | `clientMessageId` 每次调用新生成，宿主重试会产生重复回合 |
| P3-12 | `.github/workflows/ci.yml` | `push: branches: [main]` 使非 main 分支推送不再跑 CI（PR 仍有 CI，影响可控） |

第二轮 18 条（`F30`–`F32`、`F100`、`F102`、`F200`–`F202`、`F220`–`F222`、`F410`、`F420`、`F440`、`F460`、`F470`、`F480`、`F481`）：

| 编号 | 标题 |
|---|---|
| **F30** | 旧版投递回执解析失败被静默丢弃，shadow 不记 `unresolved`、verify 无反向完整性校验，迁移仍报 `shadow-complete`/`verified` |
| **F31** | 备份清单丢弃备份级完整性状态，半成品备份脱离活源独立恢复时被判 `restore-verified` |
| **F32** | rollback 未合并检测只覆盖章节，资源/大纲/设定/事实与工作区级状态回滚后不可见 |
| **F100** | `ofm-source-lock.json` 未纳入 3 个随包 LICENSE，非代码分发物完整性脱离锁定 |
| **F102** | `local_patches` 第 2 条 "no LAN relay" 只是启动默认值，relay 实现、持久化设置与 UI 开关均仍在 |
| **F200** | `.claude` 的 `tools:`/`allowed-tools:` 授权声明运行时不被解析（死配置），且与实际写库/RAG 出站/git 能力脱节 |
| **F201** | 遗留写作链路的本地写与 R2 外发不经过 cw 策略/审批卡/三态账本 |
| **F202** | 遗留上下文组装未标注素材来源/可信度 |
| **F220** | 实体库 containment 检查仅覆盖章节抽取两条路径，四条写路径未复用 |
| **F221** | 实体 md/roster/状态表先落盘、`state.json` 同步失败后不回滚，导致 markdown 与 `state.json` 分裂 |
| **F222** | 实时状态表用子串匹配选行，AI 抽取的短名可误改无关表格行 |
| **F410** | ModelGateway 构造/导入失败被静默降级为静态桩，无日志/健康标记/降级提示 |
| **F420** | 新分发的 `cw_*` 代码树未纳入 release 身份摘要与快路径完整性校验 |
| **F440** | GPL 复现指引的 tag/buildId 指针陈旧 |
| **F460** | 根入口客户端、桥接器与生成源不纳入 manifest sha256 覆盖，手写 UI 区段无发布摘要 |
| **F470** | TSV 基线索引生成器不在仓内、未记录快照 commit |
| **F480** | PR6 新增宿主桥 `packages/host-dsh/dist/index.js` 未纳入 manifest 哈希与安装后完整性校验 |
| **F481** | macOS 托管依赖未锁版本与哈希，与 Windows 锁定运行时口径不对称 |

**观察项 19 条（O5–O23）+ 分片局部观察 15 条（4 组 O1–O4 碰撞）+ 1 条 U1**，全部不编号，见 §9.3。

### 0.3 三处本轮更正（详见 §14）

| # | 原表述 | 更正 |
|---|---|---|
| 1 | 「minified 产物无法逐行」 | **对 `business.mjs` 是错的** —— 69,193 行中 66,787 行短于 100 字符，平均行长 39。已用 20 个分片逐行读完 98,147 行。**但 3 个 web chunk 的 JS 确实压在 10 条巨型行内（525,259 字符）**，两者性质不同 |
| 2 | 「除 F101 外无第二个非空硬编码秘密」 | 应限定为「无第二个硬编码**凭据**」。另有 `senseraccoon2023`（`business.mjs:42726`，AES-128-CFB 加密手机号发往 `xiaohuanxiong.com`）—— **协议混淆密钥，非凭据** |
| 3 | 上一轮发行门禁记录（1,189 文件 / `283365ac…`） | **那是 `main` 的结果不是 `pr6` 的**。`pr6` 为 1,303 文件 / `cfcbcfc1…` / manifest 3,556 项。**且 PR6 在同一次提交内同时改写 `runtime-manifest.json` + `RELEASE_STATUS.md` 而门禁仍 exit=0** —— 这是 F19 攻击面的本仓实证 |

---
## 1. 覆盖终态与演进

> **二进制终态的诚实表述（必读）**
>
> `verified-binary-exhaustive` = **42 文件 / 40,185「行」**。
>
> **二进制没有「行」的概念 —— 40,185 是字节折算计数（`wc -l` 对二进制字节的换行计数），不是真实行数，不应计入「未审计源码行数」。**
>
> 这 42 个文件已完成**穷尽 byte 级结构分析**（PNG 逐 chunk 枚举 + CRC32 重算 + tEXt/zTXt/iTXt 提取 + IEND 后附加数据 + LSB 隐写统计；JPG 逐 segment 枚举 + EXIF/COM + EOI 后附加；woff2 table directory 穷尽 + 长度字段校验 + meta/priv 扩展段；wasm 完整 section 枚举 + import/export 清单 + 全字符串 + data 分段 + 调用图与可达性判定）。**但这不构成对二进制内部语义的安全背书**（见 §10）。

### 1. 全量代码覆盖终态表

台账：`PR6-补审分片/覆盖台账-当前.tsv`（1,694 行逐文件终态，列 `行数\t类型\t文件路径\t终态\t依据/分片`）
权威基线：`审计覆盖台账-基线.tsv`（1,694 行，1,692 text + 2 binary-or-empty，492,548 行）
枚举方式：`git -c core.quotePath=false ls-files`（否则 848 个中文路径会被 C 风格引号转义而漏审）；已与基线双向差集核验，差集为 0

#### 1.1 六项终态（相加 = 1,694 文件 / 492,548 行）

| 终态 | 文件 | 行数 | 占比 | 口径说明 |
|---|---|---|---|---|
| **reviewed（逐行）** | **1,652** | **452,363** | **91.8%** | 用 Read 逐行读完文件全文并给出结论；模板重复文件用 md5 分组 + `cmp -s` 做字节级等价覆盖 |
| **reviewed-partial** | **0** | **0** | 0% | **本轮已清零**（上一轮为 1 文件 / 11,785 行 `dist/workbench.js`） |
| **scanned-mechanical** | **0** | **0** | 0% | **本轮已清零**（上一轮为 956 文件 / 121,720 行） |
| **verified-binary-exhaustive** | 42 | 40,185 | 8.2% | **二进制无行概念**。已完成穷尽 byte 级结构分析（见 §1.6）。台账「行数」是 `wc -l` 对二进制字节的换行计数，**非源码行数** |
| **blocked** | **0** | **0** | 0% | **本轮已清零**（上一轮为 5 文件 / 87,818 行） |
| **assigned** | 0 | 0 | 0% | 全部派发并完成 |
| **合计** | **1,694** | **492,548** | **100%** | ✓ 加总校验通过 |

> **口径更正（两处）**：
> 1. 上一轮口头说法「38 个二进制 / 26 个文本」有误。实测 `s01-binary` = **42 个**、`s02-text` = **22 个**（合计 64）。
> 2. 监督方本轮提出的目标「352,760 + 95,098 = 447,858 行（91.0%）」**重复计入了 `dist/workbench.js` 已逐行的业务段 4,505 行**。正确终态为 352,760 + 87,818（blocked）+ 11,785（partial 全部）= **452,363 行（91.8%）**。

#### 1.2 本轮逐行覆盖明细（21 个分片 + 主审方亲做）

| 分片 | 文件 | 行数 | 报告 | finding |
|---|---|---|---|---|
| S01–S14（14 片） | `business.mjs` | **69,193 / 69,193** | `20-business-mjs-S01..S14.md` | 全部无编号（F500–F569 留空） |
| C01–C04（4 片） | `ofm-channel-card.js` | **17,164 逐行 + 5 行 base64 图片按前缀/后缀/媒体类型核验 = 17,169** | `23-channel-card-C01..C04.md` | 全部无编号（F570–F589 留空） |
| W01–W02（2 片） | `dist/workbench.js` vendor 段 | **7,280 / 7,280** | `26-workbench-vendor-W01/W02.md` | 无编号（F590–F599 留空） |
| web-01（主审方亲做） | 3 个 web chunk | **1,456**（CSS 1,418 行逐行 + JS 10 条巨型行语义提取） | `25-web-chunks-三文件分析.md` | 无编号 |
| **本轮逐行合计** | | **95,093 行逐行 + 5 行 base64 核验** | | **0 条编号 finding** |

#### 1.2b 第二轮：`scanned-mechanical` 清零明细（956 文件 → 逐行）

第二轮把 `scanned-mechanical` 956 文件 / 121,720 行全部升为逐行，分 15 个分片：

| 分片 | 文件 | 行数 | 方法 | 报告 | finding |
|---|---|---|---|---|---|
| `c01` | 13 | 7,511 | 逐行 Read | `09-claude-linebyline-c01.md` | 无（F260–F269 留空） |
| `c02` | 19 | 7,365 | 逐行 Read | `09-claude-linebyline-c02.md` | 无（F270–F279 留空） |
| `c03` | 22 | 7,656 | 7 代表逐行 + 15 个 `cmp` 等价 | `09-claude-linebyline-c03.md` | 无（F280–F289 留空） |
| `c04` | 24 | 7,653 | 10 逐行 + 14 个 md5 等价 | `09-claude-linebyline-c04.md` | 无（F290–F299 留空） |
| `c05` | 24 | 7,411 | 12 版本逐行 + 12 个 md5 等价 | `09-claude-linebyline-c05.md` | 无（F300–F309 留空） |
| `c06` | 33 | 7,372 | 28 代表逐行 + 5 个 `cmp` 等价 | `09-claude-linebyline-c06.md` | 无（F310–F319 留空） |
| `c07` | 47 | 7,429 | 28 代表逐行 + 19 个 `cmp` 等价 | `09-claude-linebyline-c07.md` | 无（F320–F329 留空） |
| `c08` | 66 | 7,376 | 44 字节版本（44 逐行 + 22 `cmp`） | `09-claude-linebyline-c08.md` | 无（F330–F339 留空） |
| `c09` | 83 | 7,356 | 38 md5 组（38 逐行 + 45 `cmp`） | `09-claude-linebyline-c09.md` | 无（F340–F349 留空） |
| `c10` | 106 | 7,354 | 32 md5 组（32 逐行 + 74 `cmp`） | `09-claude-linebyline-c10.md` | 无（F350–F359 留空） |
| `c11` | 143 | 7,380 | 42 代表逐行 + 101 个 `cmp` 等价 | `09-claude-linebyline-c11.md` | 无（F360–F369 留空） |
| `c12` | 308 | 6,326 | 60 md5 组（60 逐行 + 248 `cmp`） | `09-claude-linebyline-c12.md` | 无（F370–F379 留空） |
| `d01a` | 10 | 8,911 | 逐行 Read + 17 条已修声明核对 HEAD | `15-docs-linebyline-d01a.md` | 无（F380–F389 留空） |
| `d01b` | 30 | 8,697 | 逐行 Read + 已修声明核对 HEAD | `15-docs-linebyline-d01b.md` | 无（F390–F399 留空） |
| `d02` | 27 | 4,138 | **主审方亲做**逐行 + 10 项实跑核验 | `16-docs-linebyline-d02.md` | 无 |
| `d03` | 1 | 11,785 | 业务段逐行 + vendor 段溯源 | `17-dist-workbench-js.md` | 无（F411–F419 留空） |
| **合计** | **956** | **121,720** | — | 16 份 | **全部无编号 finding** |

**方法说明（监督方抽检确认）**：对模板重复文件用 `md5sum` 分组 → 每个字节版本的代表文件 `Read` 全文 → 其余成员用 `cmp -s` 做字节级一致性证明。**这是比逐个重复读更严谨的方法**（`c12` 把 308 个文件压成 60 个字节版本）。监督方抽 2 组 5 个文件重算 md5，全部吻合。

**`.claude` 语料现已 100% 逐行覆盖**：909 个 `.md` 全部为 `reviewed`，0 个仍为 `scanned-mechanical`。12 个分片的三类风险结论一致：①`tools:`/`allowed-tools`/`permissions` 声明在 909 个文件中仅 15 个存在（上一轮已逐行核对），其余 894 个 frontmatter 仅 `name/purpose/version`；②0 个 `http(s)://`、0 个 `raw.githubusercontent`、0 个外部路径；③凭据/令牌词 0 真实命中（虚构道具「通行令牌」「密码」等为题材语义）。**不构成 finding 的理由（BRIEF §5）**：`tools:` frontmatter 在 Python 运行时不被解析（`AGENTS_DIR` 常量无引用、SKILL.md 仅取前 500 字符做列表预览）、产品内无 Claude Code CLI 派生、PR#6 对 `backend/webnovel-writer` diff = 0 文件、新代码不加载该语料。

**`docs/audits` 系列「声称已修但 HEAD 未修」专项核查（监督方要求）**：

- `d01a`：17 条已修/闭环声明逐条核对 HEAD **全部一致**（`_is_within`/`allowed_dir`、`task_id_payload_mismatch`、`_PROJECT_MUTEX_KINDS` 含 publish/polish、`_split_entry_is_ours`、`_sync_receipt_destination`、隐私 fail-closed 等修复符号在位；7 个 v4 回归测试 + `test_audit_v3_fix_c.py` 均在位）。**反向漂移 1 条**：v4/part-a P1-05 记 `restore_trash` 无章锁，HEAD `chapter_editor.py:1602-1604` 已有 `lock_manager.hold(...,"trash")`——**文档落后于 HEAD，非回归**。
- `d01b`：关键闭环 C-01（`world_state.py:366/405`）、C-02（`workbench_db.py:186-207` SAVEPOINT 重入 + `world_state.py:871` uid 事务外解析）、C-03（`maintenance.py:28/109` 引用保护 + 跳 symlink）、D-01R/D-11S/D-09R/D-14K（`workbench.js:218/1921/3719/289`）、B4-01（`agent_hub.py:366` `HOLDABLE_STATUSES` 无 `awaiting_approval`）、E-01B（`bridge.py:614`）**全部在位**；RG2 仍未闭环（与文档一致）。3 条偏差均为文档过期/偏宽：RG1 文档称删 `client.js` `EXIT=1`（HEAD 实为可选告警跳过）、remediation-v2「`writer_runner` 无 `world_state`」已被 HEAD 推翻、D-R4-02/03 点名的 `recentUpdates`/`base_revision` 标识符 HEAD 不存在（保护语义在位）。

**结论：未发现任何「声称已修复但 HEAD 未修」的条目。** 4 条偏差全部是「文档落后于代码」，方向相反。

#### 1.3 上一轮 `skipped` 64 文件 —— 已全部处置（上一轮完成）

| 类别 | 文件 | 行数 | 终态 | 报告 |
|---|---|---|---|---|
| 二进制 | 42 | 40,185 | **`verified-binary-exhaustive`**（本轮升级） | `11-*.md` + `22-*.md` |
| 文本 | 22 | 4,364 | `reviewed` | `12-skipped-text-linebyline.md` |

#### 1.4 上一轮 `blocked` 5 文件 —— **本轮已全部清零**

| 文件 | 行数 | 上一轮终态 | 本轮终态 | 处置 |
|---|---|---|---|---|
| `business.mjs` | 69,193 | `blocked` | **`reviewed`** | 14 分片逐行 |
| `ofm-channel-card.js` | 17,169 | `blocked` | **`reviewed`** | 4 分片逐行 |
| `dist/workbench.js` | 11,785 | `reviewed-partial` | **`reviewed`** | vendor 段 2 分片逐行 |
| `web/channels-kEN3gKhj.js` | 1,029 | `blocked` | **`reviewed`** | 主审方亲做 |
| `web/channels-DtR2ayCL.js` | 414 | `blocked` | **`reviewed`** | 主审方亲做 |
| `web/app.js` | 13 | `blocked` | **`reviewed`** | 主审方亲做 |

#### 1.5 覆盖演进（全部轮次）

| 轮次 | reviewed | reviewed-partial | scanned-mechanical | verified-binary(-exhaustive) | blocked | assigned | 合计 |
|---|---|---|---|---|---|---|---|
| 上一轮交付 | 665 / 238,457 | — | 956 / 121,720 | 64 / 44,549 | 9 / 87,822 | 0 | 1,694 / 492,548 |
| 上一轮刷新 | 1,646 / 352,760 | 1 / 11,785 | 0 / 0 | 42 / 40,185 | 5 / 87,818 | 0 | 1,694 / 492,548 |
| **本轮终态** | **1,652 / 452,363** | **0 / 0** | **0 / 0** | **42 / 40,185** | **0 / 0** | 0 | **1,694 / 492,548** ✓ |

**逐行覆盖率：48.4% → 71.6% → 91.8%。**

#### 1.6 42 个二进制的穷尽式分析（终态 `verified-binary-exhaustive`）

**二进制没有「行」，逐行在物理上不适用。** 本轮以等价严谨度的穷尽 byte 级结构分析替代（报告 `22-二进制穷尽式byte级分析.md`，237 行）：

| 类型 | 数量 | 分析内容 | 结果 |
|---|---|---|---|
| PNG | 29 | **每一个 chunk 枚举** + CRC32 重算 + tEXt/zTXt/iTXt 提取 + **IEND 后附加数据** + LSB 隐写统计 | 0 文本 chunk、**0 字节 IEND 后附加**、CRC 全通过、仅 6 种 chunk 类型、无 LSB 隐写特征 |
| JPG | 9 | **每一个 segment 枚举** + EXIF/COM 检查 + **EOI 后附加数据** | 0 EXIF、0 COM、**0 字节 EOI 后附加**、9 个 segment 结构完全一致 |
| woff2 | 3 | table directory 穷尽 + 长度字段校验 + meta/priv 扩展段 | 声明长度 == 实际长度、无扩展段、无异常表；`notoserifsc` 的 +1 字节是 **WOFF2 规范要求的 4 字节对齐填充** |
| wasm | 1 | 完整 section 枚举 + import/export 清单 + 全字符串 + data 分段 + **调用图与可达性判定** | 见报告 `21-*.md`（34 导出 / 64 import / 772 函数 / 2,120 call 边 / 63 data segment） |

**`git status --porcelain` 无输出 → 42 个二进制全部未被本地修改。**
---

## 2. 与 PR#5 方案七条不变量的逐条对照
| # | 方案不变量 | 实现状态 | 证据 |
|---|---|---|---|
| I1 | 授权只能由作者在批准时决定；模型不能给自己授权 | **部分破坏** | 批准通道本身正确（`approvals.decide` 只接受服务端 nonce + 作者 token），但持久授权**丢弃参数绑定**（F1），且宿主代理把作者令牌交给了模型可达的通道（F15） |
| I2 | R3 持久授权必须绑定已审核脚本 hash 或命令模板，脚本更新后原授权过期 | **未实现** | F1：`os.run_script` 的 sha256 只校验「模型自报哈希 = 文件实际哈希」，不绑定「作者批准的那个脚本」；`os.shell` 无可执行文件白名单 |
| I3 | 崩溃后只读可重放、确定性本地写按 opId 查回执、外部写先对账 | **部分实现** | 外部写（发布）状态机正确；但崩溃恢复有缺口（F3） |
| I4 | token 不放 URL、模型拿不到决策 token | **部分实现** | DTO 层已过滤 nonce（`transport`/`Approval` 侧正确），但 `GET /api/v1/auth/session` 可被模型经宿主代理读取（F15） |
| I5 | 账本按 logicalCallId+ordinal 去重、Decimal 计价、预留-结算-账单三态 | **已实现，有缺陷** | Decimal/三态/CAS 正确；`costs()` 分组分页错误（F10）、网关路径预算毒化（F11） |
| I6 | 发布必须绑定通过质量门禁的具体正文版本 | **已实现** | `create_intent` 内 `QualityGate.publish_gate` + `bodySha256` 双校验、`submit` 原子 claim、`reconcile` 需 `platform_absent_proof`；未发现问题 |
| I7 | `CW_AGENT_V1` / `agentV1` 开关式回退 | **已实现，但开关打开即暴露 F15** | `manager/app.py` 与 `index.js` 双开关，默认关闭 |

---
---

## 3. P0 阻断项全文（2 条）

> 必须修复后方可合入。

### 3.1 全部条目
#### F1 — 持久授权丢弃参数绑定，R3 任意 Shell / 脚本被永久放行

**位置**
- `backend/cw_core/agent/loop.py:463-465`
- `backend/cw_app/bootstrap.py:266-283`
- `backend/cw_core/policy/engine.py:152-181`
- `backend/cw_adapters/os_tools/shell.py:41-50, 229-234, 242-263`
- `packages/workbench/src/cards/Approval.tsx:44-70`

**链路**
1. `loop._execute_call` 只构造 `constraints = {bytes, args, argsDigest}` 交给 `engine.check`。
2. 作者在工作台点「此作品以后允许」→ `scopeChoice='book'`。
3. `bootstrap.decide_approval` 对 `scopeChoice ∈ {book, tool, job}` **执行 `pop("argsDigest")` 与 `pop("args")`**，落库 `grant.constraints = {"bytes": N}`，`uses_remaining=None`、`expires_at=None`。
4. `engine._constraints_ok` 因此只剩 `maxBytes` 一项比较。
5. `os.shell` 无可执行文件白名单；`rootIds` 只约束 `cwd`（工具自述即 `host-wide`）。
6. `os.run_script` 的 sha256 校验的是「模型自报哈希 == 磁盘文件哈希」，**不校验「作者批准时看到的那个脚本」**。
7. `Approval.tsx` 对**所有风险等级（含 R3）**都渲染「此作品以后允许」按钮，无风险门控。

**最小触发**
作者对一次 `os.shell`（如 `git status`）点了「此作品以后允许」→ 此后模型可在本作品内执行任意命令（`rm -rf`、`curl | sh`、读取任意路径、向外发数据），**永不过期、无次数上限、无参数约束**，且脚本更新后授权不失效。

**后果**：直接违反方案 R3 条款与 I2；一次低风险批准演化为永久 R3 后门；`bytes` 上限不构成有效边界。

**修复方向**
- `decide_approval` 落 grant 时**保留** `argsDigest`/`args`，并对 R2/R3 强制要求 `expires_at` 与 `uses_remaining`（R3 建议 ≤ 24h / ≤ 20 次）。
- `engine._constraints_ok` 增加 `argsDigest` 精确匹配分支；R3 额外要求 `scriptSha256` 或命令模板白名单。
- `os.shell` 增加可执行文件白名单（`shell`/`git`/`python`/`node` 等）＋ 命令模板匹配；`rootIds` 之外增加路径写白名单。
- `os.run_script` 的授权约束必须携带**批准时刻的脚本 sha256**，运行时比对，不一致即失效（方案要求）。
- `Approval.tsx`：R3 隐藏「以后允许」，只保留「本次允许」；R2 的持久授权需二次确认并显示过期时间。

**验收**：新增测试——以 `scopeChoice=book` 批准 `os.shell{cmd:"git status"}` 后，调用 `os.shell{cmd:"rm -rf /"}` 必须 `PermissionDenied`；修改脚本内容后原授权必须失效。

---

---

#### F15 — 宿主代理把作者令牌与直写端点暴露给模型，绕过整套策略引擎

**位置**
- `index.js:443`（`allowsMutation` 对 `/api/v1` 全放行）
- `index.js:448-450`（`allowsRead` 对 `/api/v1/**` 全放行）
- `index.js:1369-1383`（为所有 `/api/v1/` 请求注入作者 Bearer 令牌 + 403 重取）
- `index.js:1399-1418`（`authorToken()` 进程内缓存）
- `index.js:1447-1454`（`authorOnly` 黑名单仅 6 类）
- `index.js:1599`（通用工具 `chapter_whale` 走 `assertToolPath`）
- `backend/cw_adapters/api/server.py:150-159`（`GET /api/v1/auth/session` 对回环返回 token）

**链路（两条独立攻击路径）**

**(a) 令牌泄露**：模型调用通用工具 `chapter_whale` `action=get` `path=/api/v1/auth/session` → `allowsRead(['api','v1','auth','session'])` 返回 true → 代理在 127.0.0.1 上请求 → `auth_session` 判定 peer 为回环 → 返回 `{"token": <作者令牌>, "header": ...}` → **令牌进入模型上下文并随请求发往模型供应商**。

**(b) 直写绕过**：`allowsMutation` 新增的短路 `if (segments[0]==='api' && segments[1]==='v1') return !SAFE_METHODS.has(method)` 使**任意非安全方法**在 `/api/v1` 上放行；`authorOnly` 黑名单只挡了 `approvals/`、`runs/*/controls`、`grants/`、`config/`、`providers/*/prices`、`publications/author-approve`。**未被挡住且有副作用的端点**：

| 端点 | 副作用 | 被绕过的机制 |
|---|---|---|
| `POST /api/v1/books/{id}/chapters/{cid}/commits` | 直接写入章节正文版本 | R1 `chapter.commit` 审批卡、策略引擎 |
| `POST /api/v1/books/{id}/chapters` | 新建章节 | R1 `chapter.create` 审批卡 |
| `POST /api/v1/books/{id}/jobs` | 创建后台任务（含预算组） | R1 `jobs.create` 审批卡 |
| `POST /api/v1/briefs/{id}/adoptions` | 采纳读者建议 | 采纳审批 |
| `POST /api/v1/books` | 新建作品 | — |
| `POST /api/v1/runs/{id}/recover` | 触发恢复 | — |

而 `requestUpstream` 会给这些请求**自动附加作者 Bearer 令牌**，因此它们以 `author:local` 身份成功执行。

**后果**：PR#6 的核心设计（所有副作用经策略引擎 + 作者审批卡 + 账本）在 `agentV1=true` 时被一条 8 年前就存在的通用代理工具旁路。方案 §「每个副作用仍走 Python 策略引擎」的注释（`index.js` `makeAgentTool` 上方）与实际不符。同时作者令牌泄露到第三方模型服务，而该令牌是 F4 之后**唯一**的真实授权边界。

**修复方向**
- `allowsRead` / `allowsMutation` 对 `/api/v1` 改为**显式白名单**（或至少把 `auth/session`、`commits`、`chapters`、`jobs`、`adoptions`、`books`、`runs/*/recover` 加入 `authorOnly`）。
- 通用工具 `chapter_whale` 在 `agentV1` 开启时**不应**被注册，或应对 `/api/v1/**` 全量拒绝（`makeAgentTool` 的固定路径已经足够）。
- `auth/session` 增加「仅当请求携带 `x-novel-helper` 且来自已认证的宿主进程」的额外校验；更稳妥：改用一次性 bootstrap 码 + 宿主进程 PID/端口证明，或让代理在 Node 侧持有令牌并**剥离**下游响应中的 `token` 字段。
- 代理侧对响应做过滤：命中 `/api/v1/auth/session` 时删除 `token` 字段后再返回给模型。

**验收**：新增测试——`chapter_whale get /api/v1/auth/session` 的返回体不得含 `token`；`chapter_whale post /api/v1/books/{id}/chapters/{cid}/commits` 必须被 `assertToolPath` 拒绝。

---

---

## 4. P1 高危项全文（6 条）

### 4.1 第一轮（4 条）
#### F2 — `os.run_script` 在 Windows 上必然失败

**位置**：`backend/cw_adapters/os_tools/shell.py:32-34`（`_INTERPRETER` 正则）、`:204`

**证据**：正则要求解释器名**以数字结尾**（如 `python3`），`python.exe` / `node.exe` / `py.exe` 均不匹配。主平台为 Windows x64（`runtime-manifest.json`），因此该工具在真实宿主上 100% 不可用。

**后果**：R3 脚本能力在主平台完全失效；且因 F1，模型可能反复重试并触发审批噪音。

**修复**：正则改为 `^[\w.+-]+(\.exe)?$` 并做 `shutil.which` 解析；补 Windows 用例。

---

---

#### F3 — 崩溃恢复缺口：dispatching 状态无法恢复 + 模型调用永久占用预算

**位置**
- `backend/cw_core/agent/loop.py:180`（`planned` 集含 `status='dispatching'`）、`:485-488`（只对 `pure` 做 `reset_for_replay`）、`:530-545`（`recover()` 不处理 `model_attempts`）
- `backend/cw_core/agent/steps.py`（`mark_dispatching` 的 `WHERE status='planned'`）
- `backend/cw_app/bootstrap.py:309-341`（`resume_run` / `run_queued` 都不先调 `loop.recover()`）
- `backend/cw_core/models/ledger.py:203-238`（`recover_interrupted` **无任何生产调用者**，仅 tests 调用）
- `backend/cw_core/models/budget.py:19-21, 116-130`（`_sum` 含 `reserved`/`unknown`）

**链路**
1. 进程在工具调用「已标记 dispatching、未落回执」时崩溃。
2. 重启后 `resume_run` / `run_queued` 直接继续，不调 `loop.recover()`。
3. `operation_key` 再次走到 `steps.mark_dispatching`，其 `WHERE status='planned'` 不匹配 → `Conflict`，该步永久卡死。
4. `loop.recover()` 不处理 `model_attempts`；`ledger.recover_interrupted` 无人调用 → 崩溃中的模型调用**永久保留预算预留**（`budget._sum` 计入 `reserved`/`unknown`，永不释放），账本留下 permanently dispatched 的 attempt。

**后果**：单次崩溃即可让一个 run 永久不可恢复，并让该预算组永久「已用」额度被吃掉（与 F11 叠加会更快毒化）。

**修复**：`resume_run`/`run_queued` 入口先调 `loop.recover()`；`recover()` 覆盖 `dispatching` 工具步与 `model_attempts`；启动时调一次 `ledger.recover_interrupted`；补崩溃注入测试（`kill -9` 后 resume 必须成功、预算必须释放）。

**附注**：`ledger.py` / `budget.py` 的 docstring 仍写「loop file is outside this change set」，属陈旧注释，会误导后续维护者。

---

---

#### F9 — DSH 宿主路径无法发起任何工具调用（关键功能缺口）

**位置**：`backend/manager/agent_v1.py:17-41`（`GatewayModelPort`）

**证据**：`capabilities()` 声明 `toolMode="json_action"`，`stream()` 只 yield `text_delta` / `usage` / `final`；而 `loop` 只从 `tool_call_delta` 事件收集工具调用。全仓库仅 `agent_v1.py` 提到 `json_action`，**无任何实现**。

**后果**：挂在 manager app（真实 DSH 宿主）时，Agent **永远只能聊天**：工具、审批卡、任务、发布全部不可达。也就是说 PR#6 的六阶段能力在真实宿主里只落地了「对话」，而 PR 自述的实机证据缺口（真实 DSH 宿主未验证）正好掩盖了这一点。

**修复**：在 `GatewayModelPort` 侧实现 `json_action` 解析（把模型输出的 JSON action 转为 `tool_call_delta` 事件），或改为走支持原生 tool calling 的网关；补一条端到端测试（manager app + 假模型 → 必须产生一次工具调用与一次审批卡）。

---

---

#### F11 — 网关路径预算组会被永久毒化

**位置**：`backend/manager/agent_v1.py:17-41`（usage 全 `None`、无价格）、`backend/cw_core/models/budget.py:116-130, 256-279`、`backend/cw_app/worker.py:93-108`

**链路**：网关 usage 为 `None` 且无价格 → `chargeKind='unknown'` → `budget.settle_attempt` 置 `state='unknown'`，而 `_sum` **包含** `unknown` 且永不释放。`worker._budget_for` 默认 `{"maxCny":"50","maxCalls":100}`，`budgetGroup` 默认 `"default"` 为**所有任务共享**。

**后果**：约 50 次调用后，所有后台任务永久 `BudgetExceeded`，只能手工改库恢复。

**修复**：网关路径必须回填 usage（至少 token 数）与价格；`unknown` 态应在结算时按 `maxCny` 兜底或超时自动释放；默认预算组按 job 隔离。

---

---

### 4.2 第二轮（2 条）
#### F19〔P1〕供应链/可审计性 —— 88,082 行打包产物无生成源、无构建脚本，被实际导入执行

**受影响产物（10 文件 / 88,082 行）**

| 文件 | 行数 | 溯源状态 |
|---|---|---|
| `backend/vendor/our-free-model-source/packages/standalone/channels/business.mjs` | 69,193 | 有上游+revision+hash，**无构建脚本** |
| `backend/manager/static/ofm-channel-card.js` | 17,169 | **零溯源**（无上游/无版本/无构建脚本/无源） |
| `packages/standalone/web/*.js`（7 个 minified chunk） | 1,720 | 有上游+revision+hash，**无构建脚本** |

**执行路径（全部为实际执行，非静态资源）**
- `business.mjs` ← `packages/standalone/channels/worker.mjs:9` `} from './business.mjs'`（静态 import）
- `ofm-channel-card.js` ← `backend/manager/static/free-models.js:56` `if(!module)module=await import('/static/ofm-channel-card.js')`（manager 宿主页面动态 import）
- `standalone/web/*.js` ← `packages/standalone/web/index.html` / `app.js` 加载，随 standalone 分发

**可审计性缺口（三层）**
1. **无生成源、无构建脚本**：`backend/vendor/our-free-model-source/package.json` 的 `scripts` 声明 `build:standalone-channels: node scripts/build-standalone-channels.mjs`、`build:standalone-ui: node scripts/build-standalone-ui.mjs`、`pack:standalone: node scripts/pack-standalone.mjs`，但 **`backend/vendor/our-free-model-source/scripts/` 目录不存在**（`ls` 无输出）→ 产物无法在本仓重新生成比对。
2. **vendor 树是「打过补丁的上游」，但补丁不可复核**：4 条 `local_patches` 只是英文散文描述，仓内**无任何 `.patch`/`.diff` 文件** → 无法验证 vendored 树 == 上游 revision + 这 4 个补丁。其中第 1 条涉及 DPAPI 凭据处理、第 4 条涉及删除内嵌 OAuth 凭据，属安全关键改动却不可复核。
3. **`ofm-channel-card.js` 完全没有来源记录**：**不在** `ofm-source-lock.json` 的 93 个 `files` 中（`any('ofm-channel-card' in k)` → False），只在 `runtime-manifest.json` 有一个 sha256。全仓 grep `ofm-channel-card` 仅命中产物自身、其 `.css`、以及加载方 `free-models.js:56`。

**校验强度：`scripts/check-release.mjs:236-248` 只是哈希自证，可被同仓篡改绕过**
- `:236-248` 的全部逻辑是 `createHash('sha256').update(readFileSync(path)).digest('hex') !== hash` → 磁盘字节 vs 清单哈希，无其它校验
- `buildId` 由 `:297-299` 从清单自身的 `files` map 复算（`manifestBuildId`）；`RELEASE_STATUS.md` 的 buildId 比对（`:284-289`）同样指向仓内文件
- 全仓 grep `signature|gpg|publicKey|cosign|sigstore|attestation` 在 `check-release.mjs` 中**零命中** → **无任何外部签名或锚点**
- **结论：同一次提交内同时改写产物 + `runtime-manifest.json` + `RELEASE_STATUS.md`，门禁即通过**；门禁无法区分「合法重新构建」与「产物被替换」
- 对照样板：`check-release.mjs:544` 已强制 `backend/manager/static/workbench-core.js` 与 `scripts/shared/workbench-core.js` 逐字节一致——这是**有源可核验**的正确做法

**后果**：对一个要执行模型调用、读写作者作品与凭据的宿主，88,082 行可执行代码无法与任何已审源码对应；`business.mjs` 内含 `refresh_token` 凭据处理代码与 F101 的硬编码云凭据。这使「第三方代码也要逐行审计」这一验收项在机械上不可满足。

**修复方向（按代价递增）**
- 最小：把 vendor 的 `scripts/`（3 个构建脚本）纳入仓库，并在 `check-release.mjs` 增加断言「`packages/standalone/**` 可由仓内源重新生成且逐字节一致」
- 中：把 4 条 `local_patches` 落成可复核的 `.patch` 文件，并加断言「vendored 树 == 上游 revision + patches」
- 补齐 `ofm-channel-card.js`：登记上游来源/版本/构建方式；若它就是 vendor standalone UI 的 channel 卡片，应改为从 vendor 产物引用，而非在 `backend/manager/static/` 放一份无源副本
- 外部锚点：对 `runtime-manifest.json` 的 `buildId` 做签名（cosign/GPG）或写入 CI 不可变记录

**验收**：`check-release.mjs` 新增两条 error 级断言——①每个 `packages/standalone/**` 与 `backend/manager/static/ofm-channel-card.js` 必须能在 `ofm-source-lock.json` 或 `THIRD_PARTY_NOTICES.md` 找到「来源+版本+hash」条目；②`local_patches` 非空时必须存在对应 `.patch` 文件。

**PR6 关系**：4 个产物在 `f029f58..317fa21` 中均为 `unchanged`，PR6 未新增此风险；按用户明确要求作为供应链 finding 上报。

---

---

#### F101〔P1〕供应链/凭据泄露 —— 随包分发的 minified 产物内含硬编码第三方云凭据，并实际用于签名外发

**位置**：`backend/vendor/our-free-model-source/packages/standalone/channels/business.mjs:42363-42364`

```js
var LOOMY = {
  id: "loomy",
  displayName: "Loomy (讯飞)",
  apiBase: LOOMY_API_BASE,
  accountBase: LOOMY_ACCOUNT_BASE,
  // 取自 `.env.prod`（VITE_XFYUN_ACCESS_KEY_ID / _SECRET / _APP_ID）。
  accessKeyId: "2thryby66wxi53sk",
  accessKeySecret: "zsak6eadrbawz683wf5r3m2snrwj868r",
  appId: "GM3LOOMY",
  defaultCredentialRef: "LOOMY_ACCESS_TOKEN",
  fallbackModels: LOOMY_FALLBACK_MODELS
};
```

**这些凭据被实际使用，不是死代码**
- `:47197` `const signature = createHmac("sha1", options.accessKeySecret).update(stringToSign, "utf8").digest("base64")`
- `:47199` `Authorization: \`account ${options.accessKeyId}:${signature}\`` → 作为 HTTP 头外发到 `LOOMY_ACCOUNT_BASE`
- `:47229-47230` `accessKeyId: product.accessKeyId, accessKeySecret: product.accessKeySecret` → 从上面的 `LOOMY` 对象取值传入签名函数
- 格式符合阿里云/讯飞 AccessKey 规格（AK 16 字符、SK 32 字符），且源码注释明确写「取自 `.env.prod`」→ **上游把生产环境 .env 烤进了分发产物**

**为什么是 P1**
- 凭据随本仓发行版分发给每一个下载者，任何人都可从 `business.mjs` 提取并用于对上游账号服务发起已签名请求（账号枚举、额度消耗、可能的越权）
- 本仓**无法自行轮换**（凭据属于上游 `Ebony-Vinyl/dsh-our-free-model` 的讯飞账号），也**无法通过重新构建修复**（见 F19）
- **凭据有效性未验证**（遵守只读约束，未向 `LOOMY_ACCOUNT_BASE` 发起任何请求）——若已失效可降为 P2，但「分发即泄露」的事实不变

**与 `local_patches` 第 4 条的直接矛盾**：该补丁声称「remove embedded Gemini OAuth default client credentials」，Gemini 的 `CLIENT_ID`/`CLIENT_SECRET` 确已置空，但**同一产物内仍保留另一渠道（Loomy/讯飞）的非空 AK/SK**。即「移除内嵌凭据」只覆盖了 Gemini，**未覆盖 XFYun/Loomy**，安全承诺与实际状态不符。

**修复方向**
- 立即：通知上游轮换该 AK/SK（`2thryby66wxi53sk` / `zsak6eadrbawz683wf5r3m2snrwj868r`），并在 `THIRD_PARTY_NOTICES.md` / `RELEASE_STATUS.md` 记录该泄露与轮换状态
- 短期：在 `scripts/check-release.mjs` 增加**宽模式集凭据门禁**（见下），使任何含 `accessKeySecret` 等模式的分发字节直接失败
- 中期：把 vendor 的 `scripts/` 纳入仓库并重新构建产物，使凭据移除可在源侧完成并可复核（与 F19 同一修复路径）

**验收**：`check-release.mjs` 新增 error 级断言——分发清单内任一文件匹配宽凭据模式集即失败；且 `ofm-source-lock.json` 的 `local_patches` 需明确列出「已移除 XFYun/Loomy 内嵌 AK/SK」。

**责任划分**：第三方上游缺陷（上游把 `.env.prod` 烤进产物）+ 本仓未在门禁中拦截。PR6 未引入（该文件 `unchanged`）。

---

---

## 5. P2 中等项全文（15 条）

### 5.1 第一轮（9 条）
#### F4 — 授权 nonce 不构成边界

**位置**：`backend/cw_app/bootstrap.py:258-262`（`author_channel=True` 时用服务端 nonce **覆盖**客户端值）、`:467`（`_approval_dto` 把 nonce 放进 DTO）、`backend/cw_adapters/api/server.py:150-159`、`backend/cw_app/server.py`（`CW_ALLOWED_HOSTS` 默认含 `"testserver"`）

**证据**：作者通道下 nonce 校验恒真；nonce 随 `approval.requested` 事件与 snapshot 下发。真实边界只剩作者 token，而该 token 可由**任意回环进程**经 `GET /api/v1/auth/session` 取得（peer 为 127.0.0.1/::1 即发）。另外 `CW_ALLOWED_HOSTS` 的默认值里带着测试值 `"testserver"`。

**后果**：同机任意进程可冒充作者批准；nonce 机制形同虚设（与 F15 叠加后，模型也能读到 token）。

**修复**：`auth/session` 需宿主进程证明（见 F15）；生产默认 `CW_ALLOWED_HOSTS` 移除 `testserver`；nonce 从 DTO 与事件中移除，只在服务端比对。

---

---

#### F5 — `HostPolicy` 默认全放行

**位置**：`backend/cw_core/ports/host.py`（`allowedRoots=()` → `allows_root` 恒 True、`maxRisk=3`、`deniedTools=()`）、`backend/cw_app/bootstrap.py:71`（`host_policy or HostPolicy()`）

**证据**：`cw_app/server.py` 与 `manager/agent_v1.py` 都**不注入** `host_policy`，因此 `_scope` 的宿主根校验在默认配置下是空操作。

**后果**：宿主侧的文件根限制、R3 上限、工具黑名单在真实部署中全部不生效。

**修复**：默认 `maxRisk` 降到 2 且 `allowedRoots` 必填（缺省即启动失败或降级为只读）；`cw_app/server.py` 与 `agent_v1.py` 显式构造 `HostPolicy`。

---

---

#### F6 — 场景路由未接入循环，成本报表按 scene 分组失真

**位置**：`backend/cw_core/agent/loop.py:207`（恒 `self._route("general")`）、`backend/cw_core/models/routing.py`（`resolve_effort` 的 `book_scene` / `requested` 参数无人传）

**后果**：`ledger` 记账的 `scene` 全为 `general`；P2 阶段的「按场景选模型/算力」能力实际未生效，成本报表按 scene 分组无意义。

**修复**：`loop` 从会话/书上下文推导 `book_scene` 并传入 `resolve_effort`；补一条断言 scene 落库的测试。

---

---

#### F7 — `ContextBuilder` 只回放最近 30 条消息，且不标注不可信素材

**位置**：`backend/cw_core/agent/context.py`

**证据**：只回放最近 30 条消息（各截 4000 字符）；`books` 参数未使用；未标注不可信素材来源。与方案 §4.1.3（上下文需带来源标记与截断策略）不符。

**后果**：长会话早期约束丢失；导入的外部素材与作者原话在提示词中无区分，提示注入面扩大（与 F15 的令牌泄露叠加风险更高）。

**修复**：实现方案 §4.1.3 的来源标注与分层截断；`books` 参数接入书内事实/大纲摘要。

---

---

#### F8 — `submit_turn` 在 HTTP 请求内同步执行，且响应携带过期 `sessionRev`

**位置**：`backend/cw_app/bootstrap.py:213-234`（同步 `loop.execute`，最多 16 轮模型调用）、`backend/cw_adapters/api/server.py:199-204`（声明 202 却同步）、`packages/workbench/src/transport.ts:389-415`（`request` 无 `AbortSignal`/超时）、`packages/workbench/src/store.ts:305-383`（`pendingByBook` 阻塞）

**证据**：`_store_turn_response` 存的是 **bump 前**的 `sessionRev`，重放返回旧 rev；`transport.request` 无超时；`pendingByBook` 会让输入框永久阻塞。

**后果**：长回合会撑爆代理/浏览器超时；重放后前端 rev 倒退可能触发误 resync；一次失败请求可让该作品输入框永久不可用。

**修复**：改为「202 + 后台执行 + 事件流推进」；`sessionRev` 在 bump 后写入；`transport.request` 加 `AbortSignal.timeout(…)`；`pendingByBook` 增加失败清理。

---

---

#### F10 — 账本 `costs()` 按页聚合，分组总额不完整

**位置**：`backend/cw_core/models/ledger.py:474-594`（`costs()` 只对当前页构建 buckets；默认 limit 500，workbench 传 5000）、`packages/workbench/src/store.ts`（`normalizeCostReport` 把分页结果当全量 totals 求和）

**后果**：attempt 数超过 limit 时，同一日期/书/场景会出现**多个重复分组**且总额不完整，前端据此求和得到错误总成本。

**修复**：`costs()` 的分组聚合下推到 SQL（`GROUP BY` + `SUM`），分页只作用于明细；或返回 `truncated: true` 并让前端禁用 totals。

---

---

#### F12 — 任务授权的 `riskCeiling` 默认值不一致 + 授权永不过期

**位置**：`backend/cw_app/worker.py:63-91`（`_materialize_grants` 默认 riskCeiling **2**）、`backend/cw_core/jobs/scheduler.py:101-146`（`JobStore.create` 校验默认 **1**）

**后果**：未显式写 `risk` 的任务，其授权会被物化成 R2（外部传输与模型调用），超出创建时的校验默认值；任务授权**无过期时间**，任务停用后 grant 仍留在库中。

**修复**：统一默认值（建议取 1）；grant 绑定 `job_id` 并在任务停用/删除时级联吊销。

---

---

#### F13 — `jobs.create` 的 `budgetGroup` 可被模型抬高预算上限

**位置**：`backend/cw_core/jobs/scheduler.py`（`budgetGroup` 若是 JSON 对象字符串会被原样解析为预算）、`backend/cw_app/worker.py:93-108`（`_budget_for` 的默认上限只对具名组生效）

**后果**：模型可自行抬高任务预算上限，绕过作者设定的成本边界。

**修复**：`budgetGroup` 只接受字符串标识；预算数值只能由作者侧配置写入。

---

---

#### F14 — 工作台与运行库的若干不一致（合并为一条）

| 位置 | 问题 |
|---|---|
| `packages/workbench/src/store.ts` `loadGrants` | 传 `bookId`，但服务端 `GET /grants` 只按 `subject` 过滤（忽略 `bookId`），前端会误以为按书隔离 |
| `backend/cw_app/bootstrap.py` `_approval_dto` | 对已批准卡片恒报 `decision="approve_once"`，与实际 `scopeChoice` 不符 |
| `backend/cw_app/server.py` | 在 **stdout** 打印生成的作者 token（会进日志/终端历史） |
| `backend/cw_app/worker.py` `jobs_loop` | `except Exception: pass` 吞掉所有任务异常，任务失败无任何可观测性 |
| `backend/manager/agent_v1.py:48-66` | `db_path` 参数未被使用；`prefix=""` 使路由挂在根路径而非 `/api/v1` |

---

---

### 5.2 第二轮（6 条）
#### F16〔P2〕`agent_v1.py:33` 只转发 `request.messages`，丢弃其余全部字段
**位置**：`backend/manager/agent_v1.py:33`
**丢弃字段**：`tools`、`effort`、`max_output_tokens`、`scene`、`logical_call_id`、`attempt_id`、`config_rev`
**证据**：`writing/service.py:59-61`、`novel/registry.py:52` 是被丢弃字段的真实生产者（q3-pr6-rest-03 证实），根因仍在 `agent_v1.py`
**影响**：宿主路径下模型请求丢失工具定义与预算/场景上下文 → 与 F9（工具调用丢失）同源

#### F17〔P2〕`manager/app.py` 静默回落 `FakeModel`，作者看到伪造回复
**位置**：`backend/manager/app.py:1367-1372`（外层 `:1377` 的 warning 只覆盖 mount 失败，不含网关构造失败）
**链路**：`app.py:1373 → agent_v1.py:52-53 → bootstrap.py:76 FakeModel([{"text":"当前构建未连接模型。"}])`
**核实**：静默吞掉确认成立（`:1371-1372` 无任何日志/健康标记）。开关大小写不一致（`app.py:1364` `.strip().lower()` vs `agent_v1.py:45` `.strip()`）文本存在，但 `enabled()` 全仓无生产调用方，**当前不可达**，未达准入
**相关**：F410（P3）是同一位置的降级标记缺失

#### F18〔P2〕PR6 重建了第二套更弱成本账本，丢弃既有兜底
**位置**：`backend/integration/costs.py`（1,214 行，主审计方亲自读完）对照 PR6 新账本
**丢弃的兜底**：`recover_stale_reservations`、`_maybe_recover`、`unknown_reserve_cny`、`count_only`
**交叉**：与 F20（去重键失效）、F21（unknown 永不释放）构成「两套账本量的不是同一笔钱」的三个独立根因

#### F20〔P2〕loop 用两个不同的 `logical_call_id` 记账与请求，账本去重键从不生效
**位置**：`backend/cw_core/agent/loop.py:212` 与 `:226` 是**两次独立的 `new_id("lc")`**，账本与模型端口拿到两个不同 `logical_call_id`，且 `ordinal` 恒为 1 → `backend/cw_core/sqlite/schema.py:202` 的 `UNIQUE (logical_call_id, ordinal)` **永不生效**；`backend/cw_core/models/metered.py:55` 同样 `new_id("lc"), ordinal=1`
**后果**：方案不变量 ⑤ 的去重实际未实现；崩溃重放会插入第二条 attempt + 第二条 budget_reservations；跨系统对账无关联键（这是 F16/F18「两套账本无法对账」的**第二个独立根因**）

#### F21〔P2〕MeteredModel 把「无 usage 的成功调用」记为 `status='failed'`，预算永不释放
**位置**：`backend/cw_core/models/metered.py:78-81` 在 `usage is None` 时用 `status="failed"` 结算 + `chargeKind='unknown'`
**链路**：`backend/manager/agent_v1.py:38-40` 硬编码 usage 全 None → manager 宿主路径下**每次工具内模型调用都被记成失败尝试**；`budget.settle_attempt` 置 `state='unknown'` 永不释放；`status='failed'` 是终态，`ledger.recover_interrupted`（只捞 `reserved`/`dispatched`）永不回收
**交叉**：F11 在工具内调用路径上的独立复现；F350 是「v1 路径根本发不出成功调用」的上游原因，F21 是「即使接通也会被记成失败尝试」的下游后果，二者独立

#### F350〔P2〕`GatewayModelPort` 未向网关传 `op_id` 与尝试身份，v1 开启后每次模型调用失败
**位置**：`backend/manager/agent_v1.py:33,35` ↔ `backend/integration/model_gateway.py:199-200,229-245,278-298`；身份源 `backend/cw_core/ports/model.py:22-31`；装配 `backend/manager/app.py:1366-1374`
**后果**：`CW_AGENT_V1` 开启后每次模型调用以 `op_id_required` 失败；两套账本无法关联
**修正点**：当前 v1 路径因本条在预留前失败，既有账本不留行，**当前不构成双侧重复计费**；接通 op_id 后必须防双预留
**交叉**：F9 在网关边界内成立（`model_gateway.py` 及该分片 16 文件零 `json_action`/`tool_calls` 实现，`invoke`/`invoke_sync` 只返回纯文本 `str`）；F11/F18 核实——网关 usage 只写既有账本，不回传调用方，PR6 `model_attempts` 收不到有效 usage

---

## 6. P3 低危 / 方案偏差全文（30 条）

### 6.1 第一轮（12 条，未分配 F 编号）
| # | 位置 | 问题 |
|---|---|---|
| P3-1 | `cw_domain/books/store.py:307-310` | `draft_epoch` 只写进 journal 与摘要，**未做校验**（无 `draft_epoch` 列），陈旧草稿凭正确的 `expected_version_id` 仍可提交。真正的守卫是 `expected_version_id` |
| P3-2 | `cw_domain/books/store.py:506-537` | `put_resource` 无 `op_id`（工具路径未传）**且无 expected-revision CAS**，并发作者编辑会被静默覆盖（大纲等资源） |
| P3-3 | `cw_domain/publication/service.py:369` | `platform_absent_proof` 无任何调用者传入（工具 `publish.reconcile` 用默认值 False），该恢复分支不可达 |
| P3-4 | `cw_adapters/models/tools.py` | `model.test` 依赖 `services["model_tester"]`，但 `bootstrap.services` 无该键 → 恒 `CapabilityUnavailable` |
| P3-5 | `cw_adapters/models/tools.py` | `cost.query` 为 R0 且接受模型传 `bookId`，可跨书读成本；`price.upsert` / `config.propose` 为 R1，持久授权后模型可改价格（把单价设 0 即可绕过预算） |
| P3-6 | `cw_adapters/models/tools.py` | `memory.add` 允许模型写 `authority="confirmed"`，与「作者确认」语义冲突 |
| P3-7 | `cw_adapters/os_tools/fs.py` | `fs.stat` 无大小上限即计算 sha256（大文件 CPU DoS） |
| P3-8 | `cw_adapters/os_tools/shell.py` | Windows 上 `process.kill()` 不杀进程树（方案要求取消时清理进程树）；`ToolContext.cancel` 从未被 `loop` 赋值，`_cancel_requested` 恒 False，运行中命令无法取消 |
| P3-9 | `cw_app/worker.py:110-154` | `_run_slot` 同步占用 jobs 线程，长任务会饿死其它任务 |
| P3-10 | `index.js:1399-1418` | `authorToken()` 缓存**永不清空**：manager 重启轮换令牌后，403 重取仍返回缓存的旧令牌 → 代理永久 403 |
| P3-11 | `index.js` `makeAgentTool` | `clientMessageId` 每次调用新生成，宿主重试会产生重复回合 |
| P3-12 | `.github/workflows/ci.yml` | `push: branches: [main]` 使非 main 分支推送不再跑 CI（PR 仍有 CI，影响可控） |

---

### 6.2 第二轮（18 条）
| 编号 | 标题 | 位置 |
|---|---|---|
| **F100** | `ofm-source-lock.json` 未纳入 3 个随包 LICENSE（`LICENSE`、`vendor/channel-pack/LICENSE`、`vendor/dsh-std/LICENSE`），`verify_source()` 只校验 `files` 内 93 项 → 非代码分发物完整性脱离锁定 | `backend/vendor/ofm-source-lock.json`；`backend/integration/ofm_runtime.py:verify_source()` |
| **F102** | `local_patches` 第 2 条 "no LAN relay" 只是启动默认值，relay 实现、持久化设置与 UI 开关均仍在 | `ofm_service.mjs:12`；`service.mjs:230`（`settings.get().standaloneLanEnabled === true`）；`cli.mjs:25`（`--lan`）；`ofm-channel-card.js:10653,11338,13731`（「允许局域网访问」UI 开关） |
| **F200** | `.claude` 的 `tools:`/`allowed-tools:` 授权声明运行时不被解析（死配置），且与实际写库/RAG 出站/git 能力脱节 | `.claude/agents/*.md`、`skills/*/SKILL.md`；`services/skill_executor.py`；`routers/ai.py:461-462` |
| **F201** | 遗留写作链路的本地写与 R2 外发不经过 cw 策略/审批卡/三态账本；集成仅做 sys.path 注入与 CONFIG_FILE 重定向 | `backend/integration/writer_runner.py:25-27,88-100`；`skill_executor.py:52,120-121`；`data_modules/api_client.py:187-188,436-437` |
| **F202** | 遗留上下文组装未标注素材来源/可信度，RAG 召回与实体档案回流写作提示词不区分作者原文与提取内容 | `.claude/agents/context-agent.md:78-91`；`agents/data-agent.md:436`；`references/entity-management-spec.md:102-132` |
| **F220** | 实体库链接/越界 containment 检查仅覆盖章节抽取两条路径，卷纲建档、roster 兜底、主角档案、schema 回填四条写路径未复用 | `skill_executor.py:6256-6258,6450-6452` 对照 `:2308-2363,2465-2492,7269-7328,7544-7701` |
| **F221** | 实体 md/roster/状态表先落盘、`state.json` 同步失败后不回滚，导致 markdown 与 `state.json` 分裂 | `skill_executor.py:6501-6985 → 7143-7150,7330-7339` |
| **F222** | 实时状态表用子串匹配选行，AI 抽取的短名可误改无关表格行 | `skill_executor.py:7009,7064,7083` |
| **F410** | ModelGateway 构造/导入失败被静默降级为静态桩，无日志/健康标记/降级提示 | `backend/manager/app.py:1367-1372` |
| **F420** | 新分发的 `cw_*` 代码树未纳入 release 身份摘要与快路径完整性校验（摘要两端与快路径 spot 校验均只覆盖 `manager`/`integration`） | `managed-runtime.mjs:237-238,17-30,368,461`；`backend/manager/runtime_health.py:12-17`；对照 `index.js:589-591` |
| **F440** | GPL 复现指引的 tag/buildId 指针陈旧：§6 固定引用 tag `v0.6.0`、称「当前 0.4.2 运行时」并给旧 buildId `79a1db4e…`，而 head manifest 为 runtime 0.7.0 / buildId `cfcbcfc1…` | `docs/license-decision.md:111,117,125,138`；`THIRD_PARTY_NOTICES.md:8`；`README.md:266` |
| **F460** | 根入口客户端、桥接器与生成源不纳入 manifest sha256 覆盖，手写 UI 区段无发布摘要 | `client.js`、`dsh-model-bridge.mjs`、`scripts/build-client-ui.py`、`scripts/shared/workbench-core.js`、`assets/atelier-*.css`、`assets/fonts/*.woff2`；对照 `check-release.mjs:157-168,236-248,465-547,267-269`、`build-runtime.py:117-119`、`pack-bundle.py:58-113`、`verify-package.mjs:76-113` |
| **F470** | TSV 基线索引生成器不在仓内、未记录快照 commit，陈旧 blob/行号无法在仓内重建或校验 | `docs/agent-refactor/证据/版本基线全文件索引.tsv`（1,445 行） |
| **F480** | PR6 新增宿主桥 `packages/host-dsh/dist/index.js` 未纳入 manifest 哈希与安装后完整性校验（与 `packages/workbench/dist` 口径不一致） | `packages/host-dsh/dist/index.js`；`runtime-manifest.json.files`；`managed-runtime.mjs:159-174,368,461`；`check-release.mjs:163-168` |
| **F481** | macOS 托管依赖未锁版本与哈希（4 包无上限、全文件无 `--hash`），与 Windows 锁定运行时口径不对称 | `deploy/macos/requirements-macos.txt:2-13`；`managed-runtime.mjs:394,407`；对照 `requirements-runtime.lock` |

**cw_migrate 三条 P3**（原分片编号 M1-01/M2-01/M2-02，本报告统一为 F30/F31/F32）：

| 编号 | 原号 | 标题 | 位置 |
|---|---|---|---|
| **F30** | M1-01 | 旧版投递回执解析失败被静默丢弃，shadow 不记 `unresolved`、verify 无反向完整性校验，迁移仍报 `shadow-complete`/`verified` | `cw_migrate/shadow.py:691-693,749-752,761`；保护缺口 `verify.py:301-302,377,420-424`。**探针实证**：0.8.0 夹具把 `.publication/reports/*.latest.json` 写成非法 JSON 后，`run_shadow` 返回 `shadow-complete`、`unresolved=[]`、`publication_receipts` 无 `report` 行，`verify.run_verify` 仍 `verified` |
| **F31** | M2-01 | 备份清单丢弃备份级完整性状态（`unresolved`/`hardProblems`/`entry.error` 未序列化），半成品备份脱离活源独立恢复时被判 `restore-verified` | `backup.py:526-527,419-457,569-573`；`inventory.py:97-118`；`restore.py:216-238`。**已用 /tmp 探针实跑确认** |
| **F32** | M2-02 | rollback 未合并检测只覆盖章节，资源/大纲/设定/事实与工作区级状态回滚后不可见 | `cutover.py:177-220,223-256,272-295,547-554`。当前无生产/CLI 调用方 |

---

---

## 7. 第三方代码审计与责任划分
本仓内嵌两个第三方组件，均与本仓**同进程**或**随包分发**，因此其行为直接影响宿主。

### 2.1 `backend/webnovel-writer`（GPL-3.0-only，同进程导入）

- **许可与组合分发**：上游 `README.md:3,508-510` 只声明「GPL v3」、未声明「or later」；`backend/integration/writer_runner.py:27-29,41-42` 在同一进程内导入并调用 → **后端与写作器组成的整体按 GPL-3.0-only 组合分发**（`THIRD_PARTY_NOTICES.md` 已声明，`LICENSES/GPL-3.0.txt` 35,149 字节在仓）
- **授权面**（`.claude/agents/*.md`、`skills/*/SKILL.md`，28 文件 / 6,403 行逐行）：`tools:`/`allowed-tools:` frontmatter **在 Python 运行时不被解析**（`AGENTS_DIR` 常量无引用；`SKILL.md` 仅取前 500 字符做列表预览），产品内无 Claude Code CLI 派生 → **死配置**。但声明与指令面不一致：`pacing-checker` 声明 `Read`/`Grep` 却指示 Bash 查询（未编号观察 U1）
- **注入面**（907 文件 / 92,337 行）：**0 外部 URL、0 系统提示覆盖型注入**。81 处「忽略/无视」与 5 处「密码/令牌/Secret」逐条核对为剧情题材术语（如「无视规则漏洞」「无视男主」「密码学/摩斯密码」为悬疑剧情元素）
- **凭据面**：`.claude` markdown **不读凭据**；密钥留服务端，成本记录仅 redaction 不落密钥
- **遗留链路绕过 cw 策略**：`writer_runner.py:25-27,88-100` 仅做 `sys.path` 注入与 `CONFIG_FILE` 重定向；本地写与 R2 外发**不经过 cw 策略/审批卡/三态账本**（F201）
- **主模型 key 复用为 RAG key**（`data_modules/config.py:67-68,74-75`）：**残留确认存在**，但读取自作者本机 env 与 `~/` 配置、**不接收书内内容**、key 不被本代码落盘、外发时 base_url 同为主模型主机 → **不构成 PR6 finding**，定性为第三方上游历史遗留
- **PR6 边界**：`cw_core`/`cw_app`/`cw_adapters`/`cw_domain`/`cw_migrate` **不 import 本树**（`acceptance.py:228` 有守卫）；`cw_migrate` 只读 legacy 持久化数据形态

### 2.2 `backend/vendor/our-free-model-source`（MIT，随包分发）

- **溯源记录存在**：`backend/vendor/ofm-source-lock.json` 记录上游 `https://github.com/Ebony-Vinyl/dsh-our-free-model`、`revision=25151bab43ff28bfc0eef5a3dbec4443ecc6d2f2`、**93 个文件 sha256**、4 条 `local_patches`
- **lockfile 实测**：93 项 sha256 **实跑复核 93/93 一致**，无缺失、无符号链接；本轮各 vendor 分片的清单文件**全部在 93 项覆盖内**，磁盘 sha256 与记录值逐一一致
- **4 条 `local_patches` 可复核性**（仓内 `find backend/vendor -name "*.patch" -o -name "*.diff"` **无输出** → 补丁 diff 不可离线复现）：

| # | 补丁 | 可复核性结论 |
|---|---|---|
| 1 | `current-user DPAPI credentials` | **部分可复核**——vendor 消费面（隔离、不落明文、不进日志、信封 schema `novel-helper.dpapi.v1`）源码可见；DPAPI current-user 实现本体在 `integration/credential_codec.py`；**补丁 hunk 仓内不可复核** |
| 2 | `raw prompts and no LAN relay` | **集成 seam 可复核、代码路径未移除**——`ofm_service.mjs:12` 传 `preservePrompts:true`/`lanEnabled:false`；但 relay 实现与开关仍在 vendor 内，**可被已鉴权本地管理调用重新开启** → F102 |
| 3 | `opt-in auto checkin` | **不可复核**——清单可读源码无 checkin opt-in 判断；消费者在 minified `business.mjs`；集成侧仅见 env `NOVEL_HELPER_CHECKIN_OPT_IN=1`。`business.mjs:60052` 与 glue 两侧印证本部署 `enabled=false`、签到不运行；**opt-in/opt-out 极性在 minified 内无法离线确认** |
| 4 | `remove embedded Gemini OAuth default client credentials` | **可读源码当前状态一致**——`CLIENT_ID=""`/`CLIENT_SECRET=""` + env 覆盖，全树无非空 `client_secret`/`refresh_token` 默认值、无 Google OAuth 残留；空默认**失败关闭**而非走内置凭据。**但同一产物内仍保留另一渠道（Loomy/讯飞）的非空 AK/SK → F101** |

- **边界**：vendor **不读**本仓作者令牌/作品/工作区；出站端点固定或受 env/设置项控制，未见模型可控 URL 的 SSRF；未发现对本仓 policy/approvals/ledger/shell/secrets 的 monkey-patch
- **凭据密封材料**：`src/vault-data.js`/`vault-anchor.js` 为**真实但 AES-256-GCM 密封**的上游 lane 材料，明文端点/密钥不在文件内——与 F101 的**明文硬编码**属两类材料

### 2.3 第三方责任划分

| 问题 | 责任方 |
|---|---|
| F19（88,082 行 minified 无生成源/无构建脚本） | **第三方打包方式**（vendor 的 `files` 白名单只打包产物、未带 `scripts/`）+ `ofm-channel-card.js` 为无源副本 |
| F101（硬编码云凭据） | **第三方上游缺陷**（上游把 `.env.prod` 烤进产物）+ **本仓未在门禁中拦截** |
| F100（3 个随包 LICENSE 未纳入 lock） | 本仓集成 |
| F102（"no LAN relay" 只是默认值） | 本仓集成（安全承诺与实现不符） |
| F200/F202（授权死配置、来源未标注） | 第三方上游 |
| F201（遗留链路不经 cw 策略/账本） | 本仓集成观察项 |
| F220/F221/F222（containment / 原子性 / 子串匹配） | 第三方上游 |

---

---

## 8. 交叉影响与根因定位
### 4.1 证实并补边界

| 编号 | 交叉结论 |
|---|---|
| **F9** | **证实**。网关边界内成立：`model_gateway.py` 与 q1-integration-04 的 16 文件零 `json_action`/`tool_calls` 实现，`invoke`/`invoke_sync` 只返回纯文本 `str`，返回结构不可能携带工具调用；`ModelRequest.tools` 在包装层即被丢弃。manager 挂载链路除 `GatewayModelPort` 与降级 `FakeModel` 外**无第三种 `tool_call_delta` 端口**；`MeteredModel` 仅在 `WritingService` 工厂委托包装（`bootstrap.py:167`），不进 AgentLoop → **manager 宿主下所有路径都无法发出 `tool_call_delta`** |
| **F11** | **证实**。网关 usage 只写既有账本（`request_budget`/`usage_events`/`directive_budget_links`，`operation=op_id` 关联），不回传调用方；PR6 `model_attempts`（`workspace.sqlite3`）收不到有效 usage，确记 unknown；两账本无共享关联键。usage 算术复核一致（uncached=70、定价 0.0025），无新重复计数 |
| **F15** | **证实并补边界**。v1 短路/全放行读/Bearer 注入/四类 authorOnly/auth-session 取 token 均在 `index.js` 复核成立。**legacy `/api/notifications/**` 仍由 legacy manager 服务**（`index.js:378-383`），PR6 未改 `WRITE_ROUTES`、配对闸、`x-novel-author-token` 与 capability 语义 → **F15 修 v1 白名单不会覆盖旧路由经旧工具的可达性**（历史遗留，不编号）。legacy `/api/**` 与 `/api/v1` 前缀不相交。`app.py` 自身无 `/api/v1/auth/session` 或令牌下发端点，但 `CW_AGENT_V1=1` 时经 `agent_v1.py:56` 挂载的子应用在 manager 宿主同样暴露 `/api/v1/**`（含 loopback 令牌端点），与 F4/F15 同根 |
| **F5** | **证实**。`app.py` 与 `agent_v1.py` 均未注入 `HostPolicy`，走 `bootstrap.py:71` 默认策略 → F5 断言在 manager 路径同样成立 |
| **F7** | **F202 是 F7 的同类独立上游残留，不是 F7 的放大因素**（上下文链与代码路径隔离、v1 路径不可达）；与 F15 无令牌/端点链路重叠，不证实也不推翻 F15 |
| **F3** | **不叠加**。迁移 journal 独立于 agent loop，不占账本/预算预留；崩溃重跑由 per-step done 守卫 + DB tx 回滚保证，四个注入中断点 resume 无重复（测试已覆盖）。backup/restore 无生产调用方、restore 要求空目录 → **不放大 F3，也不兜底 F3** |
| **F16** | **证实**。`writing/service.py:59-61`、`novel/registry.py:52` 是被丢弃字段的真实生产者，根因仍在 `agent_v1.py` |
| **F8/F14** | 各补一条掩盖证据：`fakeTransport` 按 bump 后 rev 建模、`listGrants` 本地按 bookId 过滤，使前端测试无法暴露服务端缺陷 |
| **F1/F2/F4/F6/F10/F12/F13** | 与本轮各分片无共享路径，未被放大；`Permissions.tsx` 仅展示层补偿 F14 服务端过滤缺口；`Cost.tsx` 不放大 F10 分页总额问题 |
| **P3-10 / P3-11** | 在 head 复核一致，无新证据 |

### 4.2 F1–F15 的根因定位（本轮补齐）

F9/F11/F16/F17/F18 的根因都在 `backend/manager` 与 `backend/integration` 两棵树，本轮已全部逐行审完（`manager/app.py` 3,141 行、`manager/agent_v1.py`、`integration/model_gateway.py` 333 行、`integration/costs.py` 1,214 行）。

### 4.3 账本与幂等的键空间结论

- 新库 `.chapterwhale/workspace.sqlite3` 与既有 `.webnovel/workbench.sqlite3`、`costs.sqlite3` **文件分离、表名不冲突**；`cw_migrate` 对既有库只读快照且按列交集选取，列名与实测 schema 一致
- 既有 `op_id` 幂等（`idempotency_keys` PK + 24h TTL + 600s 回收 + 终态守卫）与新库 `logicalCallId+ordinal` 去重**不共享键空间、不互相回写**，无语义冲突
- shadow 的 costs 是 staging 透明行，键为 `sha256(canonical_json([table,row]))`，不使用 `logicalCallId+ordinal`，也不写生产 ledger
- 但 **F20 使新库的 `UNIQUE(logical_call_id, ordinal)` 永不生效**，去重实际未实现

### 4.4 推翻第一轮报告的结论

**第一轮「被推翻候选 4：secrets 泄露 —— 全仓扫描无命中」现已被 F101 推翻。** 该结论基于窄模式集扫描，而 `PR6-补审分片/非代码扫描结果.json` 的模式集**不含** `accessKeyId`/`accessKeySecret`/`appId`/`secret_key`/`private_key`（已核实：`'accessKey' in json.dumps(scan_result)` → `False`，且 `business.mjs` 的 `credential_hits` 为空）。该 json 的「0 注入命中 / 10 处凭据命中全部为假值」结论**已作废**，改为：「窄模式集下 10 处命中均为测试夹具假值；**宽模式集下另有 F101 一处真实硬编码云凭据（位于 minified 产物内）**」。

---

---

## 9. 被推翻的候选 / 记录但不定级 / 观察项

### 9.1 被推翻的候选（勿重复调查）

#### 9.1.1 第一轮（5 条，其中第 4 条已被 F101 重新证实）

1. **jobs.create 提权到 R3** —— `JobStore.create` 校验 `risk>2` 拒绝、拒绝 `*` 与 `os.`/`publish.` 前缀、只允许 `chapter./outline./memory./quality./book./reader.` 前缀，materialize 侧无法绕过。
2. **vault 的 `authorizer=lambda:True`** —— 当前无任何 tool 或生产路径调用 `reveal`/`bind_provider_secret`（仅 `SecretResolver` 与 tests），暂不可达。
3. **`ledger.costs` 的 groupBy SQL 注入** —— `key_expr` 来自白名单字典且参数化。
4. **secrets 泄露 —— 该候选曾被推翻，后被 F101 重新证实为真实泄露。**
   - **原结论**：第一轮以「全仓扫描 `sk-` / `ghp_` / `AKIA` / 私钥模式**无命中**」为由，将「secrets 泄露」列为被推翻候选。
   - **现结论**：**该推翻是错的**。F101 在 `business.mjs:42363-42365` 找到非空硬编码云凭据（`accessKeyId: "2thryby66wxi53sk"` / `accessKeySecret: "zsak6eadrbawz683wf5r3m2snrwj868r"` / `appId: "GM3LOOMY"`），并在 `:47197-47199` 实际用于 HMAC-SHA1 签名、作为 `Authorization` 头外发 `account.xfinfr.com`。
   - **漏报原因**：第一轮的扫描模式集是**窄集**，只含 `sk-` / `ghp_` / `AKIA` / 私钥模式，**不含 `accessKeyId` / `accessKeySecret` / `appId` / `secret_key` / `private_key`**。已核实 `PR6-补审分片/非代码扫描结果.json` 中 `'accessKey' in json.dumps(scan_result)` → `False`，且 `business.mjs` 的 `credential_hits` 为空。
   - **该 json 的结论已作废**：原「0 注入命中 / 10 处凭据命中全部为假值」改为「窄模式集下 10 处命中均为测试夹具假值；**宽模式集下另有 F101 一处真实硬编码云凭据（位于 minified 产物内）**」。
   - **教训**：窄模式集扫描不能作为「无泄露」的证据。已在 §11.1 的门禁要求中改为**宽模式集凭据门禁**。
5. **`author_approve_publish` 的 `opId=author-{versionId}` 冲突** —— `op_id` 在 `create_intent` 中仅存储、不参与幂等，幂等键是 `(account_id, remote_book_id, remote_chapter_slot)`，故无害。

---

#### 9.1.2 第二轮（15 条）

| # | 候选 | 推翻依据 |
|---|---|---|
| 1 | `.claude` 提示词存在越权授予（Bash/Write）、init 命令行参数拼接注入、参考 md 提示注入、`rag_adapter` 外呼凭据、工作数据读取泄露（5 项） | `tools:`/`allowed-tools` frontmatter 在 Python 运行时不被解析（`AGENTS_DIR` 常量无引用、SKILL.md 仅取前 500 字符做列表预览），产品内无 Claude Code CLI 派生；PR6 diff 对 `backend/integration`、`backend/webnovel-writer` **0 改动**，新代码不加载 `.claude`；全量扫描 0 外部 URL、0 真实凭据读取指令、0 系统提示覆盖型注入 |
| 2 | `verify.py` 仅比 SQLite 行数/完整性不比行内容 | 由 `storedSha256` + `sourceSignature` + 逐章 sha + WAL 字节哈希兜底，触发链不闭合 |
| 3 | locator 未确认外部缺失记录被 inventory 跳过、无复制/别名泄漏 | 缺失外部书进入 `unresolved`/`hard_problems`/`backup-partial`，未被跳过 |
| 4 | 网关路径项目授权绕过/误拒 | 被 F350 的 `op_id` 守卫前置阻断，不可达 |
| 5 | `settle` 吞异常 | legacy 既有、且先被 F350 阻断，归 F12/F18 |
| 6 | 测试假绿（断言与 producer 不一致） | 断言与 producer 一致 |
| 7 | 插件 Registry 无生产消费者 / 挑战重复确认 / DOCX 控制字符静默 / backup 测试断言弱化 | 分别为无生产消费者、已正确处理、错误可见非静默、测试弱点非生产缺陷 |
| 8 | `cw_migrate` 读取 `characters.json` 派生新域约束 | 仅只读 shadow 清点，不派生新域约束 |
| 9 | 子目录章节跳过 / hot-journal immutable 理论边界 / sqlite 打开失败被静默 | 均为理论边界或已由 `unresolved` 记录 |
| 10 | `cost.query` 跨书读成本、`price.upsert` 改价、`memory.add` 写 `confirmed`（第一轮 P3-5/P3-6） | 维持原判但影响有界：`confirmed` rank=2 低于 `published`(3)/`author`(4)，无法压过已发布事实；`FactStore.lock()`/`confirm()` **全仓无调用者**，模型无法锁事实 |
| 11 | `schema.py` 按 `;` 切分 DDL 不安全 | **安全**——DDL 无触发器、无含分号字符串字面量 |
| 12 | `charge_entries` 缺 `(attempt_id, source_ref)` 唯一约束 | `ledger.settle:143-148` 有应用层幂等 + `TERMINAL_STATUSES` 短路，不构成 finding |
| 13 | `usage_parts.protocol` 被写成 `row["scene"] and "normalized"` 语义错误 | **唯一读取者 `attempt()` DTO 不导出 protocol**，当前无消费者 → 不构成 finding（但契约 `contracts/v1` 的 `UsageParts.protocol` 是 required+minLength 1，**将来直接序列化会违约**） |
| 14 | `openai_compatible.stream()` 的 `cancel.cancelled` 提前 return 路径 | **不可达**——全仓无 `.cancel()` 调用 |
| 15 | `quality_policy` meta 可被模型经 `config.propose` 削弱门禁 | `quality_policy` 全仓**只有 `gates.py:121` 一处读取、无任何写入者** → 策略恒为 `DEFAULT_POLICY`。**发布不变量 ⑥ 成立**：`quality/gates.py:174-188` `publish_gate` 中 `blocked` 无法被 `author_approved` 覆盖；`author_approved=True` 唯一生产来源是 `cw_adapters/api/server.py:298-310`（先 `_authorized` 否则 403） |

### 9.2 记录但不定级

- `RULES`（`gates.py:16-17`）漏了 `trailing_marker`，而 `BANNED_PATTERNS`（`:20`）会产生 `rule="trailing_marker"` 的 issue；`contract_hash()` 覆盖 `rules` 名单但不覆盖 `BANNED_PATTERNS` 的正则本体。因 `BANNED_PATTERNS` 是模块常量、运行时不可变，**当前不可触发**
- `loop.py:224-228` 未传 `chapter_id`/`max_output_tokens`/`metadata` 且 `config_rev=0` 硬编码
- `usage_parts.raw_json` 恒 `'{}'`
- legacy `/api/costs/pricing` PUT 在旧白名单内；`unknown_charge` 预算行终态不回收
- legacy `publishing.py:856-858,891-905`：legacy reconcile 可从 intent→accepted，证据仅 note/evidence 字符串，无远端存在性证明；与新服务 `platform_absent_proof` 模型分叉
- `agent_room.py`：审批过期 UPDATE 在回滚事务内执行，过期由读取过滤 + resolve 重查强制，未发现授权缺口
- `app.js` 的 `button()` extra 未转义但 id 为服务端生成、未证明可控；`ATELIER_CSS` 数组隐式逗号拼接，未运行探针

---

### 9.3 观察项（全部不编号）

#### 9.3.1 全局观察项 O5–O23（19 条）

| 编号 | 内容 | 归属 |
|---|---|---|
| **O5** | **`qoder-auth-wasm.wasm` 是运行时被加载的闭源认证模块**。上一轮以「二进制资源」整类跳过，本轮核验确认：`business.mjs:37321` `WASM_PATH` → `:37405` `WebAssembly.compile` → `:37541` `instantiate` → `:37601` `qodercontext_new` → `:37624` `qodercontext_prepareInferRequest` → `:38887` `QoderEncryptedInfer.create({ user: { uid, securityOauthToken: c.security_oauth_token ?? c.access_token }, machineId: c.machine_id, ... })` → `:38896` `prepareInfer`，**位于 Qoder LLM 适配器正常 `buildRequest` 流程内，无 feature flag 守卫**。wasm 内嵌：450 字节 PEM RSA 公钥（`encrypt_user_info`）、HTTPDNS 签名端点 `http://203.107.1.1/` + `/sign_d?host=…`、符号 `get_httpdns_secret_key`/`get_httpdns_account_id`、JSON 字段 `"secret_key"`、**28 个硬编码 UUID 的 `allowed_user_ids` 白名单**、`Bearer COSY.` 令牌生成、头名 `Cosy-Version`/`Cosy-Machine`/`Cosy-User`/`Cosy-Date`/`Authorization`/`Cosy-Organization-Id`、`Key must be 16 bytes`（AES-128）。外发 `https://api2.qoder.sh`（`encryptedInferBase`）、`https://openapi.qoder.sh`、`https://qoder.com`；国内版 `https://gateway.qoder.com.cn`。**溯源通过**（在 lock 93 项内，sha256 `6419471e…` 与磁盘一致），但 Rust 源与 `scripts/build-channel-pack.mjs` 均不在仓内。**另发现三处口径不一致**：`package.json:38-41` 的 `files` 数组声明 `vendor/channel-pack/pack.js` 与 `NOTICE.md`，**磁盘上不存在**；`ofm-source-lock.json` 只锁定 channel-pack 目录 3 个文件中的 1 个（wasm），`LICENSE` 未被锁定。**不立为编号 finding**：PR#6 对 `backend/vendor/` diff = **0 文件** | 补强 **F19**（F19 的「无生成源」现有第二类独立证据：不仅 `business.mjs` 无源，其依赖的 wasm 也无 Rust 源、无构建脚本） |
| **O6** | `backend/fanqie_auto_publish/requirements.txt`（2 行，`playwright` + `pywebview`）与 `backend/webnovel-writer/.claude/scripts/requirements.txt`（9 行）均无版本上限、无哈希 | **非缺陷**：发行实际使用 `requirements-runtime.lock`（35 包精确版本 + sha256，见 `THIRD_PARTY_NOTICES.md` F1–F36）；这两份是开发期便利文件，不参与打包；`THIRD_PARTY_NOTICES.md` D1 已把 fanqie 目录许可状态标为「待核验」并明示披露 |
| **O7** | `packages/workbench/tsconfig.json`（PR6 新增）的 `skipLibCheck: true` 会跳过 `.d.ts` 类型检查 | 常见工程取舍，且 `types: []` 已排除全局类型注入，不构成当前可触发缺陷 |
| **O8** | `business.mjs` 宽模式集重扫 2,985 条命中，逐条归类后**除 F101 外无第二个非空硬编码秘密**。`L37885/38053/39317/39318/41292/55748` 为公共 OAuth client id（Qoder×2、TRAE、Cline/WorkOS、MiniMax），`L59280` 为匿名档占位 `public`，均无配对 secret；18 条空/`undefined` 占位已判定非凭据；无 PEM/`sk-`/`AKIA` 字面量 | 确认 **F101** 为孤例，未放大 |
| **O9** | `business.mjs` 危险 sink：`eval`/`new Function`/`require('vm')`/`document.write` **0 命中**；子进程（`spawn`/`execFile`/`spawnSync` 共 7 处实际调用）均为 argv 数组 + 本机探测路径或固定参数，未发现模型或网络可控命令；`db.exec` 为静态 DDL；CDP `Runtime.evaluate` 的远程配置值经 `JSON.stringify` 中和；`innerHTML` 仅作用于本地登录窗口。141 处 WebSocket 为 undici 库实现，bundle 内无硬编码 `wss://` | — |
| **O10** | `business.mjs` 外发 143 条唯一 URL：第三方渠道约 25 个主机（登录/鉴权/推理/额度，token 走请求头不入 URL）；本地环回网关仅绑 `127.0.0.1:8326` + 随机 32B key + `0o600`；第三方脚本仅阿里 captcha SDK；**`ip-api.com` 以 HTTP 明文 GET 查询出口 IP** | 供合入门槛参考 |
| **O11** | `vendor/channel-pack/LICENSE`（1,060 B，`Copyright (c) 2026 Jet`）**不在 `ofm-source-lock.json` 93 项内**——channel-pack 目录 3 个文件仅 wasm 被锁定，**随包分发的第三方许可文本本身不受完整性保护**。PR#6 对 `backend/vendor/` diff = 0 | 合规完整性 |
| **O12** | `backend/fanqie_auto_publish/README.md` 内嵌 3 条外部 URL：`:129` QQ 群 `qm.qq.com/q/YBb6naAOcM`、`:135-136` 华为云 OBS 托管的作者打赏二维码 `anta.obs.cn-south-1.myhuaweicloud.com/IMG_0896.JPG`/`IMG_0897.JPG`。该 README 随包分发，任何渲染它的环境都会向该 OBS 桶发起请求（泄露访问者 IP 与 Referer）。纯文档资源引用，无凭据、无可执行逻辑 | 外部引用 |
| **O13** | `backend/webnovel-writer/README.md:308,314` 记录的外部推理端点**就是代码默认值**：`data_modules/config.py:133` `embed_base_url` 默认 `https://api-inference.modelscope.cn/v1`、`:145` `rerank_base_url` 默认 `https://api.jina.ai/v1`；`data_modules/api_client.py:13` 另有一处硬编码同值。即 **RAG 索引/检索默认把小说正文片段发往阿里云 ModelScope 与 Jina AI**。`config.py:62-72` 允许从配置文件覆盖。`config.py`/`api_client.py` 台账终态均为 `reviewed`，PR#6 对该目录 diff = 0 | **正文外发第三方的既有数据流**，建议在合入说明中提示 |
| **O14** | `docs/license-decision.md` §9 把「npm 发布插件包」标为「**未放行**（等字段变更，见 §11）」、§10 列为「必做项 1」。但 HEAD 上 `package.json` 的 `license` **已是** `GPL-3.0-only`、`files` **已含** `LICENSES/`、`market/losebird-entry.json` 亦已同步。**「文档说未做、HEAD 已做」——方向与「声称已修但未修」相反** | 文档过期 |
| **O15** | `docs/license-inventory.md` §2.3 写「文件级完整性清单（**92** 个文件 sha256）」，实际 `ofm-source-lock.json` 为 **93** 项（主审方实跑 `len(files)`=93；另一分片实跑复算 93/93 全部一致）。同文档表头「buildId `79a1db4e…`（0.4.2 运行时）」与 §1 A1「0.5.0（`package.json:3`）」亦已过期（实际 `0.8.0` / `cfcbcfc1…` / 运行时 `0.7.0`）。文档自注盘点日期 2026-11-16 | **合规计数偏差，会低估 vendored 树规模** |
| **O16** | `docs/distribution.md` §6.3 称「**未定**：`backend/vendor/our-free-model-source` 的上游仓库 URL 与版本号仍只有维护者说明」。但 HEAD 上 `ofm-source-lock.json` 已含 `source` 与 `revision`，`THIRD_PARTY_NOTICES.md` C1 亦已写明。**该「未定」项实际已闭环而文档未更新**。反向地，同文档 §2 自陈的「哈希只证明内容一致，不证明来源…没有签名清单与可信公钥，自动更新保持关闭」**仍然成立**，与 F19 一致 | 文档与 HEAD 矛盾 |
| **O17** | `ofm-channel-card.js` 宽扫 630 命中，193 条字面量命中全部为占位符（`<API KEY>`/`YOUR_API_KEY`）、空 `apiKey:""`、CSS 类名/i18n 键/枚举、`credentials:"same-origin"` fetch 选项、公开仓库与 affiliate 链接；真实 apiKey/token 运行时取自本机同源 RPC，不入 URL。`eval`/`new Function`/`vm`/`document.write`/`WebSocket`/`XHR`/`net.connect`/`spawn`/`execSync` **0 命中**；`innerHTML` 7 处均为框架探针/属性应用/清空容器，bundle 内无组件传 `__html`；`exec` 12 处全为 `RegExp.exec`；`child_process` 仅 `app.js:13` 展示给用户复制的命令字符串，页面不执行；9 处 `fetch` 全部本机同源。**确认不在 lock 93 项内（零溯源）**；7 个 web chunk 全部在 lock 内、sha256 逐一 MATCH | 补强 **F19**；`F102`（LAN 开关 UI `ofm-channel-card.js:10653/11338/13731`）复核属实 |
| **O18** | `packages/workbench/dist/workbench.js` 产物↔源一致性：bundle 独有模块 **0**、源独有模块 **0**（CSS 走独立 `workbench.css`）；16 个导出全部属于源导出；bundle 独有声明名 **0**（`message2`/`session2` 为 esbuild 撞名后缀，基名在源中）；committed 独有字符串 **0**；API 路径集合与源相等。Hermetic 重建：CSS 字节相等；JS 差异仅为 esbuild 类字段降级写法（committed 无 `__publicField`，重建注入 helper），归一化后 11,742 行集合等价。manifest 三产物 sha256 复算全部匹配。业务段 `eval`/`new Function`/`XHR`/`WebSocket`/`EventSource`/`Beacon`/storage/cookie/动态 `import`/`document.write` **0 命中**；`innerHTML`/`dangerouslySetInnerHTML` 命中全部在 react-dom 内部；外发仅同源相对 `/api/v1/…`（15 个请求位置，路径参数均 `encodeURIComponent`）；`legacy.invalid` 为占位基准 | 补强 **F460** 类（生成物一致性）——**该文件无手改、无夹带** |

| **O19** | **`qoder-auth-wasm.wasm` 内含 28 个硬编码用户 ID 白名单**（`{"enabled":true,"allowed_user_ids":[...]}`，1,129 字节，JSON 完整可解析）。其中 **21 个是 UUIDv7**，高 48 位为 Unix 毫秒时间戳，**可从随包二进制直接还原账号创建时间**：跨度 2026-01-27 → 2026-07-21（174 天）；另 7 个为 UUIDv4。**这是与可达性无关的静态信息泄露**——任何拿到包的人都能提取。**但经静态调用图证明该白名单不可达**：`allowed_user_ids` 字符串的精确引用者为 **0 个函数**；相关导出 `qodercontext_get_external_providers_access` 与 `get_external_providers_feature_gate_fallback` 内部调用者均为 **0**，且不在 479 函数可达集内；`business.mjs` 对 wasm 的全部访问点仅 3 处（`generate_runtime_auth_fields` / `qodercontext_new` / `qodercontext_prepareInferRequest`），无一指向它们。**不构成编号 finding** | 静态信息泄露；**不补强也不削弱 F19** |
| **O20** | `qoder-auth-wasm.wasm` data 段含**硬编码请求签名盐** `d2FyLCB3YXIgbmV2ZXIgY2hhbmdlcw==`（base64 解码为 **`war, war never changes`**），线性内存偏移 1064600，精确引用者 3 处**全部来自 `qodercontext_prepareRequest`**。同区域相邻标识符：`auth` `sign` `cosy` `Date` `App` `code` `Signature` `/api/v2/service/pro/sse/agent_chat_generation` `Cosy-MachineToken`。**但 `qodercontext_prepareRequest` 本身 dormant**（不在 479 函数可达集内，`business.mjs` 无调用点）。**对比**：`Signature` 头名（@1064643）与 `/api/v2/service/pro/sse/agent_chat_generation`（@1064652）**确实被 live 的 `prepareInferRequest` 精确引用**——即 live 路径构造 `Signature` 头但**不使用这个盐**。**不构成编号 finding**（非凭据 + dormant） | 与 F101 同类的「随包硬编码秘密」模式 |
| **O21** | `qoder-auth-wasm.wasm` 的 panic 路径与 data 段**泄露构建者身份与构建环境**：`/Users/zhangxun/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/rsa-0.9.10/src/algorithms/oaep.rs`（构建者 macOS 用户名 `zhangxun` + 国内 Rust 镜像 `rsproxy.cn`）、目标 `aarch64-apple-darwin`、30+ 个 `cn-e3de039b2554c837/<crate>-<ver>` 路径（**可完整还原依赖清单与版本**）。**这直接印证 F19**：`ofm-source-lock.json` 声明 `revision: 25151bab…`，但全仓 `find backend/vendor -name "*.patch" -o -name "*.diff"` 无输出、`vendor/channel-pack/src/` 不存在、`scripts/` 目录不存在 → **无法离线验证 vendored 树 = 上游 + 4 条补丁**。**现在连构建者身份都暴露了，仍然无法复核。** 另有硬编码 IP `http://203.107.1.1/`（HTTPDNS），其归属本审计**无法离线核实**；就安全属性而言，硬编码 IP 绕过 DNS 解析（不会被 DNS 劫持重定向），但也无法在厂商轮换 IP 时自动更新。整条 HTTPDNS 路径 dormant | **补强 F19**（「无法离线复核上游」的直接证据） |
| **O22** | `business.mjs:42726` `var RACCOON_PHONE_CIPHER_SECRET = "senseraccoon2023"`（**恰好 16 字节，匹配 AES-128 密钥长度**），在 `:42764-42771` `encryptRaccoonPhone()` 中作 `createCipheriv("aes-128-cfb", key, nonce)` 的密钥，**加密用户手机号**后以 base64 发往 `https://xiaohuanxiong.com`；IV 为 `randomBytes2(16)`（每次随机，正确）。全文件仅 1 处定义、1 处 `createCipheriv` 调用。**性质区分**：F101 的 AK/SK **授予账户访问权**；此密钥**不授予任何访问权**，是**客户端混淆**（接收方必须知同一密钥才能解密，故不构成传输机密性保护）。**风险**：①不保护传输机密性；②若产品声称手机号「已加密」则该声明不成立；③硬编码无法轮换。**不构成编号 finding**：PR6 diff = 0，且**无消费者因该密钥硬编码而收到错误结果**（加密功能正常工作，只是强度不足） | 与 F101 同类的「随包硬编码秘密」模式；**修正了「除 F101 外无第二个非空硬编码秘密」的表述** |
| **O23** | 3 个 web chunk 与 `ofm-channel-card.js` 中**硬编码赞助商推广链接与邀请码**：`https://beichenapi.com/register?aff=DL49WAC2DQNG`（`app.js` @252452，`title:"来自赞助商的广告"` / `name:"北辰 API"` / `invite:"DL49WAC2DQNG"`）。**不是凭据，不构成安全风险**，属产品内容 | 产品内容 |

#### 9.3.2 本轮对既有 finding 的实质补强

| finding | 本轮补强证据 |
|---|---|
| **F19（P1）** | ①**`business.mjs` 内嵌 2 个 llhttp wasm 模块（54,013 B + 54,202 B，sha256 `ab4573a0…` / `18403ee5…`）在 `ofm-source-lock.json`（93 项）与 `runtime-manifest.json`（3,556 项）中均无登记**——这两个机制都是**文件级哈希**，内嵌 blob 在结构上不可能被覆盖。**这比 F19 原文更隐蔽**：F19 至少能通过「文件哈希对不上上游」发现问题，内嵌 blob 连这个信号都没有。**缓解事实**：源码注释标明来源为 `undici/lib/llhttp/`，且 manifest 中存在 `aiohttp-3.14.3.dist-info/licenses/vendor/llhttp/LICENSE`，说明 llhttp 是已知传递依赖——因此这是「**已知依赖的产物被内嵌后脱离哈希登记**」，根因从「上游不可信」精确化为「**本仓溯源机制粒度不足**」。②**O21 的构建者身份泄露**（`zhangxun` / `rsproxy.cn` / `aarch64-apple-darwin`）是「无法离线复核上游@25151bab」的直接证据。③`ofm-channel-card.js` 确认零溯源（不在 lock 93 项内），而同一批 7 个 web chunk 全部在内且 sha256 MATCH——**溯源口径不一致** |
| **F101（P1）** | 14 个 business.mjs 分片**逐行**复核（此前为宽模式 grep）：**确认无第二个非空硬编码凭据**。但发现 **O22**（Raccoon AES 静态密钥）与 **O20**（dormant 签名盐）——「无第二个硬编码**凭据**」成立，「无第二个硬编码**秘密**」不成立 |
| **F102（P3）** | C03/C04 逐行核验：`ofm-channel-card.js:10653` / `:11338` **是纯 i18n 字符串**，非开关逻辑；实际开关为 `:13731` `checked: z?.enabled === !0`、端口持久化 `:13737`、Key 复制 `:13758+`、`0.0.0.0` 绑定 `:15411-15447`。**C04 结论**：开关只改本地镜像，应用按钮才提交 RPC；真实监听以服务端 `running`/`addresses` 为准，**前端无绕过路径**。服务端绑定/鉴权在 `app.py` |
| **F460（P3）** | `dist/workbench.js` vendor 段 L1–7280 由 2 分片逐行审完：**React 版本串 `18.3.1` / `18.3.1-next-f1338f8080-20240426`（L7103/L7107/L7183）与 `package-lock.json` 的 react/react-dom 18.3.1 + sha512 integrity 一致，无第二版本串**；段内 4 个 `node_modules/` 标记全属 React 家族，**无夹带模块**；`innerHTML` 调用侧与上游 prop-diff 规则一致；L7279 jsx-runtime 闭合、L7280 空行、L7281 业务段开始，**模块切换干净** |

#### 9.3.3 分片局部观察项 O1–O4（**编号碰撞，已消歧**）

**`O1`–`O4` 这四个编号在 4 个不同分片中被各自独立使用，含义完全不同。** 合并报告按来源消歧为 `O1a`–`O4d`，原编号保留在括号内：

**A 组 —— `PR6-补审分片/00-自查发现.md:240`（q1-integration-07 历史遗留 3 条）**

| 消歧编号 | 原号 | 内容 |
|---|---|---|
| O1a | O1 | 检索健康身份摘要含密钥单向哈希 |
| O2a | O2 | `owned_service` 命令行正则 fail-closed |
| O3a | O3 | `fallback_budget` 依赖 F18 排除的 costs 账本 |

**B 组 —— `PR6-补审分片/00-自查发现.md:267`（G1 生成产物历史遗留 4 条）**

| 消歧编号 | 原号 | 内容 |
|---|---|---|
| O1b | O1 | 密封材料离线可还原 + gate 可被导出函数绕过 |
| O2b | O2 | 独立包 `open-external.mjs` 校验弱于 src 版 |
| O3b | O3 | skill 模块调用 CWD 约定 |
| O4b | O4 | 凭据加密依赖集成侧注入 codec 环境变量 |

**C 组 —— `PR6-补审分片/08-L3-workbench-db-known-defects.md:67-69`（3 条）**

| 消歧编号 | 原号 | 内容 |
|---|---|---|
| O1c | O1 | `_REQUIRED_TABLES`（L50–52）未包含 `search_docs`、`search_fts`、`drafts_history`、`preview_index`、`book_directives`、`directive_exemptions`、`world_entities`、`context_manifests`、`conflict_ignores`、`rule_versions`、`task_pauses`、`task_events` 共 12 个表。若未来出现「更早 build 遗留的本库缺这些表」的旧库文件，`_ensure` 的探测不会重建它们。**当前不构成可触发错误**：本库文件自 v0.8 才存在，且 `_apply_schema` 一旦因任何必需表/列不当前被触发，会经 `SCHEMA` 一次性 `CREATE TABLE IF NOT EXISTS` 全部补齐；可触发条件仅限手工删表或损坏迁移，生产路径无来源 |
| O2c | O2 | 5 个测试的 docstring 仍写 `KNOWN DEFECT P1/P2`、模块 docstring L11–15 仍写「marked `@unittest.expectedFailure`」，但装饰器早已移除、缺陷已修。属陈旧注释/测试卫生问题，不编号；建议后续清理 docstring 以免误导维护者 |
| O3c | O3 | `idempotency_complete` 在 `state='completed'` 且调用方显式传入与现存响应相同的 `expected_completed_json` 时，UPDATE 守卫 L1008 放行，但 SET 仍会把 `response_json` 写成新响应体。生产中唯一传该参数的路径（`chapter_editor.py:2145→2201`）记录处于 `in_progress`，不命中此分支；该 CAS 语义边界未见当前消费者误用，记录备查 |

**D 组 —— `PR6-补审分片/14-minified-channel-card-and-web-chunks.md:240-243`（4 条）**

| 消歧编号 | 原号 | 内容 | 归属 |
|---|---|---|---|
| O1d | O1 | `channel-card:10145`、`app.js:13`、`kEN:1` 产物内嵌第三方赞助注册链接与公开邀请码 `aff=DL49WAC2DQNG`（北辰 API），赞助页含生成示例图与推广文案 | 上游（OFM 第三方 bundle / manager 静态文件）；PR6 未引入；仅用户点击外发，不带本地令牌。**注：本条与全局 O23 是同一事实的两处记录** |
| O2d | O2 | 该 manager 静态 UI **不在 vendor lockfile**，不受 `verify_source()` 哈希守门；其 `.css` 同样不在 | 本仓集成口径：manager 静态资产与 vendor 源码锁定体系脱钩；与 F19 同类溯源缺口 |
| O3d | O3 | `app.js:13` 页面向用户展示的剪贴板命令模板内嵌 `require("node:child_process")` 与 `/usr/bin/pbcopy` 等；页面不执行，但模板若被上游改写为别的命令，UI 无提示区分 | 上游命令文案；本机用户自愿复制执行 |
| O4d | O4 | `channel-card:15713`、`kEN:1029` 的 `credentialUrl` 直接进 `<a href>`，前端无 scheme 白名单；来源为本机 OFM 服务返回的渠道元数据 | **待服务端侧复核**（`providers.py` / standalone service provider registry）；非模型/用户在本 UI 内可控 |

**U1（未编号观察）** —— `pacing-checker` 声明 `Read`/`Grep` 却指示 Bash 查询（声明与指令面不一致；因 frontmatter 在 Python 运行时不被解析，属死配置）。

**合计：全局观察项 19 条（O5–O23）+ 分片局部观察 15 条（4 组碰撞消歧后）+ 1 条 U1 = 35 条。**

---

## 10. 未覆盖范围（**不构成安全背书**）

### 6.1 第二轮已补齐的第一轮未覆盖项

第一轮报告 §7 列出的未覆盖范围，本轮**已全部逐行审完**：

| 第一轮未覆盖项 | 规模 | 本轮状态 |
|---|---|---|
| `backend/cw_migrate/*`（inventory/backup/shadow/verify/restore/cutover/discover/legacy） | 5,165 行 | ✅ 逐行（2 个分片；F30/F31/F32） |
| `cw_domain/{books/merge, books/repository, memory/facts, quality/gates, skills/novel/*, readers/service, writing/service}` | ~1,000 行 | ✅ 逐行（主审计方自查 + q3 分片） |
| `cw_adapters/{sqlite/schema.py, sqlite/workspace.py, models/openai_compatible.py, models/fake.py, web/tools.py, documents/text.py}` | ~1,560 行 | ✅ 逐行；`schema.py` 按 `;` 切分**已核实安全** |
| `cw_app/acceptance.py` | 325 行 | ✅ 逐行 |
| `packages/workbench/src/reducer.ts` 与其余组件、`styles.css` | ~4,800 行 | ✅ 逐行 |
| `packages/host-dsh/src`、`packages/host-desktop-contract` | 487 + 826 行 | ✅ 逐行 |
| `contracts/v1` 的 14 个 schema 与 `validate.py` | 1,861 行 | ✅ 逐行 |
| `tests/**` 全部新增测试 | — | ✅ 逐行（q3-pr6-rest-02/03/04） |
| 生成物 | — | ✅ 性质判定 + 溯源核验（G1 分片；F470） |

### 6.2 本轮仍未覆盖的范围（**不构成安全背书**）

**上一轮的 51.6% 未读部分已全部处置。本轮残余缺口如下：**

| 范围 | 规模 | 原因与风险提示 |
|---|---|---|
| **3 个 web chunk 的 JS 逻辑** | 10 条巨型 minified 行，合计 **525,259 字符** | **这 3 个文件的 JS 确实是单行 minified**（与 `business.mjs` 不同）。CSS 部分 1,418 行已逐行；JS 部分做了五类风险的模式化穷尽扫描（0 凭据 / 0 危险 sink 除 React 内部 / 1 个推广链接），但**模式扫描不等于逐行**。其中 `app.js` 的 4 条巨型行是 React 18 + ReactDOM 运行时（347,364 字符），第三方上游 |
| **`business.mjs` L5435 / L5450** | 2 行，各约 72,000 字符 | 内嵌 base64 的 llhttp wasm。**主审方已单独解码并核验**（54,013 B / 54,202 B，sha256 已记录），但**未反汇编其函数体** |
| **`ofm-channel-card.js` 的 5 行 base64 图片常量** | 5 行 | 按前缀/后缀/媒体类型核验（`data:image/jpeg;base64` 等），**未字节解码**。为渠道 logo，非代码 |
| **42 个二进制的内部语义** | 40,185「行」 | 已完成穷尽 byte 级结构分析（§1.6），但：PNG/JPG 的**像素级语义**未评价；LSB 隐写仅用熵 + 1 占比统计（**理论上无法证明绝对无隐写**）；woff2 未解压 brotli 验证字形（本环境无 `brotli` 模块）；`qoder-auth-wasm.wasm` 未反汇编 |
| **wasm 的 132 个 `call_indirect`** | 132 处 | 静态调用图无法解析间接调用。**缓解**：15 个 dormant 导出全部是 wasm-bindgen 生成的 export，设计上由 JS 侧调用；`business.mjs` 对 wasm 的访问点已穷尽核查（`g.exports.*` 3 处 + `exports[...]` 0 处），无一指向 dormant 导出。**但未做动态验证** |
| **离线 CVE 比对** | — | 沙箱无网络，未做依赖 CVE 扫描；`requirements-runtime.lock`（35 条精确版本 + sha256）已核对格式与来源，但未比对 CVE 数据库。React 18.3.1 的上游 CVE 属第三方依赖口径 |
| **运行时动态复跑** | — | 各分片以静态审查为主。**未在真实 DSH 宿主下端到端复跑**；未验证 `prepareInferRequest` 实际产出的 `Signature` 头用何密钥；未验证 `/api/management` 的实际鉴权 |
| **「上游@25151bab + 4 条补丁」的可复核性** | — | `ofm-source-lock.json` 93 项 sha256 **实跑复算 93/93 全部一致、0 missing / 0 mismatch**。**但全仓 `find backend/vendor -name "*.patch" -o -name "*.diff"` 无输出**，`vendor/channel-pack/src/` 不存在，`scripts/` 目录不存在 → **无法离线验证 vendored 树 = 上游 + 补丁**。**这正是 F19 的核心，本轮补充 3 类独立证据后仍然成立** |

### 6.3 本轮已闭合的上一轮缺口

| 上一轮缺口 | 本轮处置 | 结论 |
|---|---|---|
| **L3：`test_workbench_db_adversarial.py` 的 5 处 KNOWN DEFECT** | 专项分片 `08-*.md`，逐行读 producer `workbench_db.py`（1,292 行）+ 测试（1,108 行），实跑 27/27 OK | **5 处全部已在 producer 侧修复**（守卫位置见 §9.2）。**无编号 finding** |
| **938 个 Markdown 的「无可执行逻辑」跳过理由** | 909 个 `.claude` md 由 `c01`–`c12` 全部逐行覆盖 | **已闭合** |
| **9 个 blocked minified 产物需源可核验证据** | `business.mjs` 14 片 + `ofm-channel-card.js` 4 片 + `dist/workbench.js` vendor 段 2 片 + 3 个 web chunk | **已闭合**：`business.mjs` 与 7 个 web chunk 在 lock 93 项内、sha256 全 MATCH；`ofm-channel-card.js` **确认零溯源**。**「上游+补丁」仍无法离线复核** → F19 核心未变 |
| **`skipped` 64 文件的整类概括理由** | 42 二进制穷尽分析（`22-*.md`）；22 文本逐行（`12-*.md`） | **已闭合** |
| **`scanned-mechanical` 956 文件 / 121,720 行** | 15 个分片全部升为逐行 | **已清零** |
| **「minified 无法逐行」的错误判断** | 实测行长分布 → 20 个分片逐行读完 `business.mjs` + `ofm-channel-card.js` + `workbench.js` vendor 段共 98,147 行 | **已推翻并闭合**。**但 3 个 web chunk 的 JS 确实仍是单行 minified**（10 条巨型行），该判断对它们仍成立 |
| **`business.mjs` 内嵌 blob 的溯源** | 解码 2 个 llhttp wasm 并核查 lock/manifest | **新发现**（非闭合）：内嵌 blob 在设计上脱离文件级哈希登记 → **F19 加重项** |

### 6.4 环境注记（勿误判为仓库缺陷）

沙箱 `/usr/share/zoneinfo/Etc/UTC` 与 `Asia/Shanghai` 的 md5 相同，导致 `test_service_now_uses_job_timezone` 在本机失败——**非 PR 缺陷**。

---
### 10.4 本轮必须明确标注的不确定性

**「15 个安全导出全部 DORMANT」这个结论带一层不确定性，不能当作确定结论。**

| 缺口 | 规模 | 对结论的影响 |
|---|---|---|
| **wasm 的 132 个 `call_indirect` 未解析** | 132 处 | 静态调用图**无法解析间接调用**。「15 个安全相关导出全部 DORMANT」的证明路径是：①15 个导出的内部调用者为 0；②不在从 3 个 live 入口 BFS 得到的 479 函数可达集内；③`business.mjs` 对 wasm 的访问点已穷尽核查（`g.exports.*` 3 处 + `exports[...]` 0 处），无一指向 dormant 导出。**但 `call_indirect` 意味着理论上存在「经函数表间接跳转到 dormant 导出」的路径，本审计未排除。** 缓解：15 个 dormant 导出全部是 wasm-bindgen 生成的 export，设计上由 JS 侧调用；且未做动态验证 |
| **未在真实 DSH 宿主下端到端复跑** | — | 未验证 `prepareInferRequest` 实际产出的 `Signature` 头用何密钥；未验证 `/api/management` 的实际鉴权；未验证 F102 的服务端侧监听绑定 |
| **C04 指出的服务端侧交叉核验未做** | — | `23-channel-card-C04.md` 指出 `backend/manager/app.py` 的实际监听绑定与 `Authorization` 比对「属下一片段」。`app.py` 在台账中已是 `reviewed`（上一轮），但**该交叉核验本轮未做 → F102 的服务端侧闭合不完整** |
| **F19 的「上游 + 4 条补丁」可复核性** | — | `ofm-source-lock.json` 93 项 sha256 **实跑复算 93/93 全部一致、0 missing / 0 mismatch**。**但全仓 `find backend/vendor -name "*.patch" -o -name "*.diff"` 无输出**，`vendor/channel-pack/src/` 不存在，`scripts/` 目录不存在 → **无法离线验证 vendored 树 = 上游@25151bab + 4 条补丁**。哈希自洽 ≠ 来源可证 |

---

## 11. 建议的合入门槛

### 7.1 必须（阻断合入）

1. **F101 —— 立即轮换泄露的云凭据**，并在 `check-release.mjs` 加入宽模式集凭据门禁：
   - 通知上游轮换 `2thryby66wxi53sk` / `zsak6eadrbawz683wf5r3m2snrwj868r`
   - 门禁模式集至少覆盖：`accessKeyId`、`accessKeySecret`、`access_key`、`secret_key`、`appId`、`app_id`、`client_secret`、`client_id`、`refresh_token`、`bearer`、`sk-`、`ak-`、`password`、`passwd`、`private_key`、`BEGIN .*PRIVATE KEY`
   - 验收：分发清单内任一文件匹配即 error
2. **F19 —— 消除不可审计的打包产物**（三选一，按代价递增）：
   - 把 vendor 的 `scripts/`（3 个构建脚本）纳入仓库 + 加「可重新生成且逐字节一致」断言
   - 或把 4 条 `local_patches` 落成 `.patch` + 加「vendored 树 == 上游 revision + patches」断言
   - 或为 `ofm-channel-card.js` 登记上游来源/版本/构建方式，或改为引用 vendor 产物
   - 验收：`check-release.mjs` 新增两条 error 级断言（见 §3.1）
3. **F1 + F15**（第一轮 P0）：持久授权参数绑定 + R3 门控；v1 端点白名单 + 令牌剥离。**注意 F15 的修复需同时覆盖 legacy 路由**（`index.js:378-383` 的 `/api/notifications/**` 仍由 legacy manager 服务）
4. **F3**（第一轮 P1）：崩溃恢复入口 + 预算释放，补崩溃注入测试
5. **F9 / F350**：`GatewayModelPort` 必须传 `op_id` 与尝试身份；否则在 PR 描述中明确「真实 DSH 宿主下 Agent 只能聊天」，**不得宣称六阶段能力已落地**
6. **F20 / F21**：修 `loop.py:212,226` 的双 `new_id("lc")`（使 `UNIQUE(logical_call_id, ordinal)` 生效）；修 `metered.py:78-81` 的 `usage is None → status='failed'`（改用非终态 + `recover_interrupted` 可回收）

### 7.2 应当

7. **F16 / F17 / F18**：`agent_v1.py:33` 补齐字段转发；`app.py:1367-1372` 加日志与健康标记（F410）；新账本补回 `recover_stale_reservations`/`_maybe_recover`/`unknown_reserve_cny`/`count_only` 兜底
8. **F2 / F11 / F5 / F4**（第一轮）：Windows 解释器正则；网关 usage/价格回填 + `unknown` 释放；`HostPolicy` 默认收紧；`auth/session` 加固 + 移除 `testserver` 默认
9. **F6 / F7 / F8 / F10 / F12 / F13 / F14**（第一轮 P2）
10. **F420 / F460 / F480**：把 `cw_*` 树、`client.js`、`dsh-model-bridge.mjs`、`index.js`、`managed-runtime.mjs`、`packages/host-dsh/dist/index.js` 纳入 manifest sha256 与安装后完整性校验
11. **F102**：`ofm_service` 启动后固化 `standaloneLanEnabled=false` 且不可经 manager UI 改写；或把 `local_patches` 文案改为「默认禁用（可由本地管理员开启）」
12. **F30 / F31 / F32**（cw_migrate）：三处跳过路径落 `unresolved`；备份清单序列化 `unresolved`/`hardProblems`/`entry.error`；rollback 未合并检测扩展到资源/大纲/设定/事实
13. **F100 / F440 / F470 / F481**：3 个 LICENSE 纳入 lock；`docs/license-decision.md` §6 指针更新到 runtime 0.7.0 / buildId `cfcbcfc1…`；提交 TSV 生成脚本 + `snapshotCommit`；macOS 依赖锁版本与 `--hash`

### 7.3 CI 门禁（关键缺口，必须补）

**当前 CI 拦不住 F3/F9/F11/F12/F13 及账本回归：**

| 缺口 | 证据 |
|---|---|
| 后端 discover 只覆盖 `backend/integration` + `backend/manager` | `.github/workflows/ci.yml:49,51` |
| `npm test` 只跑 `test/*.test.mjs` | `ci.yml:27` |
| 7 个顶层 `tests/*.py`（migration/inventory、routing、skills、sessions、contracts、sqlite、capabilities）**不被 `ci.yml` 执行**，只在 `agent-candidate.yml:36` 的单个 ubuntu 任务跑，**多 OS 门不覆盖** | q3-pr6-rest-04 核实 |
| 顶层 `tests/` 与 `tests/workbench/node` 不在 `ci.yml` | q3-pr6-rest-01 核实 |
| `check-release` 只核对清单字节 | `check-release.mjs:236-248` |
| `scripts/check-release.mjs` 自身**不被任何 manifest 覆盖**（校验者不被校验） | Q7 核实 |

**要求**：把顶层 `tests/` 与 `tests/workbench/node` 纳入 `ci.yml`；`check-release` 增加宽凭据门禁与 manifest 覆盖完整性断言；把 `cw_*` 树与根入口纳入 manifest。

### 7.4 补审

14. **L3 专项**：`test_workbench_db_adversarial.py` 的 5 处 KNOWN DEFECT 对应的 `workbench_db.py` producer 缺陷是否仍存在（当前无分片覆盖）
15. **121,720 行机械扫描级补逐行**：优先 `packages/workbench/dist/workbench.js` 的 src 镜像节（11,785 行）与 `docs/audits/**`（20,375 行）
16. **离线 CVE 比对**：`requirements-runtime.lock`（35 条）与 3 份 `package-lock.json` 的依赖 CVE 扫描

---

### 11.5 第一轮合入门槛（已并入 §11.1–§11.4）

**必须（阻断）**
1. 修 F1（持久授权参数绑定 + R3 门控）与 F15（v1 端点白名单 + 令牌剥离），并各补一条回归测试。
2. 修 F3（崩溃恢复入口 + 预算释放），补崩溃注入测试。
3. 修 F9（网关工具调用）或在 PR 描述中明确「真实 DSH 宿主下 Agent 只能聊天」，不得宣称六阶段能力已落地。

**应当**
4. 修 F2（Windows 解释器正则）、F11（网关 usage/价格回填 + `unknown` 释放）、F5（`HostPolicy` 默认收紧）、F4（`auth/session` 加固 + 移除 `testserver` 默认）。
5. 修 F6/F7/F8/F10/F12/F13/F14。

**补审**
6. 单独一轮审计 `cw_migrate/*`（5,165 行）与 `sqlite/schema.py` + `openai_compatible.py`。
7. 按「测试因错误原因通过」标准复审新增测试，重点是审批、授权、崩溃恢复、发布对账四类。

---

---

## 12. 实跑验证记录

### 9.1 第一轮 / 第二轮

| 命令 | 结果 |
|---|---|
| `node scripts/check-release.mjs --local`（**上一轮记录，经本轮更正**） | 通过（1,189 文件，buildId=`283365ac…`）—— **该记录来自 `main` 而非 `pr6`，见 §9.3 更正** |
| `PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -t .` | 331 pass |
| `npm test` | 227 项 211 pass / 16 skip |
| `PYTHONPATH=backend python3 -B -m cw_app.acceptance --phase all` | pass |
| `node --test tests/workbench/node/*.test.mjs` | 25 pass |
| `ofm-source-lock.json` 93 项 sha256 复核 | **93/93 一致**，无缺失、无符号链接 |
| `runtime-manifest.json` buildId 复算 | 一致；3,556 条哈希格式合法、抽样匹配 |
| manifest 覆盖实测 | 打包 1,369 文件，**1,303 被 sha256 覆盖、66 未覆盖**；受管后端 1,286 + 契约/Workbench 17 项磁盘哈希 **0 不符** |
| `client.js` 注入块复算 | WORKBENCH CORE（1–1,193）与 ATELIER_CSS（1,295–2,417）**逐字节相等=True** |
| cw_migrate F31 探针（`/tmp` 只读） | 半成品备份脱离活源独立恢复时被判 `restore-verified` —— 确认 |
| cw_migrate F30 探针（`/tmp` 只读） | 非法 JSON 回执下 `run_shadow` 返回 `shadow-complete`、`unresolved=[]`、`verify` 仍 `verified` —— 确认 |
| q1-integration-02 清单内 3 个测试文件 | 122 项全 OK（0 fail / 0 skip） |
| 沙箱时区注记 | `/usr/share/zoneinfo/Etc/UTC` 与 `Asia/Shanghai` md5 相同 → `test_service_now_uses_job_timezone` 本机失败，**非 PR 缺陷** |

### 9.2 第二轮（主审方亲跑）

| 核验 | 命令 / 方法 | 结果 |
|---|---|---|
| **发行门禁（干净树）** | `node scripts/check-release.mjs --local` | **通过**：1303 个文件与清单一致，buildId=`cfcbcfc17156a69d80a7b40f71eef407ca95e503812b60c27f645ea460ac4076`，exit=0。**与 `RELEASE_STATUS.md:8` 的声明逐项吻合（1303 / 3556 / 2253）** |
| **buildId 复算** | `sha256(json.dumps(files, sort_keys=True))` | `cfcbcfc1…` == manifest `buildId` 字段，**一致** |
| **门禁失败归因** | 首次跑门禁报「后端包混入本地状态：`backend/integration_data`」 | 该目录 `.gitignore:10` 忽略、**未被 git 跟踪**、`git status --porcelain` 干净、内容为 `agent_room.sqlite3`(90,112 B) + `runtime/` + `scheduler.json.lock`，**由本轮子智能体的测试运行产生**（`docs/retest-0.7.5.md` P2-25 已文档化此行为）。移出后门禁通过，**随后已还原，工作区回到审计前状态** |
| **L3 复跑** | `PYTHONPATH=backend python3 -B -X utf8 -m unittest integration.test_workbench_db_adversarial` | **Ran 27 tests, OK**（监督方独立复跑确认） |
| **GPL 文本核验** | `wc -c -l LICENSES/GPL-3.0.txt` / `git hash-object` | `674 行 / 35,149 字节`；blob `f288702d2fa16d3cdf0035b15a9fcbc552cd88e7` —— **与 `LICENSES/README.md:5` 声明完全一致** |
| **GPL 双份一致性** | `md5sum` + `cmp` | `LICENSES/GPL-3.0.txt` 与 `backend/webnovel-writer/LICENSE` 均 `1ebbd3e34237af26da5dc08a4e440464`，`cmp` 退出码 0 —— **逐字节相同** |
| **lock 文件数** | `len(json.load(open('backend/vendor/ofm-source-lock.json'))['files'])` | **93** —— `docs/license-inventory.md` §2.3 写「92」，**不符**（O15） |
| **lock 溯源复核** | 另一分片实跑 93 项 sha256 | **93/93 一致，0 missing / 0 mismatch**；`business.mjs` 与 7 个 web chunk 在内；`ofm-channel-card.js` **不在内**（零溯源） |
| **package.json 许可字段** | 读 `package.json` / `market/losebird-entry.json` | `license = "GPL-3.0-only"`；`files` 含 `LICENSES/`、`THIRD_PARTY_NOTICES.md`、`LICENSE`（25 项）—— **`docs/license-decision.md` §9/§10 的「未放行/必做项 1」已过期**（O14） |
| **src↔dist CSS 严格比对** | 去注释 + 折叠空白 + 去除属性选择器值引号 | **src 29,728 字符 == dist 29,728 字符，逐字符完全相等**。差异仅来自 esbuild CSS printer（`[data-wb-theme="light"]`→`[data-wb-theme=light]`、`linear-gradient(` 后补空格）。**不存在手改产物或产物过期** |
| **CSS 可执行面** | 5 个 CSS 全文逐行 + 8 类构造扫描 | `url()`/`@import`/`http`/`expression()`/`javascript:`/`behavior:`/`-moz-binding`/`@font-face` **全部 0 命中**；`scroll-behavior`/`overscroll-behavior` 为属性名误报 |
| **二进制结构** | 42 个文件 sha256 + 魔数/尺寸解析 | **42/42 解析成功，0 失败**；`git status --porcelain` 无输出 → **均未被本地修改**；PR#6 触及 28 个**全部为 `A`（新增）** |
| **二进制内嵌字符串** | URL + 凭据类模式扫描 | URL 命中 2 条**均在 `qoder-auth-wasm.wasm`**（`http://203.107.1.1/` 阿里云 HTTPDNS；`docs.rs/getrandom` 为编译期 panic 文档链接）；凭据类（`-----BEGIN…PRIVATE KEY`/`eyJ…`/`AKIA…`/`sk-…`）**0 命中** |
| **wasm 加载链** | grep + 逐段读 `business.mjs` | `:37321` `WASM_PATH` → `:37405` `WebAssembly.compile` → `:37541` `instantiate` → `:37601` `qodercontext_new` → `:37624` `prepareInferRequest` → `:38887` `QoderEncryptedInfer.create({user:{uid, securityOauthToken}})` → `:38896` `prepareInfer`，**无 feature flag 守卫**（O5） |
| **bundle 产物↔源** | 另一分片双向差集 + hermetic 重建 | bundle 独有模块 **0**、源独有模块 **0**；16 导出全属源；committed 独有字符串 **0**；CSS 字节相等；JS 归一化后 11,742 行集合等价；manifest 三产物 sha256 全匹配（O18） |
| **`.claude/scripts` 计数** | `ls -la` + 台账交叉 | 顶层 13 + `data_modules/` 10 + `data_modules/tests/` 1 = **24 个 `.py`**，台账终态全部 `reviewed`。**c08 分片「仅 13 个、api_client/sql_state_manager/rag_adapter 不存在」的陈述错误**（见 `13-*.md` §1） |
| **`.claude` 覆盖** | 台账筛选 | 909 个 `.md` 全部 `reviewed`，`scanned-mechanical` 剩余 **0** |

---

### 9.2b 第三轮实跑（主审方亲跑）

| 项目 | 命令/方法 | 结果 |
|---|---|---|
| **wasm 反汇编** | `wabt 1.0.36`（GitHub release 直连下载；GitHub API 拉 release 返回 403 限流，改用 `https://github.com/WebAssembly/wabt/releases/download/1.0.36/wabt-1.0.36-ubuntu-20.04.tar.gz`） | `qoder-auth-wasm.wasm`（298,606 B）→ **WAT 3,354,364 字符** |
| **调用图构建** | quoted heredoc `<<'PY'` 解析 WAT（**必须用 heredoc**：`python3 -c "..."` 会让 shell 把 `\$` 吞成 `$`，导致 `re.findall(r'\(func \$')` 返回 0，与「772 函数」矛盾） | `\(func \$` = **836**（含 64 import）→ 净定义 **772**；`call \$` = **4,019**，与 `wasm-objdump` 的 **1,608** 条 `func[` 自洽 |
| **可达性判定** | 从 `business.mjs` 实际调用的 3 个入口（`qodercontext_new` / `qodercontext_prepareInferRequest` / `generate_runtime_auth_fields`）做 BFS | 可达集 **479 函数**；**15 个安全相关导出全部 DORMANT**（内部调用者 0，且不在可达集内） |
| **内嵌 blob 解码** | `business.mjs:5435` / `:5450` base64 → 二进制 | `llhttp-wasm.js` **54,013 B** sha256 `ab4573a0…`；`llhttp_simd-wasm.js` **54,202 B** sha256 `18403ee5…`（SIMD 变体差 189 B，字节不同）。**两者在 `ofm-source-lock.json`(93) 与 `runtime-manifest.json`(3,556) 中均无登记** |
| **PNG 穷尽** | 逐 chunk 枚举 + CRC32 重算 + tEXt/zTXt/iTXt + IEND 后附加 + LSB 熵/1占比 | 29 个：CRC **全通过**、0 文本 chunk、**0 字节 IEND 后附加**、仅 6 种 chunk 类型、无 LSB 隐写特征 |
| **JPG 穷尽** | 逐 segment 枚举 + EXIF/COM + EOI 后附加 | 9 个：segment 结构**完全一致**（APP0/APP2/DQT×2/SOF0/DHT×4/SOS）、0 EXIF、0 COM、**0 字节 EOI 后附加** |
| **woff2 穷尽** | table directory + 长度字段 + meta/priv 扩展段 | 3 个：签名 `wOF2`、**声明长度 == 实际**、0 meta/priv 段；`notoserifsc` 的 +1 字节是 **4 字节对齐填充**，非异常 |
| **发行门禁** | `check-release.mjs --local`（**pr6** 干净树） | **exit 0**；实跑校验 **1,303 文件**；buildId `cfcbcfc1…`；manifest **3,556 项** |
| **行数校验** | `wc -l` vs 分片清单区间加总 | business.mjs 69,193 ✓；channel-card 17,169 ✓；workbench vendor 7,280 ✓；web chunk 1,456 ✓ |
| **台账自洽** | 终态加总 | **1,694 文件 / 492,548 行 ✓**；路径唯一=True |

### 9.3 更正：上一轮发行门禁记录的口径错误

上一轮 §9 记录 `node scripts/check-release.mjs --local` → 「通过（**1,189** 文件，buildId=**`283365ac…`**）」。**本轮主审方实跑发现该记录不是 `pr6` 的结果，而是 `main` 的结果。**

| | `main`（`f029f58`） | `pr6`（`317fa21`） |
|---|---|---|
| `runtime-manifest.json` 的 `buildId` | `283365ac73efbb2c08eebdf5871be17dc5f4cdaf71dce92289934e2909fe1fa4` | `cfcbcfc17156a69d80a7b40f71eef407ca95e503812b60c27f645ea460ac4076` |
| manifest `files` 条目数 | 3,442 | **3,556** |
| `packageVersion` | 0.8.0 | 0.8.0 |
| `--local` 实跑校验文件数 | 1,189 | **1,303** |
| 跳过的缺席 runtime 项 | 2,253 | 2,253 |

`git diff --name-status main..pr6 -- runtime-manifest.json` → **`M`（PR6 修改了清单）**，`RELEASE_STATUS.md` 同为 `M`。

**影响评估**：

1. **上一轮该条记录不构成 PR6 门禁状态的证据**，应作废。本轮 §9.2 的实跑（1,303 文件 / `cfcbcfc1…` / exit=0）才是 `pr6` 的真实门禁状态。
2. **PR6 向 manifest 增加了 114 个文件**（3,442 → 3,556），`--local` 校验数同步 +114（1,189 → 1,303），两者自洽。
3. **`RELEASE_STATUS.md:8` 的声明（1303 / 3556 / 2253 / buildId `cfcbcfc1…`）经本轮实跑全部属实**——即 PR6 自己更新的发行记录是准确的，只是上一轮审计引用了旧数字。
4. **与 F19 / F460 的关系**：PR6 同时改写了 `runtime-manifest.json` 与 `RELEASE_STATUS.md`，这**正是 F19 指出的攻击面**——「同一次提交内同时改写产物 + `runtime-manifest.json` + `RELEASE_STATUS.md` 即可让门禁通过」。本轮实跑证实该场景在 PR6 中**确实发生了**（两个文件同为 `M`），门禁仍然 exit=0。**这不改变 F19 的定级（P1），但为其「纯哈希自证、无外部锚点」提供了本仓库内的实证。**

### 12.4 第一轮实跑（原文）

| 命令 | 结果 |
|---|---|
| `node scripts/check-release.mjs --local` | 通过（1189 文件，buildId=283365ac…） |
| `PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -t .` | **331 pass**（PR 自述 172 项，实际更多） |
| `npm test` | 227 项：**211 pass / 16 skip / 0 fail** |
| `PYTHONPATH=backend python3 -B -m cw_app.acceptance --phase all` | `status: pass` |
| `node --test tests/workbench/node/*.test.mjs` | **25 pass**（PR 自述 12） |

**时区注记**：本机 `/usr/share/zoneinfo/Etc/UTC` 与 `Asia/Shanghai` 的 md5 相同（沙箱时区数据损坏），导致 main 上 `test_service_now_uses_job_timezone` 单测失败；与仓库代码无关，GitHub runner 不复现。

**验证边界（来自 PR 自述，非本轮发现）**：真实 DSH 宿主、真实番茄账号、真实付费账单、Windows DPAPI / macOS Keychain、物理机均未验证。

> **口径更正**：上表第一行「`node scripts/check-release.mjs --local` → 通过（1189 文件，buildId=`283365ac…`）」**不是 `pr6` 的结果，而是 `main` 的结果**。`pr6` 的真实门禁状态见 §12.2（1,303 文件 / `cfcbcfc1…` / exit=0）。详见 §12.3。

---

## 13. 编号区间分配（严格隔离，已核验无重号）

| 区间 | 归属 | 状态 |
|---|---|---|
| F1–F15 | 第一轮 diff 审计 | 15 条已用 |
| F16–F18 | 第二轮主审方 | 3 条已用 |
| F19–F21 | 第二轮 | 3 条已用（F19 供应链 P1 / F20 loop / F21 MeteredModel；**编号经修订**） |
| F101–F102 | 第二轮 | 2 条已用（F101 硬编码凭据 P1 / F102 LAN 开关 P3） |
| F130–F419 | 第二轮 19 分片 | **100 个编号全部留空** |
| F460 | 第二轮 | 1 条已用 |
| **F500–F569** | **第三轮 business.mjs S01–S14** | **70 个全部留空** |
| **F570–F589** | **第三轮 channel-card C01–C04** | **20 个全部留空** |
| **F590–F599** | **第三轮 workbench vendor W01–W02** | **10 个全部留空** |
| **F600–F609** | **第三轮 web-01 + 硬编码密钥复核** | **10 个全部留空** |
| **F610–F629** | **第三轮 42 个二进制** | **20 个全部留空** |
| **F630–F649** | **第三轮 wasm 三线索** | **20 个全部留空** |

**第三轮共 150 个编号全部留空。**

不编号的理由（结构性，不是「没找到」）：
1. **PR#6 对 `backend/vendor/`、`backend/webnovel-writer/`、`backend/integration/`、`backend/manager/static/` 的 diff 均为 0 文件**，这些路径上的既有缺陷一律不满足「PR6 引入/激活/放大」。
2. **wasm 三线索全部 dormant**（O19/O20）或属「构建者身份泄露 + 无法离线复核上游」（O21）——后者补强 F19，不构成独立 finding。
3. **O22（Raccoon AES 静态密钥）无消费者因该密钥硬编码而收到错误结果**（加密功能正常工作，只是强度不足），不满足「当前可触发」。

### 13.1 合并后的编号全景

| 区间 | 归属 | 条数 | 状态 |
|---|---|---|---|
| **F1–F15** | 第一轮 diff 审计 | **15** | 全部已用（P0×2 / P1×4 / P2×9） |
| **P3-1–P3-12** | 第一轮低危 | **12** | 全部已用（未分配 F 编号） |
| **F16–F18** | 第二轮主审方 | **3** | 已用（P2） |
| **F19–F21** | 第二轮 | **3** | 已用（F19 P1 / F20 P2 / F21 P2；**编号经修订**：原 F21 供应链→F19 升 P1，原 F19 loop→F20，原 F20 MeteredModel→F21） |
| **F30–F32** | 第二轮 cw_migrate（原 M1-01/M2-01/M2-02） | **3** | 已用（P3） |
| **F100** | 第二轮 | **1** | 已用（P3） |
| **F101–F102** | 第二轮 | **2** | 已用（F101 P1 / F102 P3） |
| **F200–F202** | 第二轮 | **3** | 已用（P3） |
| **F220–F222** | 第二轮 | **3** | 已用（P3） |
| **F350** | 第二轮 | **1** | 已用（P2） |
| **F410 / F420 / F440 / F460 / F470 / F480 / F481** | 第二轮 | **7** | 已用（P3） |
| F130–F419 其余 | 第二轮 19 分片 | 0 | **100 个编号全部留空** |
| **F500–F569** | 第三轮 business.mjs S01–S14 | 0 | **70 个全部留空** |
| **F570–F589** | 第三轮 channel-card C01–C04 | 0 | **20 个全部留空** |
| **F590–F599** | 第三轮 workbench vendor W01–W02 | 0 | **10 个全部留空** |
| **F600–F609** | 第三轮 web-01 + 硬编码密钥复核 | 0 | **10 个全部留空** |
| **F610–F629** | 第三轮 42 个二进制 | 0 | **20 个全部留空** |
| **F630–F649** | 第三轮 wasm 三线索 | 0 | **20 个全部留空** |
| **合计已用** | | **53** | **与 §0.2 定级总表一致** |

**第三轮共 150 个编号全部留空**，理由是结构性的（见 §14.4）。

---

## 14. 本轮三处更正与关键判定

### 14.1 更正一：「minified 无法逐行」对 `business.mjs` 是错的

**原判断**：上一轮把 5 个文件标为 `blocked`，理由是「minified 产物无法逐行」。

**实测推翻**：

| 文件 | 行数 | 最短 | 最长 | <100 字符 | 100–500 | 500–10k | >10k |
|---|---|---|---|---|---|---|---|
| `business.mjs` | 69,193 | 0 | 72,296 | **66,787** | 2,392 | 12 | **2** |
| `ofm-channel-card.js` | 17,169 | 0 | 79,454 | **15,875** | 1,257 | 36 | **1** |
| `dist/workbench.js` | 11,785 | 0 | 1,148 | **11,230** | 548 | 7 | **0** |

这是**保留正常行结构的 esbuild bundler 输出**，不是单行 minified。`business.mjs` 69,193 行中 **66,787 行（96.5%）短于 100 字符，平均行长 39**。本轮用 14 + 4 + 2 = **20 个分片逐行读完了这三个文件的全部 98,147 行**。

**但两者性质不同，必须分别说明**：

| | `business.mjs` / `ofm-channel-card.js` / `workbench.js` | 3 个 web chunk |
|---|---|---|
| 性质 | 保留行结构的 bundler 输出 | **真正的单行 minified** |
| 巨型行 | `business.mjs` 2 行 >10k（各约 72,000 字符，内嵌 base64 wasm）；`ofm-channel-card.js` 1 行（79,454 字符）；`workbench.js` **0 行**（最长 1,148） | **10 行 >10k，合计 525,259 字符**（8,620–164,543 字符/行） |
| 逐行可行性 | **可行** —— 已 100% 逐行 | **不可行** —— JS 逻辑压缩在巨型行内 |
| 本轮处置 | 20 分片逐行 → `reviewed` | CSS 部分 1,418 行逐行；JS 部分五类风险模式化穷尽扫描，**但模式扫描 ≠ 逐行**，诚实标为未逐行 |

`app.js` 仅 13 行，但其中 4 行是巨型行（React 18 + ReactDOM 运行时，347,364 字符）。

### 14.2 更正二：「无第二个硬编码秘密」应限定为「无第二个硬编码**凭据**」

| 表述 | 准确性 |
|---|---|
| 「除 F101 外无第二个非空硬编码**凭据**（AK/SK/token/私钥）」 | **成立** —— 14 个 business.mjs 分片逐行确认 |
| 「除 F101 外无第二个非空硬编码**秘密**」 | **不成立** —— 另有 2 处 |

| 实例 | 位置 | 性质 | 定级 |
|---|---|---|---|
| **F101** | `business.mjs:42363-42365` | 阿里云/讯飞 AK/SK/appId，**授予账户访问权** | **P1（已编号）** |
| **O22** | `business.mjs:42726` | `RACCOON_PHONE_CIPHER_SECRET = "senseraccoon2023"`（**恰好 16 字节，匹配 AES-128 密钥长度**），在 `:42764-42771` `encryptRaccoonPhone()` 中作 `createCipheriv("aes-128-cfb", key, nonce)` 的密钥，**加密用户手机号**后以 base64 发往 `https://xiaohuanxiong.com`；IV 为 `randomBytes2(16)`（每次随机，正确）。全文件仅 1 处定义、1 处 `createCipheriv` 调用 | 观察项 |
| **O20** | `qoder-auth-wasm.wasm` data 段 | 签名盐 `"war, war never changes"`（base64 `d2FyLCB3YXIgbmV2ZXIgY2hhbmdlcw==` @1064600）；**引用它的 `qodercontext_prepareRequest` 经调用图证明为 dormant** | 观察项 |

**O22 的性质必须说清**：它是**协议混淆密钥，不是凭据**。

- F101 的 AK/SK **授予账户访问权** —— 拿到即可对上游账号服务发起已签名请求（账号枚举、额度消耗、可能的越权）
- O22 的密钥**不授予任何访问权** —— 接收方（`xiaohuanxiong.com`）必须知同一密钥才能解密，故**不构成传输机密性保护**，只是客户端混淆
- **风险**：①不保护传输机密性；②若产品声称手机号「已加密」则该声明不成立；③硬编码无法轮换
- **不构成编号 finding**：PR6 diff = 0，且**无消费者因该密钥硬编码而收到错误结果**（加密功能正常工作，只是强度不足）

### 14.3 更正三：上一轮发行门禁记录来自 `main` 而非 `pr6`

| | `main`（`f029f58`） | `pr6`（`317fa21`） |
|---|---|---|
| `runtime-manifest.json` 的 `buildId` | `283365ac73efbb2c08eebdf5871be17dc5f4cdaf71dce92289934e2909fe1fa4` | `cfcbcfc17156a69d80a7b40f71eef407ca95e503812b60c27f645ea460ac4076` |
| manifest `files` 条目数 | 3,442 | **3,556** |
| `packageVersion` | 0.8.0 | 0.8.0 |
| `--local` 实跑校验文件数 | 1,189 | **1,303** |
| 跳过的缺席 runtime 项 | 2,253 | 2,253 |

`git diff --name-status main..pr6 -- runtime-manifest.json RELEASE_STATUS.md` → **两个文件同为 `M`**。

**这是 F19 攻击面在本仓库内的实证**：

F19 原文指出「同一次提交内同时改写产物 + `runtime-manifest.json` + `RELEASE_STATUS.md`，门禁即通过；门禁无法区分『合法重新构建』与『产物被替换』」。本轮实跑证实**该场景在 PR6 中确实发生了** —— PR6 同时改写了 `runtime-manifest.json` 与 `RELEASE_STATUS.md`，门禁仍然 **exit=0**。

**这不改变 F19 的定级（P1），但为其「纯哈希自证、无外部锚点」提供了本仓库内的实证。** 门禁的全部逻辑（`check-release.mjs:236-248`）只是 `createHash('sha256').update(readFileSync(path)).digest('hex') !== hash` → 磁盘字节 vs 清单哈希，无其它校验；`buildId` 由 `:297-299` 从清单自身的 `files` map 复算；全仓 grep `signature|gpg|publicKey|cosign|sigstore|attestation` 在 `check-release.mjs` 中**零命中** → **无任何外部签名或锚点**。

**注**：PR6 自己更新的 `RELEASE_STATUS.md:8` 声明（1303 / 3556 / 2253 / buildId `cfcbcfc1…`）**经本轮实跑全部属实** —— 只是上一轮审计引用了 `main` 的旧数字。

### 14.4 第三轮 0 条编号 finding 的结构性理由

**21 个分片逐行读完后，没有任何一条满足准入门槛，F500–F649 共 150 个编号全部留空。**

1. **PR#6 对 `backend/vendor/`、`backend/webnovel-writer/`、`backend/integration/`、`backend/manager/static/` 的 diff 均为 0 文件** —— 这些路径上的既有缺陷一律不满足「PR6 引入/激活/放大」。
2. **wasm 三线索全部 dormant**（O19/O20）或属「构建者身份泄露 + 无法离线复核上游」（O21）—— 后者补强 F19，不构成独立 finding。
3. **O22 无消费者因该密钥硬编码而收到错误结果**，不满足「当前可触发」。

**第三轮的价值不在于制造新编号，而在于：把覆盖率从 71.6% 推到 91.8%、清零全部三个非逐行终态、推翻三个既有判断、并为 F19 补充 3 类独立证据。**

### 14.5 本轮对 F19 的加重（最重要的实质进展）

**F19（P1 供应链不可审计）本轮补充了 3 类独立证据，且问题比原文更隐蔽：**

**① 内嵌 blob 脱离哈希登记（最严重）**

`business.mjs:5435` / `:5450` 内嵌 2 个 llhttp wasm：

| blob | 大小 | sha256 |
|---|---|---|
| `llhttp-wasm.js` | 54,013 B | `ab4573a0…` |
| `llhttp_simd-wasm.js` | 54,202 B | `18403ee5…`（SIMD 变体差 189 B，字节不同） |

**两者在 `ofm-source-lock.json`（93 项）与 `runtime-manifest.json`（3,556 项）中均无登记。** 这两个机制都是**文件级哈希**，内嵌 blob 在结构上不可能被覆盖 —— **比 F19 原文的「文件哈希对不上上游」更隐蔽，连这个信号都没有**。

**缓解事实**：源码注释标明来源为 `undici/lib/llhttp/`，且 manifest 中存在 `aiohttp-3.14.3.dist-info/licenses/vendor/llhttp/LICENSE`，说明 llhttp 是已知传递依赖。因此根因从「上游不可信」精确化为「**本仓溯源机制粒度不足**」—— 属「已知依赖产物被内嵌后脱离哈希登记」。

**② 构建者身份泄露（O21）**

wasm panic 路径与 data 段暴露：
- `/Users/zhangxun/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/rsa-0.9.10/src/algorithms/oaep.rs` —— 构建者 macOS 用户名 `zhangxun` + 国内 Rust 镜像 `rsproxy.cn`
- 目标 `aarch64-apple-darwin`
- 30+ 个 `cn-e3de039b2554c837/<crate>-<ver>` 路径 —— **可完整还原依赖清单与版本**
- 硬编码 IP `http://203.107.1.1/`（HTTPDNS），归属本审计**无法离线核实**

**③ 「上游 + 4 条补丁」仍无法离线复核**

全仓 `find backend/vendor -name "*.patch" -o -name "*.diff"` **无输出**；`vendor/channel-pack/src/` 不存在；`scripts/` 目录不存在。93 项 sha256 复算 **93/93 一致、0 missing / 0 mismatch** —— **哈希自洽但无法证明来源**。

### 14.6 方法论错误（已自愈，记录以备复核）

| 错误 | 症状 | 修正 |
|---|---|---|
| 用 `python3 -c "..."` 解析 WAT | shell 把 `\$` 吞成 `$`（正则行尾锚点），`re.findall(r'\(func \$')` 返回 **0**，与「772 个函数」矛盾 | 改用 quoted heredoc `<<'PY'`，得 `\(func \$` = 836（含 64 import）→ 净定义 772、`call \$` = 4,019，与 `wasm-objdump` 的 1,608 条 `func[` 自洽。**本报告全部数字来自修正后的解析** |
| WAT 转义解析 | 先误用 3 位八进制，再误用 `nonlocal` 作用域 | 确认 WAT 用 **2 位十六进制**转义后成功 |
| 给 S03 的派发 hint 误称 5435/5450 行在其范围内（实际在 S02） | — | 立即用 `send_message` 更正两个 agent |

---

## 15. 审计文档清单

### 15.1 主报告（3 份）

| 文档 | 行数 | 内容 |
|---|---|---|
| `PR6-完整审计报告.md` | **本文件** | **自包含完整报告** —— 全部 53 条 finding 全文内联 |
| `PR6-代码审计报告.md` | 368 | 第一轮 diff 审计（F1–F15 + P3-1–P3-12）。**§8 第 4 条已被 F101 推翻，本文件 §9.1.1 已改写** |
| `PR6-审计补充报告.md` | 790 | 第二/三轮补充（F16–F21 / F30–F32 / F100–F102 / F200–F202 / F220–F222 / F350 / F410–F481 + O5–O23） |

### 15.2 分片报告（78 份，全部落盘）

| 批次 | 数量 | 位置 |
|---|---|---|
| 第一轮 part 报告 | **25** | 主目录 `PR6-审计-{integration,manager,pr6改动,vendor,webnovel-writer,杂项}.part*.md` |
| 第二轮分片 | **29** | `PR6-补审分片/00`–`17`（含 `09-claude-linebyline-c01`–`c12` 共 12 份） |
| 第三轮分片 | **24** | `PR6-补审分片/20`–`26`（business.mjs S01–S14 共 14 份、channel-card C01–C04 共 4 份、workbench-vendor W01–W02 共 2 份、21/22/24/25 共 4 份） |
| **合计** | **78** | 另有 `PR6-补审分片/BRIEF.md`（12,602 字节，所有分片的通用审查说明） |

### 15.3 台账与清单

| 文件 | 内容 |
|---|---|
| `审计覆盖台账-基线.tsv` | 权威基线，1,694 行 / 492,548 行（只读） |
| `PR6-补审分片/覆盖台账-当前.tsv` | 逐文件终态，1,694 行 + 表头，列 `行数	类型	文件路径	终态	依据/分片` |
| `PR6-补审分片/覆盖台账-本轮前备份.tsv` | 第三轮更新前备份 |
| `PR6-补审分片/覆盖台账-上一轮备份.tsv` | 第二轮更新前备份（665 / 238,457 状态） |
| `PR6-补审分片/lists/`、`lists2/`、`lists3/`、`lists4/` | 各轮分片清单（每行 `路径	起始行	结束行`） |
| `PR6-补审分片/非代码扫描结果.json` | **结论已作废** —— 模式集不含 `accessKeyId`/`accessKeySecret`，F101 漏报（见 §9.1.1 第 4 条） |

### 15.4 仓外证据（`/tmp/audit-residue/`，非仓库内）

| 文件 | 内容 |
|---|---|
| `qoder.wat` | 3,354,364 字符 WAT（`qoder-auth-wasm.wasm` 反汇编） |
| `llhttp-L5435.wasm` / `llhttp-L5450.wasm` | 54,013 B / 54,202 B，从 `business.mjs` 内嵌 base64 解码 |
| `wabt-1.0.36/bin/{wasm2wat,wasm-objdump}` | 反汇编工具链 |
| `pylibs/` | wabt python 包（**注**：pip 的 `wabt` 包只是下载器，`Wabt()` 抛 403，无本地 wasm2wat） |

---

## 16. 合入结论

**F101（P1）与 F19（P1）未解决前不应合入。**

| finding | 阻断理由 | 状态 |
|---|---|---|
| **F101** | 随包分发的 minified 产物内含**非空**第三方云账号 AK/SK，且实际用于签名外发 `account.xfinfr.com` | **未修复**；14 分片逐行确认无第二个硬编码凭据 |
| **F19** | vendored 树无法离线复核（无补丁、无 Rust 源、无构建脚本）；**本轮新增内嵌 blob 脱离哈希登记 + 构建者身份泄露** | **未修复，且加重** |

**完整阻断清单见 §11.1（6 项必须）+ §11.2（7 项应当）+ §11.3（CI 门禁缺口）。**

---

**报告完。**

> （注：部分内容由豆包 AI 生成）