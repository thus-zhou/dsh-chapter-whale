# PR#6 修复批次 04 —— DSH 宿主模型端口（F9/F16/F17/F350/F410 同模块组）

**最高定级**：P1　|　**finding 条数**：5　|　**独占文件数**：5

---

## 0. 批次目标 / 独占文件 / 前置条件 / 完成后如何验证

### 0.1 批次目标

| 编号 | 定级 | 标题 |
|---|---|---|
| **F9** | P1 | F9 — DSH 宿主路径无法发起任何工具调用（关键功能缺口） |
| **F16** | P2 | F16〔P2〕`agent_v1.py:33` 只转发 `request.messages`，丢弃其余全部字段 |
| **F17** | P2 | F17〔P2〕`manager/app.py` 静默回落 `FakeModel`，作者看到伪造回复 |
| **F350** | P2 | F350〔P2〕`GatewayModelPort` 未向网关传 `op_id` 与尝试身份，v1 开启后每次模型调用失败 |
| **F410** | P3 | ModelGateway 构造/导入失败被静默降级为静态桩，无日志/健康标记/降级提示 |

### 0.2 本批次独占文件（**不得越界修改任何其它文件**）

- `backend/cw_adapters/models/fake.py`
- `backend/cw_core/ports/model.py`
- `backend/integration/model_gateway.py`
- `backend/manager/agent_v1.py`
- `backend/manager/app.py`

**越界后果**：修改上表之外的文件会与其它批次冲突，导致合并失败。跨批次需求一律写成 §5 的接口约定，由对方批次实现。

### 0.3 前置条件

无硬性前置条件，本批次可独立启动。

**建议波次**（总索引 §6.2）：第 1 波 = B01、B06；第 2 波 = B02、B03、B04、B05、B07、B09；第 3 波 = B08、B10、B11、B12。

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

#### F9 — DSH 宿主路径无法发起任何工具调用（关键功能缺口）

**位置**：`backend/manager/agent_v1.py:17-41`（`GatewayModelPort`）

**证据**：`capabilities()` 声明 `toolMode="json_action"`，`stream()` 只 yield `text_delta` / `usage` / `final`；而 `loop` 只从 `tool_call_delta` 事件收集工具调用。全仓库仅 `agent_v1.py` 提到 `json_action`，**无任何实现**。

**后果**：挂在 manager app（真实 DSH 宿主）时，Agent **永远只能聊天**：工具、审批卡、任务、发布全部不可达。也就是说 PR#6 的六阶段能力在真实宿主里只落地了「对话」，而 PR 自述的实机证据缺口（真实 DSH 宿主未验证）正好掩盖了这一点。

**修复**：在 `GatewayModelPort` 侧实现 `json_action` 解析（把模型输出的 JSON action 转为 `tool_call_delta` 事件），或改为走支持原生 tool calling 的网关；补一条端到端测试（manager app + 假模型 → 必须产生一次工具调用与一次审批卡）。
---

#### F16〔P2〕`agent_v1.py:33` 只转发 `request.messages`，丢弃其余全部字段
**位置**：`backend/manager/agent_v1.py:33`
**丢弃字段**：`tools`、`effort`、`max_output_tokens`、`scene`、`logical_call_id`、`attempt_id`、`config_rev`
**证据**：`writing/service.py:59-61`、`novel/registry.py:52` 是被丢弃字段的真实生产者（q3-pr6-rest-03 证实），根因仍在 `agent_v1.py`
**影响**：宿主路径下模型请求丢失工具定义与预算/场景上下文 → 与 F9（工具调用丢失）同源
---

#### F17〔P2〕`manager/app.py` 静默回落 `FakeModel`，作者看到伪造回复
**位置**：`backend/manager/app.py:1367-1372`（外层 `:1377` 的 warning 只覆盖 mount 失败，不含网关构造失败）
**链路**：`app.py:1373 → agent_v1.py:52-53 → bootstrap.py:76 FakeModel([{"text":"当前构建未连接模型。"}])`
**核实**：静默吞掉确认成立（`:1371-1372` 无任何日志/健康标记）。开关大小写不一致（`app.py:1364` `.strip().lower()` vs `agent_v1.py:45` `.strip()`）文本存在，但 `enabled()` 全仓无生产调用方，**当前不可达**，未达准入
**相关**：F410（P3）是同一位置的降级标记缺失
---

