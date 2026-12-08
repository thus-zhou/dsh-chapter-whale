# PR6 修复交接

## 2026-12-08 续接 · Draft PR #7（集成测试对齐 OFM 移除 + 清单重算）

**继续在 `fix/pr6-security-wave1` 工作。本轮已修复 OFM 移除后的遗留集成测试回归，并基于 v0.7.0 固定运行时重算候选 `runtime-manifest.json`（`buildId = b659bd80619f22c9433d7f97d2b5562ca0324f7813a42b7c86d7acb4af0c6394`，共 `3456` 项，其中受管源码 `1203` 项、v0.7.0 `runtime/` `2253` 项）。**

- **集成测试对齐 OFM 退役**：更新 `backend/integration/free_pool.py`（补齐 `PoolWait` 与 `next_day` 兼容签名）及 `test_audit_fix_d.py`、`test_model_gateway.py`、`test_secrets.py` 中对已移除 OFM/free-pool 能力的测试预期（保留全部付费主模型隔离、允许项目白名单与凭据加密保护断言）。
- **门禁脚本容错**：`scripts/check-release.mjs` 的 `scanSecretsWalk` 对本机不可读目录做 `try/catch` 跳过并记录 note，不再因遗留无权限临时目录中断本地门禁。
- **清单与合规文档同步**：同步更新 `runtime-manifest.json`、`runtime-download.json`、`RELEASE_STATUS.md` 与 `docs/license-decision.md`。
- **CI 全绿（`71665cf`）**：`Agent candidate`（`48006572086`）与 `Source checks`（`48006566652` / `48006572006`，12/12 作业，含 Ubuntu/Windows/macOS × Python 3.11/3.13、`baseline-index`、以及 Apple Silicon `macos-latest` 与 Intel `macos-15-intel` 的 `macos-first-start`）已全部通过。此前在 `c983454` 将 `managed-runtime.mjs::findMacPython()` 约束为 `(3, 11) <= sys.version_info[:2] <= (3, 13)` 并于 `71665cf` 修复了 `test/managed-runtime.test.mjs` 的纯 Node runner 跨平台兼容。
- **Windows 真机首启与 DPAPI 实测通过**：下载 `48006572086` 产出的 `dsh-chapter-whale-0.8.0.tgz`（`11,210,290` B，SHA-256 `ba2d9cb0066731528b20b6070fe80dc44b0f5b317759be9994d04d87058ca64a`），运行 `node scripts/verify-package.mjs` 从 GitHub Release 拉取 `v0.7.0` 固定运行时并校验 `3456` 项清单、启动内置 Python 3.13.17 服务及完整启停（`success: true`，`0` 错误）；本机正常用户会话下 `tests.test_model_adapters`（15 项，1 跳过）与 `python -m integration.credential_codec probe`（返回 `ok`）均通过。
- **真实 `DeepSeek Harness 0.2.2-rc.3` 隔离宿主联调通过**：在独立临时 `DSH_HOME` profile（`cw-e2e`）安装上述候选 `.tgz` 并以 `dsh.cmd cw-e2e --no-open` 启动真实宿主，实测通过 9 项端到端校验：同源 `_session` 发证、跨域 `Origin` 403 拦截、`_service` 拉起后端、`/api/overview` 200、退役 OFM `/api/free-model/status` (`removed: true`) 与 `PUT /pool` (`410`)、`/api/v1/auth/session` 匿名 403 与授权 200（无明文 token 回显）、`/api/v1/books` + `/sessions` + `/snapshot` 全链路往返、非 API 路由 `/` 白名单拒绝（400）及 `_stop` 干净退出。
- **仍待外部人工/硬件验收边界**：macOS 物理机钥匙串与真机 DSH 安装、真实付费大模型账号 API Key 扣费生成、真实番茄账号外部发布写入仍待对应真实凭据/硬件环境验收。

---

## 2026-12-08 续接 · Draft PR #7（工程/CI 尾项 + OFM 免费渠道移除）

**继续在 `fix/pr6-security-wave1` 工作。当前仍为 Draft，待代码冻结重算 `manifest/buildId` 与真机端到端验收后方可合并或发行。** 本轮在 `77d81e6` 之后完成以下收口：

- **CI 缺包修复**：`.github/workflows/agent-candidate.yml` 补齐 `python-multipart`。
- **F4 一次性 bootstrap**：`backend/cw_adapters/api/server.py` 新增 `X-ChapterWhale-Bootstrap` 一次性限时兑换码（消费即失效、过期拒绝）；已验证作者凭据访问 `/api/v1/auth/session` 不再回显明文 token。
- **F10 SQL 下推聚合**：`backend/cw_adapters/sqlite/db.py` + `backend/cw_core/models/ledger.py` 新增 `cw_decimal_sum` 聚合函数与 `_sql_cost_totals()`，分页时按 SQL `GROUP BY` 汇总全量 `totals` 与 `unknownCount`。
- **F19 / F101 / F102 彻底移除关闭**：删除 `backend/vendor/our-free-model-source`、`ofm-source-lock.json`、`LICENSES/MIT-our-free-model.txt`、`ofm_service.mjs`、`ofm-channel-card.*`、`free-models.*`；退役 `ofm_runtime.py`、`free_pool.py`、`free_model_api.py`（410 Gone）及 `providers.py` / `provider_client.py` 对 `ofm_standalone`/`free_pool` 的执行支持；`scripts/check-release.mjs` 新增违禁 OFM 产物与硬编码云凭据扫描硬门禁。

### 仍开放项（真机验证 & 发行冻结）

