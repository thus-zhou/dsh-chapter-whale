# Phase 3　搭建可恢复的 Agent Loop、通用工具与持续授权

**给 Codex 的指令**　在 P1 契约和 P2 模型端口上打通第一条动态闭环。让同一个模型看到工具返回值并能改变下一步；实现文件、文档、搜索、浏览器和本地脚本的真实适配器。以临时作品目录、公开静态测试页、无害脚本和隔离凭据验收。只实现本阶段，番茄专用发布和正式写作技能留给后续阶段。

**前置输入**　P1 的注册表、BookId/WorkspaceId、测试宿主；P2 的模型能力协商、请求快照和预算。对照旧 `agent_hub.route` 在未注入 planner 时可返回空节点、`index.js` 原通用 path 工具和作者审批通道；保留旧接口在兼容模式下的拒绝语义。

## 文件与职责

- 新增 `backend/cw_core/agent/{loop,steps,context,controls}.py`、`policy/{engine,grants,approvals}.py`、`sessions/{journal,projection}.py`、`ports/{tool,policy,session,search,browser}.py`，所有外部调用经接口注入。
- 新增 `backend/cw_adapters/{os_tools,documents,web}/`、`sqlite/{session_store,grant_store,step_store}.py`、`api/{turns,events,approvals}.py`，以及 `tests/agent/` 的回放、授权和崩溃用例。TXT/DOCX 解析器需在 Windows 固定 Python 和两种 Mac Python 中可分发。
- 改造 `index.js,dsh-model-bridge.mjs` 及 `packages/host-dsh/src/{mount,author-channel,web}.ts`，以语义入口取代新业务的 path/post；迁移 `agent_room.py,concurrent_engine.py,lock_manager.py` 可复用的事件序、租约、短锁与撤销逻辑。每个 run 只由一处实际执行。
- 废弃对新会话“根据命令名/模板推导整条执行图”和“模型填 confirm 即视作授权”的任何新代码路径。旧桥实际还要求宿主 approval；本轮要把既有保护保留下来。

## 核心契约

~~~text
submitTurn(sessionId,clientMessageId,text,attachmentRefs,expectedSessionRev) → runId
choose(context,toolSpecs,modelSnapshot) → final | calls[]
authorize(subject,resolvedCall,grantStore,hostPolicy) → allow | ask(card) | deny(reason)
execute(call,opId,leaseFence,cancellation) → resultRef | deferred | uncertain
observe(resultRef,newState) → next model decision or final
control(runId,opId,expectedRev,pause|resume|cancel|amend) → runRev
~~~

`Run/Step/ToolCall` 引用稳定书、会话、工具版本和操作摘要。SQL 事务内写 step 与 tool.intent，提交后派发；输出进可信结果存储，模型观察的是脱敏摘要和授权范围内所需文本。SSE 事件可断线回补。同一网络请求再次提交从 opId 返回旧结果，变更参数返回冲突。只读并行、写提交短锁、模型等待不持有正文锁。租约带 fence，过期 worker 回来不得落地。已经对外派发但结果未知的调用由工具专用 reconcile，不能让第二 worker 自动再写。

**授权规则**。R0 已许可本地只读。R1 本地写。R2 对外传输、模型额外开支、平台写入。R3 Shell/系统范围写/凭据和重要配置。先解析实际文件、目标域、账号和命令，再取宿主策略、工作区规则、工具默认策略的交集。明确拒绝覆盖允许；其余规则匹配 tool ID、参数、书/账号、时段、预算和触发方式。允许“仅这次”“此目录/作品的同类操作”“仅该定时任务”，支持永久或到期/次数限制，随时撤销。按工具族授权保存当时展开的工具 ID 列表，新插件不能继承旧通配授权。直达 API、卡片、计划任务及重放使用同一裁决。作者批准由受信界面签名/回环绑定，nonce 一次性消费；模型或后台网页不能伪造卡片决定。[Grant 与 ToolCall 字段](契约/agent-v1.schema.json)

