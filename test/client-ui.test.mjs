/**
 * Recursive component tests for the browser half.
 *
 * The legacy smoke test only walked the top-level element, so a `ReferenceError`
 * inside `Bars` (and the crashed CostsPage/ReadersPage tabs) still passed. The
 * renderer below actually invokes function components, keeps hook slots across
 * passes, and runs effects — enough to execute every page end to end without a
 * browser. Data comes from a fetch stub that records request bodies, so the
 * pricing/job contracts are checked as payloads rather than string matches.
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const root = new URL('..', import.meta.url);
const source = readFileSync(new URL('client.js', root), 'utf8');
const appSource = readFileSync(new URL('backend/manager/static/app.js', root), 'utf8');

const noop = () => {};
const depsEqual = (a, b) =>
  Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((value, index) => Object.is(value, b[index]));

function createReactRuntime() {
  let current = null;
  const stack = [];
  let dirty = false;
  const React = {
    Fragment: Symbol('Fragment'),
    createContext(value) {
      return {
        _default: value,
        Provider: (props) => props.children,
        Consumer: (props) => (typeof props.children === 'function' ? props.children(value) : null),
      };
    },
    createElement(type, props, ...children) {
      const merged = { ...(props || {}) };
      if (children.length) merged.children = children.length === 1 ? children[0] : children;
      return { type, props: merged };
    },
    useContext(context) {
      return context ? context._default : undefined;
    },
    useState(initial) {
      const index = current.index++;
      if (!(index in current.hooks)) {
        current.hooks[index] = { value: typeof initial === 'function' ? initial() : initial };
      }
      const slot = current.hooks[index];
      return [
        slot.value,
        (next) => {
          slot.value = typeof next === 'function' ? next(slot.value) : next;
          dirty = true;
        },
      ];
    },
    useRef(initial) {
      const index = current.index++;
      if (!(index in current.hooks)) current.hooks[index] = { current: initial };
      return current.hooks[index];
    },
    useMemo(make, deps) {
      const index = current.index++;
      const slot = current.hooks[index];
      if (!slot || !depsEqual(slot.deps, deps)) current.hooks[index] = { deps, value: make() };
      return current.hooks[index].value;
    },
    useCallback(fn, deps) {
      return React.useMemo(() => fn, deps);
    },
    useEffect(fn, deps) {
      const index = current.index++;
      const slot = current.hooks[index];
      if (slot && depsEqual(slot.deps, deps)) return;
      current.hooks[index] = { deps };
      const cleanup = fn();
      if (typeof cleanup === 'function') current.hooks[index].cleanup = cleanup;
    },
  };
  return {
    React,
    push(instance) {
      stack.push(current);
      current = instance;
    },
    pop() {
      current = stack.pop();
    },
    consumeDirty() {
      const value = dirty;
      dirty = false;
      return value;
    },
  };
}

function normalizeChildren(props) {
  const children = props && props.children;
  if (children === undefined || children === null) return [];
  return Array.isArray(children) ? children.flat(Infinity) : [children];
}

function createRenderer(runtime) {
  const instances = new Map();

  const renderNode = (node, path) => {
    if (node === null || node === undefined || node === false || node === true) return null;
    if (typeof node !== 'object') return { kind: 'text', text: String(node) };
    const { type, props = {} } = node;
    if (typeof type === 'function') {
      let instance = instances.get(path);
      if (!instance || instance.type !== type) {
        instance = { type, hooks: [], index: 0 };
        instances.set(path, instance);
      }
      instance.index = 0;
      runtime.push(instance);
      let output;
      try {
        output = type(props);
      } finally {
        runtime.pop();
      }
      return renderNode(output, `${path}/c`);
    }
    const children = normalizeChildren(props);
    if (type === runtime.React.Fragment) {
      return { kind: 'fragment', type, props, children: children.map((child, index) => renderNode(child, `${path}/f${index}`)) };
    }
    return { kind: 'element', type, props, children: children.map((child, index) => renderNode(child, `${path}/${index}`)) };
  };

  return {
    render(element) {
      return renderNode(element, 'root');
    },
  };
}

function walk(node, visit) {
  if (!node) return;
  visit(node);
  for (const child of node.children || []) walk(child, visit);
}

function textOf(node) {
  if (!node) return '';
  if (node.kind === 'text') return node.text;
  return (node.children || []).map(textOf).join('');
}

function findAll(tree, predicate) {
  const matches = [];
  walk(tree, (node) => {
    if (predicate(node)) matches.push(node);
  });
  return matches;
}

function findByText(tree, text) {
  return findAll(tree, (node) => node.kind === 'element' && node.type === 'button' && textOf(node) === text)[0] || null;
}

function jsonResponse(data) {
  const text = JSON.stringify(data);
  return {
    ok: true,
    status: 200,
    headers: { get: () => 'application/json' },
    text: async () => text,
    json: async () => data,
  };
}

function fakeNode() {
  return {
    style: { setProperty: noop, removeProperty: noop },
    dataset: {},
    classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
    setAttribute: noop,
    appendChild: noop,
    removeChild: noop,
    addEventListener: noop,
    removeEventListener: noop,
    querySelector: () => null,
    querySelectorAll: () => [],
    remove: noop,
    focus: noop,
    getClientRects: () => [],
  };
}

function loadClient(routes = {}) {
  let loaded = null;
  const calls = [];
  const fetch = async (url, init = {}) => {
    let path = String(url).replace(/^.*\/novel-helper/, '') || '/';
    if (path.startsWith('/api')) path = path.slice(4);
    const method = String(init.method || 'GET').toUpperCase();
    calls.push({ path, method, body: init.body ? JSON.parse(init.body) : undefined });
    if (path === '/_session') return jsonResponse({ token: 'test-token' });
    let data = await (typeof routes === 'function' ? routes(path, method, init) : routes[path]);
    if (data === undefined) data = {};
    if (data instanceof Error) throw data;
    return jsonResponse(data);
  };
  const sandbox = {
    window: {
      __ModuleLoader__: { load: (definition) => { loaded = definition; } },
      addEventListener: noop,
      removeEventListener: noop,
      location: { origin: 'http://127.0.0.1:8765', href: 'http://127.0.0.1:8765/' },
      matchMedia: () => ({ matches: false, addEventListener: noop, removeEventListener: noop }),
      dispatchEvent: noop,
    },
    document: {
      hidden: false,
      activeElement: null,
      createElement: fakeNode,
      createTextNode: () => fakeNode(),
      head: fakeNode(),
      body: fakeNode(),
      documentElement: { style: { setProperty: noop }, dataset: {} },
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener: noop,
      removeEventListener: noop,
    },
    navigator: { language: 'zh-CN', userAgent: 'node' },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    MutationObserver: class {
      observe() {}
      disconnect() {}
    },
    requestAnimationFrame: (fn) => setTimeout(fn, 0),
    cancelAnimationFrame: noop,
    fetch,
    AbortController,
    URL,
    URLSearchParams,
    TextDecoder,
    Intl,
    console,
    setTimeout,
    clearTimeout,
    setInterval: () => 0,
    clearInterval: noop,
  };
  sandbox.globalThis = sandbox;
  sandbox.self = sandbox.window;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: 'client.js' });
  assert.ok(loaded, '客户端没有注册模块');
  const runtime = createReactRuntime();
  const exported = loaded.factory((name) => (name === 'react' ? runtime.React : {}));
  return { internals: exported.__internals, runtime, renderer: createRenderer(runtime), calls };
}

async function renderPasses(harness, element, passes = 4) {
  let tree = null;
  for (let pass = 0; pass < passes; pass += 1) {
    tree = harness.renderer.render(element);
    await new Promise((resolve) => setImmediate(resolve));
    if (!harness.runtime.consumeDirty()) break;
  }
  return tree;
}

const overview = (extra = {}) => ({  projects: [{ id: 'p1', title: '星海归途', chapters: 3, target_chapters: 100 }],
  jobs: [],
  queue: { queued: 0, published: 0, books: [] },
  accounts: [],
  ai: { configured: true },
  operations: [],
  ...extra,
});

test('CostsPage 默认 cost tab 真实递归渲染（P1-21）', async () => {
  const harness = loadClient({
    '/costs': {
      summary: { cost_cny: '2.50', calls: 4, input_tokens: 1000, output_tokens: 500, cached_tokens: 100, reasoning_tokens: 0, complete: true, unpriced: 0, unknown_usage: 0 },
      daily: [{ key: '2026-11-01', cost_cny: '1.20' }, { key: '2026-11-02', cost_cny: '0.80' }],
      models: [{ key: 'gpt-x', calls: 2, input_tokens: 100, output_tokens: 50, cost_cny: '1.2' }],
      stages: [{ key: 'writing', cost_cny: '1.2' }],
    },
  });
  const tree = await renderPasses(harness, harness.runtime.React.createElement(harness.internals.CostsPage, {}));
  assert.ok(tree, 'CostsPage 没有返回组件树');
  const activeTab = findByText(tree, '用量与成本');
  assert.ok(activeTab, '缺少“用量与成本”标签');
  assert.equal(activeTab.props['data-active'], 'true', '默认 tab 必须是 cost');
  const bars = findAll(tree, (node) => node.kind === 'element' && node.props.className === 'nh-bar');
  assert.equal(bars.length, 2, '按天成本条形图应渲染两个数据点');
});

test('ReadersPage 有数据时真实渲染，Bars 不再抛 ReferenceError（P1-21）', async () => {
  const harness = loadClient((path) => {
    if (path === '/projects/p1/readers/dictionary') return { metrics: [{ metric: 'chapter_completion_rate', label: '读完率' }], batches: [] };
    if (path.startsWith('/projects/p1/readers/series')) {
      return {
        points: [
          { key: 'k1', chapter_id: 1, value: 42, unit: '%', denominator: 100, denominator_known: true, window: ['2026-11-01', '2026-11-02'], stage: 'ok', batch: 'b1' },
          { key: 'k2', chapter_id: 2, value: 55, unit: '%', denominator: 100, denominator_known: true, window: ['2026-11-02', '2026-11-03'], stage: 'ok', batch: 'b1' },
        ],
        limitations: ['样本仍小'],
      };
    }
    if (path.startsWith('/projects/p1/readers/comments')) return { clusters: [], trace: [] };
    if (path.startsWith('/projects/p1/readers/observations')) return { cards: [], active: [] };
    return {};
  });
  const element = harness.runtime.React.createElement(harness.internals.ReadersPage, { overview: overview() });
  let tree = await renderPasses(harness, element);
  assert.ok(tree, 'ReadersPage 没有返回组件树');
  const trendTab = findByText(tree, '趋势与局限');
  assert.ok(trendTab, '缺少趋势与局限标签');
  trendTab.props.onClick();
  tree = await renderPasses(harness, element, 2);
  const bars = findAll(tree, (node) => node.kind === 'element' && node.props.className === 'nh-bar');
  assert.equal(bars.length, 2, '读者趋势条形图应渲染两个读数点');
  assert.match(textOf(tree), /55/);
});

test('未完成批次使用 id，不再请求 batches/undefined（P1-14）', async () => {
  const harness = loadClient((path) => {
    if (path === '/projects/p1/chapters') return { chapters: [] };
    if (path === '/projects/p1/workflow') return { pending_batches: [{ id: 'abc123def456' }] };
    return {};
  });
  const tree = await renderPasses(harness, harness.runtime.React.createElement(harness.internals.ChaptersPage, {
    overview: overview(),
    allOperations: [],
    studio: { wordCount: '3500' },
    refreshOverview: noop,
  }));
  const button = findByText(tree, '继续原批次');
  assert.ok(button, '没有渲染继续原批次按钮');
  await button.props.onClick();
  const posted = harness.calls.find((call) => call.method === 'POST' && call.path.includes('/batches/'));
  assert.ok(posted, '没有发出批次请求');
  assert.equal(posted.path, '/projects/p1/batches/abc123def456/resume');
  assert.ok(!posted.path.includes('undefined'), `路径不应包含 undefined：${posted.path}`);
  assert.doesNotMatch(source, /batch_id\s*\)/);
});

test('定价 payload 符合 CostRateInput，且同模型多 base_url 独立编辑（P1-15/P2-7）', async () => {
  const harness = loadClient();
  const { buildPricingPayload, pricingRateKey } = harness.internals;
  const data = {
    revision: 4,
    usd_to_cny: null,
    rates: [
      { base_url: 'https://a.example/v1', model: 'gpt-x', currency: 'USD', input: '1', output: '2', cached: '0.5' },
      { base_url: 'https://b.example/v1', model: 'gpt-x', currency: 'USD', input: '3', output: '4', cached: null },
    ],
  };
  const keyA = pricingRateKey(data.rates[0]);
  const keyB = pricingRateKey(data.rates[1]);
  assert.notEqual(keyA, keyB, '同模型不同 base_url 不能共用编辑 key');
  const payload = buildPricingPayload(data, { [keyA]: { input: '9' }, [keyB]: { output: '8' } });
  assert.equal(payload.rates.length, 2);
  assert.equal(payload.rates[0].input_per_million, 9);
  assert.equal(payload.rates[1].input_per_million, 3);
  assert.equal(payload.rates[1].output_per_million, 8);
  assert.equal(payload.rates[1].base_url, 'https://b.example/v1');
  assert.equal(payload.rates[0].currency, 'USD');
  assert.deepEqual(Object.keys(payload.rates[0]).sort(), [
    'base_url', 'cached_per_million', 'currency', 'input_per_million', 'model', 'output_per_million',
  ]);
  assert.equal('usd_to_cny' in payload, false, 'usd_to_cny 为 null 时不能写默认 7.2');
  assert.equal(payload.reprice_unpriced, true);

  const withFx = buildPricingPayload({ ...data, usd_to_cny: 7.11 }, {});
  assert.equal(withFx.usd_to_cny, 7.11);
  assert.equal(withFx.rates[1].cached_per_million, undefined);
});

test('PricingPage 保存时按 CostRateInput 提交且不写默认汇率（P1-15/P2-7）', async () => {
  const rates = [
    { base_url: 'https://a.example/v1', model: 'gpt-x', currency: 'USD', input: '1', output: '2', cached: '0.5' },
    { base_url: 'https://b.example/v1', model: 'gpt-x', currency: 'USD', input: '3', output: '4', cached: null },
  ];
  const harness = loadClient({
    '/costs/pricing': { revision: 2, usd_to_cny: null, rates, models: [] },
  });
  const element = harness.runtime.React.createElement(harness.internals.PricingPage, { embedded: true });
  let tree = await renderPasses(harness, element);
  const rows = findAll(tree, (node) => node.kind === 'element' && node.type === 'tr');
  assert.equal(rows.length, 3, '表头 + 两行同模型不同 base_url 的定价');
  const numberInputs = findAll(tree, (node) => node.kind === 'element' && node.type === 'input' && node.props.type === 'number');
  assert.equal(numberInputs.length, 6);
  numberInputs[0].props.onChange({ target: { value: '9' } });
  tree = await renderPasses(harness, element, 2);
  const save = findByText(tree, '保存定价并重算');
  assert.ok(save, '编辑后应出现保存按钮');
  await save.props.onClick();
  const put = harness.calls.find((call) => call.method === 'PUT' && call.path === '/costs/pricing');
  assert.ok(put, '没有提交定价 PUT');
  assert.equal(put.body.rates.length, 2);
  assert.equal(put.body.rates[0].input_per_million, 9);
  assert.equal(put.body.rates[1].input_per_million, 3, '第二条同模型不同 base_url 的编辑不能串到第一条');
  assert.equal('usd_to_cny' in put.body, false);
  assert.equal(put.body.rates[0].input, undefined);
  assert.equal(put.body.rates[0].model, 'gpt-x');
});

test('JobsPage 空态表单可选账号，发布模式必填账号（P1-17/P1-25）', async () => {
  const harness = loadClient();
  const element = harness.runtime.React.createElement(harness.internals.JobsPage, {
    overview: overview({ accounts: [{ name: 'main', logged_in: true }] }),
    allOperations: [],
    studio: { wordCount: '3500' },
    refreshOverview: noop,
  });
  let tree = await renderPasses(harness, element);
  const modeSelect = findAll(tree, (node) => node.kind === 'element' && node.type === 'select')
    .find((node) => textOf(node).includes('立即发布到番茄'));
  assert.ok(modeSelect, '空态表单缺少投递方式下拉');
  const accountSelect = findAll(tree, (node) => node.kind === 'element' && node.type === 'select')
    .find((node) => textOf(node).includes('main'));
  assert.ok(accountSelect, '空态表单缺少账号选择');

  const createButton = findByText(tree, '创建日更任务');
  await createButton.props.onClick();
  let post = harness.calls.filter((call) => call.method === 'POST' && call.path === '/jobs').at(-1);
  assert.equal(post.body.publication_mode, 'draft_only');
  assert.equal(post.body.account, '');
  assert.equal(post.body.name, '《星海归途》· 日更');

  modeSelect.props.onChange({ target: { value: 'publish_now' } });
  tree = await renderPasses(harness, element, 2);
  const refreshedAccount = findAll(tree, (node) => node.kind === 'element' && node.type === 'select')
    .find((node) => textOf(node).includes('main'));
  refreshedAccount.props.onChange({ target: { value: 'main' } });
  tree = await renderPasses(harness, element, 2);
  await findByText(tree, '创建日更任务').props.onClick();
  post = harness.calls.filter((call) => call.method === 'POST' && call.path === '/jobs').at(-1);
  assert.equal(post.body.publication_mode, 'publish_now');
  assert.equal(post.body.account, 'main');
});

test('排期能力表单保留零容量和未知上限', async () => {
  const harness = loadClient({
    '/jobs/j1/schedule': {
      capability: {lead_time_minutes: 0, max_chapters_per_day: 0, max_scheduled: null},
    },
  });
  const element = harness.runtime.React.createElement(harness.internals.JobsPage, {
    overview: overview({ jobs: [{ id: 'j1', name: '排期任务', publication_mode: 'platform_scheduled' }] }),
    allOperations: [],
    refreshOverview: noop,
  });
  let tree = await renderPasses(harness, element);
  findByText(tree, '排期缓冲（候选）').props.onClick();
  tree = await renderPasses(harness, element);
  await findByText(tree, '记录能力观测').props.onClick();

  const submitted = harness.calls.find((call) => call.method === 'POST' && call.path === '/jobs/j1/schedule/capability');
  assert.equal(submitted.body.lead_time_minutes, 0);
  assert.equal(submitted.body.max_chapters_per_day, 0);
  assert.equal(submitted.body.max_scheduled, null);
});

test('人工排期对账保留空状态字段和后面的日期', async () => {
  const harness = loadClient({ '/jobs/j1/schedule': {} });
  const element = harness.runtime.React.createElement(harness.internals.JobsPage, {
    overview: overview({ jobs: [{ id: 'j1', name: '排期任务', publication_mode: 'platform_scheduled' }] }),
    allOperations: [],
    refreshOverview: noop,
  });
  let tree = await renderPasses(harness, element);
  findByText(tree, '排期缓冲（候选）').props.onClick();
  tree = await renderPasses(harness, element);
  const [textarea] = findAll(tree, (node) => node.type === 'textarea');
  textarea.props.onChange({target: {value: '12,,2026-11-24T08:00:00+08:00'}});
  tree = await renderPasses(harness, element);
  await findByText(tree, '提交对账结果').props.onClick();

  const submitted = harness.calls.find((call) => call.method === 'POST' && call.path === '/jobs/j1/schedule/reconcile');
  assert.deepEqual(submitted.body.rows, [{
    chapter_id: 12, state: 'scheduled', planned_at: '2026-11-24T08:00:00+08:00',
  }]);
});

test('排期核对按钮准确说明重新加入计划的效果', async () => {
  const harness = loadClient({
    '/jobs/j1/schedule': { review: [{ chapter_id: 12, state: 'needs_review' }] },
  });
  const element = harness.runtime.React.createElement(harness.internals.JobsPage, {
    overview: overview({ jobs: [{ id: 'j1', name: '排期任务', publication_mode: 'platform_scheduled' }] }),
    allOperations: [],
    refreshOverview: noop,
  });
  let tree = await renderPasses(harness, element);
  findByText(tree, '排期缓冲（候选）').props.onClick();
  tree = await renderPasses(harness, element);
  const replan = findByText(tree, '确认未排，加入计划');
  assert.ok(replan);
  assert.ok(findByText(tree, '取消本地计划'));
  await replan.props.onClick();

  const submitted = harness.calls.find((call) => call.method === 'POST' && call.path === '/jobs/j1/schedule/resolve');
  assert.equal(submitted.body.resolution, 'planned');
  assert.equal(submitted.body.chapter_id, 12);
});

test('切换排期任务时等待新观测，清空旧任务的对账内容', async () => {
  let secondAvailable = false;
  const harness = loadClient((path) => {
    if (path === '/jobs/j1/schedule') return {target: ['fanqie', 'first', '旧书']};
    if (path === '/jobs/j2/schedule') {
      return secondAvailable ? {target: ['fanqie', 'second', '新书']} : new Error('暂时无法读取排期');
    }
    return {};
  });
  const { React } = harness.runtime;
  const jobElement = (id) => React.createElement(harness.internals.JobsPage, {
    overview: overview({jobs: [{id, name: id, publication_mode: 'platform_scheduled'}]}),
    allOperations: [],
    refreshOverview: noop,
  });
  const first = jobElement('j1');
  let tree = await renderPasses(harness, first);
  findByText(tree, '排期缓冲（候选）').props.onClick();
  tree = await renderPasses(harness, first);
  findAll(tree, (node) => node.type === 'textarea')[0].props.onChange({target: {value: '[]'}});

  const second = jobElement('j2');
  tree = await renderPasses(harness, second);
  assert.equal(findByText(tree, '提交对账结果'), null);
  secondAvailable = true;
  await findByText(tree, '重试读取排期').props.onClick();
  tree = await renderPasses(harness, second);
  const [emptyField] = findAll(tree, (node) => node.type === 'textarea');
  assert.equal(emptyField.props.value, '');
  await findByText(tree, '记录能力观测').props.onClick();
  const saved = harness.calls.find((call) => call.method === 'POST' && call.path === '/jobs/j2/schedule/capability');
  assert.deepEqual(saved.body.expected_target, ['fanqie', 'second', '新书']);
});

test('通知发件箱只为结果未知的记录提供人工确认', async () => {
  const harness = loadClient({
    '/notifications?limit=20': {
      outbox: [{id: 1, state: 'unknown'}, {id: 2, state: 'failed'}, {id: 3, state: 'dead'}],
    },
  });
  const element = harness.runtime.React.createElement(harness.internals.JobsPage, {
    overview: overview({jobs: [{id: 'j1', name: '日更'}]}),
    allOperations: [],
    refreshOverview: noop,
  });
  let tree = await renderPasses(harness, element);
  findByText(tree, '运行与通知').props.onClick();
  tree = await renderPasses(harness, element);
  const buttons = (label) => findAll(tree, (node) => node.type === 'button' && textOf(node) === label);
  assert.equal(buttons('重新入队').length, 3);
  assert.equal(buttons('标为已发').length, 1);
  assert.equal(buttons('标为死信').length, 1);
  const [secret] = findAll(tree, (node) => node.type === 'input' && node.props.type === 'password');
  assert.ok(secret, '录入签名密钥时应遮盖内容');
  await buttons('标为已发')[0].props.onClick();
  assert.ok(harness.calls.some((call) => call.path === '/notifications/outbox/1/resolve'));
});

test('任务进度属于选中的日更任务', async () => {
  const harness = loadClient();
  const { React } = harness.runtime;
  const jobs = [{id: 'j1', name: '当前任务'}, {id: 'j2', name: '其他任务'}];
  const allOperations = [
    {kind: 'daily', status: 'running', identity: 'job:j2', project_id: 'p1', progress: {label: '另一个任务的进度'}},
    {kind: 'daily', status: 'running', identity: 'job:j1', project_id: 'p1', progress: {label: '当前任务的进度'}},
  ];
  const element = React.createElement(harness.internals.JobsPage, {
    overview: overview({jobs}), allOperations, refreshOverview: noop,
  });
  const tree = await renderPasses(harness, element);
  assert.match(textOf(tree), /当前任务的进度/);
  assert.doesNotMatch(textOf(tree), /另一个任务的进度/);
});

test('切换日更任务后忽略迟到的运行详情', async () => {
  let finishFirst;
  const oldDetail = new Promise((resolve) => { finishFirst = resolve; });
  const harness = loadClient((path) => {
    if (path === '/jobs/j1/runs?limit=20') return [{run_id: 'first', publication_mode: 'publish_now', mode: 'serial'}];
    if (path === '/jobs/j2/runs?limit=20') return [{run_id: 'second', publication_mode: 'draft_only', mode: 'batch'}];
    if (path === '/jobs/j1/runs/first') return oldDetail;
    if (path === '/jobs/j2/runs/second') return {run_id: 'second', decision: '当前任务详情'};
    return {};
  });
  const { React } = harness.runtime;
  const jobElement = (id) => React.createElement(harness.internals.JobsPage, {
    overview: overview({jobs: [{id, name: id}]}), refreshOverview: noop,
  });
  const first = jobElement('j1');
  let tree = await renderPasses(harness, first);
  findByText(tree, '运行与通知').props.onClick();
  tree = await renderPasses(harness, first);
  assert.match(textOf(tree), /发布到平台/);
  assert.doesNotMatch(textOf(tree), /serial/);
  const opening = findByText(tree, '查看详情').props.onClick();

  const second = jobElement('j2');
  tree = await renderPasses(harness, second);
  finishFirst({run_id: 'first', decision: '旧任务详情'});
  await opening;
  tree = await renderPasses(harness, second);
  assert.doesNotMatch(textOf(tree), /旧任务详情/);
  await findByText(tree, '查看详情').props.onClick();
  tree = await renderPasses(harness, second);
  assert.match(textOf(tree), /当前任务详情/);
});

test('旧任务保存完成后保留当前任务的编辑内容', async () => {
  let finishRefresh;
  const refreshed = new Promise((resolve) => { finishRefresh = resolve; });
  const harness = loadClient();
  const { React } = harness.runtime;
  const jobElement = (id, book) => React.createElement(harness.internals.JobsPage, {
    overview: overview({jobs: [{id, name: id, book, project: 'fixture'}]}),
    refreshOverview: () => refreshed,
  });
  const first = jobElement('j1', '旧任务作品');
  const tree = await renderPasses(harness, first);
  const saving = findByText(tree, '保存配置').props.onClick();
  await new Promise((resolve) => setImmediate(resolve));

  const second = jobElement('j2', '新任务作品');
  let next = await renderPasses(harness, second);
  const [bookField] = findAll(next, (node) => node.type === 'input' && node.props.value === '新任务作品');
  bookField.props.onChange({target: {value: '新任务编辑中的书名'}});
  next = await renderPasses(harness, second);
  finishRefresh();
  await saving;
  next = await renderPasses(harness, second);
  assert.ok(findAll(next, (node) => node.type === 'input' && node.props.value === '新任务编辑中的书名').length);
});

test('章节版本详情忽略较早、已收起和其他章节的响应', async () => {
  const pending = [];
  const harness = loadClient((path) => {
    const chapter = path.match(/^\/projects\/p1\/chapters\/(\d+)$/);
    if (chapter) return { id: Number(chapter[1]), content: `第 ${chapter[1]} 章当前正文` };
    if (path.endsWith('/workbench')) return { history: { versions: [
      { version_id: 'older', seq: 1 }, { version_id: 'newer', seq: 2, current: true },
    ] } };
    if (path.includes('/versions/')) return new Promise((resolve) => { pending.push(resolve); });
    return {};
  });
  const { React } = harness.runtime;
  const modal = (chapter) => React.createElement(harness.internals.ChapterModal, {
    open: true, projectId: 'p1', chapter, onClose: noop,
  });
  const lookups = (tree) => findAll(tree, (node) => node.type === 'button' && textOf(node) === '查看');
  const first = modal(1);
  let tree = await renderPasses(harness, first);
  findByText(tree, '版本历史').props.onClick();
  tree = await renderPasses(harness, first);
  const [older, newer] = lookups(tree);
  older.props.onClick();
  newer.props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  pending[1]({ version_id: 'newer', body: '最后选择的版本' });
  tree = await renderPasses(harness, first);
  assert.match(textOf(tree), /最后选择的版本/);
  pending[0]({ version_id: 'older', body: '先点后到的版本' });
  tree = await renderPasses(harness, first);
  assert.doesNotMatch(textOf(tree), /先点后到的版本/);
  assert.match(textOf(tree), /最后选择的版本/);

  older.props.onClick();
  findByText(tree, '收起').props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  pending[2]({ version_id: 'older', body: '已收起的版本' });
  tree = await renderPasses(harness, first);
  assert.doesNotMatch(textOf(tree), /已收起的版本/);

  lookups(tree)[0].props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  const second = modal(2);
  tree = await renderPasses(harness, second);
  pending[3]({ version_id: 'older', body: '另一章的版本' });
  tree = await renderPasses(harness, second);
  assert.doesNotMatch(textOf(tree), /另一章的版本/);
  lookups(tree)[1].props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  pending[4]({ version_id: 'newer', body: '当前章节的版本' });
  tree = await renderPasses(harness, second);
  assert.match(textOf(tree), /当前章节的版本/);
});

test('规则反馈和保存期间的刷新保留未提交的预检忽略词', async () => {
  let terms = ['已保存'];
  let finishSave;
  const harness = loadClient((path, method) => {
    if (path === '/projects/p1/chapters/1') return { id: 1 };
    if (path === '/projects/p1/precheck?chapter=1') return {
      ignore_terms: terms,
      findings: [{ rule_id: 'style.test' }],
    };
    if (path === '/projects/p1/precheck/ignore' && method === 'PUT') {
      return new Promise((resolve) => { finishSave = resolve; });
    }
    return {};
  });
  const { React } = harness.runtime;
  const modal = React.createElement(harness.internals.ChapterModal, {
    open: true, projectId: 'p1', chapter: 1, onClose: noop,
  });
  const field = (tree) => findAll(tree, (node) => node.type === 'textarea')[0];
  let tree = await renderPasses(harness, modal);
  findByText(tree, '预检').props.onClick();
  tree = await renderPasses(harness, modal);
  assert.equal(field(tree).props.value, '已保存');
  field(tree).props.onChange({ target: { value: '' } });
  tree = await renderPasses(harness, modal);
  await findByText(tree, '采纳').props.onClick();
  tree = await renderPasses(harness, modal);
  assert.equal(field(tree).props.value, '');

  field(tree).props.onChange({ target: { value: '本次提交' } });
  tree = await renderPasses(harness, modal);
  const saving = findByText(tree, '保存忽略词表').props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  field(tree).props.onChange({ target: { value: '稍后再保存' } });
  terms = ['本次提交'];
  finishSave({ terms });
  await saving;
  tree = await renderPasses(harness, modal);
  assert.equal(field(tree).props.value, '稍后再保存');
});

test('预检读取失败后显示错误并允许重试', async () => {
  let attempts = 0;
  const harness = loadClient((path) => {
    if (path === '/projects/p1/chapters/1') return { id: 1 };
    if (path === '/projects/p1/precheck?chapter=1') {
      attempts += 1;
      if (attempts === 1) return new Error('读取预检超时');
      return { ignore_terms: ['重试读到的词'] };
    }
    return {};
  });
  const { React } = harness.runtime;
  const modal = React.createElement(harness.internals.ChapterModal, {
    open: true, projectId: 'p1', chapter: 1, onClose: noop,
  });
  let tree = await renderPasses(harness, modal);
  findByText(tree, '预检').props.onClick();
  tree = await renderPasses(harness, modal);
  assert.match(textOf(tree), /读取预检超时/);
  findByText(tree, '重试').props.onClick();
  tree = await renderPasses(harness, modal);
  assert.equal(findAll(tree, (node) => node.type === 'textarea')[0].props.value, '重试读到的词');
  assert.doesNotMatch(textOf(tree), /读取预检超时/);
});

test('PublishPage 只显示当前作品的发布任务（login 例外）（P2-2）', async () => {
  const harness = loadClient();
  const tree = await renderPasses(harness, harness.runtime.React.createElement(harness.internals.PublishPage, {
    overview: overview({
      accounts: [{ name: 'main', logged_in: true }],
      operations: [
        { id: 'op-a', kind: 'publish', status: 'running', project_id: 'p1' },
        { id: 'op-b', kind: 'publish', status: 'running', project_id: 'p2' },
        { id: 'op-login', kind: 'login', status: 'awaiting_login' },
      ],
    }),
    refreshOverview: noop,
  }));
  const bars = findAll(tree, (node) => node.kind === 'element' && node.props.className === 'cw-progress-wrap');
  assert.equal(bars.length, 2, '应只保留当前书 publish 与全局 login 两条进度');
});

test('Dashboard 全局操作单独分组，不算当前书（P2-3）', async () => {
  const harness = loadClient({
    '/costs': { summary: {}, daily: [], models: [], stages: [], recent: [] },
    '/projects/p1/chapters': { chapters: [] },
    '/projects/p1/workflow': { steps: [] },
  });
  const tree = await renderPasses(harness, harness.runtime.React.createElement(harness.internals.DashboardPage, {
    overview: overview(),
    allOperations: [{ id: 'global-1', kind: 'generate', status: 'running' }],
    job: null,
    studio: { wordCount: '3500' },
    navigate: noop,
    onOpenChapter: noop,
  }));
  assert.match(textOf(tree), /全局任务/);
  const ribbons = findAll(tree, (node) => node.kind === 'element' && node.props.className === 'cw-gemini-box');
  assert.equal(ribbons.length, 0, '全局任务不应占据当前书的工作流进度条');
});

test('免费渠道兜底 id 与后端一致，登录链接/二维码过滤协议（P1-18/P2-5/P2-6）', () => {
  const harness = loadClient();
  const { FREE_CHANNEL_FALLBACKS, safeHttpUrl, safeQrSrc, loginPollReady, OP_ACTIVE_STATUSES } = harness.internals;
  assert.deepEqual(
    Array.from(FREE_CHANNEL_FALLBACKS, (channel) => channel.id),
    ['codearts', 'buddy', 'workbuddy', 'lobsterai', 'qoder', 'qodercn', 'trae', 'cline', 'loomy', 'raccoon', 'minimax', 'zcode', 'gemini'],
  );
  assert.equal(safeHttpUrl('javascript:alert(1)'), '');
  assert.equal(safeHttpUrl('data:text/html,x'), '');
  assert.equal(safeHttpUrl('https://example.com/login'), 'https://example.com/login');
  assert.equal(safeQrSrc('javascript:alert(1)'), '');
  assert.equal(safeQrSrc('data:image/png;base64,AAAA'), 'data:image/png;base64,AAAA');
  assert.equal(safeQrSrc(''), '');
  assert.equal(loginPollReady({ provider: 'x', accountId: 'pending' }), false);
  assert.equal(loginPollReady({ provider: 'x', accountId: '' }), false);
  assert.equal(loginPollReady({ provider: 'x', accountId: 'x-1' }), true);
  assert.ok(OP_ACTIVE_STATUSES.includes('awaiting_login'));
});

/* ---------------------------------------------------------- Web 控制台 */

