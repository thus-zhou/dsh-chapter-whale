# 码章鲸对话式 Agent 重构 · 六阶段成品（候选）

分支：`feat/conversational-novel-agent`（基于 `main@f029f58` + 方案 PR #5 `7009d58`）
代码提交：`312b337`（主体实现）、`4424259`（打包/CI 修复）、`549c5b2`（工作台脚本可移植性）；随后为文档提交。
状态：**Draft**。原因见最后一节：真实 DSH 宿主、真实番茄账号/测试书、Windows/macOS 物理机与真实付费账单尚未取得证据。

## 一、六阶段实现对照

| 阶段 | 交付 | 主要路径 | 验证命令 | 结果 |
| --- | --- | --- | --- | --- |
| P1 内核边界与迁移预演 | 版本化契约、插件注册表、稳定 ID、工作区发现、盘点/备份/影子迁移/校验/恢复演练、代际切换与回滚 | `contracts/v1/`、`backend/cw_core/runtime/`、`backend/cw_adapters/workspace/`、`backend/cw_migrate/`、`tests/migration/`、`tests/fixtures/` | `python -m unittest discover -s tests -t .`；`python -m cw_migrate inventory/backup/shadow/verify/restore-drill` | 通过：六种 0.7.x + 0.8 夹具，逐字节恢复，源目录哈希不变，嵌套目标拒绝 |
| P2 模型路由与成本账本 | ModelPort（宿主/OpenAI 兼容/假模型）、场景强度、价目版本、逐 attempt 账本、账单去重、成本查询、配置 CAS、密钥保管 | `backend/cw_core/models/`、`backend/cw_adapters/models/`、`backend/cw_adapters/secrets/` | `tests.test_pricing`、`tests.test_routing`、`tests.test_model_adapters`、`tests.test_model_config` | 通过：0.00365 CNY 精确复算；实扣 0.00350 覆盖报价；重复终态只结一次；缺价保持未知 |
| P3 Agent 循环与通用工具 | submitTurn 去重、动态工具选择、观察结果再决策、审批/持续授权/撤销、改令与取消、崩溃恢复、文件/文档/Shell/搜索工具、HTTP+SSE | `backend/cw_core/agent/`、`backend/cw_core/policy/`、`backend/cw_core/sessions/`、`backend/cw_adapters/{os_tools,documents,web,api}/` | `tests.test_agent_loop`、`tests.test_policy`、`tests.test_sessions`、`tests.test_tools`、`tests.test_api` | 通过：无授权发卡；批准后真实落盘；改令作废旧步骤；纯读重放/外部写转对账 |
| P4 自研写作与记忆引擎 | 逐书版本库、选区补丁、三方合并、事实台账/检索清单/影响分析、质量门禁、六项自研技能 | `backend/cw_domain/` | `tests.test_domain`、`tests.test_skills`、`tests.test_journey` | 通过：旧 writer 零导入（AST 扫描）；跨书不漏；未来事实不提前；2 次审查转人工 |
| P5 DSH 对话工作台 | React 18 + TS 单产物工作台、消息卡、五类画布、容器断点布局、OverlayHost、草稿隔离、审批通道、离线宿主替身 | `packages/workbench/`、`packages/host-dsh/`、`packages/host-desktop-contract/` | `npm run build`；`tests/workbench/run.py`；`node --test tests/workbench/node/*.test.mjs` | 通过（离线宿主）：93/93 布局与交互检查、26 张截图、12 项 reducer/宿主单测；真实 DSH 未装 |
| P6 番茄闭环与升级切换 | 评论/榜单采集边界、简报去重与采纳、发布意图状态机与对账、定时任务 slotKey/租约/DST、代际切换与回滚、旧版兼容导出 | `backend/cw_adapters/fanqie/`、`backend/cw_domain/{readers,publication}/`、`backend/cw_core/jobs/`、`backend/cw_app/worker.py`、`backend/cw_migrate/cutover.py` | `tests.test_fanqie`、`tests.test_jobs`、`tests.test_journey`、`tests.migration.test_cutover` | 通过（夹具）：响应丢失 → `needs_reconciliation` → 对账 verified；不重发；DST 跳变正确 |

## 二、作者使用方法

1. **独立服务**（无 DSH 也能验证）：
   ```bash
   cd packages/workbench && npm install --registry=https://registry.npmjs.org && npm run build && cd ../..
   PYTHONPATH=backend python3 -m cw_app.server --workspace ./ws --port 18766
   # 打印作者通道 token；请求头 X-Author-Channel: <token>
   ```
2. **DSH 内**：安装插件后设置 `agentV1: true`，或在服务进程设置 `CW_AGENT_V1=1`，重启 DSH；新工具名为 `chapter_whale_run`，旧 `chapter_whale` 保留。关闭开关即回退。
3. 作者在对话里说“按大纲写第 18 章，晚八点发番茄”；首次写正文/发布出现审批卡（一次性/此作品/此任务）；改令会作废未执行步骤；发布结果显示“已发布”必须有平台正文哈希核验。

主要 API：`POST /api/v1/sessions`、`POST /api/v1/sessions/{id}/turns`、`GET .../events`（SSE）、`POST /api/v1/runs/{id}/controls`、`POST /api/v1/approvals/{id}/decision`、`GET /api/v1/costs`、`PUT /api/v1/providers/{id}/prices`、`POST /api/v1/books/{id}/chapters/{cid}/commits`、`POST /api/v1/books/{id}/jobs`、`POST /api/v1/briefs/{id}/adoptions`。

## 三、架构与数据迁移变化

