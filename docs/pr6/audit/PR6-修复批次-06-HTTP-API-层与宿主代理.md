# PR#6 修复批次 06 —— HTTP API 层与宿主代理（含 P0 F15）

**最高定级**：P0　|　**finding 条数**：3　|　**独占文件数**：3

---

## 0. 批次目标 / 独占文件 / 前置条件 / 完成后如何验证

### 0.1 批次目标

| 编号 | 定级 | 标题 |
|---|---|---|
| **F15** | P0 | F15 — 宿主代理把作者令牌与直写端点暴露给模型，绕过整套策略引擎 |
| **P3-10** | P3 | `authorToken()` 缓存永不清空：manager 重启轮换令牌后，403 重取仍返回缓存的旧令牌 → 代理永久 403 |
| **P3-11** | P3 | `clientMessageId` 每次调用新生成，宿主重试会产生重复回合 `makeAgentTool` |

### 0.2 本批次独占文件（**不得越界修改任何其它文件**）

- `backend/cw_adapters/api/server.py`
- `backend/cw_app/server.py`
- `index.js`

**越界后果**：修改上表之外的文件会与其它批次冲突，导致合并失败。跨批次需求一律写成 §5 的接口约定，由对方批次实现。

### 0.3 前置条件

无硬性前置条件，本批次可独立启动。

**建议波次**（总索引 §6.2）：第 1 波 = B01、B06；第 2 波 = B02、B03、B04、B05、B07、B09；第 3 波 = B08、B10、B11、B12。

### 0.4 完成后如何验证

**必须全部通过**：

```bash
npm test
node --test tests/workbench/node/*.test.mjs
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

#### P3-10〔P3〕`authorToken()` 缓存永不清空：manager 重启轮换令牌后，403 重取仍返回缓存的旧令牌 → 代理永久 403

**位置**：``index.js:1399-1418``

**问题**

`authorToken()` 缓存**永不清空**：manager 重启轮换令牌后，403 重取仍返回缓存的旧令牌 → 代理永久 403

**完整问题描述**

`index.js:1399-1418` 的 `authorToken()` 进程内缓存**永不清空**：manager 重启轮换令牌后，403 重取仍返回缓存的旧令牌 → **代理永久 403**。

**修复方向**

给 `authorToken()` 缓存加 TTL 或在 403 时清空重取，避免 manager 重启轮换令牌后代理永久 403。

**验收标准**

新增测试：manager 轮换令牌后，代理的首次 403 应触发重取并成功。

---

#### P3-11〔P3〕`clientMessageId` 每次调用新生成，宿主重试会产生重复回合

**位置**：``index.js` `makeAgentTool``

**问题**

`clientMessageId` 每次调用新生成，宿主重试会产生重复回合

**完整问题描述**

`index.js` 的 `makeAgentTool` 每次调用**新生成 `clientMessageId`** → 宿主重试会产生**重复回合**。

**修复方向**

把 `clientMessageId` 改为由调用方传入或按回合内容派生，使宿主重试幂等。

**验收标准**

新增测试：同一回合重试两次，断言只产生一个回合。

---

## 5. 与其它批次的接口约定

**规则**：接口约定只声明「对方需要满足什么行为」，**不要求对方改代码**。本批次**不得**修改下列文件。

| # | 对方文件 | 归属批次 | 约定内容 |
|---|---|---|---|
| 1 | `backend/cw_app/bootstrap.py` | B01 | F4 需 bootstrap.py:258-262 停止用服务端 nonce 覆盖客户端值、:467 从 DTO 移除 nonce → 由批次 01 实现 |
| 2 | `backend/cw_core/ports/host.py` | B01 | F5 需 HostPolicy 默认收紧 → 由批次 01 实现 |
| 3 | `backend/manager/agent_v1.py` | B04 | F5 需显式构造 HostPolicy → 由批次 04 实现 |
| 4 | `packages/workbench/src/transport.ts` | B07 | F8 需 transport.request 加 AbortSignal.timeout → 由批次 07 实现 |
| 5 | `packages/workbench/src/store.ts` | B07 | F8 需 pendingByBook 增加失败清理；F14 需 loadGrants 不再假定服务端按 bookId 过滤 → 由批次 07 实现 |

---

## 6. 冲突矩阵核验

本批次独占 **3** 个文件。已机械核验：**与其它 11 个批次的文件集合交集全部为空**（方法：把每个批次声明的 glob 展开到 `git -c core.quotePath=false ls-files` 的真实跟踪文件列表，两两求交集）。

完整矩阵见 `PR6-修复批次-00-总索引.md` §4。

---

**批次 06 文档完。**

> （注：部分内容由豆包 AI 生成）