- **真实环境验证**：本机已检出真实 `DeepSeek Harness 44.7.0`（`%LOCALAPPDATA%\Programs\DeepSeek Harness\DeepSeek Harness.exe`）；仍需真机 DSH 宿主端到端挂载、正常 Windows 用户配置下 DPAPI、macOS 真机安装与钥匙串、真实番茄发布外部回执对账。
- **发行冻结**：代码未冻结，刻意保留原 `manifest/buildId`（待上述真机验收后统一重算）。

---

## 2026-12-08 续接 · Draft PR #7（F18 + B08 + B12 本仓收尾）

**继续在 `fix/pr6-security-wave1` 工作。当前仍为 Draft，真机/上游/发行冻结未完成前不可合并或发行。** 本轮基于 `a96bd12` 继续追加修复并完成本地回归（不含新 `manifest/buildId`）。

### 本轮新增落地（F18 / B08 / B12）

| 范围 | 实施内容与证据 |
|---|---|
| B03 / F18 统一账本与兜底 | `schema.py` 升至 `WORKSPACE_SCHEMA = 3`（`budget_reservations.release_reason`）。`budget.py` 补齐 `countOnly`、`unknownReserveCny`、`release_expired_unknown` 的 `unknown_ttl_expired` 标记以及 `unreconciled_unknown()` 独立对账视图（`status()` / `costs()` 均暴露）。`ledger.py` 新增 `recover_stale_reservations()`、`_maybe_recover()` 周期回收与幂等只读迁移对账 `import_legacy_costs()`。`costs.py` / `model_gateway.py` / `agent_v1.py` 通过 `external_ledger_owner` 消除 DSH 网关路径双预留与双结算。回归见 `tests/test_pr6_f18_unified_ledger.py`。 |
| B08 并发切换与崩溃恢复 | `cutover.py` 改用 `mkstemp` + Windows 重试原子写、`cleanup_stale_temps()`、以及无 `threading` 依赖的 OS 级 `_cutover_lock` 串行化 `switch`/`rollback`。`_changed_nonchapter_state` 扩展至动态扫描全部用户表并支持新增默认列/空表 schema 演进。新增 8 线程并发切换、schema 演进、真实子进程 `proc.kill()` 强杀恢复测试，见 `tests/migration/test_pr6_b08_concurrency_crash.py`。 |
| B12 遗留写作器集成 seam | `writer_runner.py` 新增 `cw_bridge_scope`、`_enforce_cw_policy` 与 `_cw_ledger_attempt`（接通 `external_ledger_owner` 防双预留，未配置策略时发 warning 并记录 `cw_governance`）。`skill_executor.py` 补齐 4 条实体写路径统一 containment 校验（F220）、`_EntityWriteJournal` 失败全量回滚（F221）、`parse_claude_frontmatter` / `enforce_claude_tool_policy`（F200，同步 `routers/ai.py` 与 `pacing-checker.md`）、上下文来源与可信度标注（F202，同步 `context-agent.md` / `data-agent.md` / `entity-management-spec.md`）。回归见 `tests/test_pr6_b12_legacy_seam.py`。 |

### 本轮实测回归结果（2026-12-08）

- `tests.test_pr6_f18_unified_ledger` + `tests.migration.test_pr6_b08_concurrency_crash` + `tests.test_pr6_b12_legacy_seam`：**14/14 通过**。
- `tests/migration` 全量：**108 项，107 通过、1 跳过**（含 `test_dependency_boundary`）。
- `integration.test_model_gateway` + `integration.test_writer_runner` + `integration.test_workbench_db_adversarial`：**127 项，126 通过、1 跳过**。
- `python -B -X utf8 -m unittest discover -s tests -t .`：**394 项，388 通过、6 跳过、0 失败/0 错误**。
- `npm test`：**233 项，232 通过、1 跳过、0 失败**。
- `python -B -X utf8 -m cw_app.acceptance --phase all`：**6 阶段 23 项，22 通过、1 物理 DSH 跳过（`status: pass`）**。
- `git diff --check`：无空白/行尾错误。

### 仍开放的外部与冻结门禁

- **真实环境验证**：真实 DSH 宿主启动与模型调用、正常 Windows 用户配置下 DPAPI、macOS 真机安装与钥匙串、真实番茄发布外部回执对账。
- **上游 / 外部闭环**：F19 / F101 / F102 上游可重建来源与外部凭据轮换/处置证明（保持开放）。
- **发行冻结**：代码未冻结，刻意保留原 `manifest/buildId`；待上述外部项闭环并冻结代码后再生成最终 `manifest/buildId`。

---

## 2026-12-08 交接 · Draft PR #7

**继续在 `fix/pr6-security-wave1` 工作。当前不可合并或发行。** 起点为 `98f648d`，最新完整本地回归对应 `735ff18669cb2eda5bfd394da5b637e488b66932`。文末保留起点记录供追溯。

### 已推送的本地候选修复

