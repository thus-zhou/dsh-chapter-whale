import test from 'node:test';
import assert from 'node:assert/strict';
import { DshModelBridge } from '../dsh-model-bridge.mjs';

async function fixture(t, chunks) {
  const captured = [];
  const llm = {
    listProviders: () => [{ id: 'account', name: '已登录账号' }, { id: 'empty', name: '未登录' }],
    listModels: async (id) => id === 'account' ? [{ id: 'writer', name: '写作模型' }] : [],
    prepareCall: async (config, signal) => ({ config, stream: async function* (options) {
      captured.push(options);
      for (const chunk of chunks || [{ type: 'text-delta', text: '连接成功' }, { type: 'finish', reason: { kind: 'stop' } }]) yield chunk;
      assert.equal(signal.aborted, false);
    } }),
  };
  const bridge = new DshModelBridge({ llm, get: () => ({ currentSelection: () => ({ provider: 'account', model: 'writer' }) }) });
  t.after(() => bridge.close());
  await bridge.ready; await bridge.refresh();
  const request = async (body, token = bridge.token) => fetch(`${bridge.url}/chat/completions`, {
    method: 'POST', headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
    body: JSON.stringify({ model: 'account/writer', messages: [{ role: 'user', content: '连接检测' }], ...body }),
  });
  return { bridge, captured, request };
}

test('复用宿主路由、思考强度、JSON 指令及用量；不读取账号凭据', async (t) => {
  const { bridge, captured, request } = await fixture(t, [
    { type: 'reasoning-delta', text: '思考' }, { type: 'text-delta', text: '{"ok":true}' },
    { type: 'usage', usage: { inputTokens: 10, outputTokens: 5, cacheReadTokens: 3, totalTokens: 18 } },
    { type: 'finish', reason: { kind: 'stop' } },
  ]);
  assert.equal(bridge.catalog.size, 1);
  assert.equal(bridge.defaultModel, 'account/writer');
  const result = await (await request({ reasoning_effort: 'none', response_format: { type: 'json_object' }, max_tokens: 100 })).json();
  assert.equal(result.choices[0].message.content, '{"ok":true}');
  assert.equal(result.usage.prompt_tokens, 13);
  assert.equal(captured[0].provider, 'account');
  assert.equal(captured[0].model, 'writer');
  assert.equal(captured[0].reasoningEffort, 'off');
  assert.match(captured[0].system, /JSON/);
  assert.equal(captured[0].apiKey, undefined);
});

test('工具调用和工具结果完整往返宿主，不在桥内执行工具', async (t) => {
  const { request, captured } = await fixture(t, [
    { type: 'tool-call-delta', index: 0, id: 'call1', name: 'connectivity_check', argumentsDelta: '{' },
    { type: 'tool-call-delta', index: 0, id: 'call1', argumentsDelta: '}' },
    { type: 'finish', reason: { kind: 'tool-calls' } },
  ]);
  const result = await (await request({ tools: [{ type: 'function', function: { name: 'connectivity_check', parameters: { type: 'object' } } }], messages: [
    { role: 'user', content: '检查' },
    { role: 'assistant', content: null, tool_calls: [{ id: 'previous', function: { name: 'check', arguments: '{}' } }] },
    { role: 'tool', tool_call_id: 'previous', content: 'ok' },
  ] })).json();
  assert.equal(result.choices[0].finish_reason, 'tool_calls');
  assert.equal(result.choices[0].message.tool_calls[0].function.arguments, '{}');
  assert.equal(captured[0].tools[0].name, 'connectivity_check');
  assert.equal(captured[0].messages[1].content[0].type, 'tool-call');
  assert.equal(captured[0].messages[2].toolCallId, 'previous');
});

test('流式终端失败不返回已生成的半章，也不暴露异常凭据', async (t) => {
  const { request } = await fixture(t, [
    { type: 'text-delta', text: '这是一段未完成的正文' },
    { type: 'finish', reason: { kind: 'error', failure: { message: 'secret-token' } } },
  ]);
  const result = await request({ stream: true });
  const body = await result.text();
  assert.match(body, /DSH_MODEL_FAILED/);
  assert.doesNotMatch(body, /未完成的正文|secret-token/);
});

test('本机桥要求令牌，拒绝跨站和未知模型；没有模型调用', async (t) => {
  const { request, bridge, captured } = await fixture(t);
  assert.equal((await request({}, 'invalid')).status, 401);
  const foreign = await fetch(`${bridge.url}/models`, { headers: { authorization: `Bearer ${bridge.token}`, origin: 'https://other.test' } });
  assert.equal(foreign.status, 401);
  assert.equal((await request({ model: 'unknown' })).status, 400);
  assert.equal(captured.length, 0);
});