function webConsoleHarness() {
  const elements = new Map();
  const form = {
    elements: {},
    querySelector: () => null,
    reportValidity: () => true,
  };
  for (const name of ['name', 'project', 'book', 'publication_mode', 'account', 'daily_times_text', 'chapters_per_run', 'word_count', 'timezone', 'max_revisions', 'approval_mode']) {
    form.elements[name] = { value: '', checked: false, onchange: null };
  }
  form.elements.enabled = { value: '', checked: false, onchange: null };

  const element = (id) => {
    if (!elements.has(id)) {
      elements.set(id, {
        id,
        style: { setProperty: noop },
        dataset: {},
        classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
        textContent: '',
        innerHTML: '',
        value: '',
        checked: false,
        hidden: false,
        disabled: false,
        open: false,
        addEventListener: noop,
        removeEventListener: noop,
        setAttribute: noop,
        appendChild: noop,
        firstElementChild: null,
        querySelector: () => (id === 'action-dialog' ? form : null),
        querySelectorAll: () => [],
        closest: (selector) => (selector === '.file-drop' ? element('sample-file') : null),
        showModal() { this.open = true; },
        close() { this.open = false; },
        remove: noop,
        prepend: noop,
        focus: noop,
      });
    }
    return elements.get(id);
  };
  const document = {
    getElementById: element,
    querySelector: () => null,
    querySelectorAll: () => [],
    createElement: () => element(`created-${Math.random()}`),
    documentElement: { dataset: {} },
    addEventListener: noop,
    removeEventListener: noop,
    body: { classList: { add: noop, remove: noop, toggle: noop, contains: () => false } },
  };
  const sandbox = {
    document,
    window: { addEventListener: noop, removeEventListener: noop, dispatchEvent: noop, NovelCosts: null, NovelProviders: null, NovelMemory: null },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    Intl,
    console,
    setTimeout,
    clearTimeout,
    setInterval: () => 0,
    clearInterval: noop,
    fetch: async () => jsonResponse({ projects: [{ id: 'p1', path: 'O:/A', title: '星海归途', chapters: 0 }], jobs: [], operations: [], accounts: [], queue: { books: [] }, diagnostics: { checks: [] }, ai: {}, settings: {} }),
    AbortController,
    CustomEvent: class {
      constructor(type, init) { this.type = type; this.detail = init && init.detail; }
    },
    confirm: () => false,
    location: { hash: '', assign: noop },
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(appSource, sandbox, { filename: 'app.js' });
  return { sandbox, element, form };
}

function formData(entries) {
  return {
    get(key) { return entries[key]; },
    [Symbol.iterator]() { return Object.entries(entries)[Symbol.iterator](); },
  };
}

test('Web 控制台 jobDialog 支持 publication_mode，draft_only 不要登录账号（P1-24）', async () => {
  const { sandbox, form } = webConsoleHarness();
  vm.runInContext(`
    state.projects = [{ id: 'p1', path: 'O:/A', title: '星海归途' }];
    state.accounts = [];
    globalThis.__dialog = null;
    openDialog = (title, content, onSubmit) => { globalThis.__dialog = { title, content, onSubmit }; };
    closeDialog = () => {};
    toast = () => {};
    refresh = async () => {};
    api = async (path, method, payload) => { globalThis.__api = { path, method, payload }; return {}; };
  `, sandbox);
  vm.runInContext('jobDialog()', sandbox);
  const dialog = sandbox.__dialog;
  assert.ok(dialog, '没有登录账号时仍应打开只存稿任务对话框');
  assert.match(dialog.content, /name="publication_mode"/);
  assert.match(dialog.content, /value="platform_scheduled"/);

  await dialog.onSubmit(formData({
    name: '《星海归途》· 日更', project: 'O:/A', book: '星海归途',
    publication_mode: 'draft_only', account: '', daily_times_text: '09:00',
    chapters_per_run: '2', word_count: '3500', timezone: 'Asia/Shanghai',
    max_revisions: '1', approval_mode: 'unattended',
  }), form);
  assert.equal(sandbox.__api.path, '/api/jobs');
  assert.equal(sandbox.__api.method, 'POST');
  assert.equal(sandbox.__api.payload.publication_mode, 'draft_only');
  assert.equal(sandbox.__api.payload.account, '');

  const publishDialog = sandbox.__dialog;
  await assert.rejects(
    publishDialog.onSubmit(formData({
      name: 'n', project: 'O:/A', book: 'b', publication_mode: 'publish_now', account: '',
      daily_times_text: '09:00', chapters_per_run: '1', word_count: '3500',
      timezone: 'Asia/Shanghai', max_revisions: '1', approval_mode: 'unattended',
    }), form),
    /必须选择已登录账号/,
  );

  vm.runInContext("state.accounts = [{ name: 'main', logged_in: true }];", sandbox);
  const jobDialogFn = vm.runInContext('jobDialog', sandbox);
  jobDialogFn({ id: 'j1', name: 'n', project: 'O:/A', book: 'b', account: 'main', publication_mode: 'platform_scheduled', daily_time: '09:00', timezone: 'Asia/Shanghai', chapters_per_run: 1, word_count: 3500, max_revisions: 1, enabled: true });
  const editDialog = sandbox.__dialog;
  assert.equal(editDialog.title, '编辑日更');
  await editDialog.onSubmit(formData({
    name: 'n', project: 'O:/A', book: 'b', publication_mode: 'platform_scheduled', account: 'main',
    daily_times_text: '09:00', chapters_per_run: '1', word_count: '3500',
    timezone: 'Asia/Shanghai', max_revisions: '1', approval_mode: 'unattended',
  }), form);
  assert.equal(sandbox.__api.path, '/api/jobs/j1');
  assert.equal(sandbox.__api.method, 'PUT');
  assert.equal(sandbox.__api.payload.publication_mode, 'platform_scheduled');
  assert.equal(sandbox.__api.payload.account, 'main');
});

test('默认任务名统一为《书名》· 日更（P2-11）', () => {
  assert.match(source, /`《\$\{project\.title\}》· 日更`/);
  assert.match(appSource, /`《\$\{firstBook\}》· 日更`/);
  assert.match(appSource, /`《\$\{p\.title\}》· 日更`/);
});
