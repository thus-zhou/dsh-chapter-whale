# PR#6 修复批次 02 —— Agent 循环、上下文与崩溃恢复

**最高定级**：P1　|　**finding 条数**：4　|　**独占文件数**：4

---

## 0. 批次目标 / 独占文件 / 前置条件 / 完成后如何验证

### 0.1 批次目标

| 编号 | 定级 | 标题 |
|---|---|---|
| **F3** | P1 | F3 — 崩溃恢复缺口：dispatching 状态无法恢复 + 模型调用永久占用预算 |
| **F6** | P2 | F6 — 场景路由未接入循环，成本报表按 scene 分组失真 |
| **F7** | P2 | F7 — `ContextBuilder` 只回放最近 30 条消息，且不标注不可信素材 |
| **F20** | P2 | F20〔P2〕loop 用两个不同的 `logical_call_id` 记账与请求，账本去重键从不生效 |

### 0.2 本批次独占文件（**不得越界修改任何其它文件**）

- `backend/cw_core/agent/context.py`
- `backend/cw_core/agent/loop.py`
- `backend/cw_core/agent/steps.py`
- `backend/cw_core/models/routing.py`

**越界后果**：修改上表之外的文件会与其它批次冲突，导致合并失败。跨批次需求一律写成 §5 的接口约定，由对方批次实现。

### 0.3 前置条件

无硬性前置条件，本批次可独立启动。

**建议波次**（总索引 §6.2）：第 1 波 = B01、B06；第 2 波 = B02、B03、B04、B05、B07、B09；第 3 波 = B08、B10、B11、B12。

### 0.4 完成后如何验证

**必须全部通过**：

```bash
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -t .
PYTHONPATH=backend python3 -B -X utf8 -m unittest integration.test_workbench_db_adversarial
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

#### F6 — 场景路由未接入循环，成本报表按 scene 分组失真

**位置**：`backend/cw_core/agent/loop.py:207`（恒 `self._route("general")`）、`backend/cw_core/models/routing.py`（`resolve_effort` 的 `book_scene` / `requested` 参数无人传）

**后果**：`ledger` 记账的 `scene` 全为 `general`；P2 阶段的「按场景选模型/算力」能力实际未生效，成本报表按 scene 分组无意义。

**修复**：`loop` 从会话/书上下文推导 `book_scene` 并传入 `resolve_effort`；补一条断言 scene 落库的测试。
---

#### F7 — `ContextBuilder` 只回放最近 30 条消息，且不标注不可信素材

**位置**：`backend/cw_core/agent/context.py`

**证据**：只回放最近 30 条消息（各截 4000 字符）；`books` 参数未使用；未标注不可信素材来源。与方案 §4.1.3（上下文需带来源标记与截断策略）不符。

**后果**：长会话早期约束丢失；导入的外部素材与作者原话在提示词中无区分，提示注入面扩大（与 F15 的令牌泄露叠加风险更高）。

**修复**：实现方案 §4.1.3 的来源标注与分层截断；`books` 参数接入书内事实/大纲摘要。
---

#### F20〔P2〕loop 用两个不同的 `logical_call_id` 记账与请求，账本去重键从不生效
**位置**：`backend/cw_core/agent/loop.py:212` 与 `:226` 是**两次独立的 `new_id("lc")`**，账本与模型端口拿到两个不同 `logical_call_id`，且 `ordinal` 恒为 1 → `backend/cw_core/sqlite/schema.py:202` 的 `UNIQUE (logical_call_id, ordinal)` **永不生效**；`backend/cw_core/models/metered.py:55` 同样 `new_id("lc"), ordinal=1`
**后果**：方案不变量 ⑤ 的去重实际未实现；崩溃重放会插入第二条 attempt + 第二条 budget_reservations；跨系统对账无关联键（这是 F16/F18「两套账本无法对账」的**第二个独立根因**）
---

## 5. 与其它批次的接口约定

**规则**：接口约定只声明「对方需要满足什么行为」，**不要求对方改代码**。本批次**不得**修改下列文件。

| # | 对方文件 | 归属批次 | 约定内容 |
|---|---|---|---|
| 1 | `backend/cw_app/bootstrap.py` | B01 | F3 需 resume_run/run_queued 入口先调 loop.recover() → 由批次 01 实现 |
| 2 | `backend/cw_core/models/ledger.py` | B03 | F3 需启动时调 ledger.recover_interrupted → 由批次 03 实现 |
| 3 | `backend/cw_core/models/budget.py` | B03 | F3 需崩溃中的模型调用释放预算预留 → 由批次 03 实现 |
| 4 | `backend/cw_adapters/sqlite/schema.py` | B03 | F20 的 UNIQUE(logical_call_id, ordinal) 约束已存在，本批次只需让 loop 侧传入稳定 id → 无需改 schema |
| 5 | `backend/cw_core/models/metered.py` | B03 | F20 需 metered.py:55 的 new_id("lc") 改用同一 logical_call_id → 由批次 03 实现 |

---

## 6. 冲突矩阵核验

本批次独占 **4** 个文件。已机械核验：**与其它 11 个批次的文件集合交集全部为空**（方法：把每个批次声明的 glob 展开到 `git -c core.quotePath=false ls-files` 的真实跟踪文件列表，两两求交集）。

完整矩阵见 `PR6-修复批次-00-总索引.md` §4。

---

**批次 02 文档完。**

> （注：部分内容由豆包 AI 生成）