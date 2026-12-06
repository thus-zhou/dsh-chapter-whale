/**
 * 宿主适配测试：作者通道令牌不可伪造、挑战一次性、Cordis 挂载不重复。
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AuthorApprovalChannel,
  AuthorChannelError,
  createMountRegistry,
  mountForContext,
} from '../../../packages/host-dsh/dist/index.js';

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