## 通用工具最低交付面

| 工具与实际行为 | 验收用例 |
| --- | --- |
| `fs.list/read/stat/mkdir/write/copy/move/trash` | 作品内以及作者挑选的外部目录可读写；跨卷复制核对 SHA 后完成移动。路径校验针对真实解析目的地，符号链接和 junction 单测，删除走可恢复区。写同一受管正文时经 BookStore CAS 或返回占用 |
| `doc.import/export` | TXT 支持 BOM、UTF-8 和作者选择的旧编码；模糊编码先预览。DOCX 导入段落、标题、换行与表格文本，导出标准 DOCX；未支持的批注/嵌入对象/样式列入提示，原件保留。读入压缩体积、展开体积和页/段数有界。实测 Word 或 LibreOffice 打开导出的中文长篇 |
| `web.search/fetch` | 优先探测 DSH web 能力；无宿主服务时开内置 Chromium 搜索/读取公开来源；显式配置时可切换 Tavily/博查等。结果均含标题、来源、采集时间、简短摘要；查无或受限返回可诊断空结果。外域 redirect 重做 scope 核对，私有用户资料不作自动搜索词 |
| `browser.open/read/interact` | 每任务使用受控 BrowserPort 与隔离 context；公共读、站内已登录读和有副作用交互分级，目标域改变重新授权。番茄写动作只能委派专用工具；会话数据按身份分区 |
| `os.run_script/os.shell` | 支持 Windows PowerShell/批准的解释器和 macOS shell，结构化 argv、cwd、超时、输出截断/脱敏、取消清理进程树。任务授权包含审核过的脚本 hash 或命令模板、批准范围及运行身份，脚本更新后原授权过期。任意命令必须如实展示同一 OS 用户的实际权限。若不能可靠限制已授权文件/网络边界，部署受限 worker 或独立系统身份；不可把 cwd、黑名单或环境过滤当沙箱。默认无人值守脚本使用隔离 worker，不可读取作者专用发布 profile 或系统凭据 |
| `model.list/test,config.propose/apply,price.upsert,cost.query` | 经 P2 服务；模型可以解释和提出配置/令牌需求，secret 由受保护输入通道录入。测试费用归属、费率 revision、撤销和真实回执均可查 |

## 验收与退出

1. 让作者说“整理这两个素材文件，缺题材资料就搜索，写出大纲草案”。准备资料已足与缺资料两个受控情境，模型分别直接生成提案、先查网页后生成提案；使用同一条自然语言输入，工具轨迹不同且均可回放。再验证一个支持原生 tool_calls 的真实模型和一个仅支持 JSON 的测试模型。达到 16 轮/32 调用或连续两次同参无进展时可控结束。
2. 首次出现写入授权卡；作者给 B 书某目录持续授权，同类动作 10 次卡数仍为 1。换书、换账号、换根、脚本字节改变、过期、撤销、计数抢占、插件升级增加新工具均不能继承不匹配授权。无宿主权限不得后台替代。测试中的真实 Shell 仅对隔离目录做无害读写；作者可取消剩余工作。
3. 假钟模拟模型返回前/本地写后/外部 dispatch 后断电、用户中途改令、前台关闭与重启。只读安全回放，本地写一次，远端未知入对账；旧会话事件不流入新书。日志含 run/step/op/call 可追踪，不出现 key、Cookie 或未授权文件正文。
4. Windows 与 Mac 跑真实 DOCX 往返、中文路径、shell 非零退出/超时、隔离 Chromium 可读页面、宿主联网发现与无宿主浏览器降级。若某宿主版本没有搜索能力，回执须真实显示用了哪种结果来源。未验证的 OS 权限隔离或可复现越权阻止默认开启对应工具。
5. 提交接口文档、工具清单、已运行样例轨迹、授权规则和故障注入结果。可回退到旧会话入口，但新会话与授权日志保留只读；旧程序不继承新的高风险 grant。
