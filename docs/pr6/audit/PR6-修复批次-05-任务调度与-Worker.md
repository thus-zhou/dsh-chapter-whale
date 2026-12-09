# PR#6 修复批次 05 —— 任务调度与 Worker

**最高定级**：P2　|　**finding 条数**：3　|　**独占文件数**：2

---

## 0. 批次目标 / 独占文件 / 前置条件 / 完成后如何验证

### 0.1 批次目标

| 编号 | 定级 | 标题 |
|---|---|---|
| **F12** | P2 | F12 — 任务授权的 `riskCeiling` 默认值不一致 + 授权永不过期 |
| **F13** | P2 | F13 — `jobs.create` 的 `budgetGroup` 可被模型抬高预算上限 |
| **P3-9** | P3 | `_run_slot` 同步占用 jobs 线程，长任务会饿死其它任务 |

### 0.2 本批次独占文件（**不得越界修改任何其它文件**）

- `backend/cw_app/worker.py`
- `backend/cw_core/jobs/scheduler.py`

**越界后果**：修改上表之外的文件会与其它批次冲突，导致合并失败。跨批次需求一律写成 §5 的接口约定，由对方批次实现。

### 0.3 前置条件

无硬性前置条件，本批次可独立启动。

**建议波次**（总索引 §6.2）：第 1 波 = B01、B06；第 2 波 = B02、B03、B04、B05、B07、B09；第 3 波 = B08、B10、B11、B12。

### 0.4 完成后如何验证

**必须全部通过**：

```bash
PYTHONPATH=backend python3 -B -X utf8 -m unittest discover -s tests -t .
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

#### F12 — 任务授权的 `riskCeiling` 默认值不一致 + 授权永不过期

**位置**：`backend/cw_app/worker.py:63-91`（`_materialize_grants` 默认 riskCeiling **2**）、`backend/cw_core/jobs/scheduler.py:101-146`（`JobStore.create` 校验默认 **1**）

**后果**：未显式写 `risk` 的任务，其授权会被物化成 R2（外部传输与模型调用），超出创建时的校验默认值；任务授权**无过期时间**，任务停用后 grant 仍留在库中。

**修复**：统一默认值（建议取 1）；grant 绑定 `job_id` 并在任务停用/删除时级联吊销。
---

#### F13 — `jobs.create` 的 `budgetGroup` 可被模型抬高预算上限

**位置**：`backend/cw_core/jobs/scheduler.py`（`budgetGroup` 若是 JSON 对象字符串会被原样解析为预算）、`backend/cw_app/worker.py:93-108`（`_budget_for` 的默认上限只对具名组生效）

**后果**：模型可自行抬高任务预算上限，绕过作者设定的成本边界。

**修复**：`budgetGroup` 只接受字符串标识；预算数值只能由作者侧配置写入。
---

#### P3-9〔P3〕`_run_slot` 同步占用 jobs 线程，长任务会饿死其它任务

**位置**：``cw_app/worker.py:110-154``

**问题**

`_run_slot` 同步占用 jobs 线程，长任务会饿死其它任务

**完整问题描述**

`_run_slot`（`cw_app/worker.py:110-154`）**同步占用 jobs 线程** → 长任务会饿死其它任务。

**修复方向**

把 `_run_slot`（`cw_app/worker.py:110-154`）改为线程池/异步执行，避免同步占用 jobs 线程。

**验收标准**

新增测试：提交一个长任务与一个短任务，断言短任务不被饿死。

---

## 5. 与其它批次的接口约定

**规则**：接口约定只声明「对方需要满足什么行为」，**不要求对方改代码**。本批次**不得**修改下列文件。

| # | 对方文件 | 归属批次 | 约定内容 |
|---|---|---|---|
| 1 | `backend/cw_core/models/budget.py` | B03 | F11 需 budget.settle_attempt 的 unknown 态可释放 → 由批次 03 实现 |
| 2 | `backend/manager/agent_v1.py` | B04 | F11 需网关 usage 回填 → 由批次 04 实现 |

---

## 6. 冲突矩阵核验

本批次独占 **2** 个文件。已机械核验：**与其它 11 个批次的文件集合交集全部为空**（方法：把每个批次声明的 glob 展开到 `git -c core.quotePath=false ls-files` 的真实跟踪文件列表，两两求交集）。

完整矩阵见 `PR6-修复批次-00-总索引.md` §4。

---

**批次 05 文档完。**

> （注：部分内容由豆包 AI 生成）