#### F350〔P2〕`GatewayModelPort` 未向网关传 `op_id` 与尝试身份，v1 开启后每次模型调用失败
**位置**：`backend/manager/agent_v1.py:33,35` ↔ `backend/integration/model_gateway.py:199-200,229-245,278-298`；身份源 `backend/cw_core/ports/model.py:22-31`；装配 `backend/manager/app.py:1366-1374`
**后果**：`CW_AGENT_V1` 开启后每次模型调用以 `op_id_required` 失败；两套账本无法关联
**修正点**：当前 v1 路径因本条在预留前失败，既有账本不留行，**当前不构成双侧重复计费**；接通 op_id 后必须防双预留
**交叉**：F9 在网关边界内成立（`model_gateway.py` 及该分片 16 文件零 `json_action`/`tool_calls` 实现，`invoke`/`invoke_sync` 只返回纯文本 `str`）；F11/F18 核实——网关 usage 只写既有账本，不回传调用方，PR6 `model_attempts` 收不到有效 usage
---

#### F410〔P3〕ModelGateway 构造/导入失败被静默降级为静态桩，无日志/健康标记/降级提示

**位置**

`backend/manager/app.py:1367-1372`

**完整问题描述**

`backend/manager/app.py:1367-1372` 在 ModelGateway 构造/导入失败时**静默降级为静态桩**，`:1371-1372` 无任何日志/健康标记/降级提示；外层 `:1377` 的 warning 只覆盖 mount 失败，**不含网关构造失败**。链路：`app.py:1373 → agent_v1.py:52-53 → bootstrap.py:76 FakeModel([{"text":"当前构建未连接模型。"}])`。审计交叉：**F17 静默吞掉确认成立**；开关大小写不一致（`app.py:1364` `.strip().lower()` vs `agent_v1.py:45` `.strip()`）文本存在，但 `enabled()` 全仓无生产调用方，当前不可达。

**修复方向**

`backend/manager/app.py:1367-1372` 的降级分支加 `logger.warning(..., exc_info=True)`，并在 `app.state` 与 `/api/health` 暴露降级标记（如 `{"model_gateway": "degraded"}`）；同时统一开关大小写处理（`app.py:1364` `.strip().lower()` vs `agent_v1.py:45` `.strip()`）。

**验收标准**

新增测试：注入 ModelGateway 导入失败，断言 `/api/health` 返回降级标记且日志含 traceback。

---

## 5. 与其它批次的接口约定

**规则**：接口约定只声明「对方需要满足什么行为」，**不要求对方改代码**。本批次**不得**修改下列文件。

| # | 对方文件 | 归属批次 | 约定内容 |
|---|---|---|---|
| 1 | `backend/cw_app/bootstrap.py` | B01 | F17 链路终点 bootstrap.py:76 FakeModel([{"text":"当前构建未连接模型。"}])；本批次负责在 app.py 侧加日志与健康标记，bootstrap.py 侧不动 |
| 2 | `backend/cw_core/models/budget.py` | B03 | F11 需 unknown 态在结算时按 maxCny 兜底或超时自动释放 → 由批次 03 实现 |
| 3 | `backend/cw_core/models/ledger.py` | B03 | F18 需桥接既有 integration/costs.py 账本而非维护第二套 → 由批次 03 实现 |

---

## 6. 冲突矩阵核验

本批次独占 **5** 个文件。已机械核验：**与其它 11 个批次的文件集合交集全部为空**（方法：把每个批次声明的 glob 展开到 `git -c core.quotePath=false ls-files` 的真实跟踪文件列表，两两求交集）。

完整矩阵见 `PR6-修复批次-00-总索引.md` §4。

---

**批次 04 文档完。**

> （注：部分内容由豆包 AI 生成）