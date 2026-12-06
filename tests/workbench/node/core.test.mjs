/**
 * 纯状态机测试：不依赖浏览器，直接验证 reducer 的去重、旧回包拒收、
 * 草稿分书与画布抢占规则。构建产物与 DSH 使用同一份代码。
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  initialState,
  reducer,
  EMPTY_CAPABILITIES,
} from '../../../packages/workbench/dist/workbench.js';

const session = {
  sessionId: 'sess-1',
  scope: 'book',
  bookId: 'book-1',
  label: '测试',
  sessionRev: 1,
};
const meta = { sessionId: 'sess-1', bookId: 'book-1', generation: 1 };

function baseState() {
  let state = initialState('ws-1');
  state = reducer(state, {
    type: 'BOOKS_LOADED',
    books: [
      { bookId: 'book-1', title: '书一', updatedAt: '', chapterCount: 1, legacyAlias: null },
      { bookId: 'book-2', title: '书二', updatedAt: '', chapterCount: 1, legacyAlias: null },
    ],
    capabilities: EMPTY_CAPABILITIES,
  });
  state = reducer(state, { type: 'BOOK_ACTIVATED', bookId: 'book-1', session, generation: 1 });
  state = reducer(state, { type: 'SESSION_ACTIVATED', session });
  return state;
}

function message(overrides) {
  return {
    messageId: 'm-1',
    clientMessageId: null,
    role: 'assistant',
    text: '',
    seq: 1,
    createdAt: '2026-01-01T00:00:00Z',
    status: 'completed',
    opId: null,
    cards: [],
    ...overrides,
  };
}

function event(seq, type, payload, overrides = {}) {
  return {
    kind: 'persisted',
    seq,
    eventId: `e-${seq}`,
    sessionId: 'sess-1',
    bookId: 'book-1',
    runId: null,
    opId: null,
    occurredAt: '2026-01-01T00:00:00Z',
    type,
    payload,
    ...overrides,
  };
}

test('乐观消息在 ack 与事件重放后只保留一条', () => {
  let state = baseState();
  const optimistic = message({
    messageId: 'local:client-1',
    clientMessageId: 'client-1',
    role: 'user',
    text: '写第18章',
    status: 'pending',
  });
  state = reducer(state, { type: 'OPTIMISTIC', message: optimistic, meta });
  assert.equal(state.timeline.messages.length, 1);

  state = reducer(state, {
    type: 'TURN_ACK',
    clientMessageId: 'client-1',
    messageId: 'srv-1',
    runId: 'run-1',
    sessionRev: 2,
    meta,
  });
  assert.equal(state.timeline.messages.length, 1);
  assert.equal(state.timeline.messages[0].messageId, 'srv-1');

  state = reducer(state, {
    type: 'EVENT',
    event: event(1, 'message.accepted', {
      message: message({
        messageId: 'srv-1',
        clientMessageId: 'client-1',
        role: 'user',
        text: '写第18章',
        seq: 1,
        status: 'accepted',
      }),
    }),
    meta,
  });
  assert.equal(state.timeline.messages.length, 1);
  assert.equal(state.timeline.messages[0].clientMessageId, 'client-1');
});

test('旧书/旧代次的异步结果被拒收', () => {
  const state = baseState();
  const stale = reducer(state, {
    type: 'OPTIMISTIC',
    message: message({ messageId: 'local:late', clientMessageId: 'late', role: 'user', text: '迟到' }),
    meta: { ...meta, generation: 0 },
  });
  assert.equal(stale, state);

  const otherBook = reducer(state, {
    type: 'OPTIMISTIC',
    message: message({ messageId: 'local:x', clientMessageId: 'x', role: 'user', text: '别的书' }),
    meta: { ...meta, bookId: 'book-2' },
  });
  assert.equal(otherBook, state);

  const oldSession = reducer(state, {
    type: 'EVENT',
    event: event(1, 'message.completed', { message: message({ messageId: 'm-9' }) }),
    meta: { ...meta, sessionId: 'sess-old' },
  });
  assert.equal(oldSession, state);
});

test('事件 seq 单调，重放不重复追加卡片', () => {
  let state = baseState();
  state = reducer(state, {
    type: 'EVENT',
    event: event(5, 'message.completed', { message: message({ messageId: 'm-1', seq: 5 }) }),
    meta,
  });
  const replay = reducer(state, {
    type: 'EVENT',
    event: event(5, 'message.completed', { message: message({ messageId: 'm-1', seq: 5 }) }),
    meta,
  });
  assert.equal(replay.timeline.messages.length, 1);

  const receipt = {
    kind: 'config_receipt',
    cardId: 'c-1',
    opId: 'op-1',
    channel: '手动表单',
    before: '旧',
    after: '新',
    cost: null,
    saved: 1,
    backfilled: 0,
    missing: 0,
    failures: [],
  };
  state = reducer(state, {
    type: 'EVENT',
    event: event(6, 'config.receipt', { messageId: 'm-1', card: receipt }),
    meta,
  });
  state = reducer(state, {
    type: 'EVENT',
    event: event(7, 'config.receipt', { messageId: 'm-1', card: { ...receipt, missing: 2 } }),
    meta,
  });
  assert.equal(state.timeline.messages[0].cards.length, 1);
  assert.equal(state.timeline.messages[0].cards[0].missing, 2);
});

test('草稿按 bookId 隔离，切书不丢另一本', () => {
  let state = baseState();
  state = reducer(state, { type: 'DRAFT_CHANGED', bookId: 'book-1', text: '书一草稿' });
  state = reducer(state, { type: 'DRAFT_CHANGED', bookId: 'book-2', text: '书二草稿' });
  assert.equal(state.drafts['book-1'].text, '书一草稿');
  assert.equal(state.drafts['book-2'].text, '书二草稿');
  assert.equal(state.drafts['book-1'].bookId, 'book-1');
  assert.notEqual(state.drafts['book-1'].text, state.drafts['book-2'].text);
});

test('画布固定或未保存时自动打开只进入待查看', () => {
  let state = baseState();
  const targetA = {
    kind: 'chapter',
    bookId: 'book-1',
    resourceId: 'ch18',
    versionId: 'v1',
    sourceMessageId: null,
  };
  const targetB = { ...targetA, resourceId: 'ch19', versionId: 'v1' };
  state = reducer(state, { type: 'CANVAS_OPEN', target: targetA, mode: 'manual', resource: null, meta });
  state = reducer(state, { type: 'CANVAS_PIN', pinned: true });

  state = reducer(state, {
    type: 'EVENT',
    event: event(2, 'canvas.open', { target: targetB, mode: 'auto', resource: null }),
    meta,
  });
  assert.equal(state.canvas.target.resourceId, 'ch18');
  assert.equal(state.canvas.deferred.resourceId, 'ch19');
  assert.equal(state.canvas.deferredCount, 1);

  const deferred = state.canvas.deferred;
  state = reducer(state, { type: 'CANVAS_PIN', pinned: false });
  state = reducer(state, { type: 'CANVAS_EDIT', text: '未保存的修改' });
  assert.equal(state.canvas.dirty, true);
  state = reducer(state, {
    type: 'EVENT',
    event: event(3, 'canvas.open', { target: targetB, mode: 'auto', resource: null }),
    meta,
  });
  assert.equal(state.canvas.target.resourceId, 'ch18');
  assert.equal(state.canvas.deferred.resourceId, 'ch19');
  assert.equal(state.canvas.deferredCount, 2);

  state = reducer(state, { type: 'CANVAS_DEFERRED_TAKE', meta });
  assert.equal(state.canvas.target.resourceId, 'ch19');
  assert.equal(state.canvas.deferred, null);
  assert.equal(deferred.resourceId, 'ch19');
});

test('另一本书的画布目标不会在当前书打开', () => {
  const state = baseState();
  const next = reducer(state, {
    type: 'CANVAS_OPEN',
    target: { kind: 'chapter', bookId: 'book-2', resourceId: 'x', versionId: null, sourceMessageId: null },
    mode: 'manual',
    resource: null,
    meta,
  });
  assert.equal(next.canvas.open, false);
  assert.ok(next.notices.some((notice) => notice.text.includes('另一本书')));
});

test('切书清空上一本的授权与成本，SNAPSHOT 容忍缺省集合', () => {
  let state = baseState();
  state = reducer(state, {
    type: 'GRANTS_LOADED',
    grants: [
      {
        grantId: 'g1',
        subject: 'author:local',
        effect: 'allow',
        toolPattern: 'fs.write',
        riskCeiling: 'R1',
        scope: { workspaceId: 'ws-1', bookId: 'book-1' },
        constraints: {},
        expiresAt: null,
        usesRemaining: null,
        policyRev: 1,
        revokedAt: null,
      },
    ],
  });
  state = reducer(state, {
    type: 'COSTS_LOADED',
    report: { asOf: '', groupBy: 'chapter', totals: [], groups: [], nextCursor: null },
  });
  state = reducer(state, { type: 'BOOK_ACTIVATED', bookId: 'book-2', session: null, generation: 2 });
  assert.deepEqual(state.settings.grants, []);
  assert.equal(state.settings.costs, null);

  state = reducer(state, { type: 'SESSION_ACTIVATED', session: { ...session, sessionId: 'sess-2', bookId: 'book-2' } });
  state = reducer(state, {
    type: 'SNAPSHOT',
    meta: { sessionId: 'sess-2', bookId: 'book-2', generation: 2 },
    snapshot: {
      sessionId: 'sess-2',
      scope: 'book',
      bookId: 'book-2',
      sessionRev: 1,
      asOfSeq: 3,
      messages: [message({ messageId: 'm-new', text: '快照消息' })],
    },
  });
  assert.equal(state.project.status, 'ready');
  assert.equal(state.timeline.messages[0].text, '快照消息');
  assert.deepEqual(state.approvals, {});
  assert.deepEqual(state.canvasResources, {});
  assert.equal(state.activeRun.run, null);
});

test('布局测量只按容器宽度切换三档', () => {
  let state = baseState();
  const modes = [];
  for (const width of [320, 360, 420, 599, 600, 620, 959, 960, 1280]) {
    state = reducer(state, {
      type: 'LAYOUT',
      width,
      mode: width >= 960 ? 'wide' : width >= 600 ? 'medium' : 'narrow',
    });
    modes.push(state.layout.mode);
  }
  assert.deepEqual(modes, [
    'narrow',
    'narrow',
    'narrow',
    'narrow',
    'medium',
    'medium',
    'medium',
    'wide',
    'wide',
  ]);
});

test('SNAPSHOT 恢复 pending approval 并把它挂到消息卡片', () => {
  let state = baseState();
  state = reducer(state, {
    type: 'SNAPSHOT',
    meta,
    snapshot: {
      sessionId: 'sess-1',
      scope: 'book',
      bookId: 'book-1',
      sessionRev: 2,
      asOfSeq: 4,
      messages: [
        {
          messageId: 'm-user', clientMessageId: 'c1', role: 'user', text: '写第一章',
          seq: 1, createdAt: '2026-01-01T00:00:00Z', status: 'completed', opId: null, cards: [],
        },
      ],
      run: { runId: 'run-1', status: 'awaiting_approval', rev: 1, phase: '', planRev: 0,
             model: null, startedAt: '', updatedAt: '', stepCount: 0 },
      approvals: [{
        approvalId: 'apv-1', messageId: 'm-user', opId: 'apv-1', operation: 'fs.write note.txt',
        scope: '/books/book-1', destination: 'fs.write', budget: null, risk: 'R1', policyRev: 1,
        expiresAt: null, status: 'pending', decision: null, nonce: 'n-1',
      }],
      resources: {},
    },
  });
  assert.equal(state.approvals['apv-1'].status, 'pending');
  const card = state.timeline.messages[0].cards.find((item) => item.kind === 'approval');
  assert.equal(card.approvalId, 'apv-1');
  assert.equal(card.scope, '/books/book-1');
  assert.equal(state.activeRun.run.status, 'awaiting_approval');
});