| 范围 | 实施内容与证据 |
|---|---|
| B09 旅程、章节与资源 | 两条旅程读取实际章节的 `draftEpoch`。覆盖 v1 升级后旧章节保留、陈旧 epoch 被拒、并发大纲 CAS 仅一方成功、相同 opId 回放和冲突。回归位于 `tests/test_journey.py`、`tests/test_pr6_domain_tools.py`。 |
| B09 发布、计量与权限 | `publish.reconcile` 的 schema 接受 `platformAbsentProof`，只有传输层回读 absent 且给出证明才允许按缺席处理。测试覆盖 unknown 保留待对账、模型探测成功和未知用量归属、跨书查询隔离、price/config 的 R3 单次审批以及拒绝模型创建 confirmed 记忆。 |
| 异步 HTTP 与回执 | HTTP 保持真实 202。SQLite 在标记 run 终态的同一事务内更新该 run 的原消息回执，重试可读到原消息身份与终态。新增不依赖调度时序的恢复用例，复核后台模型阻塞、相同 clientMessageId 去重及恢复后读取最终文本。见 `tests/test_pr6_async_api.py`。 |
| B08 迁移与回滚 | 解析或读取失败写入 unresolved；缺失或损坏的迁移回执不得推进 shadow 指针。按源回执核对目标内容。备份保留缺口，脱离源目录恢复仍能报告 partial。回滚前校验跨代资源、事实、工作区记录等，拒绝遗弃新写入。见 `tests/migration/test_pr6_integrity.py`、`test_cutover.py`、`test_restore.py`。 |
| Windows 凭据与 ACL | 迁移凭据在写入字节前创建受保护 DACL。旧集成服务、通知与浏览器目录使用当前进程令牌 SID 设置 ACL。Windows 临时 NTFS 文件与目录独立测了授权及回读。测试账户的 DPAPI 仍返回 0x00000002。 |
| F18 与宿主 | 工具模型请求传递作品、attempt 与推理参数，旧写作器保留真实 usage，网关空响应或缺失用量保留 unknown。缺少可用宿主时报告不可用。此处只覆盖调用和计量边界。双账本金钱、预算、旧记录和崩溃恢复仍开放。 |
| B10/B11 | OFM 来源锁覆盖 96 个文件，包括三份许可证；逐份篡改测试通过。Python 与 Node 的运行时身份纳入 cw_* 树，安装复检含宿主桥。基线 TSV 使用固定源码提交重算 1,444 个路径，人工注解另取原始注解提交；缺索引凭据或字节不符时失败。许可证文档已校正来源数量及历史版本指针。 |
| F481 macOS | 35 个直接和传递依赖锁定版本，203 个 wheel SHA-256。首装限定 wheel、启用 `--require-hashes`，安装前校验依赖锁与发行清单。已在 Windows 核对 PyPI 元数据，arm64/x86_64 × CPython 3.11/3.12/3.13 的六个组合均匹配 35 个包；两个 macOS 原生 runner 的安装结果见下方。 |
| B12 | F222 的状态表更新按首列标识精确匹配，已用包含关系和其他列出现同名的表格验证。F201 仍须把旧写作器策略决策与费用账目贯通。 |

提交顺序为 `627a106`（B09）、`fba1098`（迁移、宿主、发行与账本边界）、`3fd4772`（ACL、基线索引、Workbench 测试入口）、`42a8e9c`（异步终态、macOS 依赖锁）、`8b8dbb0`（跨平台路径识别、原生安装 CI 与交接）。GitHub CLI 的本地登录失效，本轮使用 Git 取得 PR head，通过同一分支追加提交并核对 `refs/pull/7/head`。

### Windows 并发锁补修

Windows 3.13 CI 的并发 style 计数用例返回 `lock_unavailable`。用真实 Windows 字节范围锁可稳定复现其中一条故障路径：其他句柄已锁住空文件的第一个字节时，旧代码会先写占位字节，在 flush 处报 PermissionError，调用方无法按锁竞争重试。本次改为无截断地打开永久锁文件，直接获取 OS 锁。既有文件内容、线程内重入以及线程/进程间互斥均保留。

补修前两个新用例分别得到 1 次断言失败、1 次 PermissionError；补修后 `integration.test_lock_manager` 与 `integration.test_style_rules` 共 28/28 通过。后续完整套件的结果见下表。

锁补修提交 `9d08d1f` 在本机将原并发计数场景连续重跑 50/50 次通过。完整 integration 执行 1,724 项，1,693 通过、4 失败、3 错误、24 跳过，余下为同一组凭据/协调进程用例。干净源码的发行门禁报告 49 项不一致。

同次 Windows 3.11 CI 还观察到两个线程同时写同一内容对象时出现 `PermissionError`。本次对已经存在或由并发写入者提交的对象逐字节校验，只接受字节相同的结果，文件缺失或内容不同仍报错。测试覆盖三个竞争结果。领域、B09 和旅程聚焦 53/53 通过，原双线程写入场景连续 100/100 次通过。[Windows 3.11 作业](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47978986076/job/147183400579)

### 实际执行记录

各集合存在交叉，不能相加当成不重复用例总数。Python 均使用 `PYTHONPATH=backend` 和 UTF-8。

| 入口 | 执行结果 |
|---|---|
| 旅程 + B09 专项 | 9/9 通过，其中旅程 2 项、B09 新增测试 7 项 |
| 旅程、B09、异步、发行和 agent loop 聚焦 | 25/25 通过 |
| B08 备份、定位、切换与完整性专项 | 44 项，43 通过、1 跳过 |
| `python -B -m unittest discover -s tests -t .` | 380 项，372 通过、2 错误、6 跳过。错误为 `test_build_vault_provider_binding_and_resolver` 及 `test_provider_and_model_profiles_drive_the_adapter`，两者均在 `CryptProtectData` 返回 0x00000002 |
| `npm test` | 233 项，232 通过、1 跳过 |
| `npm --prefix packages/workbench test` | 29/29 通过；已修正原包入口指向空目录的问题 |
| `tests/workbench/run.py` | 本机 Chromium 与 HTTP 夹具执行 104/104 通过，报告输出到独立临时目录 |
| `python -B -m cw_app.acceptance --phase all` | 6 阶段，23 项，22 通过、1 个实体环境检查跳过 |
| `unittest discover -s backend/integration -p '*adversarial.py' -t backend` | 82 项，80 通过、2 跳过 |
| `python scripts/check-baseline-index.py` | 1,444 行与固定 Git 快照一致 |
| 完整 integration / manager | 指定可写 npm 缓存后，integration 最终执行 1,724 项，1,693 通过、4 失败、3 错误、24 跳过。6 项涉及 Windows 凭据编解码，1 项为后台协调进程归属校验。manager 执行 290 项，289 通过、1 跳过。 |
| 干净检出的 `node scripts/check-release.mjs --local` | 失败 49 项，核验 1,303 个文件，2,253 个未随源码检出的 runtime 条目跳过。旧 manifest 缺宿主桥与 macOS 依赖锁条目，并与多处修复后的代码哈希不符 |

