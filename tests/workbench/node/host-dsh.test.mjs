/**
 * 宿主适配测试：作者通道令牌不可伪造、挑战一次性、Cordis 挂载不重复。
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import {
  AuthorApprovalChannel,
  AuthorChannelError,
  DshTransport,
  createMountRegistry,
  mountForContext,
} from '../../../packages/host-dsh/dist/index.js';
import { WorkbenchApiError } from '../../../packages/workbench/dist/workbench.js';

function listen(handler) {
  return new Promise((resolve) => {
    const server = createServer(async (request, response) => {
      await handler(request, response);
    });
    server.listen(0, '127.0.0.1', () => {
      resolve({ server, baseUrl: `http://127.0.0.1:${server.address().port}` });
    });
  });
}

function json(response, status, body) {
  const text = JSON.stringify(body);
  response.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(text) });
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

test('审批挑战签发后只能消费一次', () => {
  const channel = new AuthorApprovalChannel({ now: () => 1000, ttlMs: 60_000 });
  const descriptor = channel.issue('appr-1', 3);
  assert.equal(descriptor.approvalId, 'appr-1');
  assert.equal(Object.hasOwn(descriptor, 'token'), false, '描述符不得包含令牌');

  const token = channel.consume('appr-1', 3);
  assert.equal(typeof token, 'string');
  assert.ok(token.length >= 32);

  assert.throws(
    () => channel.consume('appr-1', 3),
    (error) => error instanceof AuthorChannelError && error.code === 'forbidden',
  );
});

test('策略版本变化与过期都返回 stale_approval', () => {
  let now = 1000;
  const channel = new AuthorApprovalChannel({ now: () => now, ttlMs: 1000 });
  channel.issue('appr-2', 3);
  assert.throws(
    () => channel.consume('appr-2', 4),
    (error) => error instanceof AuthorChannelError && error.code === 'stale_approval',
  );

  channel.issue('appr-3', 1);
  now += 5000;
  assert.throws(
    () => channel.consume('appr-3', 1),
    (error) => error instanceof AuthorChannelError && error.code === 'stale_approval',
  );
});

test('模型路径永远不能提交审批决定', () => {
  const channel = new AuthorApprovalChannel();
  channel.issue('appr-4', 2);
  assert.throws(
    () => channel.attemptFromModel(),
    (error) => error instanceof AuthorChannelError && error.code === 'forbidden',
  );
  assert.equal(channel.modelAttempts, 1);
  assert.throws(() => AuthorApprovalChannel.modelDecide(), /模型通道/);
  // 模型失败后作者通道仍可正常消费。
  assert.equal(typeof channel.consume('appr-4', 2), 'string');
});

test('同一元素重复挂载只创建一套根，引用计数归零才卸载', () => {
  let mounts = 0;
  let unmounts = 0;
  const handle = {
    store: {},
    transport: {},
    unmount() {
      unmounts += 1;
    },
  };
  const registry = createMountRegistry(() => {
    mounts += 1;
    return handle;
  });
  const el = {};
  const transport = {};

  const first = registry.mount(el, transport);
  const second = registry.mount(el, transport);
  assert.equal(mounts, 1);
  assert.equal(first, second);
  assert.equal(second.refs, 2);

  first.dispose();
  assert.equal(unmounts, 0);
  second.dispose();
  assert.equal(unmounts, 1);
  assert.equal(registry.entry(el), undefined);
});

test('Cordis effect 释放时只卸载一次', () => {
  let mounts = 0;
  let unmounts = 0;
  const registry = createMountRegistry(() => {
    mounts += 1;
    return { store: {}, transport: {}, unmount: () => (unmounts += 1) };
  });
  const disposers = [];
  const ctx = {
    effect(factory) {
      disposers.push(factory());
    },
  };
  const el = {};
  const transport = {};

  mountForContext(ctx, el, transport, {}, registry);
  mountForContext(ctx, el, transport, {}, registry);
  assert.equal(mounts, 1);
  assert.equal(disposers.length, 2);

  disposers[0]();
  assert.equal(unmounts, 0);
  disposers[1]();
  assert.equal(unmounts, 1);
});

test('DshTransport 以 nonce + X-Author-Channel 提交审批，失败不烧挑战', async () => {
  const bodies = [];
  const channels = [];
  let calls = 0;
  const { server, baseUrl } = await listen(async (request, response) => {
    if (request.url === '/api/v1/auth/session') {
      return json(response, 200, { token: 'test-token' });
    }
    calls += 1;
    bodies.push(await bodyOf(request));
    channels.push(request.headers['x-author-channel'] ?? null);
    if (calls === 1) {
      return json(response, 500, { code: 'internal_error', message: '暂时失败', retryable: true, details: {} });
    }
    return json(response, 200, { approvalId: 'appr-1', decision: 'allow', scopeChoice: 'once' });
  });
  try {
    const channel = new AuthorApprovalChannel();
    const transport = new DshTransport({
      baseUrl,
      authorChannel: channel,
      authorToken: () => 'server-secret',
    });
    transport.issueApprovalChallenge('appr-1', 3);

    await assert.rejects(
      () => transport.decideApproval('appr-1', { decision: 'approve_once', scopeChoice: 'once', expectedPolicyRev: 3 }),
      (error) => error instanceof WorkbenchApiError && error.status === 500,
    );
    assert.equal(channel.hasPending('appr-1'), true, '5xx 后挑战必须仍然可用');

    const receipt = await transport.decideApproval('appr-1', {
      decision: 'approve_once',
      scopeChoice: 'once',
      expectedPolicyRev: 3,
    });
    assert.equal(receipt.approvalId, 'appr-1');
    assert.equal(receipt.decision, 'approve_once');
    assert.equal(receipt.scopeChoice, 'once');
    assert.equal(channel.hasPending('appr-1'), false, '2xx 后挑战才失效');
    assert.equal(channels[0], 'server-secret');
    assert.equal(channels[1], 'server-secret');
    assert.ok(bodies[0].nonce, '请求体必须带 nonce');
    assert.equal(bodies[0].nonce, bodies[1].nonce);
    assert.equal(bodies[0].decision, 'allow', '服务端词汇是 allow/deny');
  } finally {
    server.close();
  }
});

test('宿主收到 approval.requested 时自动签发挑战', async () => {
  const { server, baseUrl } = await listen((request, response) => {
    if (request.url === '/api/v1/auth/session') {
      json(response, 200, { token: 'test-token' });
      return;
    }
    response.writeHead(200, { 'Content-Type': 'text/event-stream' });
    response.write(
      'id: 9\ndata: {"seq":9,"type":"approval.requested","payload":{"approval":{"approvalId":"appr-9","policyRev":5}}}\n\n',
    );
    response.end();
  });
  try {
    const channel = new AuthorApprovalChannel();
    const transport = new DshTransport({ baseUrl, authorChannel: channel });
    const events = [];
    const unsubscribe = transport.subscribeEvents('sess-1', 0, (event) => events.push(event));
    await waitFor(() => events.length >= 1);
    assert.equal(channel.hasPending('appr-9'), true);
    // 宿主签发后作者通道可以按同一 policyRev 租用并确认。
    const token = channel.acquire('appr-9', 5);
    channel.confirm('appr-9', token);
    assert.equal(channel.hasPending('appr-9'), false);
    unsubscribe();
  } finally {
    server.close();
  }
});
