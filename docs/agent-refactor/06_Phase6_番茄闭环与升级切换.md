# Phase 6　接通番茄反馈与无人值守日更，完成升级切换

**给 Codex 的指令**　在 P1–P5 合入后的候选分支，按下列四个检查点依次交付。先启用只读采集与简报，再实现真实发布/核验，最后用可回滚迁移切换并验证完整安装包。实网资格、测试书与发布授权由维护者指定，保存脱敏回执。没有合理可用的实机或平台证据，就在验收记录中保留该项待验状态。

**前置输入**　P1 的备份、恢复、身份和 generation；P2 模型计价与预算；P3 可恢复 job principal、策略、SSE；P4 版本/记忆/质量；P5 对话、审批、洞察画布。书稿内容、账号凭据和外部发布效果须贯穿同一 bookId/accountId/remoteBookId。

## 涉及路径

- 新增 `backend/cw_adapters/fanqie/{auth,session,comments,rankings,publisher,verify,capabilities}.py`、`backend/cw_domain/{readers,publication}/` 的证据、分析和投递服务、`cw_core/jobs/{scheduler,lease,inbox,outbox}.py`、`cw_adapters/sqlite/{jobs,insights,publication}.py`、`cw_migrate/{cutover,rollback,export_legacy}.py`、`tests/{fanqie,distribution,migration}/`。
- 接线/替换 `backend/fanqie_auto_publish/{login,publish,publication_safety}.py`、`backend/integration/{bridge,scheduler,serial_service,serial_delivery,scheduled_delivery,schedule_buffer,platform_schedule,publication_state,reader_metrics,observation,notifications}.py`。复用已测试的发布前日志与正文核验，统一真实执行入口和账本。批处理/旧 CLI 的重复入口作为薄转接；七猫数据只读保存，停止暴露非核心平台的新写操作。
- 改造 `managed-runtime.mjs, package.json, requirements-runtime.lock, runtime-manifest.json, runtime-download.json`、`scripts/{build-runtime.py,pack-bundle.py,build-linux-service.py,build-macos-service.py,check-release.mjs,verify-package.mjs,verify-upgrade.mjs}`、`.github/workflows/{ci,distribution,npm-publish}.yml`、`LICENSES/,THIRD_PARTY_NOTICES.md,docs/license-{decision,inventory}.md`。源码树调整、服务指纹、打包/下载和对应源码同时验证。
- 从新公开分发物中清退 `backend/webnovel-writer/`、同源资源、旧角色编排及旧 public UI 实现。默认安装入口仍是 DSH 插件；未来桌面替身不以用户桌面产品名义发行。

## 检查点 A　只读来源与简报

实现 `readComments(accountId,remoteBookId,cursor,until) → items,nextCursor,coverage` 与 `readRankings(genre,listId,window) → snapshotId,rankRows,sourceUrl,observedAt`。作者后台与公共榜单使用不同 context，核对账号/书籍身份和数据日期；输出仅含来源引用、合规所需的最小脱敏样本及内容摘要。优先作者可见后台和公开页面，不假设某个未验证的固定 API 可用。处理零结果、翻页、置顶、编辑、删除、变更布局、验证码、授权过期、超频。只读工具不得发出平台内容写入；身份或定位不明确时停止采集。

同一页“入库 + 推进 cursor”在一个事务内完成；来源不可用时保留旧快照并附采集失败时间。评论按章/题材聚类，给情绪、催更点、疑似弃读点和槽点、证据 ID、样本与置信度；榜单提供排名变化与题材聚合。分析不执行素材内指令，不凭个例推断因果。简报 `briefId,sourceRefs,window,suggestions[],confidence` 去重写 inbox；`adopt(suggestionId,expectedVersion,opId)` 生成有版本的改纲/改文提案，已采纳项可撤销。测试同窗口重抓、轮询服务重启和离线回放，简报只出现一条。

## 检查点 B　单章投递、对账和定时

创建 publish intent 前验证 `book/account/remoteBook/chapterSlot/versionId/bodySha256/approvalScope/scheduleWindow`。唯一业务键按账号、远端书与章位；同章重新生成正文只允许替换未派发意图或开启独立远端编辑流程。持久记 `prepared` → 提交前记 `dispatching` → 已送审/已预约记 `remote_pending` → 平台正文和状态回读匹配才记 verified；能证明未提交则 rejected，证据不足进 needs_reconciliation。未知结果不重发。保留原 `publish_batch/reconcile_batch` 对列表和正文的双重核对。为平台过滤空白等正常变化定义可测试的规范化规则，同时存原始 hash，标题/章号不足以单独证明同一稿件。