### 原生 CI 证据

- 最新源码 `735ff18` 的 6 个平台与 Python 版本组合均通过顶层 Python 步骤，Windows 3.11 上原章节对象并发写入用例随完整套件通过。Linux 两个版本通过全部后端步骤。Windows 3.13 上原 style 并发锁用例已在修复提交 `9d08d1f` 的整套 integration 复跑通过。两个 macOS runner 均安装了锁定依赖，随后的完整首启继续受冻结前的 manifest 阻断。[最新源码的 CI](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47979723433) · [锁修复的 Windows 3.13 复跑](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47978986076/job/147183399408)

下列记录对应之前的 `8b8dbb0`，保留用于核对两次 Windows 修复的来源。

- GitHub Actions 的 Windows、Ubuntu、macOS × Python 3.11/3.13 六格均通过顶层 Python 步骤。Ubuntu 3.11/3.13 均完成顶层 379 项、integration 1,722 项（跳过 11）、manager 290 项，均无失败。Windows 本机受限配置文件的错误另见上表。[源码提交的 CI 记录](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47961104100)
- 在同一提交上，macOS 3.11/3.13 和 Windows 3.11 的完整 backend 作业通过。Windows 3.13 顶层通过，随后 integration 的 1,722 项中有 1 个错误、14 项跳过：并发 style 计数获取 diagnostics 锁时返回 `lock_unavailable`，manager 步骤未执行。[Windows 3.13 日志](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47961104100/job/147123406946)
- Apple Silicon 与 Intel runner 各用干净 venv 安装精确锁定的依赖。两者均通过 `pip check` 和导入检查，日志分别记录 `arm64` 和 `x86_64`。两台机器接下来的插件整包首启均在“macOS 依赖锁与发行清单不一致”处停止。Windows 本地跨平台下载未取得完整 wheel 字节验证结果。[Apple Silicon 日志](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47961104100/job/147123407324) · [Intel 日志](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47961104100/job/147123406928)
- 上一版 CI 揭示两处平台差异。Windows 的迁移链接分类现按链接自身解析目标；macOS 的 NFC/NFD 用例按文件系统实际报告的文件身份断言书数。更新后的 Windows 与 macOS 顶层测试均通过。

### 仍开放的工作

- **本仓代码**。B08 的共享表演进、并发切换、kill -9 后恢复；F18 两套账本的统一预留、预算、结算与恢复；B12 的 F200/F201/F202/F220/F221 及 F222 的完整回归。原审计中的其他未关闭项见下方看板。TTL 释放后仍须独立对账。
- **真实环境验证**。补齐真实 DSH 启动和模型调用、可用 Windows 用户配置文件下的 DPAPI 往返、macOS Intel/Apple Silicon 安装与钥匙串、进程硬中断及外部发布副作用证据。当前浏览器、发布传输和模型夹具只证明本地契约。
- **上游/外部关闭**。F19/F101/F102 缺少可复核的上游提交、受影响产物的可重建来源和凭据轮换或处置证明，保持开放。未向外部维护者发送消息。许可证指针和本仓哈希核验仅作本仓证据。
- **发行**。先解决红项并复核 CI，在代码冻结后生成最终 manifest/buildId 并用对应安装包重跑干净环境验收。此轮保留原 manifest/buildId，PR 继续 Draft。

<details>
<summary>2026-12-07 起点交接记录（以下状态与命令均为历史记录）</summary>

> 交接时间：2026-12-07
> 当前状态：**修复中途交接，以 Draft PR 共享；未完成、不可合并、不可发行**。
> 本文以 PR 分支源码和实际测试输出为准。审计文档中的路径、行号或旧摘要若与源码冲突，以源码为准。

## 0. 接手后先做什么

1. 克隆 `https://github.com/thus-zhou/dsh-chapter-whale.git`，切换到此 Draft PR 的 head 分支 `fix/pr6-security-wave1`。审计基线为 `317fa2115412317950fc2f0144ed0a5751387e4c`；后续修改以 PR head 为准。
2. 先阅读本文件、`docs/pr6/PR6-可执行修复计划.md` 和 `docs/pr6/audit/` 中的原始审计材料。
3. 先处理当前已知的 `test_journey.py` 两项失败，再补 B09 专项测试；不要先跑发行门禁或生成 manifest。
4. 完成 `publish.reconcile` schema 中遗漏的 `platformAbsentProof`。
5. 跑 B09/领域/旅程/API 聚焦回归，再跑完整 Python、Node、Workbench、acceptance 和对抗集成。
6. 继续 B08、F18、B10/B11/B12；真实 DSH、Windows/macOS、kill -9、上游和外部凭据事项不得用本地测试冒充关闭。

## 1. 任务目标与边界

用户已明确要求按 PR6 审计计划实际修复代码。总范围是 53 条 finding、跨批次集成测试、发行门禁和文档闭环。

不可放宽的口径：

