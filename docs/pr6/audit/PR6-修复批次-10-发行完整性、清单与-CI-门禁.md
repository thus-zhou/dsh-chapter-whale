# PR#6 修复批次 10 —— 发行完整性、清单与 CI 门禁

**最高定级**：P1　|　**finding 条数**：10　|　**独占文件数**：23

---

## 0. 批次目标 / 独占文件 / 前置条件 / 完成后如何验证

### 0.1 批次目标

| 编号 | 定级 | 标题 |
|---|---|---|
| **F100** | P3 | `ofm-source-lock.json` 未纳入 3 个随包 LICENSE（`LICENSE`、`vendor/channel-pack/LICENSE` |
| **F420** | P3 | 新分发的 `cw_*` 代码树未纳入 release 身份摘要与快路径完整性校验（摘要两端与快路径 spot 校验均只覆盖 `manager`/`integra |
| **F460** | P3 | 根入口客户端、桥接器与生成源不纳入 manifest sha256 覆盖，手写 UI 区段无发布摘要 |
| **F470** | P3 | TSV 基线索引生成器不在仓内、未记录快照 commit，陈旧 blob/行号无法在仓内重建或校验 |
| **F480** | P3 | PR6 新增宿主桥 `packages/host-dsh/dist/index.js` 未纳入 manifest 哈希与安装后完整性校验（与 `packages |
| **F481** | P3 | macOS 托管依赖未锁版本与哈希（4 包无上限、全文件无 `--hash`），与 Windows 锁定运行时口径不对称 |
| **P3-12** | P3 | `push: branches: [main]` 使非 main 分支推送不再跑 CI（PR 仍有 CI，影响可控） |
| **F19-本仓部分** | P1 | F19 的本仓可做缓解（门禁断言 + 外部锚点） |
| **F101-本仓部分** | P1 | F101 的本仓可做缓解（宽模式集凭据门禁） |
| **F102-本仓部分** | P3 | F102 的本仓可做缓解（固化 lanEnabled=false） |

### 0.2 本批次独占文件（**不得越界修改任何其它文件**）

- `.github/workflows/ci.yml`
- `RELEASE_STATUS.md`
- `assets/atelier-base.css`
- `assets/atelier-native.css`
- `assets/fonts/manrope.woff2`
- `assets/fonts/notosanssc.woff2`
- `assets/fonts/notoserifsc.woff2`
- `backend/integration/ofm_runtime.py`
- `backend/integration/ofm_service.mjs`
- `backend/vendor/ofm-source-lock.json`
- `client.js`
- `deploy/macos/requirements-macos.txt`
- `docs/agent-refactor/证据/版本基线全文件索引.tsv`
- `dsh-model-bridge.mjs`
- `managed-runtime.mjs`
- `packages/host-dsh/dist/index.js`
- `runtime-manifest.json`
- `scripts/build-client-ui.py`
- `scripts/build-runtime.py`
- `scripts/check-release.mjs`
- `scripts/pack-bundle.py`
- `scripts/shared/workbench-core.js`
- `scripts/verify-package.mjs`

**越界后果**：修改上表之外的文件会与其它批次冲突，导致合并失败。跨批次需求一律写成 §5 的接口约定，由对方批次实现。

### 0.3 前置条件

无硬性前置条件，本批次可独立启动。

**建议波次**（总索引 §6.2）：第 1 波 = B01、B06；第 2 波 = B02、B03、B04、B05、B07、B09；第 3 波 = B08、B10、B11、B12。

### 0.4 完成后如何验证

**必须全部通过**：

