import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { makeAgentTool, resolveConfig } from '../index.js';

test('agent v1 tool creates a session then submits one turn', async () => {
  const calls = [];
  const backend = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      calls.push({ path: req.url, body: body ? JSON.parse(body) : null });
      res.setHeader('content-type', 'application/json');
      if (req.url === '/api/v1/sessions') {
        res.end(JSON.stringify({ sessionId: 'ses_1', bookId: 'bk_1', scope: 'book' }));
      } else {
        res.end(JSON.stringify({ runId: 'run_1', state: 'completed', finalText: '已写入', messageId: 'm1' }));
      }
    });
  });
  await new Promise((resolve) => backend.listen(0, '127.0.0.1', resolve));
  const root = await mkdtemp(join(tmpdir(), 'cw-agent-tool-'));
  try {
    const config = resolveConfig({ rootDir: root, port: backend.address().port });
    const tool = makeAgentTool({}, config);
    const result = await tool.execute({ bookId: 'bk_1', text: '写第一章' }, {});
    assert.equal(result.ok, true);
    assert.equal(result.sessionId, 'ses_1');
    assert.equal(result.state, 'completed');
    assert.equal(calls.length, 2);
    assert.equal(calls[0].path, '/api/v1/sessions');
    assert.match(calls[1].path, /^\/api\/v1\/sessions\/ses_1\/turns$/);
    assert.ok(calls[1].body.clientMessageId);
    assert.equal(calls[1].body.text, '写第一章');
  } finally {
    backend.close();
    await rm(root, { recursive: true, force: true });
  }
});

test('agent v1 retry reuses clientMessageId and polls an asynchronous turn', async () => {
  const turns = new Map();
  const postedIds = [];
  let snapshots = 0;
  const backend = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      res.setHeader('content-type', 'application/json');
      if (req.method === 'GET' && req.url === '/api/v1/sessions/ses_1/snapshot') {
        snapshots += 1;
        res.end(JSON.stringify({
          run: { status: 'completed' },
          messages: [{ role: 'assistant', text: '异步完成' }],
          approvals: [],
        }));
        return;
      }
      const parsed = body ? JSON.parse(body) : {};
      postedIds.push(parsed.clientMessageId);
      if (!turns.has(parsed.clientMessageId)) {
        turns.set(parsed.clientMessageId, { runId: 'run_1', messageId: 'm1' });
      }
      res.end(JSON.stringify({ ...turns.get(parsed.clientMessageId), state: 'queued' }));
    });
  });
  await new Promise((resolve) => backend.listen(0, '127.0.0.1', resolve));
  const root = await mkdtemp(join(tmpdir(), 'cw-agent-tool-retry-'));
  try {
    const config = resolveConfig({ rootDir: root, port: backend.address().port });
    const tool = makeAgentTool({}, config);
    const args = { sessionId: 'ses_1', bookId: 'bk_1', text: '同一回合' };
    const first = await tool.execute(args, { toolCallId: 'host-call-1' });
    const second = await tool.execute(args, { toolCallId: 'host-call-1' });
    assert.equal(first.finalText, '异步完成');
    assert.equal(second.finalText, '异步完成');
    assert.equal(new Set(postedIds).size, 1);
    assert.equal(turns.size, 1);
    assert.ok(snapshots >= 2);
  } finally {
    backend.close();
    await rm(root, { recursive: true, force: true });
  }
});
