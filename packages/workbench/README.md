# @chapterwhale/workbench

码章鲸 Phase 5 对话工作台：React 18 + TypeScript，esbuild 打成单一 ESM 产物。DSH 插件与离线桌面宿主加载**同一份** `dist/workbench.js`，不维护第二套页面或状态。

## 构建

```bash
cd packages/workbench
npm install --registry=https://registry.npmjs.org
npm run typecheck
npm run build
```

产物：

- `dist/workbench.js`（ESM，内置 React/React DOM，外部依赖为空）
- `dist/workbench.css`（随 JS 一起输出，由宿主 `<link>` 或 `ensureWorkbenchStyles` 加载）

## 挂载

```ts
import { mountWorkbench, FakeTransport } from './dist/workbench.js';

const handle = mountWorkbench(el, transport, {
  initialBookId: 'book-a',
  authorChannelName: 'author',
  cssHref: '/packages/workbench/dist/workbench.css',
});

handle.store.getState();
handle.unmount();
```

- `el` 必须有可测宽度和高度；布局按 **面板容器** 宽度（ResizeObserver）切三档：≥960 双栏、600–959 单槽切换、<600 单列全屏画布子视图。根节点 `min-width/min-height: 0`，对话与画布独立滚动，输入框在 grid 最后一行。
- 同一元素重复 `mountWorkbench` 返回同一 handle；`unmount()` 释放订阅、React 根和样式属性。
- 导出还包括 `WorkbenchStore`、`reducer`、`initialState`、`HttpTransport`、`FakeTransport`、`layoutModeFor` 及全部 v1 DTO 类型。

## 视觉基线（0.8 Liquid Glass）

样式对齐 0.8 的 `assets/atelier-native.css`：极光底 + 磨砂玻璃、金色品牌强调、蓝色状态色、26/17/12 px 圆角、编辑衬线正文；布局仍只由容器宽度 `data-layout` 决定。

```ts
mountWorkbench(el, transport, { theme: 'light', palette: 'frost' });
// theme: 'dark' | 'light'（默认 dark；frost 默认 light）
// palette: 'aurora'（星曜极光）| 'jade'（墨玉暖金）| 'frost'（冰霜极简）
```

宿主可在挂载后修改 `el.dataset.wbTheme` / `el.dataset.wbPalette` 做外观切换；组件不保存用户外观偏好。

## 传输契约

`WorkbenchTransport`（`src/transport.ts`）是唯一服务端依赖：

```ts
createSession, listBooks, submitTurn, controlRun, decideApproval,
getSnapshot, subscribeEvents, getCapabilities, getCosts,
upsertPrice, listGrants, revokeGrant, optional commitChapter
```

- 错误统一为 v1 envelope `{code,message,retryable,details,opId}`，实现方抛 `WorkbenchApiError`。
- SSE 使用 `fetch` + `ReadableStream`，`Last-Event-ID` 续读；持久事件 `seq` 单调，`message.delta` 只作为可丢弃增量。`resync_required` 时按快照 `asOfSeq` 原子重建再续读。
- `FakeTransport` 从宿主提供的 `FakeWorld` 脚本化事件日志运行，不内置作者数据、路径或密钥。它按 `sessionId+clientMessageId` 去重；`attemptModelDecision` 永远因缺少作者通道令牌被拒绝。

## 状态规则

- 域：`ProjectSession`、`MessageTimeline`、`ActiveRun`、`PendingApproval`、`Canvas`、`LocalDraft`。
- 乐观消息带 `clientMessageId`，ack 与事件重放按它合并；卡片主键 `messageId+opId`。
- 每个草稿带 `bookId`，切书只渲染当前书草稿；异步回包携带发起时的 `bookId/sessionId/generation`，旧代次在 reducer 入口丢弃。
- 自动开画布只在同书、当前会话、画布未 dirty/未 pinned 时发生；否则出现“查看新结果”。

## 两种宿主

### DSH

`packages/host-dsh` 提供 `mountForContext(ctx, el, transport)`（Cordis effect 生命周期，引用计数防重复挂载）、`createDshTransport`（HTTP/SSE + 作者通道）与 `AuthorApprovalChannel`。审批挑战令牌只存在于宿主进程；UI 通过 `transport.decideApproval` 消费，模型路径没有实例可用。

### 离线桌面替身

```bash
node packages/host-desktop-contract/server.mjs
# http://127.0.0.1:4173/packages/host-desktop-contract/index.html
```

`packages/host-desktop-contract` 只做测试宿主：加载 `packages/workbench/dist`，用 `FakeTransport` + `fixture.js`（合成书稿）暴露 `window.__workbenchHost` 钩子。它不是产品网站。

## 验收

```bash
PLAYWRIGHT_BROWSERS_PATH=/home/ubuntu/.cache/ms-playwright \
/home/ubuntu/venvs/dsh/bin/python tests/workbench/run.py

node --test tests/workbench/node/core.test.mjs tests/workbench/node/host-dsh.test.mjs
```

报告与截图写入 `tests/workbench/artifacts/`。
