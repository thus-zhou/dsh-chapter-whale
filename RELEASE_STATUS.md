# 码章鲸验证与发布记录

## 0.8.6 已发布版本（2026-12-18）

[PR #11](https://github.com/thus-zhou/dsh-chapter-whale/pull/11) 已合并至 `main`（`17446f3`）并发布为 [v0.8.6](https://github.com/thus-zhou/dsh-chapter-whale/releases/tag/v0.8.6)，npm `latest` = `0.8.6`。

- **发行包**：`dsh-chapter-whale-0.8.6.tgz`，`11,008,784` 字节，SHA-256 `03002d85bb086b6a776aa1976b2cfca0569d259133e2dfd5829ba60d482ab8fb`；npm 公开包与 Release 附件逐字节一致；运行时清单 `buildId` `5d5aaa3903e48c0db32532384d5b8ae014f80dfd3bcf88a4ffa037b8c99617dc`（与 `runtime-download.json` 一致），`node scripts/check-release.mjs --local` 校验 1210 个文件。
- **CI**：[Source checks](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/50210744568)、[Distribution first start](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/50212802150)（Windows / macOS 安装首启）、[npm 发布](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/50213805922) 全部通过；Windows 真机 `verify-package.mjs` 隔离首启通过。

### 发布前验证

- **源码门禁**：发布提交前 PR #9 最新提交 `da2cb45` 的 24 项 CI 检查全部通过（Ubuntu / Windows / macOS 源码检查、Agent candidate、`macos-first-start`）；运行时清单 `buildId` 不变（`5d5aaa39…`，与 `runtime-download.json` 一致），仍复用 v0.7.0 固定运行时。
- **DSH 账号模型与思考过程（Windows 真机隔离环境，DeepSeek V4.1 Flash 官方渠道）**：「跟随 DSH」+ DeepSeek 不支持的「适中」强度两轮对话成功（0.8.5 下同组合整次失败）；思考内容实时增长、步骤实时显示，结束后折叠为「已思考 N 秒 · N 步」并可展开；复测分隔符与短思考显示修复，4 项全部通过。
- **界面第二轮实机截图**（1440×900，隔离 DSH web）：空闲 / 工作中 / 完成三态 0 页面报错；发现的 6 处界面问题已在 `5c7552b`、`da2cb45` 修复，修复后的版本只做了云端渲染与单元测试，未再上真机复拍。
- **写作质量**：真实模型 A/B 三轮（DeepSeek Flash / V4 Pro，小额度）；元叙述、精确数字、格言段指标改善，文笔整体仍不够自然，作者决定暂缓文风方向，精简写法模式保留为默认关闭的实验开关。
- **仍待外部验收**：真实番茄发布、真实付费账单对账、macOS 物理机钥匙串、订阅登录真实账号端到端（实验性）。

## 0.8.5 已发布版本（2026-12-09）

[PR #7](https://github.com/thus-zhou/dsh-chapter-whale/pull/7) 已合并至 `main`（`0156ec6`）并发布为 [v0.8.5](https://github.com/thus-zhou/dsh-chapter-whale/releases/tag/v0.8.5)。源码清单共 `3460` 项，`node scripts/check-release.mjs --local` 校验 1207 个文件（跳过 `2253` 个缺席 runtime 项），`buildId` 为 `b519c1f35032a6b49d2dad6d285416a47bb3ca83b6a36bbffa19af7a09628d17`。

- **发行包**：`dsh-chapter-whale-0.8.5.tgz`，`10,961,563` 字节，SHA-256 `e7ca3ac86d91ce4d65193002f14555efb133fa64fbba2571398b65a8a2a8c1f9`；Linux CI 环境与 Windows 真机分别打包逐字节一致，Windows 真机 `verify-package.mjs`（拉取 v0.7.0 运行时）通过。
- **CI**：[Source checks](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/48302875911)、[Distribution first start](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/48305247042)（Windows / macOS 安装首启）、[npm 发布](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/48305824611) 全部通过；npm `latest=0.8.5` 下载与 Release 附件逐字节一致。

### 发布前真机验收（2026-12-09）

- **Windows 真机接口实测**（隔离工作区，DeepSeek V4.1 Flash 官方渠道，约 ¥1.4）：建书、写章、审稿、四种回退与分支、正文编辑与选段 AI 改写、日更排期（不发布）、番茄预检、命令开关与花费上限；发现的 3 个 P1、3 个 P2 已修复并复测通过（`c35e806`、`770fe7b`）。
- **真实工作区原地升级**：0.8.0 时代的工作区完整备份后升级到 0.8.5，只读检查 102 章长书正常打开。
- **DSH 界面实测**：独立 DSH 环境（`dsh web`）+ 真实长书副本，1440 / 900 宽、深浅色、正文抽屉、选段工具条、设置各页，三轮复测后无页面报错（`0e03e7b`）。

### 0.8.5 候选阶段记录

本分支在 0.8.0 基础上引入 `backend/cw_core|cw_domain|cw_adapters|cw_migrate|cw_app`、`contracts/v1`、`packages/workbench/dist` 与 `packages/host-dsh/dist`，并彻底移除了第三方 `our-free-model`（OFM）免费渠道产物与运行时，将其余受管文件（含 `deploy/macos/requirements-macos.txt`）全部纳入受管清单：`buildId = 5cb35fc2ef6b02b067cb73d3e7537ad4017d2141246f18cdc601934d87ca55dd`，`node scripts/check-release.mjs --local` 校验 1203 个文件（清单共 3456 项；跳过 2253 个缺席 runtime 项）。

候选分支**未**创建 GitHub Release、未发布 npm，也未重建 Windows 轻量包运行时；安装包仍复用已发布的 v0.7.0 运行时。切换开关为 `CW_AGENT_V1=1`（后端挂载）与插件配置 `agentV1=true`（语义工具），关闭即回退旧入口。

- **候选 CI 门禁（提交 `71665cf`）**：`Agent candidate`（`48006572086`）与 `Source checks`（`48006566652` / `48006572006`，12/12 作业，含 Apple Silicon 与 Intel `macos-first-start`）均已全绿通过。
- **Windows 真机首启与真实 DSH 宿主隔离联调**：基于 `48006572086` 产出的候选包 `dsh-chapter-whale-0.8.0.tgz`（`11,210,290` B，SHA-256 `ba2d9cb0066731528b20b6070fe80dc44b0f5b317759be9994d04d87058ca64a`），`scripts/verify-package.mjs`（拉取 `v0.7.0` 运行时）、Windows DPAPI 探针及真实 `DeepSeek Harness 0.2.2-rc.3` 隔离 profile 宿主联调（9/9 项）均已通过；macOS 物理机、真实付费模型账单与真实番茄发布仍待外部环境验收。


## 0.8.0 已发布版本

[PR #4](https://github.com/thus-zhou/dsh-chapter-whale/pull/4) 已合并至 `main`（`ceba5d8`），严格作为 `0.8.0` 正式发布，功能和修复见 [更新日志](CHANGELOG.md)。源码清单包含 `1189` 个受管后端文件（完整清单共 `3442` 项），`buildId` 为 `283365ac73efbb2c08eebdf5871be17dc5f4cdaf71dce92289934e2909fe1fa4`。

- **干净源码门禁（`node scripts/check-release.mjs --local`）**：`1189` 个文件与清单一致，跳过 `2253` 个缺席 `runtime` 项，`buildId` 复算一致。
- **Node / 面板与宿主桥契约（`npm test`）**：共 `225` 项，`224 pass / 0 fail / 1 skipped`（Windows 11，POSIX-only 用例跳过）。
- **发行与文档回归（`node --test scripts/test-release-fix.mjs`）**：共 `8` 项，`7 pass / 0 fail / 1 skipped`。
- **后端集成层（`python -B -X utf8 -m unittest discover -s backend/integration -t backend`）**：共 `1721` 项，全部通过（`0 fail / 0 error / 24 skipped`）。
- **后端管理层（`python -B -X utf8 -m unittest discover -s backend/manager -t backend`）**：共 `290` 项，全部通过（`0 fail / 0 error / 1 skipped`）。
- **Windows 真机包首启与无头浏览器端到端冒烟**：`npm pack` + `scripts/verify-package.mjs` 验证 `v0.7.0` 固定运行时拉取与服务启停（`success: true`，`0` 错误）；本地无头 Chromium + `index.js` 代理 + FastAPI 管理服务全链路冒烟通过（`0` 页错、`0` 个 5xx）。

Windows 轻量包安装 `0.8.0` 的后端代码，并复用已发布的 [v0.7.0 固定 Python 与浏览器运行时](https://github.com/thus-zhou/dsh-chapter-whale/releases/tag/v0.7.0)。

## 0.7.5 历史版本

0.7.5 在 `feat/v0.7.5` 分支完成对 0.7.4 用户反馈 9 大问题的修复、界面四工作区收敛、免费渠道自愈与「最多 2 次自动审查转人工复核」闭环重构。逐项修复和回归证据见 [复测记录](docs/retest-0.7.5.md)，行为变更见 [更新日志](CHANGELOG.md)。

Windows 轻量插件复用 [v0.7.0 固定 Python 与浏览器运行时](https://github.com/thus-zhou/dsh-chapter-whale/releases/tag/v0.7.0)，始终从 0.7.5 插件包安装后端代码。代码包与运行时清单分别计算 SHA-256 与 `buildId` 校验。

## 2026-11-26 审计后离线验收规模

- **Node / 面板与宿主桥契约（`npm test`）**：共 125 项，`109 pass / 0 fail / 16 skipped`（Linux；Windows/macOS 条件用例跳过）。
- **后端集成层（`python -B -X utf8 -m unittest discover -s backend/integration -t backend`）**：共 `828` 项，全部通过（`0 fail / 0 error / 8 skipped`）。
- **后端管理层（`python -B -X utf8 -m unittest discover -s backend/manager -t backend`）**：共 `187` 项，全部通过（`0 fail / 0 error`）。
- **干净源码门禁（`node scripts/check-release.mjs --local`）**：1189 个文件通过，跳过 2253 个缺席 runtime 项，buildId `c083e97a720615efa8f0b9ce135de7b9e9675f45ca6509ff5e73ba3eaa4a50b2`。
- **完整包门禁（HEAD 源码 + 真实 v0.7.0 runtime）**：3442 个文件全部通过，`downloadRuntime()` 用真实归档字节复现成功。

> `--local` 的 1189 与完整包的 3442 不是同一个口径；前者不校验缺席的 runtime 项，不能单独证明运行时归档对齐。
> `buildId` 覆盖 `backend/` 与 `runtime/` 受管文件（3442 项），不包含 `client.js`、`index.js`、`managed-runtime.mjs` 等根入口；这些文件由客户端/宿主契约测试覆盖。

## 公开发布与 CI 验证状态

- **GitHub Release**：[v0.8.0](https://github.com/thus-zhou/dsh-chapter-whale/releases/tag/v0.8.0) 已发布并设为 `latest`（`dsh-chapter-whale-0.8.0.tgz`，`12,833,516` 字节，SHA-256 `23fb4e0ae91d8219df5141ec8f06231e9af29d961aafa48ef6ba69bbb965ae09`）。
- **npm 仓库**：[`dsh-chapter-whale@0.8.0`](https://www.npmjs.com/package/dsh-chapter-whale) 已由 [npm-publish 工作流 #47606924362](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47606924362) 发布为 `latest`，在线包校验与轻量归档逐字节一致。
- **跨平台源码门禁**：[Source checks #47605547072](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47605547072) 全部 10 项作业通过（Ubuntu / Windows / macOS × Node & Python 3.11/3.13 + `macos-first-start`）。
- **公开包首启验证**：[Distribution first start #47606665901](https://github.com/thus-zhou/dsh-chapter-whale/actions/runs/47606665901) 通过（Windows 完整包 + 轻量包在线拉取 `v0.7.0` 运行时、macOS 隔离 `.venv` 首启）。
- **插件市场同步**：自托管市场清单（`market/index.json`、`market/losebird-entry.json`、`market/catalog-entry.yml`）已更新至 `0.8.0`；社区目录 [awesome-dsh-plugin PR #18894](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin/pull/18894)（`0.7.5`）已合并，待提交 `0.8.0` 更新 PR。

## 未实测边界说明

- 模型接口与免费渠道服务探测/连接修复以离线测试夹具及本地路由测试验证，未使用真实外部账号凭证或消耗付费额度进行端到端真实生成，真实番茄/七猫写入及 macOS/Linux 物理机环境仍须按实际环境验收。