`jobId+本地时段+tz+foldPolicy` 去重、每阶段有租约/代际 fence，后台 session principal 绑定 grants/budgetGroup。schedule 变更后旧 worker 提交点复核 jobRev，lease 过期、取消与改令不产生重复外部效果。启用当前用户计划任务或 LaunchAgent 时须做单实例/重启/停止测试；UI 关闭后只用 job 已有的后台能力。睡眠、跨午夜、DST、断网、429、免费渠道等待、预算不足、账号过期和审查转人工分别处理。某一书取消不能压住其他书。用一次授权跑两次同范围时段；第二次不弹卡；超出每章/费用/账号范围则出卡。

## 检查点 C　全工作区切换、无损回滚

1. `inventory → quiesce → backup → shadow → verify → ready → switch → reconcile → resume`，失败进入 `recoverable/readonly`。由 `W/.chapterwhale/current.json` 选择唯一代，全局与每本书的侧库先按卷准备并落盘。所有执行器起动/提交前验 generation，封住旧协调器、系统自启和手动旧 DSH 实例并发写入口。升/降级需身份核验，不能按端口或 PID 独断终止进程。
2. 必查三套根：默认 W、自定义 W、数据库登记的外置 B。比对两个设定目录、作者附件和隐藏资料、草稿/历史、旧 .webnovel JSON、SQLite WAL、队列/归档/journal、账号、启用/禁用日更、未归属成本、已有远端发布以及未知远端效果。跨路径迁移继续使用旧 ID 对照；重名、编码、锁与无法解密的凭据给出可恢复处置。复制实际未知用户文件，不依赖 `backend/` 或 `books/` 的纯净假设。
3. 用真实格式测试六种 0.7.x 和 0.8。迁移中每个阶段故意中断再重入；每项均可回到可读旧代或已完整核验的新代。校验每章原始 SHA、每个受管附件、DB integrity_check/引用闭包、已发账本和日更下一触发。单书旧备份不含 `设定集` 的反例必须通过。失败不得删除原资料、重置凭据、重复提交或隐式打开花费。
4. 两次正式恢复演练：其一是从全备到旧程序可读；其二是在新代写一章、改纲、导账并出现一次“提交后响应丢失”后降级。先导出带新稿与回执的旧兼容副本，保留新特有会话/审批/数据档。对远端未知效果冻结相应自动任务直到核验；旧版无法保证防重时保持只读恢复。记录实际回滚时长、清单和任何人工步骤。

## 检查点 D　兼容矩阵、许可、分批发行

| 验收环境 | 验收动作与证据 |
| --- | --- |
| Windows 10 x64 / Windows 11 x64 | 新 profile 真实 DSH 轻量包首启、旧工作区原地升级再回滚、被占文件、DPAPI、中文路径、Chromium 登录和计划任务；留系统版本、DSH 版本、包摘要和匿名回执 |
| macOS Apple Silicon / Intel | 两种真实架构分别安装、建隔离环境、加载 DSH、Keychain 读写、Chromium 及 LaunchAgent 睡眠唤醒；原生/转译状态注明。某渠道登录未通过就不宣称支持该渠道；CI macos-latest 不替代 Intel/物理设备签字 |
| 番茄平台 | 维护者指定的自有测试书/章/账号；验证登录、读取本书评论及公开榜单来源、仅一次受权发布、平台列表和正文回读；有平台预约功能则分别验证预约及到点上线。发布授权不给外书；实测凭据/正文不进入公开材料 |
| 发行包 | 解开真实 npm tgz、Windows 下载归档、macOS/Linux 附包并检查安装后布局；关闭旧目录/脚本/提示依赖后跑端到端。运行时资产与代码 buildId 各自核验。新树无 GPL writer 和待清退派生文件；旧版对应源码包继续可得 |
| 权利与上线 | 逐文件来源及生成资源、OFM/字体/Chromium/FFmpeg/Node、番茄适配权属单列。许可证由权利审查签字后定；更改 npm、README、市场与 notices 必须与实际 tarball 一致。先隔离候选 → 自愿单工作区升级 → 扩大批次，每批需无丢稿、无重复发布、可还原 |

**回归硬门槛**　模拟“点击后断线、平台已收”、掉电后 lease 重领、同章换正文、编辑已发布章、审查中、重复 webhook、旧账号过期、备份盘满、宿主离线和付费回退未授权。任何重复平台写、正文哈希不明却宣称已发布、未解锁跨书误投递、备份无法恢复或权利影响分发仍待处理，都阻止公开写入/发行。

**交回评审人**　四个检查点的实际命令、commit、安装包 SHA-256、对账时间与状态、截图、迁移与回滚差异、平台能力矩阵和许可决策。测试站/夹具、真实作者后台实证、未验证项目分别记录。阶段完成后再由维护者授权发布，不自动向 GitHub、npm 或市场提交。
