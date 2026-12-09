import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { apply, __internals } from '../index.js';

function fixture(t) {
  const rootDir = mkdtempSync(join(tmpdir(), 'cw-pr6-security-'));
  t.after(() => rmSync(rootDir, { recursive: true, force: true }));
  return rootDir;
}

test('PR6 F15: generic tool cannot read the author token oracle', () => {
  assert.throws(
    () => __internals.assertToolPath('/api/v1/auth/session', 'GET'),
    /作者|agent v1|会话|令牌/,
  );
});

test('PR6 F15: generic tool cannot submit arbitrary v1 writes', () => {
  for (const [method, path] of [
    ['POST', '/api/v1/books/bk/chapters/ch1/commits'],
    ['POST', '/api/v1/books'],
    ['POST', '/api/v1/books/bk/jobs'],
    ['POST', '/api/v1/briefs/br1/adoptions'],
    ['POST', '/api/v1/runs/run1/recover'],
  ]) {
    assert.throws(() => __internals.assertToolPath(path, method), /agent v1|语义工具|禁止/, path);
  }
});

test('PR6 F15: agentV1 registers only the semantic tool', (t) => {
  const registered = [];
  const ctx = {
    inject() {},
    tools: { register(tool) { registered.push(tool.name); return () => {}; } },
    effect(callback) { return callback(); },
  };
  apply(ctx, { rootDir: fixture(t), port: 1, agentV1: true });
  assert.deepEqual(registered, ['chapter_whale_run']);
});

test('PR6 F15: legacy mode retains only the legacy generic tool', (t) => {
  const registered = [];
  const ctx = {
    inject() {},
    tools: { register(tool) { registered.push(tool.name); return () => {}; } },
    effect(callback) { return callback(); },
  };
  apply(ctx, { rootDir: fixture(t), port: 1, agentV1: false });
  assert.deepEqual(registered, ['chapter_whale']);
});