- **依赖方向**：`contracts/v1`（纯 DTO）← `cw_core`（端口/策略/循环/账本）← `cw_domain`（版本/记忆/质量/写作/发布）← `cw_adapters`（SQLite/文件/模型/浏览器/番茄/HTTP）← `cw_app`（唯一组合根）。AST 测试禁止 core/domain/migrate 导入 `backend.integration`、`backend.manager`、旧 writer。
- **新数据**：`W/.chapterwhale/workspace.sqlite3`（会话、事件、run/step/call、grant、approval、provider/profile/price/attempt/charge、jobs/slots、briefs、publication、adoptions）；每书 `B/.chapterwhale/book.sqlite3`（章节/版本/资源/事实/质量/outbox）。正文仍以作者可见 Markdown 保存，版本对象按 SHA-256 内容寻址。
- **迁移**：旧工作区 `inventory → backup → shadow → verify → restore-drill`；影子代在 `W/.chapterwhale/generations/G*/`，唯一指针 `current.json` 原子切换，fence 阻止旧 worker 写入；回滚把新稿/回执投影成旧版兼容副本，不覆盖远端事实。
- **后端挂载**：`CW_AGENT_V1=1` 时在现有 manager app 内挂载 `/api/v1` 与 `/workbench`，默认关闭。

## 四、测试与实机矩阵

| 层 | 命令 | 实际结果 |
| --- | --- | --- |
| Python 全量 | `PYTHONPATH=backend python3 -m unittest discover -s tests -t .` | **172 项通过** |
| 迁移 | `tests/migration` | 75 项通过（七代夹具、WAL、BOM/CRLF、外置书、中断重入） |
| Node/宿主回归 | `npm test` | **226 项**（210 pass / 16 平台跳过 / 0 fail） |
| 工作台单测 | `node --test tests/workbench/node/*.test.mjs` | 12 项通过 |
| 工作台布局 | `tests/workbench/run.py`（Playwright Chromium 143） | **93/93 检查**，26 张截图，0 控制台错误 |
| 阶段验收 | `python -m cw_app.acceptance --phase all` | Phase 1–6 通过（夹具） |
| 解包安装包 | 解包 → `check-release --local` → `cw_app.acceptance --phase 1,2,3,4,6` | 通过；1296 受管文件一致 |

**未取得的实机证据**：Windows 10/11 与 macOS（Apple Silicon/Intel）物理机、真实 DSH 宿主面板、真实番茄账号/测试书/发章与评论、真实付费模型账单、DPAPI/Keychain 实际读写。以上均按“待实机/待账号验证”保留，未写成已完成。

## 五、候选安装包

- 文件：`dsh-chapter-whale-0.8.0.tgz`
- 大小：**13,104,847 字节**
- SHA-256：`1436a1c4e382d80b830567759693ff36c3ef7071fe854cdedeaf034aa8299ffc`
- 受管清单：`buildId=1a5e5b62c88d647f92040583c3e3e4cdacf0af54cb73c147d11c515670718ac8`，`check-release --local` 1296 个文件一致。
- 复现：`npm pack`（前置 `check-release --local`）；包内 `contracts/`、`packages/workbench/dist/`、`packages/host-dsh/dist/` 与五个 `backend/cw_*` 均已包含。运行时仍复用已发布的 v0.7.0 归档，未重建 Windows 运行时。
- CI：`Agent candidate` 工作流在 ubuntu-latest 重新构建同一包、跑工作台矩阵、解包复验并上传 artifact（`dsh-chapter-whale-agent-candidate`，约 15 MB）。CI 构建（npm 10 / Node 22）为 13,095,311 字节，SHA-256 `3e0d4c156bbe34fd06f38b95f62d1dfb34ba4781b1cdbc5e263a3ed2fe5a097f`；本地 Linux 构建为 13,104,847 字节，SHA-256 `a801289f…7cd0c`。两者同为 1366 个文件，差异来自 npm/zlib 的压缩实现而非内容；评审以 CI artifact 内 `candidate.sha256` 为准。

## 六、升级与回滚

1. 备份：`python -m cw_migrate backup --workspace <W> --destination <D>`（SQLite backup API + WAL + 全量清单）。
2. 影子迁移：`... shadow --workspace <W> --destination <D>/shadow`，`verify`，再从备份 `restore-drill` 到空目录比对字节。
3. 切换：`GenerationManager.switch()` 只改 `W/.chapterwhale/current.json`，fence+1；worker 提交前校验 generation/fence。
4. 回滚：`rollback()` 回到上一代；新代已有写入时先 `export_legacy_copy()` 生成旧版可读副本，再切回；远端未知效果冻结对应自动任务直到核验。
5. 插件回退：关闭 `CW_AGENT_V1` / `agentV1`，旧入口与旧数据继续可用。

## 七、许可证结论

- 新代码为本次原创，未复制上游提示/技能文本；`backend/webnovel-writer/` 仍随包分发，因此**整体仍按 GPL-3.0-only 组合分发**，本 PR 不改变发行许可声明。
- 清退旧 writer 与逐文件权利复核属于 P6 检查点 D，未执行前不得声明改为 MIT；`THIRD_PARTY_NOTICES.md` 与 `LICENSES/` 保持原状。

## 八、仍待验证 / 阻塞

- 真实 DSH 插件安装与面板操作（本机无 DSH 运行时）：P5 仅离线宿主替身证据。
- 真实番茄登录、评论/榜单采集、发章与预约（无测试账号/测试书）：适配器写能力默认关闭，`FixtureTransport` 只证状态机。
- 真实付费模型账单与缓存/推理计费（无指定供应商）：账本口径已验证，实扣证据待补。
- Windows DPAPI、macOS Keychain、计划任务/LaunchAgent、中文长路径与杀软占用：待物理机。
- 生产工作区正式切换：按 P6 检查点 C 由维护者执行，本 PR 只在夹具上演练。