test('自动接入保留独立模型配置，空配置选择宿主当前模型，重载只更新自己的连接', async (t) => {
  const { bridge } = await fixture(t);
  let settings = { providers: [{ id: 'manual', name: '独立接口', base_url: 'https://api.example/v1', has_key: true, models: ['existing'] }], default_binding: { provider_id: 'manual', model_id: 'existing' } };
  const writes = [];
  const request = async (method, path, body) => {
    if (method !== 'GET') writes.push({ method, path, body });
    if (method === 'POST' && path === '/api/ai/providers') settings = { ...settings, id: 'host', providers: [...settings.providers, { id: 'host', ...body, has_key: true, models: [] }] };
    if (method === 'PUT' && path === '/api/ai/providers/host') Object.assign(settings.providers.find((p) => p.id === 'host'), body);
    if (path.endsWith('/models')) settings.providers.find((p) => p.id === 'host').models = [...bridge.catalog.keys()];
    if (path === '/api/ai/bindings') settings.default_binding = body.default_binding;
    return { response: { ok: true }, parsed: structuredClone(settings) };
  };
  await bridge.sync(request);
  assert.equal(settings.default_binding.provider_id, 'manual');
  settings.default_binding = {};
  await bridge.sync(request);
  assert.equal(settings.default_binding.model_id, 'account/writer');
  settings.providers.find((p) => p.id === 'host').base_url = 'http://127.0.0.1:2/chapter-whale-host/v1';
  await bridge.sync(request);
  assert.equal(settings.providers.length, 2);
  assert.equal(settings.providers.find((p) => p.id === 'host').base_url, bridge.url);
  assert.equal(writes.filter((w) => w.path === '/api/ai/providers').length, 1);
});

test('0.8.6 思考强度映射到模型自己声明的档位（DSH 不做别名，错一档就整次失败）', async () => {
  const { mapEffort } = await import('../dsh-model-bridge.mjs');
  const deepseek = ['off', 'low', 'high', 'max'];
  assert.equal(mapEffort('medium', deepseek), 'high', '与后端设置页显示的实际档位一致');
  assert.equal(mapEffort('minimal', deepseek), 'low');
  assert.equal(mapEffort('xhigh', deepseek), 'high');
  assert.equal(mapEffort('max', deepseek), 'max');
  assert.equal(mapEffort('none', deepseek), 'off');
  assert.equal(mapEffort('off', ['low', 'high']), undefined, '不支持关闭时用模型默认，而不是报错');
  assert.equal(mapEffort('high', []), undefined, '不支持思考强度的模型不传');
  assert.equal(mapEffort('high', ['quick', 'deep']), undefined, '未知档位名不猜');
  assert.equal(mapEffort('medium', undefined), 'medium', '旧版宿主无法查询时保持原样');
  assert.equal(mapEffort('auto', deepseek), undefined);
});

test('0.8.6 按模型档位发送强度；宿主拒绝强度时退回模型默认再试一次；工具轮回传思考', async (t) => {
  const captured = [];
  const configs = [];
  const llm = {
    listProviders: () => [{ id: 'account', name: 'DeepSeek 账号' }],
    listModels: async () => [{ id: 'v4', name: 'V4' }],
    resolveModelInfo: async () => ({ reasoning: { efforts: [{ id: 'off' }, { id: 'low' }, { id: 'high' }, { id: 'max' }] } }),
    prepareCall: async (config) => {
      configs.push(config);
      if (config.reasoningEffort === 'max') throw Object.assign(new Error('unsupported'), { code: 'UNSUPPORTED_REASONING_EFFORT' });
      return { config, stream: async function* (options) {
        captured.push(options);
        yield { type: 'reasoning-delta', text: '想' };
        yield { type: 'text-delta', text: '好' };
        yield { type: 'finish', reason: { kind: 'stop' } };
      } };
    },
  };
  const bridge = new DshModelBridge({ llm });
  t.after(() => bridge.close());
  await bridge.ready; await bridge.refresh();
  const call = (body) => fetch(`${bridge.url}/chat/completions`, {
    method: 'POST', headers: { authorization: `Bearer ${bridge.token}`, 'content-type': 'application/json' },
    body: JSON.stringify({ model: 'account/v4', messages: [
      { role: 'user', content: '写' },
      { role: 'assistant', content: '', reasoning_content: '上一轮的思考', tool_calls: [{ id: 'c1', function: { name: 'read', arguments: '{}' } }] },
      { role: 'tool', tool_call_id: 'c1', content: 'ok' },
    ], ...body }),
  });
  const first = await (await call({ reasoning_effort: 'medium' })).json();
  assert.equal(first.choices[0].message.content, '好');
  assert.equal(configs[0].reasoningEffort, 'high');
  assert.deepEqual(captured[0].messages[1].content[0], { type: 'reasoning', text: '上一轮的思考' });
  await (await call({ reasoning_effort: 'max' })).json();
  assert.equal(configs[1].reasoningEffort, 'max');
  assert.equal(configs[2].reasoningEffort, undefined, '被拒后用模型默认强度重试');
  assert.equal(captured.length, 2);
});