- 本地候选修复不等于真实宿主或真实平台验收通过。
- F19/F101/F102 等上游事项必须在上游源码/PR 闭环；本仓扫描、文档说明或签名不能代替。
- 外部凭据轮换、吊销和泄漏检查未执行，不得标为完成。
- 未知费用不能记成 0；预算释放不等于费用已对账。
- 当前旧 manifest/buildId 不能覆盖这些源码变更；代码冻结后才可重建。
- 接手后在同一 PR 分支追加提交；不要 reset、clean 或覆盖他人新增修改。

既有执行计划：`docs/pr6/PR6-可执行修复计划.md`。

审计依据：

- `docs/pr6/audit/PR6-完整审计报告.md`
- `docs/pr6/audit/` 下 `PR6-修复批次-00-总索引.md` 及 B01–B12 共 12 份批次文档。

## 2. 源码与工作区事实

- 仓库：`https://github.com/thus-zhou/dsh-chapter-whale`
- PR head 分支：`fix/pr6-security-wave1`
- 审计基线：`317fa2115412317950fc2f0144ed0a5751387e4c`（短号 `317fa21`）
- main 基线：`f029f58`
- 交接提交/PR：以 GitHub Draft PR 页面为准。
- 交接内容：30 个已跟踪产品/测试文件修改、7 个新测试文件，以及 `docs/pr6/` 下的计划、交接和 14 份原始审计文档。
- 已跟踪源码 diff 在打包前约为 1067 行新增、223 行删除；该数字不含新测试和交接材料。
- `packages/workbench/dist/workbench.js` 已随构建变化；Workbench 的锁定依赖已通过 `npm ci --ignore-scripts` 安装，包锁文件未改。
- 打包前发现的 HTTP 合同测试末尾多余空行已清理。

### 当前修改文件

```text
backend/cw_adapters/api/server.py
backend/cw_adapters/models/tools.py
backend/cw_adapters/os_tools/fs.py
backend/cw_adapters/os_tools/shell.py
backend/cw_adapters/tools_books.py
backend/cw_app/bootstrap.py
backend/cw_app/server.py
backend/cw_app/worker.py
backend/cw_core/agent/context.py
backend/cw_core/agent/loop.py
backend/cw_core/jobs/scheduler.py
backend/cw_core/models/budget.py
backend/cw_core/models/ledger.py
backend/cw_core/models/metered.py
backend/cw_core/policy/approvals.py
backend/cw_core/ports/host.py
backend/cw_domain/books/store.py
backend/integration/model_gateway.py
backend/manager/agent_v1.py
backend/manager/app.py
backend/webnovel-writer/backend/services/ai_service.py
index.js
packages/workbench/dist/workbench.js
packages/workbench/src/store.ts
packages/workbench/src/transport.ts
packages/workbench/src/types.ts
test/agent-tool.test.mjs
test/gate.test.mjs
tests/test_api.py
tests/workbench/node/http-contract.test.mjs
```

### 新测试文件（未跟踪）

```text
test/pr6-security-wave1.test.mjs
tests/test_pr6_async_api.py
tests/test_pr6_dsh_wave2.py
tests/test_pr6_recovery_context.py
tests/test_pr6_runtime_wave2.py
tests/test_pr6_security_wave1.py
tests/test_pr6_worker_wave2.py
```

## 3. 已实施的主要修复

### 3.1 第一阶段：安全止损

已落地：

- R3 审批只产生 once 授权；R2 持久授权默认 24 小时、20 次，once/session 使用审批过期时间。
- once 授权保留参数摘要和脚本哈希约束；审批 DTO 与 pending approval 不再携带 nonce。
- HostPolicy 默认 `maxRisk=2`；空 `allowedRoots` 失败关闭；Application 默认只开放当前 workspace root。
- `auth/session` 不再匿名开放，生产默认 Host 集合移除 `testserver`。
- `create_app` 要求显式作者令牌；standalone 要求 `CW_AUTHOR_TOKEN`，不再向 stdout 打印生成令牌。
- agentV1 缺少令牌时挂载失败关闭；宿主生成独立高熵令牌并通过子进程环境注入 manager。
- 通用工具拒绝全部 `/api/v1` 与 `/api/v1/**`；agentV1 只注册 `chapter_whale_run`，legacy 只注册旧通用工具。
- 修复 `resolveConfig` 原先丢弃 `agentV1` 的配置解析问题；403 会清除缓存并重新获取令牌。
- Workbench 不再发送审批 nonce。
- OS 工具补 Windows 裸解释器、`.exe/.cmd/.bat/.com` 规范化、`py` 启动器、`taskkill /T /F` 进程树清理。
- `fs.stat`/`fs.write` 增加 2 MiB 门禁。

注意：`auth/session` 当前只是“作者凭据 + loopback”的简化封堵，不是一次性 bootstrap；已授权调用者仍可取得令牌。真实 standalone/前端启动链路仍需端到端验证。

### 3.2 第二阶段：AgentLoop、恢复、成本、DSH、Worker

已落地：

