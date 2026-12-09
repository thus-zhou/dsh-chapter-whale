/**
 * 跨 HTTP 边界测试：用与 cw_adapters.api.server 相同的响应形状驱动
 * HttpTransport 与 WorkbenchStore，锁住 books 信封、snapshot DTO、
 * SSE 重连、costs 参数与价目版本。
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import {
  HttpTransport,
  WorkbenchApiError,
  WorkbenchStore,
  parseLegacyLink,
} from '../../../packages/workbench/dist/workbench.js';
import { FakeTransport } from '../../../packages/workbench/dist/workbench.js';
import { createWorld } from '../../../packages/host-desktop-contract/fixture.js';

function listen(handler) {
  return new Promise((resolve) => {
    const server = createServer(async (request, response) => {
      try {
        await handler(request, response);
      } catch (error) {
        response.writeHead(500, { 'Content-Type': 'application/json' });
        response.end(JSON.stringify({ code: 'internal_error', message: String(error) }));
      }
    });
    server.listen(0, '127.0.0.1', () => {
      const address = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${address.port}` });
    });
  });
}

function json(response, status, body) {
  const text = JSON.stringify(body);
  response.writeHead(status, {
    'Content-Type': 'application/json',
    'Content-Length': Buffer.byteLength(text),
  });
  response.end(text);
}

async function bodyOf(request) {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  return chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : null;
}

function waitFor(predicate, timeoutMs = 3000) {
  return new Promise((resolve, reject) => {
    const started = Date.now();
    const tick = () => {
      if (predicate()) return resolve();
      if (Date.now() - started > timeoutMs) return reject(new Error('waitFor timeout'));
      setTimeout(tick, 10);
    };
    tick();
  });
}

const capabilities = {
  contractMajor: 1,
  generation: 'G1',
  workspaceId: 'ws',
  available: { agentLoop: 'local', models: 'FakeModel', search: 'unavailable' },
  host: {},
};

test('GET /books 解包 {books: []} 并拒绝非数组', async () => {
  const good = await listen((request, response) => {
    if (request.url === '/api/v1/auth/session') {
      json(response, 200, { token: 'test-token' });
      return;
    }
    if (request.url === '/api/v1/books') {
      json(response, 200, { books: [{ bookId: 'b1', title: '书一', root: '/tmp/book' }] });
      return;
    }
    json(response, 404, { code: 'not_found', message: 'missing' });
  });
  try {
    const transport = new HttpTransport({ baseUrl: good.baseUrl });
    const books = await transport.listBooks();
    assert.deepEqual(books, [
      { bookId: 'b1', title: '书一', updatedAt: '', chapterCount: 0, legacyAlias: null },
    ]);
  } finally {
    good.server.close();
  }

  const bad = await listen((request, response) => {
    if (request.url === '/api/v1/auth/session') {
      json(response, 200, { token: 'test-token' });
      return;
    }
    json(response, 200, { books: { bookId: 'b1' } });
  });
  try {
    const transport = new HttpTransport({ baseUrl: bad.baseUrl });
    await assert.rejects(
      () => transport.listBooks(),
      (error) => error instanceof WorkbenchApiError && error.code === 'contract_mismatch',
    );
  } finally {
    bad.server.close();
  }
});

test('tokenProvider 为空时自动取 auth/session；取不到给出明确 403', async () => {
  let booksCalls = 0;
  const okServer = await listen((request, response) => {
    if (request.url === '/api/v1/auth/session') return json(response, 200, { token: 'auto-token' });
    booksCalls += 1;
    assert.equal(request.headers.authorization, 'Bearer auto-token');
    return json(response, 200, { books: [{ bookId: 'b1', title: '书一' }] });
  });
  try {
    const transport = new HttpTransport({ baseUrl: okServer.baseUrl });
    assert.equal((await transport.listBooks()).length, 1);
    assert.equal(booksCalls, 1);
    // 第二次请求复用缓存令牌，不重复访问 auth/session。
    await transport.listBooks();
    assert.equal(booksCalls, 2);
  } finally {
    okServer.server.close();
  }

  let authCalls = 0;
  const denied = await listen((request, response) => {
    authCalls += 1;
    json(response, 403, { code: 'forbidden', message: 'author channel required' });
  });
  try {
    const transport = new HttpTransport({ baseUrl: denied.baseUrl });
    await assert.rejects(
      () => transport.listBooks(),
      (error) =>
        error instanceof WorkbenchApiError &&
        error.code === 'forbidden' &&
        error.status === 403 &&
        /无法取得作者会话令牌/.test(error.message),
    );
    assert.equal(authCalls, 1);
  } finally {
    denied.server.close();
  }
});

test('真实 snapshot {session,asOfSeq,messages} 展平后驱动 SNAPSHOT 就绪', async () => {
  const { server, baseUrl } = await listen(async (request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    if (url.pathname === '/api/v1/auth/session') return json(response, 200, { token: 'test-token' });
    if (url.pathname === '/api/v1/capabilities') return json(response, 200, capabilities);
    if (url.pathname === '/api/v1/books') {
      return json(response, 200, { books: [{ bookId: 'book-real', title: '真实书', root: '/tmp/x' }] });
    }
    if (url.pathname === '/api/v1/sessions' && request.method === 'POST') {
      await bodyOf(request);
      return json(response, 200, {
        sessionId: 'sess-real',
        workspaceId: 'ws',
        bookId: 'book-real',
        label: '码章鲸',
        revision: 4,
        scope: 'book',
      });
    }
    if (url.pathname === '/api/v1/sessions/sess-real/snapshot') {
      return json(response, 200, {
        session: {
          sessionId: 'sess-real',
          workspaceId: 'ws',
          bookId: 'book-real',
          label: '码章鲸',
          revision: 4,
          scope: 'book',
        },
        asOfSeq: 7,
        messages: [
          {
            messageId: 'm1',
            sessionId: 'sess-real',
            clientMessageId: 'c1',
            role: 'user',
            text: '真实快照消息',
            attachments: [],
            status: 'completed',
            requestDigest: null,
            response: null,
            createdUtc: '2026-12-06T09:00:00Z',
          },
          {
            messageId: 'm2',
            sessionId: 'sess-real',
            clientMessageId: null,
            role: 'assistant',
            text: '真实回复',
            attachments: [],
            status: 'completed',
            requestDigest: null,
            response: null,
            createdUtc: '2026-12-06T09:00:01Z',
          },
        ],
      });
    }
    if (url.pathname === '/api/v1/grants') return json(response, 200, { grants: [] });
    if (url.pathname === '/api/v1/costs') {
      return json(response, 200, { groupBy: 'chapter', groups: [], unknownCount: 0, nextCursor: null });
    }
    return json(response, 404, { code: 'not_found', message: 'missing' });
  });
  try {
    const transport = new HttpTransport({ baseUrl, reconnectBaseMs: 10 });
    const store = new WorkbenchStore(transport);
    await store.bootstrap();
    await waitFor(() => store.getState().project.status === 'ready');
    const state = store.getState();
    assert.equal(state.project.currentBookId, 'book-real');
    assert.equal(state.project.sessionId, 'sess-real');
    assert.equal(state.project.sessionRev, 4);
    assert.equal(state.timeline.messages.length, 2);
    assert.equal(state.timeline.messages[0].text, '真实快照消息');
    assert.equal(state.timeline.messages[0].createdAt, '2026-12-06T09:00:00Z');
    assert.deepEqual(state.timeline.messages[0].cards, []);
    assert.equal(state.timeline.lastSeq, 7);
    assert.deepEqual(state.approvals, {});
    await waitFor(() => store.getState().settings.costs !== null);
    assert.equal(store.getState().settings.costs.groupBy, 'chapter');
    store.destroy();
  } finally {
    server.close();
  }
});

test('bootstrap 遇到非数组 books 显示 contract_mismatch 而不是卡在 loading', async () => {
  const { server, baseUrl } = await listen((request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    if (url.pathname === '/api/v1/auth/session') return json(response, 200, { token: 'test-token' });
    if (url.pathname === '/api/v1/capabilities') return json(response, 200, capabilities);
    return json(response, 200, { books: { oops: true } });
  });
  try {
    const store = new WorkbenchStore(new HttpTransport({ baseUrl }));
    await store.bootstrap();
    const state = store.getState();
    assert.equal(state.project.status, 'error');
    assert.match(state.project.error ?? '', /契约/);
    store.destroy();
  } finally {
    server.close();
  }
});

test('SSE 正常结束后带 last seq 指数退避重连，取消后停止', async () => {
  const requests = [];
  let calls = 0;
  const { server, baseUrl } = await listen((request, response) => {
    if (request.url === '/api/v1/auth/session') {
      json(response, 200, { token: 'test-token' });
      return;
    }
    calls += 1;
    requests.push({
      lastEventId: request.headers['last-event-id'] ?? null,
      url: request.url,
    });
    response.writeHead(200, { 'Content-Type': 'text/event-stream' });
    if (calls === 1) {
      response.write(
        'id: 1\ndata: {"seq":1,"type":"message.completed","payload":{"message":{"messageId":"m1","text":"一"}}}\n\n',
      );
      response.end();
      return;
    }
    response.write(
      'id: 2\ndata: {"seq":2,"type":"message.completed","payload":{"message":{"messageId":"m2","text":"二"}}}\n\n',
    );
    response.end();
  });
  try {
    const transport = new HttpTransport({ baseUrl, reconnectBaseMs: 10, reconnectMaxMs: 20 });
    const events = [];
    const errors = [];
    const unsubscribe = transport.subscribeEvents(
      'sess-1',
      0,
      (event) => events.push(event),
      (error) => errors.push(error),
    );
    await waitFor(() => events.length >= 2);
    assert.equal(requests.length, 2);
    assert.equal(requests[0].lastEventId, '0');
    assert.equal(requests[1].lastEventId, '1');
    assert.match(requests[1].url, /after=1/);
    assert.deepEqual(errors, []);
    unsubscribe();
    const countAfterStop = requests.length;
    await new Promise((resolve) => setTimeout(resolve, 80));
    assert.equal(requests.length, countAfterStop);
  } finally {
    server.close();
  }
});

test('costs 使用服务端 fromUtc/toUtc 参数并归一化真实报表', async () => {
  let seenUrl = '';
  const { server, baseUrl } = await listen((request, response) => {
    if (request.url === '/api/v1/auth/session') {
      json(response, 200, { token: 'test-token' });
      return;
    }
    seenUrl = request.url;
    json(response, 200, {
      groupBy: 'day',
      groups: [
        {
          group: '2026-12-01',
          byCurrency: { CNY: { billed: '1.5', rated: '1.5', estimated: '0', count: 1 } },
        },
      ],
      unknownCount: 2,
      nextCursor: null,
    });
  });
  try {
    const transport = new HttpTransport({ baseUrl });
    const report = await transport.getCosts({
      from: '2026-12-01',
      to: '2026-12-06',
      groupBy: 'day',
    });
    assert.match(seenUrl, /fromUtc=2026-12-01/);
    assert.match(seenUrl, /toUtc=2026-12-06/);
    assert.doesNotMatch(seenUrl, /[?&]from=/);
    assert.equal(report.totals.length, 1);
    assert.equal(report.totals[0].currency, 'CNY');
    assert.equal(report.totals[0].billed, '1.5');
    assert.equal(report.totals[0].unknownCount, 2);
    assert.equal(report.groups[0].label, '2026-12-01');
  } finally {
    server.close();
  }
});

test('价目保存发送数字 expectedRev 并归一化真实回执', async () => {
  let payload = null;
  const { server, baseUrl } = await listen(async (request, response) => {
    if (request.url === '/api/v1/auth/session') {
      json(response, 200, { token: 'test-token' });
      return;
    }
    payload = await bodyOf(request);
    json(response, 200, { priceId: 'p1', providerId: 'prov', modelId: 'm1', rev: 1 });
  });
  try {
    const transport = new HttpTransport({ baseUrl });
    const receipt = await transport.upsertPrice('prov', {
      opId: 'op-1',
      modelId: 'm1',
      expectedRev: 0,
      effectiveFromUtc: '2026-12-06T00:00:00Z',
      currency: 'CNY',
      input: '2',
      output: '8',
      cacheRead: null,
      cacheWrite: null,
      reasoning: null,
      inheritInputFor: [],
    });
    assert.equal(payload.expectedRev, 0);
    assert.equal(typeof payload.expectedRev, 'number');
    assert.equal(receipt.rev, 1);
    assert.equal(receipt.saved, 1);
    assert.equal(receipt.missing, 0);
  } finally {
    server.close();
  }
});

test('legacyLinks 只接受本地/相对入口', () => {
  assert.equal(parseLegacyLink('https://evil.example/#/chapter/1'), null);
  assert.equal(parseLegacyLink('//evil.example/#/chapter/1'), null);
  assert.equal(parseLegacyLink('javascript:alert(1)'), null);
  assert.equal(parseLegacyLink('http://127.0.0.1:8765/#/chapter/18'), null);
  const local = parseLegacyLink('http://127.0.0.1:8765/#/chapter/18', 'http://127.0.0.1:8765');
  assert.equal(local?.kind, 'chapter');
  assert.equal(local?.resourceId, '18');
  const relative = parseLegacyLink('#/costs', 'http://127.0.0.1:8765');
  assert.equal(relative?.kind, 'cost');
  assert.ok(relative?.raw.origin === 'http://127.0.0.1:8765');
});

test('采纳建议不清空作者未发送的输入框草稿', async () => {
  const store = new WorkbenchStore(new FakeTransport(createWorld(), { latencyMs: 0 }));
  try {
    await store.bootstrap();
    await waitFor(() => store.getState().project.status === 'ready');
    store.setDraft('作者还没发的草稿');
    await store.submitTurn('采纳简报 brief-1 的建议，先给我一份可审阅的改动提案。');
    assert.equal(store.getState().drafts['book-a'].text, '作者还没发的草稿');
  } finally {
    store.destroy();
  }
});

test('成本报表展开完整 totals，且不会把分页 groups 当作总额', async () => {
  const payload = {
    groupBy: 'book', truncated: true, totalsComplete: true, unknownCount: 4, pageUnknownCount: 1,
    totals: [{ group: '*', byCurrency: {
      CNY: { billed: '9', rated: '8', estimated: '1' },
      USD: { billed: '2', rated: '2', estimated: '0' },
    } }],
    groups: [{ group: 'book-a', byCurrency: { CNY: { billed: '3', rated: '3', estimated: '0' } } }],
    nextCursor: 'next',
  };
  const { server, baseUrl } = await listen((request, response) => json(response, 200, payload));
  try {
    const transport = new HttpTransport({ baseUrl, tokenProvider: () => 'token' });
    const report = await transport.getCosts({ groupBy: 'book' });
    assert.equal(report.totals.length, 2);
    assert.equal(report.totals.find((item) => item.currency === 'CNY').billed, '9');
    assert.equal(report.totals.find((item) => item.currency === 'USD').billed, '2');
    assert.equal(report.groups[0].key, 'book-a');
    assert.equal(report.groups[0].unknownCount, 1);
    assert.equal(report.totals[0].unknownCount, 4);
  } finally {
    server.close();
  }
});

test('truncated 旧成本响应缺少完整 totals 时明确失败', async () => {
  const { server, baseUrl } = await listen((request, response) => json(response, 200, {
    groupBy: 'book', truncated: true, groups: [
      { group: 'book-a', byCurrency: { CNY: { billed: '3', rated: '3', estimated: '0' } } },
    ], nextCursor: 'next',
  }));
  try {
    const transport = new HttpTransport({ baseUrl, tokenProvider: () => 'token' });
    await assert.rejects(transport.getCosts({ groupBy: 'book' }), /完整 totals/);
  } finally {
    server.close();
  }
});

test('HTTP 请求超时主动 abort，不会永久 pending', { timeout: 1000 }, async () => {
  let aborted = false;
  const transport = new HttpTransport({
    baseUrl: 'http://127.0.0.1:1', tokenProvider: () => 'token', requestTimeoutMs: 10,
    fetchImpl: (_url, init) => new Promise((_resolve, reject) => {
      init.signal?.addEventListener('abort', () => {
        aborted = true;
        reject(init.signal.reason ?? new Error('aborted'));
      }, { once: true });
    }),
  });
  await assert.rejects(transport.listBooks());
  assert.equal(aborted, true);
});

test('loadGrants 对服务端跨书结果做防御性过滤', async () => {
  const transport = new FakeTransport(createWorld(), { latencyMs: 0 });
  transport.listGrants = async () => [
    { grantId: 'right', toolPattern: 'fs.write', scope: { bookId: 'book-a' }, policyRev: 1 },
    { grantId: 'wrong-book', toolPattern: 'fs.write', scope: { bookId: 'book-b' }, policyRev: 1 },
  ];
  const store = new WorkbenchStore(transport);
  try {
    await store.bootstrap();
    await waitFor(() => store.getState().project.status === 'ready');
    await store.loadGrants();
    assert.deepEqual(store.getState().settings.grants.map((grant) => grant.grantId), ['right']);
  } finally {
    store.destroy();
  }
});
