import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { persistentAgentToken, resolveConfig } from '../index.js';

test('the conversational agent is on by default and can still be switched off', async () => {
  const root = await mkdtemp(join(tmpdir(), 'cw-agent-'));
  try {
    assert.equal(resolveConfig({ rootDir: root }).agentV1, true);
    assert.equal(resolveConfig({ rootDir: root, agentV1: false }).agentV1, false);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test('the agent author token survives a host restart so a detached manager keeps accepting calls', async () => {
  const root = await mkdtemp(join(tmpdir(), 'cw-token-'));
  try {
    const first = persistentAgentToken(root);
    assert.match(first, /^[A-Za-z0-9_-]{32,}$/);
    assert.equal(persistentAgentToken(root), first);
    const stored = (await readFile(join(root, 'integration_data', '.agent-author-token'), 'utf8')).trim();
    assert.equal(stored, first);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