- AgentLoop 同一次主模型调用复用同一 `logical_call_id`；真实 routing revision/scene 写入 attempt 与 ModelRequest。
- turn 可声明 scene；未知 scene 在 Application 入口拒绝，未声明时回退 `general`。
- MeteredModel 对“正常完成但无 usage”记为 `unknown_charge`，不再记 failed。
- `AgentLoop.recover()` 接入 `ledger.recover_interrupted()`；Application 在 resume/run_queued 前恢复，新 Application 打开 workspace 时执行一次全量恢复。
- `needs_reconciliation` 会停止自动重放。
- run 级 CancelToken 同时传入模型流和 ToolContext；API cancel 持久化后触发 loop.cancel；真实阻塞工具测试证明取消可达工具。
- 成本接口保留 groups 分页兼容，新增全量 `totals`、`totalsComplete`、`truncated`、`unknownCount`、`pageUnknownCount`。
- 当前全量 totals 由 Python `_cost_aggregates()` 聚合，不是 SQL 下推；大数据量性能未测。
- unknown 预算预留 15 分钟后可由后续检查释放；已有失败保守占用语义仍保留。
- ContextBuilder 默认回放上限 200，采用“最早作者约束 + 最近消息 + 书内资源”分层选择；来源标记、不可信资源、截断说明和 `<` 转义已接入。
- DSH 真实路径是 `GatewayModelPort -> ModelGateway.invoke_sync`，不存在所谓 AgentV1Bridge；修复均基于磁盘真实实现。
- 底层已有 `AIService.chat_with_tools`，因此接通原生 function calling，没有另造 JSON action 协议。
- ModelGateway 新增 tools、logical/attempt/config/scene/effort/book/chapter/metadata 参数和结构化响应；复用 op_id、预算 scope 和结算路径。
- GatewayModelPort 将原生 tool call 映射为 `tool_call_delta`；无 usage 时保留 unknown。
- manager 的 ModelGateway 构造失败记录 traceback，并在 `/api/health` 暴露 `model_gateway`/`agent_v1` 降级状态。
- `agent_v1.enabled()` 大小写不敏感。
- Worker/JobStore 默认授权改为 R1；grant 使用确定性 job id 和 `family="job"`；停用吊销、启用恢复对应 grant。
- `budgetGroup` 只接受非空字符串，默认 `job:<jobId>`；模型不能提交预算数字，服务端固定 CNY 50、100 次。
- `tick(limit=N)` 原子领取多个不同 slot，再用有界 ThreadPoolExecutor 并发执行，避免长 slot 饥饿短 slot。

限制：

- Worker tick 仍等待本轮 futures，不是完整异步 worker 架构；未做真实模型/数据库并发压测。
- 作者自定义 Worker 数值预算档位未实现。
- F18 双账本统一未完成；op_id 关联不等于金额、预算、旧记录和恢复语义已统一。
- 本地 `ai_service.py` 的 effort 修改属于本仓第三方/集成源码补丁，不代表上游接受。
- F17 目前主要是日志和健康降级可见；不能据此宣称假回复路径已彻底消失。

### 3.3 第三阶段：异步 202、前端、宿主重试

本轮新增并完成本地验证：

- Application 新增 `submit_turn_async()`；HTTP `POST /sessions/{id}/turns` 只持久化受理并快速返回 202/queued。
- 后台由 Application 自有 ThreadPoolExecutor（4 workers）执行；异常会写 failed run、run.error 和去重回执。
- 内部 `submit_turn()` 默认仍同步执行，保持既有内部调用；HTTP 不再走同步路径。
- 最终 run 状态会覆盖 clientMessageId 对应的持久回执；同 clientMessageId 重试不会创建第二个 run。
- 新增同步预算 preflight：不可能满足的预算在 202 前返回错误，真正预留仍在模型调用前原子执行。
- API 审批测试迁移为 202 后轮询 snapshot，不再假设同步响应内嵌 approval。
- TurnBody/API 已接 scene。
- Workbench HttpTransport 新增默认 30 秒请求超时，覆盖普通请求和 token bootstrap；SSE 不使用该超时。
- 成本 DTO 能把 grouped/byCurrency totals 展开成前端列表；truncated 且没有完整 totals 的旧响应会明确失败，不再把当前页冒充总额。
- `loadGrants` 对服务端结果再做当前 bookId 防御性过滤。
- 宿主 agent 工具支持可选 clientMessageId；缺省时优先使用宿主调用 ID，再按 session/book/text 派生稳定键。
- agent 工具在 202/queued 后每 50ms 轮询 snapshot，直到终态、审批或客户端超时，并提取最终助手文本。

设计注意：无宿主调用 ID 且未显式传 clientMessageId 时，内容派生键会使“同 session/book/text 的有意重复发送”也被去重。这是当前兼容取舍，后续如需支持相同文本的新回合，应要求显式回合键或引入明确的宿主 turn id，不能重新使用随机键破坏重试幂等。

### 3.4 交接前正在实施的 B09（未完成）

已写入但尚未完成专项验收：

- `BookStore` schema 升为 v2，`chapters` 新增 `draft_epoch`；chapter DTO 返回 `draftEpoch`。
- commit 校验 draftEpoch，并在章节更新时 CAS 递增。
- `put_resource` 新增 expectedRevision CAS、rowcount 检查和工具路径 opId 传递；请求摘要纳入 expectedRevision。
- `memory.add` 工具只允许 `extracted`，不再允许模型写 `confirmed`。
- `publish.reconcile` handler 已传 `platformAbsentProof`，但 **input schema 仍只有 intentId**，这是最后一处未完成编辑。
- `model.test` 新增 `LocalModelTester` 回退，使用 model_catalog + usage_ledger，校验 provider/model 并计量。
- `cost.query` 从会话 scope 取 bookId，模型指定他书时 Forbidden。
- `price.upsert` 和 `config.propose` 提升为 R3，结合 R3 单次授权规则避免持久授权无限改价。
- 审批 DTO 增加真实 scopeChoice；once 映射 `approve_once`，持久范围映射 `approve_always`。
- Worker/jobs_loop 异常补 traceback 日志，requeue 失败不再静默。

B09 尚缺专门的 stale epoch、resource CAS/opId、发布 absent proof、model.test 计量、跨书成本、R3 和 memory authority 测试。现有 `test_domain.py` 通过不能替代这些新增攻击面测试。

## 4. 验证证据与当前失败

### 4.1 历史阶段结果（不是当前工作区的全量新结果）

第一阶段：

