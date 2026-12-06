# Phase 2　统一模型配置、思考强度和费用账本

**给 Codex 的指令**　基于已通过 P1 的候选分支，实现可直接通过 API 和最小作者表单验证的模型/价格/用量闭环。先复现“有绑定、无报价”的两个缺陷，保存失败样例，再接入调用归因、回退与费用核对。仅用临时工作区和专用测试供应商。后面的 Agent Loop 只能经本阶段 ModelPort 访问模型。

**前置输入**　P1 的 BookId、capabilities、schema fixtures 与配置 revision。旧成本事件、DSH 宿主 token 计数契约、provider binding 和价目双源见[审计 A03](证据/代码审计与复验.md)。本阶段改造代码，不承诺历史无证据费用能补成实扣。

## 涉及路径

| 处理 | 路径 |
| --- | --- |
| 新增核心 | `backend/cw_core/models/{profiles,routing,pricing,ledger,budget}.py`、`ports/{model,secrets}.py`；模型能力、价目选择、不可变 attempt 和对账规则 |
| 新增适配 | `backend/cw_adapters/models/{host_dsh,openai_compatible,free_channel,usage_normalize}.py`、`secrets/{dpapi,keychain}.py`、`sqlite/model_ledger.py`、`api/model_routes.py`、`backend/cw_migrate/model_config.py` |
| 改造 | `dsh-model-bridge.mjs` 的模型枚举/流协议、`backend/manager/provider_api.py` 与 `app.py` 的成本定价路由；旧 `client.js::PricingPage,CostsPage` 及独立 Web 的价格入口临时适配同一 PriceBook。P5 替换这两套展示 |
| 保留并提取 | `backend/integration/{model_gateway,model_roles,provider_client,providers,reasoning,costs,fallback_budget,resource_policy,free_channels,free_pool,ofm_runtime,secret_store}.py` 里的隐私与预算、计数和密钥约束。对旧模型服务调用使用兼容适配，P4 负责切断上游依赖 |
| 废弃 | 新业务写入 SQLite 全局 rates 与 ai_config 供应商 pricing 两套权威价目的行为。旧价只读导入；旧 PUT 若能唯一映射则转发新服务，URL+model 对应多个 provider 时返回 409 并列候选 |

## 核心接口与实施任务

1. `ModelPort.list/capabilities/stream(request,cancel)`，事件 `text_delta/tool_call_delta/usage/final/error`。一次请求持有 `logicalCallId,attemptId,bookId?,chapterId?,scene,providerId,modelId,requestedEffort,effectiveEffort`。宿主适配器对齐原桥的工具碎片、终止、截断和尾部 usage；响应只有工具调用时也算有效。新自配适配器独立实现标准协议，禁止 import 上游 AIService。DSH 只传公开模型 ID 和作用域令牌，不导出账号凭据。
2. 配置实体及模型能力见[字段规范](契约/agent-v1.schema.json)。实现 `config.propose/apply` CAS、脱敏差异、opId、连接测试、旧配置快照回退。受信表单录入凭据，DPAPI/Keychain 保存，其他组件只拿 secretRef；老 ACL 模式读入后可迁移。允许无新增密钥的 DSH host 绑定。模型、域、隐私等级变更重核授权，免费渠道等登录而不无限重试。
3. 路由按本轮 > 书内场景 > 全局场景 > 全局默认，auto 推断；outline/reader_analysis/trend_analysis/climax_edit 偏高，draft 中，proofread 低。每个实际模型映射 high/medium/low/off 等支持集。显式强度不支持返回带选项的错误，auto 可降级并说明；重试换模型需重新核对预算、隐私和能力。兼容读取 A→outline，B→draft，C→revision，D→quality，E 的创作/执行偏好仅在适合的任务引用，外部写入授权不能由 E 的模型绑定推导。
4. `PriceBook.upsert(providerId,modelId,expectedRev,rate,opId)` 允许直接新增未出现过的 modelId；`resolve(binding,startedUtc)` 只返回一组 effective price 和汇率快照。单价填 decimal 字符串，百万 Token，币种 CNY/USD；显式零、未知及继承缓存价区分。两位小数不作为输入精度限制。创建、更新、结束某条价目（无报价）均可撤回到新 revision。过期配置不能覆盖作者刚刚修改的价格。
5. 每次真实 dispatch 前记 reservation、attempt 和 snapshot，工具调用、规划、分析、润色、embedding、测试与回退都遵守统一入口。中断后会计状态仍可能 unknown_charge；先记未知，等 providerRequestId/账单，不盲重试。保留同 attempt 的原始计数摘要，拒绝负数和矛盾字段，支持只有单侧计数。DSH 分拆输入只加一次，其他协议按各自语义归一，cache miss 不能据此证明 cache creation。
6. `PriceBook.rate(usage,priceId) → {chargeKind,amount?,currency,missing[]}`。记录 billed/rated/estimated/unknown。账单导入先 preview，按 provider+invoice+line 幂等；只有唯一匹配的 attempt 才升级实扣证据。一个账单行跨多次且无分摊依据时计“待归属实扣”，不强摊章节。负向退款用独立方向与原账单行关联，保留原值。报告分列账单实扣、仍未对账的报价/估算及未知笔数，原币与折算可追溯。
7. `GET /api/v1/costs` 按书/章节/半开 UTC 边界及用户 tz 过滤，分页加索引。测试用大账本插入 100,000 个 attempt，在指定测试机报告首屏 P95、峰值内存、查询计划与 issue；目标为筛选窗口 P95 ≤500 ms，不拉全库 JSON。前端价格表由模型目录与价目做并集，允许手动新增行及设置汇率，成功后显示真实保存/补算数量。

## 可复算验收

| 场景 | 预期结果 |
| --- | --- |
| 空价库 + 已绑定模型 | 手动表单和对话提案都可写第一行；保存后新请求能取到相同 priceId。迁移供应商与普通新供应商各跑一次。两个供应商同名模型数字不互串 |
| 800 未缓存、100 缓存读、100 缓存写、200 输出含 50 思考；费率 2/0.5/4/8 | 得 CNY 0.00365。账单实扣 0.00350 后主汇总实扣 0.00350，保留价格差 0.00015；同一账单导两次金额不增 |
| 重试、尾帧、缺价、币种 | 两次真实请求两条 attempt；重复相同结束帧只结一次；单侧 usage 或缺价不得显示 0 元实扣。无汇率 USD 保留原币不合并。有效期交界、当地午夜与退款按约定处理 |
| 手动与对话同时改配置 | 一个成功、另一个 409，显示 diff；对话、日志、崩溃报告和模型 prompt 中无原始 key。失效等待的免费渠道不自动用付费端点 |
| 实机 | DSH 已有模型、一个可控兼容接口、一个适用的免费渠道分别验证发现/连接/短调用；保留脱敏 usage 与供应商账单证据。分别检查 Win DPAPI 和 macOS Keychain 写读、锁定/拒绝状态。若无法获取供应商实扣证据，只验收对应计价能力并登记缺口 |

**退出与回退**　提交端到端价格回归、schema 契约、包内无泄密抽查、账单证明或明确缺项，以及 P3 可复用的 deterministic fake provider。未达门槛时关闭新模型路由，保存新价目和账单，旧配置及历史费用库保持可恢复。禁止为过关把估算改标为实扣。