```bash
node scripts/check-release.mjs --local
npm test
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

#### F100〔P3〕`ofm-source-lock.json` 未纳入 3 个随包 LICENSE（`LICENSE`、`vendor/channel-pack/LICENSE`、`vendor/dsh-std/LICENSE`），`verify_source()` 只校验 `files` 内 93 项 → 非代码分发物完整性脱离锁定

**位置**

`backend/vendor/ofm-source-lock.json`；`backend/integration/ofm_runtime.py:verify_source()`

**完整问题描述**

`backend/vendor/ofm-source-lock.json` 的 `files` 只有 93 项，**未纳入 3 个随包 LICENSE**（`LICENSE`、`vendor/channel-pack/LICENSE`、`vendor/dsh-std/LICENSE`）→ `backend/integration/ofm_runtime.py:verify_source()` 只校验 `files` 内 93 项，**非代码分发物的完整性脱离锁定**。审计已确认：channel-pack 目录 3 个文件仅 wasm 被锁定，`LICENSE` 未被锁定（观察项 O11）。

**修复方向**

把 3 个 LICENSE（`LICENSE`、`vendor/channel-pack/LICENSE`、`vendor/dsh-std/LICENSE`）加入 `backend/vendor/ofm-source-lock.json` 的 `files` 并记录 sha256；`backend/integration/ofm_runtime.py:verify_source()` 随之覆盖。

**验收标准**

`verify_source()` 对 96 项（93 + 3）全部通过；新增测试：篡改任一 LICENSE 后 `verify_source()` 必须失败。

---

#### F420〔P3〕新分发的 `cw_*` 代码树未纳入 release 身份摘要与快路径完整性校验（摘要两端与快路径 spot 校验均只覆盖 `manager`/`integration`）

**位置**

`managed-runtime.mjs:237-238,17-30,368,461`；`backend/manager/runtime_health.py:12-17`；对照 `index.js:589-591`

**完整问题描述**

`managed-runtime.mjs:237-238,17-30,368,461` 的 release 身份摘要两端与快路径 spot 校验**均只覆盖 `manager`/`integration`**，**不含 `cw_core`/`cw_domain`/`cw_adapters`/`cw_migrate`/`cw_app`** → 仅触及 `cw_*` 的陈旧/损坏状态不会触发升级守卫。`backend/manager/runtime_health.py:12-17` 同样只覆盖 manager/integration。对照 `index.js:589-591`。**fresh install 全量校验与 manifest 覆盖已核实正常**（93 个 vendor 文件哈希与磁盘/manifest 三方复核一致，0 缺失 0 不符）。**与 F19 同属完整性家族但根因不同**：F19 是产物无源，F420 是新代码树未被完整性守卫覆盖；二者叠加使 `cw_*` 既无源可审、也无运行时完整性保护。

**修复方向**

把 `managed-runtime.mjs:237-238,17-30,368,461` 的 release 身份摘要与快路径 spot 校验范围从 `manager`/`integration` 扩展到 `cw_core`/`cw_domain`/`cw_adapters`/`cw_migrate`/`cw_app`；`backend/manager/runtime_health.py:12-17` 同步扩展（该文件归 B04，见 §5）。

**验收标准**

`check-release.mjs --local` 通过；新增测试：篡改 `cw_core` 下任一文件后，快路径校验必须报不一致。

---

#### F460〔P3〕根入口客户端、桥接器与生成源不纳入 manifest sha256 覆盖，手写 UI 区段无发布摘要

**位置**

`client.js`、`dsh-model-bridge.mjs`、`scripts/build-client-ui.py`、`scripts/shared/workbench-core.js`、`assets/atelier-*.css`、`assets/fonts/*.woff2`；对照 `check-release.mjs:157-168,236-248,465-547,267-269`、`build-runtime.py:117-119`、`pack-bundle.py:58-113`、`verify-package.mjs:76-113`

**完整问题描述**

`client.js`（15,175 行）区段判定：1–24 手写；**25–1193 注入 WORKBENCH CORE**（与 `scripts/shared/workbench-core.js` 归一化后**逐字节相等，已独立复算=True**）；1194–1294 手写；**1295–2417 注入 ATELIER_CSS**（按 D-08 规则复算**逐字节相等=True**）；2418–15175 手写。**manifest 覆盖缺口完整清单**：`client.js`、`dsh-model-bridge.mjs`、`index.js`、`managed-runtime.mjs`、生成脚本、core 源、CSS/字体源**均 ABSENT 于 `manifest.files`** → `check-release.mjs:236-248` 的 sha256 循环不覆盖。现有守卫仅：load-point 存在性 / pack allow-list / D-08 块级复算 / D-15 体积上限 / 暂存前重算。**注入内核的 shipped 字节经 manifest 内 static 副本间接覆盖；手写 UI 与桥接器字节无任何发布摘要，`verify-package.mjs` 也不复核。** 注入确定性来自本地源、不读作者/远端；D-08 只证明内嵌块 == 本地源，**源自身无摘要**。凭据面：宽模式复扫 21 文件**无硬编码云凭据/私钥/secret**；令牌仅模块内存 + `x-novel-helper-token` 头，不入 localStorage/URL/body/日志。

**修复方向**

把 `client.js`、`dsh-model-bridge.mjs`、`index.js`、`managed-runtime.mjs`、`scripts/build-client-ui.py`、`scripts/shared/workbench-core.js`、`assets/atelier-*.css`、`assets/fonts/*.woff2` 纳入 `runtime-manifest.json.files` 的 sha256 覆盖；`verify-package.mjs:76-113` 增加对这些文件的复核。**注意**：`index.js` 归 B06，本批次不得修改它，只能把它加入 manifest 覆盖（manifest 是本批次独占文件）。

**验收标准**

`check-release.mjs --local` 通过且 manifest 条目数增加；新增测试：篡改 `client.js` 手写区段后，`verify-package.mjs` 必须报不一致。

---

#### F470〔P3〕TSV 基线索引生成器不在仓内、未记录快照 commit，陈旧 blob/行号无法在仓内重建或校验

**位置**

`docs/agent-refactor/证据/版本基线全文件索引.tsv`（1,445 行）

**完整问题描述**

`docs/agent-refactor/证据/版本基线全文件索引.tsv`（1,445 行）的**生成器不在仓内、未记录快照 commit** → 陈旧 blob/行号无法在仓内重建或校验（供应链可追溯性）。

**修复方向**

把 `docs/agent-refactor/证据/版本基线全文件索引.tsv` 的生成脚本提交进仓，并在 TSV 或脚本中记录 `snapshotCommit`；把该 TSV 纳入 `check-release.mjs` 校验。

**验收标准**

`check-release.mjs --local` 通过；新增测试：删除生成脚本或 `snapshotCommit` 后门禁必须失败。

---

#### F480〔P3〕PR6 新增宿主桥 `packages/host-dsh/dist/index.js` 未纳入 manifest 哈希与安装后完整性校验（与 `packages/workbench/dist` 口径不一致）

**位置**

`packages/host-dsh/dist/index.js`；`runtime-manifest.json.files`；`managed-runtime.mjs:159-174,368,461`；`check-release.mjs:163-168`

**完整问题描述**

PR6 新增的宿主桥产物 `packages/host-dsh/dist/index.js` **未纳入 `runtime-manifest.json.files` 的 sha256 覆盖**，也未纳入安装后完整性校验（`managed-runtime.mjs:159-174,368,461`、`check-release.mjs:163-168`）—— **与 `packages/workbench/dist` 的口径不一致**（后者已被覆盖）。

**修复方向**

把 `packages/host-dsh/dist/index.js` 加入 `runtime-manifest.json.files`；`managed-runtime.mjs:159-174,368,461` 与 `check-release.mjs:163-168` 增加对它的安装后完整性校验，与 `packages/workbench/dist` 口径对齐。

**验收标准**

`check-release.mjs --local` 通过；新增测试：篡改该文件后安装后校验必须报不一致。

---

#### F481〔P3〕macOS 托管依赖未锁版本与哈希（4 包无上限、全文件无 `--hash`），与 Windows 锁定运行时口径不对称

**位置**

`deploy/macos/requirements-macos.txt:2-13`；`managed-runtime.mjs:394,407`；对照 `requirements-runtime.lock`

**完整问题描述**

`deploy/macos/requirements-macos.txt:2-13` 的 4 个包**无版本上限、全文件无 `--hash`**，与 Windows 锁定运行时（`requirements-runtime.lock` 35 包精确版本 + sha256）**口径不对称** → 新鲜安装可解析未复核的新版本。`managed-runtime.mjs:394,407` 是消费侧。

**修复方向**

给 `deploy/macos/requirements-macos.txt:2-13` 的 4 个包加版本上限并生成 `--hash` 锁定（参照 `requirements-runtime.lock` 的 35 包精确版本 + sha256 口径）；`managed-runtime.mjs:394,407` 消费侧同步。

**验收标准**

`pip install --require-hashes -r deploy/macos/requirements-macos.txt` 在干净环境成功；且与 Windows 运行时口径一致。

---

#### P3-12〔P3〕`push: branches: [main]` 使非 main 分支推送不再跑 CI（PR 仍有 CI，影响可控）

**位置**：``.github/workflows/ci.yml``

**问题**

`push: branches: [main]` 使非 main 分支推送不再跑 CI（PR 仍有 CI，影响可控）

**完整问题描述**

`.github/workflows/ci.yml` 的 `push: branches: [main]` 使**非 main 分支推送不再跑 CI**（PR 仍有 CI，影响可控）。**审计另发现更严重的 CI 缺口**：后端 discover 只覆盖 `backend/integration` + `backend/manager`（`ci.yml:49,51`）；`npm test` 只跑 `test/*.test.mjs`（`ci.yml:27`）；7 个顶层 `tests/*.py` 不被 `ci.yml` 执行，只在 `agent-candidate.yml:36` 的单个 ubuntu 任务跑，**多 OS 门不覆盖**；顶层 `tests/` 与 `tests/workbench/node` 不在 `ci.yml` → **CI 拦不住 F3/F9/F11/F12/F13 及账本回归**。

**修复方向**

把 `ci.yml` 的 `push: branches: [main]` 改为覆盖所有分支（或至少 `feat/**`）；并把顶层 `tests/` 与 `tests/workbench/node` 纳入 `ci.yml`；后端 discover 从 `backend/integration` + `backend/manager` 扩展到 `cw_*` 全树。

**验收标准**

`ci.yml` 在非 main 分支推送时触发；7 个顶层 `tests/*.py` 与 `tests/workbench/node` 在 CI 中执行。

---

#### F19-本仓部分

**性质**：该 finding 的**核心在本仓不可修**（见总索引 §5），本条目只覆盖本仓可做的缓解部分。

**修复方向**

在 `scripts/check-release.mjs` 增加两条 error 级断言：①每个 `packages/standalone/**` 与 `backend/manager/static/ofm-channel-card.js` 必须能在 `ofm-source-lock.json` 或 `THIRD_PARTY_NOTICES.md` 找到「来源+版本+hash」条目；②`local_patches` 非空时必须存在对应 `.patch` 文件。
- 对 `runtime-manifest.json` 的 `buildId` 做外部签名（cosign/GPG）或写入 CI 不可变记录 —— 当前门禁全仓 grep `signature|gpg|publicKey|cosign|sigstore|attestation` **零命中**，无任何外部锚点。
- 对照样板：`check-release.mjs:544` 已强制 `backend/manager/static/workbench-core.js` 与 `scripts/shared/workbench-core.js` 逐字节一致 —— 这是**有源可核验**的正确做法，可作为扩展模板。

**验收标准**

`check-release.mjs --local` 在补齐 `.patch` 与来源条目后通过；新增测试：删除任一 `.patch` 文件后门禁必须失败；`buildId` 签名可由独立公钥验证。

---

#### F101-本仓部分

**性质**：该 finding 的**核心在本仓不可修**（见总索引 §5），本条目只覆盖本仓可做的缓解部分。

**修复方向**

在 `scripts/check-release.mjs` 增加**宽模式集凭据门禁**，模式集至少覆盖：`accessKeyId`、`accessKeySecret`、`access_key`、`secret_key`、`appId`、`app_id`、`client_secret`、`client_id`、`refresh_token`、`bearer`、`sk-`、`ak-`、`password`、`passwd`、`private_key`、`BEGIN .*PRIVATE KEY`。
- 在 `ofm-source-lock.json` 的 `local_patches` 中明确列出「已移除 XFYun/Loomy 内嵌 AK/SK」。
- 在 `THIRD_PARTY_NOTICES.md` / `RELEASE_STATUS.md` 记录该泄露与上游轮换状态。

**验收标准**

分发清单内任一文件匹配宽凭据模式集即 error（当前 `business.mjs` 必然触发，故本断言在修复前会失败 —— 这是预期行为，用于证明门禁有效）。

---

#### F102-本仓部分

**性质**：该 finding 的**核心在本仓不可修**（见总索引 §5），本条目只覆盖本仓可做的缓解部分。

**修复方向**

`backend/integration/ofm_service.mjs` 启动后固化 `standaloneLanEnabled=false` 且不可经 manager UI 改写；**或**把 `ofm-source-lock.json` 的 `local_patches` 文案改为「默认禁用（可由本地管理员开启）」使安全承诺与实现一致。
- 在 `check-release.mjs` 增加断言，验证 `ofm_service.mjs` 传入的 `lanEnabled` 恒为 false。

**验收标准**

新增测试：`ofm_service.mjs` 启动后尝试经 manager UI 开启 LAN 必须失败；`check-release.mjs` 断言生效。

---

## 5. 与其它批次的接口约定

**规则**：接口约定只声明「对方需要满足什么行为」，**不要求对方改代码**。本批次**不得**修改下列文件。

| # | 对方文件 | 归属批次 | 约定内容 |
|---|---|---|---|
| 1 | `backend/manager/runtime_health.py` | （未认领） | F420 需 runtime_health.py:12-17 的快路径 spot 校验扩展到 cw_* 树 → 由批次 04 实现（本批次只改 managed-runtime.mjs 侧摘要范围） |
| 2 | `backend/manager/app.py` | B04 | F420 需 app.py 侧健康检查暴露 cw_* 完整性 → 由批次 04 实现 |

---

## 6. 冲突矩阵核验

本批次独占 **23** 个文件。已机械核验：**与其它 11 个批次的文件集合交集全部为空**（方法：把每个批次声明的 glob 展开到 `git -c core.quotePath=false ls-files` 的真实跟踪文件列表，两两求交集）。

完整矩阵见 `PR6-修复批次-00-总索引.md` §4。

---

**批次 10 文档完。**

> （注：部分内容由豆包 AI 生成）