- 独立 Python 安全回归 11 项通过。
- Node 安全回归 4 项通过。
- 完整 Python：342 项通过。
- 完整 npm：231 项中 215 通过、0 失败、16 个环境跳过。
- Workbench Node：25 项通过。

第二阶段聚焦：

- runtime 4、recovery/context 5、DSH 4、Worker 3、pricing 31、ModelGateway 29、manager 12、旧 jobs 14，均曾通过。

这些结果早于后续异步/API/B09 修改，不能当作当前全量通过证明。

### 4.2 本轮新增且通过的结果

- 异步 API 测试先用旧实现复现 5.02 秒同步阻塞；修复后 1 项通过，证明模型阻塞时快速 202、重试去重、后台完成、最终回执更新。
- API 当前 15 项通过，包括同步预算拒绝和真实授权范围。
- Worker 新测试 3 项、旧 jobs 14 项通过。
- Workbench HTTP/Store 合同 13 项通过，覆盖 totals、truncated 拒绝、真实 abort、跨书 grants 过滤。
- Workbench TypeScript 当前类型检查通过。
- agent-tool 2 项通过，覆盖稳定 clientMessageId 和 queued 轮询最终文本。
- 最新 B09 修改后，`test_domain.py` 43 项通过。

### 4.3 当前明确失败

`test_journey.py`：2 项中 1 failure + 1 error。

- `test_full_author_journey`：章节 `currentVersionId` 仍为 None。
- `test_unknown_publish_is_not_resent`：后续以 `version_id=None` 调用 QualityGate，触发 NotFound。
- 根因线索：`tests/test_journey.py:76` 对新建空章仍提交 `draftEpoch: 1`；新空章实际 draftEpoch 为 0，新的真实校验拒绝了这次提交。
- 建议修测试/调用方为当前 chapter 的 draftEpoch（此处首次空章提交应为 0），不要为了旧测试放宽 CAS。
- 修复后需确认完整旅程和未知发布不被重发两项都恢复。

### 4.4 从未取得或仍未更新的证据

- 第二阶段以后完整 Python/npm/Workbench/acceptance/对抗集成未重跑。
- 无真实 DSH 宿主端到端。
- 无真实 Windows/macOS 平台验证。
- 无 kill -9 崩溃注入与真实外部副作用 reconcile。
- 无最终验收 harness 全通过。
- 无发行重建、冻结后 manifest/buildId、安装/升级/回滚演练。
- 无上游 PR/发布或外部凭据轮换证据。

曾出现两条 unittest 因测试文件名错误显示 `Ran 0 tests`，另有一次模块参数误用；这些均未计入通过证据。后续不要用 `Ran 0 tests` 作为成功。

## 5. Finding 状态看板（保守口径）

| 范围 | 当前判断 |
|---|---|
| F1/F2/F4/F5/F15 | 主要安全边界已落地并有本地测试；F4 的一次性 bootstrap、standalone/真实宿主兼容仍未闭环。 |
| F3/F7 | 恢复、取消、上下文已接线并有聚焦测试；缺 kill -9、真实外部副作用和全平台证据。 |
| F6 | turn scene/configRev 已接通；需在全量回归中确认所有主调用与工具内模型调用口径。 |
| F8 | 后端真实异步 202、前端超时/成本/授权过滤和宿主轮询已做本地候选；需 acceptance 验证。 |
| F9/F16/F350 | 原生工具与身份/诊断字段已接通；真实 DSH 未运行。 |
| F10 | 后端 totals 和前端转换已做；Python 全量聚合性能未验证。 |
| F11 | unknown 15 分钟 TTL 解除永久阻塞；费用 reconcile 未完成。 |
| F12/F13 | Worker R1、停用吊销、服务端预算和有界并发已做；长期授权策略、自定义预算和真实压力仍待确认。 |
| F14 | scopeChoice、日志、前端过滤已修；完整宿主身份/启动链路仍需端到端验收。 |
| F17/F410 | 健康降级和日志已可见；不能宣称所有假回复或失败关闭路径已关闭。 |
| F18 | **未完成**：两套账本、恢复、金额、预算、旧记录迁移仍需统一设计与验证。 |
| F20/F21 | 默认风险、job budgetGroup 和停用生命周期已有本地修复与测试。 |
| P3-1 | 代码已加真实 draftEpoch，但当前 journey 失败；专项 stale-epoch 测试未写。 |
| P3-2 | 资源 opId/CAS 代码已写；专项并发/重试测试未写。 |
| P3-3 | **部分编辑**：handler 已传 platformAbsentProof，schema 未补，分支测试未写。 |
| P3-4 | LocalModelTester 已写；可用性、usage 入账和异常测试未写。 |
| P3-5/P3-6 | 成本隔离、R3 和 extracted-only 已写；专项负向测试未写。 |
| P3-7/P3-8/P3-9/P3-10/P3-11 | 本地补丁和聚焦测试已见；真实平台/宿主/压力验收未完成。 |
| B08 F30/F31/F32 | 未进入实际迁移修复；schema 演进、共享表、原子恢复、影子库/回滚均待做。 |
| B10 F470/F480/F481/P3-12 | 未完成；当前源码变化使旧发行产物失效，冻结前不要生成最终 manifest。 |
| B11 F460 等 | 文档/合规指针未系统落地。 |
| B12 F19/F100/F101/F102/F200/F201/F202/F220/F221/F222/F420/F440 等 | 大部分未处理；上游/外部事项保持开放。 |

如需逐条精确状态，回到原审计 53 条和已交付计划矩阵逐项勾选；不要把上表中的“本地候选”改成“已发行关闭”。

## 6. 建议的续接顺序

### 第一步：恢复当前可回归状态

