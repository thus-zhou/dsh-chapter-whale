# Phase 1　建立内核边界，先证明老书能恢复

**给 Codex 的指令**　人工批准后，只实施本阶段。以 `dsh-chapter-whale` 正式基线 `v0.8.0` 开始，在独立开发分支和临时工作区工作。新增候选接口、迁移预演命令和测试，运行原有正常入口的回归。交付 PR 与测试证据，不安装到作者正在使用的 profile。后续阶段读取本阶段的基线报告、契约和恢复演练结果。

**目标与前置**　前置为总方案人工签字。完成能在 DSH 替身和无宿主 CLI 启动的组合根，确立一书一身份、统一信封、版本化组件和恢复工具。该阶段在新目录和影子副本上工作。实际工作区切换归 P6。

## 文件与职责

| 处理 | 路径与内容 |
| --- | --- |
| 新增 | `contracts/v1/{agent.schema.json,errors.json,fixtures/}`，从[评审 schema](契约/agent-v1.schema.json)提取并纳入版本控制；同步[跨阶段命令及状态协议](契约/跨阶段接口与验收协议.md)，区分逻辑字段与数据库列，生成 TS/Python 校验器或双实现契约测试 |
| 新增 | `backend/cw_core/runtime/{registry.py,context.py}`、`ports/{clock.py,store.py,host.py}`、`backend/cw_app/bootstrap.py`，实现服务声明、能力探测、生命周期和逆序释放 |
| 新增 | `backend/cw_migrate/{__main__.py,discover.py,inventory.py,backup.py,shadow.py,verify.py,restore.py}`、`backend/cw_adapters/workspace/locator.py`、`tests/migration/`，稳定 ID、盘点和隔离恢复 |
| 改造 | `managed-runtime.mjs`、`index.js` 增加 opt-in 候选握手及版本识别；同步 `scripts/check-release.mjs`、清单构建与服务身份计算，建立隔离候选的受管代码树，确保新 Python 包随包安装且参与完整性校验。P2–P5 每新增一个运行目录都要过候选包首启；`backend/manager/app.py` 可挂载只读 /api/v1/capabilities。在真实写路径启用前保留原入口 |
| 兼容基线 | `backend/integration/{bridge,scheduler,transaction_journal,workbench_db,chapter_versions,secret_store}.py`、`backend/fanqie_auto_publish/publication_safety.py`、`backend/manager/upgrade.py`；记录旧接口特征。旧项目 backup/legacy export 只作参考，不能代替全工作区备份 |
| 废弃范围 | 移除“以 books 目录推断全部作品”“用旧路径哈希当永久 ID”在新代码中的使用；已发布模块此阶段继续服务 |

## 实施顺序与契约

1. 锁定读本与兼容行为。记录当前 HEAD 相对 `ceba5d8` 的差异并保留已有变更。工作区根从运行配置解析，补测环境覆盖、外部登记书、两个平台默认根。为旧目录获取 `legacyProjectId→bookId` 映射；同书多条别名需要卷/文件身份与作者映射证据，同名/同 hash 内容不足以合并。回归黑盒入口包括 DSH 插件加载、管理端 `/api/health`、加书/登记书、旧日更查询、成本和发布预览。
2. 实现 `PluginSpec(id,version,apiMajor,requires,optional,provides,platforms)`；`register/start/stop` 有显式依赖、冲突检查、拓扑启动、部分失败清理和测试 Clock。Core/Domain 禁止导入 DSH/HTTP/浏览器/进程环境。capabilities 回应 `contractMajor,buildId,workspaceId,generation,available,unavailableReasons`，诊断去除私有路径和密钥。独立 CLI 与 DSH 替身须同样工作。
3. 提供 `python -B -m cw_migrate inventory|backup|shadow|verify|restore-drill`，从 backend 模块根启动。每个子命令都显式接收 `--workspace`；涉及写入的命令还需 `--destination` 指向非源且可核验的独立目录。库存读取不得触发旧模块导入时的建库/首启。返回 JSON `{migrationId,fromFingerprint,manifestHash,state,bookResults,unresolved,excludedByReason}`。一旦涉及真实源备份则通过旧 coordinator 的升级互斥/停写屏障；开发与 CI 用独立夹具。
4. 备份范围 = 全部登记书 + books 实体 + 调度/清单引用根 + workspace 用户数据。包括隐藏文件、设定集与设定、正文/大纲、注册库和 WAL、费用、账号、OFM、全局/逐章投递回执和旧 .publication。区分受管代码和用户混放数据。无权读、循环链接、卷丢失、损坏关键库、空间不足、活跃远端提交等分别给 reason。清单记录长度/摘要/可恢复权限；未知用户文件保留。SQLite backup API + integrity_check；外部编辑须二次确认指纹。恢复产物不能包含可执行的活动旧任务。
5. 建立 staging 全局 `workspace.sqlite3`、逐书 `book.sqlite3` 与 objects、迁移 journal，每阶段写 checkpoint。真实 cutover 命令留 P6；本阶段只验证同卷原子指针在两个临时 generation 间切换/恢复的协议。定义单一活动 generation 与 worker fencing。维护者必须能单独从备份恢复，不依赖新数据库中未提交的转换映射。
6. 建六个旧 tag 格式夹具和一个 0.8 夹具。各 tag 通过其数据格式/序列化器或脱敏夹具证据产出，再断言形式与来源，避免只给同一假样本改版本号。覆盖缺失可选字段、零修订、同名书、外置书、UTF-8 BOM/CRLF、两种设定目录、仍在 WAL 的记录、旧回执与新增 0.8 草稿、批注和提交事务。

## 验收与停止条件

- **自动验收**：配置缺可选服务时能启动；重复工具 ID、依赖环/不兼容 major 被拒；故障插件所开资源释放。扫描/备份/演练前后对源目录做全量摘要，字节一致。在无活跃写者的 WAL 夹具上恢复到独立目录，已提交行、外键、正文和两类设定逐项一致；源/目标同目录或相互嵌套须拒绝。短路注入在复制一半、逐书已完成、全局指针前后，二次运行不能重复导入。
- **实机验收**：Windows x64 和 macOS 分别做 DSH 旧入口与候选握手，使用自定义中文空格目录及外置作品；同一用户的可访问备份可读回，恢复目录仅对预期用户可读。实机记录 OS、架构、commit、路径类型及差异计数，日志只留匿名标识。最终四类物理系统覆盖在 P6 补齐。
- **交付**：契约、旧数据字段表、机器可读 manifest、恢复演练清单、core 依赖反向导入检测，以及 P2 可复用的假宿主与 bookId fixture。源文件遗漏、在途远端写被误归为未发、旧书被改动或任一关键库不可恢复时停止进入下一阶段。撤下候选挂载即可回旧入口。