1. 修 `test_journey.py` 的空章 draftEpoch 调用，并确认不是产品 CAS 缺陷。
2. 增加“draftEpoch 陈旧但 expectedVersionId 正确”专项测试；必要时用受控数据库状态构造，确保测试确实区分两道守卫。
3. 补 book schema v1 -> v2 升级测试，确认已有 chapters 默认 draft_epoch=0 且数据不丢。
4. 给 `publish.reconcile` schema 补 `platformAbsentProof: boolean`，增加 absent-proof 分支测试，并审查模型自报证明是否还需作者确认。
5. 删除 HTTP 合同测试末尾多余空行，使 `git diff --check` 通过。

### 第二步：补齐 B09 专项测试

- resource：相同 opId 重试返回原回执；不同内容复用冲突；expectedRevision 陈旧时拒绝；并发后者不能覆盖。
- model.test：可用模型不再 CapabilityUnavailable；不可用 provider/model 明确拒绝；工具内 usage 进入 UsageLedger；无 usage 进入 unknown 语义。
- cost.query：他书 bookId 被拒绝；当前书过滤生效。
- price/config：R3 且持久授权不能绕过逐次作者审批；设单价 0 必须产生作者审批。
- memory.add：confirmed/author 等被工具拒绝，extracted 正常。
- publish.reconcile：只有显式 absent proof 才进入 rejected，普通 unknown 仍 needs_reconciliation。

### 第三步：全量回归并处理连带破坏

先跑 Python 全套和 Node/Workbench，再跑 acceptance 与对抗集成。所有测试选择必须确认实际数量大于 0。

### 第四步：继续未完成批次

- B08 迁移/遗留数据：先做影子库、备份和故障注入，再改 schema/共享表。
- F18：设计统一账本端口、恢复与迁移证明，不只关联 op_id。
- B10/B11：代码冻结后再做 manifest、发行说明、文档与合规。
- B12：只改本仓最小 seam；上游源码、CI 和外部凭据分别留真实证据。

### 第五步：真实验收与发行

真实 DSH、Windows/macOS、kill -9、外部 reconcile、升级/回滚全部完成后，才冻结代码、重建 buildId/manifest 并跑 release gate。

## 7. 常用验证命令

```bash
cd /home/user/Doubao/chats/38458752761202946/dsh-chapter-whale

git status --short
git diff --check

PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -p 'test_domain.py' -t .
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -p 'test_journey.py' -t .
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -p 'test_api.py' -t .
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -p 'test_pr6_async_api.py' -t .
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -p 'test_pr6_*wave*.py' -t .
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -p 'test_*.py' -t .

npm --prefix packages/workbench run typecheck
npm --prefix packages/workbench run build
node --test test/agent-tool.test.mjs
node --test tests/workbench/node/http-contract.test.mjs
npm test

PYTHONPATH=backend python3 -B -X utf8 -m cw_app.acceptance --phase all
PYTHONPATH=backend python3 -B -X utf8 -m unittest integration.test_workbench_db_adversarial
```

注意：`test_pr6_*wave*.py` 的 glob 是否覆盖所有目标要在输出中核对；必要时逐文件运行，不要把 0 tests 当通过。acceptance 命令的准确参数若与本仓 CLI 不一致，以 `cw_app.acceptance --help` 和磁盘源码为准。

## 8. 风险与操作约束

- 全部劳动成果由 Draft PR 分支承载；接手时保留 7 个新测试和 `docs/pr6/` 材料，不要只挑产品代码。
- 不要为了让旧测试通过而恢复匿名 auth/session、R3 持久授权、默认 R3 HostPolicy、通用 `/api/v1` 写入或随机 clientMessageId。
- 不要把异步 202 改回同步 HTTP 来迎合旧审批测试；应通过 snapshot/SSE 观察审批。
- 不要把 unknown 费用清零，也不要把 TTL 释放描述成已结算。
- 不要修改/重排作者现有消息内容或发送 nonce。
- `submit_turn_async` 的 4-worker executor 和 `close(wait=True)` 需要关注 shutdown/积压语义；高并发和进程崩溃时尚未形成持久分布式队列保证。
- 成本 totals 当前 Python 全量聚合可能在大数据量下产生性能问题；优化时必须保持 totalsComplete/truncated 语义。
- 本地第三方源码补丁要记录为 local delta，上游事项仍需独立闭环。
- 在任何 commit 前查看完整 diff，确认没有环境产物、令牌、临时数据库或个人信息进入提交。

## 9. 可直接给下一位 Agent 的续接指令

```text
克隆 https://github.com/thus-zhou/dsh-chapter-whale.git，并切换到 Draft PR 的
fix/pr6-security-wave1 分支，在同一分支追加提交继续修复 PR6。

先读 docs/pr6/PR6-修复交接.md、docs/pr6/PR6-可执行修复计划.md 和
docs/pr6/audit/ 原始材料。当前 test_journey.py 两项失败，优先处理空章 draftEpoch=1
与新真实 CAS 的冲突，不放宽安全校验。补 publish.reconcile schema 的
platformAbsentProof 和 B09 专项测试。

之后按交接文档顺序跑全量回归，再继续 B08、F18、B10/B11/B12。
真实 DSH、Windows/macOS、kill -9、外部 reconcile、上游 PR 和凭据轮换没有证据，
不得标为完成。最终 manifest/buildId 只能在代码冻结后生成。
```

---

交接结论：当前已经有较大范围的真实代码修复和多层本地测试，但仍处于中间态。最紧迫的是 journey 回归和 B09 未完成编辑；最重大的后续缺口是迁移/双账本、真实平台验收、上游闭环与发行冻结。
</details>
