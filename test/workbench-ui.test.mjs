/**
 * Static invariants for the local-Web 直写工作台.
 *
 * These tests deliberately do not boot a browser: they pin the contracts that
 * are easy to break silently — script order, IME safety, the no-innerHTML rule,
 * the draft identity fields, mobile layout, and that every mutation route used
 * by the UI is registered in index.js WRITE_ROUTES.
 */
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const root = new URL('..', import.meta.url);
const read = (path) => readFileSync(new URL(path, root), 'utf8');

const html = read('backend/manager/static/index.html');
const js = read('backend/manager/static/workbench.js');
const css = read('backend/manager/static/workbench.css');
const core = read('backend/manager/static/workbench-core.js');
const indexJs = read('index.js');

const workbenchSection = (() => {
  const start = html.indexOf('id="page-workbench"');
  assert.ok(start >= 0, 'index.html must contain section#page-workbench');
  const open = html.lastIndexOf('<section', start);
  const next = html.indexOf('<section class="page" id="page-jobs"', start);
  assert.ok(open >= 0 && next > open, 'workbench section must be a sibling page section');
  return html.slice(open, next);
})();

const clientSource = read('client.js');

function between(text, begin, end) {
  const start = text.indexOf(begin);
  assert.ok(start >= 0, 'missing generated block start: ' + begin);
  const stop = text.indexOf(end, start + begin.length);
  assert.ok(stop > start, 'missing generated block end: ' + end);
  return text.slice(start + begin.length, stop);
}

function generatedAtelierCss(client) {
  const block = between(client,
    '        // BEGIN GENERATED ATELIER CSS\n',
    '        // END GENERATED ATELIER CSS\n');
  const chunks = [];
  for (const line of block.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const literal = trimmed.endsWith(',') ? trimmed.slice(0, -1) : trimmed;
    if (!/^".*"$/.test(literal)) continue;
    chunks.push(JSON.parse(literal));
  }
  return chunks.join('');
}

function expectedAtelierCss() {
  const fonts = [
    ['manrope', 'Whale Geometric', '200 800'],
    ['notosanssc', 'Whale Text', '100 900'],
    ['notoserifsc', 'Whale Editorial', '400'],
  ].map(([file, family, weight]) => {
    const data = readFileSync(new URL(`assets/fonts/${file}.woff2`, root)).toString('base64');
    return `@font-face{font-family:"${family}";src:url(data:font/woff2;base64,${data}) format("woff2");font-weight:${weight};font-display:swap}`;
  });
  return fonts.join('\n') + '\n' + read('assets/atelier-base.css') + '\n' + read('assets/atelier-native.css');
}

function generatedWorkbenchCore(client) {
  return between(client,
    '        // BEGIN GENERATED WORKBENCH CORE\n',
    '        // END GENERATED WORKBENCH CORE\n');
}

function loadWorkbenchHooks() {
  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    WorkbenchCore: {},
    document: { readyState: 'loading', addEventListener: () => {} },
    window: {},
    localStorage: { getItem: () => null, setItem: () => {} },
    location: { hash: '' },
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(js, sandbox, { filename: 'workbench.js' });
  assert.ok(sandbox.__workbenchTestHooks, 'workbench.js must expose its pure decisions for behaviour tests');
  return sandbox.__workbenchTestHooks;
}

test('workbench assets exist and are non-trivial', () => {
  assert.ok(existsSync(new URL('backend/manager/static/workbench.js', root)));
  assert.ok(existsSync(new URL('backend/manager/static/workbench.css', root)));
  assert.ok(js.length > 40000, 'workbench.js should contain the real implementation');
  assert.ok(css.length > 12000, 'workbench.css should contain the responsive layout');
});

test('index.html loads workbench-core before workbench, both deferred, with css', () => {
  assert.match(html, /<link rel="stylesheet" href="\/static\/workbench\.css">/);
  const coreAt = html.indexOf('src="/static/workbench-core.js"');
  const workbenchAt = html.indexOf('src="/static/workbench.js"');
  assert.ok(coreAt >= 0, 'workbench-core.js must be linked');
  assert.ok(workbenchAt > coreAt, 'workbench-core.js must load before workbench.js');
  assert.match(html.slice(coreAt, workbenchAt), /defer/);
  assert.match(html.slice(workbenchAt, workbenchAt + 120), /defer/);
});

test('nav item and page section are wired', () => {
  assert.match(html, /href="#workbench"[^>]*data-page="workbench"/);
  assert.match(workbenchSection, /<h1 id="workbench-title">/);
  assert.match(workbenchSection, /<textarea id="wb-editor"/);
  assert.match(workbenchSection, /id="wb-project"/);
  assert.match(workbenchSection, /id="wb-outline-view"/);
});

test('every element id referenced by workbench.js exists in index.html', () => {
  const start = js.indexOf('const ELEMENT_IDS = [');
  const end = js.indexOf('];', start);
  assert.ok(start >= 0 && end > start);
  const ids = [...js.slice(start, end).matchAll(/"(wb-[a-z0-9-]+)"/g)].map((match) => match[1]);
  assert.ok(ids.length > 50);
  for (const id of ids) {
    assert.ok(html.includes('id="' + id + '"'), 'index.html is missing #' + id);
  }
});

test('IME composition defers editor writes instead of force-overwriting', () => {
  const hooks = loadWorkbenchHooks();
  assert.equal(hooks.editorWriteBlocked(false, true, false), true, 'composing text must not be overwritten');
  assert.equal(hooks.editorWriteBlocked(false, false, true), true, 'adapter composition must also block writes');
  assert.equal(hooks.editorWriteBlocked(true, true, true), false, 'explicit force is the only bypass');
  assert.equal(hooks.chapterApplyDeferred(true, false), true);
  assert.equal(hooks.chapterApplyDeferred(false, true), true);
  assert.equal(hooks.chapterApplyDeferred(false, false), false);
});

test('a restored draft keeps the version it was based on (D-01)', () => {
  const hooks = loadWorkbenchHooks();
  const current = { version_id: 'v2', sha256: 'b'.repeat(64) };
  const stale = hooks.resolveDraftBaseline(
    { exists: true, baseVersionId: 'v1', baseSha: 'a'.repeat(64), baseContent: 'v1 正文' },
    current,
  );
  assert.equal(stale.baseVersionId, 'v1');
  assert.equal(stale.baseSha, 'a'.repeat(64));
  assert.equal(stale.baseContent, 'v1 正文');
  const fresh = hooks.resolveDraftBaseline({ exists: false }, current);
  assert.equal(fresh.baseVersionId, 'v2');
  assert.equal(fresh.baseSha, 'b'.repeat(64));
  const unbased = hooks.resolveDraftBaseline({ exists: true, baseVersionId: null, baseSha: null }, { version_id: 'v3', content_sha256: 'c' });
  assert.equal(unbased.baseVersionId, '');
  assert.equal(unbased.baseSha, '');
  assert.equal(unbased.blocked, true, 'a draft without its own base must not fall back to v3');
});

test('a null base_content blocks the draft but an empty string is a valid base (D-01R)', () => {
  const hooks = loadWorkbenchHooks();
  const current = { version_id: 'v2', sha256: 'b'.repeat(64), content: '后台新增段落' };
  const missing = hooks.resolveDraftBaseline(
    { exists: true, baseVersionId: 'v1', baseSha: 'a'.repeat(64), baseContent: null },
    current,
  );
  assert.equal(missing.blocked, true, 'unknown base body must never fall back to the current file');
  assert.equal(missing.baseContent, null);
  const empty = hooks.resolveDraftBaseline(
    { exists: true, baseVersionId: 'v1', baseSha: 'a'.repeat(64), baseContent: '' },
    current,
  );
  assert.equal(empty.blocked, false, 'an empty new chapter is a legitimate base');
  assert.equal(empty.baseContent, '');
});

test('draft conflict adoption uses the other draft base and refuses foreign bases (D-01R2)', () => {
  const hooks = loadWorkbenchHooks();
  const local = { baseVersionId: 'v1', baseSha: 'a'.repeat(64), baseContent: 'v1 正文' };

  const same = hooks.conflictDraftBaseline({ base_version_id: 'v1', base_content_sha256: 'a'.repeat(64) }, local);
  assert.equal(same.baseVersionId, 'v1');
  assert.equal(same.baseContent, 'v1 正文', 'same version+hash may reuse the local base body');
  assert.equal(same.blocked, false);

  const content = hooks.conflictDraftBaseline({
    base_version_id: 'v2', base_content_sha256: 'b'.repeat(64), base_content: 'v2 正文',
  }, local);
  assert.equal(content.baseVersionId, 'v2');
  assert.equal(content.baseContent, 'v2 正文');
  assert.equal(content.blocked, false);

  const foreign = hooks.conflictDraftBaseline({ base_version_id: 'v2', base_content_sha256: 'b'.repeat(64) }, local);
  assert.equal(foreign.blocked, true, 'a different base without body must not reuse v1 text');
  assert.equal(foreign.baseContent, null);

  assert.equal(hooks.draftConflictSharesBase(
    { base_version_id: 'v1', base_content_sha256: 'a'.repeat(64) }, local,
  ), true);
  assert.equal(hooks.draftConflictSharesBase(
    { base_version_id: 'v2', base_content_sha256: 'b'.repeat(64) }, local,
  ), false);
  assert.equal(hooks.draftConflictSharesBase({}, local), false);
});

test('pagehide skips keepalive for bfcache and writes only on teardown (D-14K)', () => {
  const hooks = loadWorkbenchHooks();
  assert.equal(hooks.pageHideAction(true, true, false), 'none', 'bfcache must rely on visibilitychange');
  assert.equal(hooks.pageHideAction(false, true, false), 'keepalive');
  assert.equal(hooks.pageHideAction(false, false, false), 'none');
  assert.equal(hooks.pageHideAction(false, true, true), 'none');
});

test('merge-tail warns about drafts in either of the last two chapters (D-09R)', () => {
  const hooks = loadWorkbenchHooks();
  assert.equal(hooks.mergeTailDraftMessage([
    { id: 1, draft: { exists: false } },
    { id: 2, draft: { exists: false } },
  ]), null);
  const warning = hooks.mergeTailDraftMessage([
    { id: 1, draft: { exists: false } },
    { id: 2, draft: { exists: true } },
  ]);
  assert.match(warning, /第 2 章/);
  assert.match(warning, /未提交草稿/);
  const both = hooks.mergeTailDraftMessage([
    { id: 1, draft: { exists: true } },
    { id: 2, draft: { exists: true } },
  ]);
  assert.match(both, /第 1 章、第 2 章/);
});

test('Ctrl+S targets the focused editor instead of always saving a chapter (D-05)', () => {
  const hooks = loadWorkbenchHooks();
  const element = (id, tagName, extra) => ({ id, tagName: tagName || 'TEXTAREA', ...(extra || {}) });
  assert.equal(hooks.ctrlSIntentFor(element('wb-editor')), 'save-version');
  assert.equal(hooks.ctrlSIntentFor(element('wb-title', 'INPUT')), 'save-version');
  assert.equal(hooks.ctrlSIntentFor(element('wb-outline-text')), 'save-outline');
  assert.equal(hooks.ctrlSIntentFor(element('wb-lore-text')), 'save-lore');
  assert.equal(hooks.ctrlSIntentFor(element('wb-meta-master')), 'save-meta');
  assert.equal(hooks.ctrlSIntentFor(element('wb-annotation-input')), 'none');
  assert.equal(hooks.ctrlSIntentFor(element('other', 'DIV')), 'save-version');
});

test('annotation POST matches the backend create_annotation contract (D-02)', () => {
  const hooks = loadWorkbenchHooks();
  const body = hooks.annotationPayload(
    { startCp: 3, endCp: 9, text: '选中的正文' },
    '这里更紧张',
    { exists: true, baseVersionId: 'v1', baseSha: 'a'.repeat(64) },
    'v2', 'b'.repeat(64),
  );
  assert.equal(body.instruction, '这里更紧张');
  assert.equal(body.scope, 'selection');
  assert.equal(body.anchor.char_start, 3);
  assert.equal(body.anchor.char_end, 9);
  assert.equal(body.anchor.quote, '选中的正文');
  assert.equal(body.base_version_id, 'v1');
  assert.equal(body.base_content_sha256, 'a'.repeat(64));
  assert.equal(body.note, undefined, 'backend rejects unknown top-level note fields by ignoring them; the contract field is instruction');
});

test('generated ATELIER CSS is byte-identical to fonts + source stylesheets (D-08)', () => {
  assert.equal(generatedAtelierCss(clientSource), expectedAtelierCss(),
    'client.js CSS drift: run python3 -X utf8 scripts/build-client-ui.py');
  for (const name of ['assets/atelier-base.css', 'assets/atelier-native.css']) {
    assert.doesNotMatch(read(name), /\r/, name + ' must be LF-only');
  }
});

test('generated workbench core blocks match the shared kernel byte-for-byte (D-08)', () => {
  const coreText = core.endsWith('\n') ? core : core + '\n';
  assert.equal(generatedWorkbenchCore(clientSource), coreText,
    'client.js workbench core drift: run python3 -X utf8 scripts/build-client-ui.py');
  assert.equal(read('backend/manager/static/workbench-core.js'), coreText,
    'static workbench core drift: run python3 -X utf8 scripts/build-client-ui.py');
});

test('no contenteditable and no hidden mirror div for caret measurement', () => {
  assert.doesNotMatch(js, /contenteditable/i);
  assert.doesNotMatch(workbenchSection, /contenteditable/i);
  assert.doesNotMatch(js, /mirror/i);
  assert.doesNotMatch(css, /mirror/i);
  assert.match(js, /Core\.floatBarPosition\(/);
});

test('UTF-8 stream decoding is delegated to workbench-core', () => {
  assert.match(core, /decoder\.decode\(chunk,\s*\{\s*stream:\s*true\s*\}\)/);
  assert.doesNotMatch(js, /new TextDecoder/);
  assert.doesNotMatch(js, /\.decode\(/);
  assert.match(js, /new Core\.EditorAdapter\(/);
  assert.match(js, /new Core\.UndoStack\(/);
});

test('workbench.js never assigns innerHTML (all API text uses textContent)', () => {
  assert.doesNotMatch(js, /\.innerHTML\b/);
  assert.doesNotMatch(js, /\binsertAdjacentHTML\b/);
  assert.doesNotMatch(js, /\.outerHTML\b/);
  assert.match(js, /\.textContent\s*=/);
});

test('draft and version payloads carry exact optimistic-concurrency fields', () => {
  for (const field of [
    'expected_draft_id', 'expected_draft_epoch', 'expected_draft_revision',
    'submitted_draft_id', 'submitted_draft_epoch', 'submitted_draft_revision',
    'expected_version_id', 'expected_content_sha256', 'restore_title',
  ]) {
    assert.ok(js.includes(field), 'workbench.js must send ' + field);
  }
  assert.match(js, /DRAFT_DEBOUNCE_MS\s*=\s*1500/);
  assert.match(js, /"draft_conflict"/);
  assert.match(js, /"concurrent_modification"/);
  assert.ok(js.includes('保存后继续输入的内容已保留'), 'draft_preserved notice must be present');
  assert.ok(js.includes('零模型费用'), 'quick-check must show the zero model cost label');
});

test('every mutation endpoint used by the UI exists in index.js WRITE_ROUTES', () => {
  const start = indexJs.indexOf('const WRITE_ROUTES = [');
  assert.ok(start >= 0, 'index.js must define WRITE_ROUTES');
  const end = indexJs.indexOf('];', start);
  assert.ok(end > start);
  const routes = new Set(
    [...indexJs.slice(start, end).matchAll(/'([A-Z]+) ([^']+)'/g)].map((match) => match[1] + ' ' + match[2]),
  );

  const used = [
    ['POST', '/api/projects/:identity/chapters'],
    ['PUT', '/api/projects/:identity/chapters/:chapter'],
    ['DELETE', '/api/projects/:identity/chapters/:chapter'],
    ['PUT', '/api/projects/:identity/chapters/:chapter/draft'],
    ['POST', '/api/projects/:identity/chapters/:chapter/quick-check'],
    ['POST', '/api/projects/:identity/chapters/:chapter/annotations'],
    ['POST', '/api/projects/:identity/chapters/:chapter/restore'],
    ['POST', '/api/projects/:identity/chapters/:chapter/split'],
    ['POST', '/api/projects/:identity/chapters/merge-tail'],
    ['POST', '/api/projects/:identity/import-chapters'],
    ['POST', '/api/projects/:identity/trash/:entry/restore'],
    ['PUT', '/api/projects/:identity/outline/files/:filename'],
    ['PUT', '/api/projects/:identity/outline/meta'],
    ['PUT', '/api/projects/:identity/lore/files/:filename'],
  ];
  for (const [method, path] of used) {
    assert.ok(routes.has(method + ' ' + path), 'missing WRITE_ROUTES entry: ' + method + ' ' + path);
  }

  const tokens = [
    '"/chapters"', '"/chapters/"', '"/draft"', '"/quick-check"', '"/restore"',
    '"/split"', '"/chapters/merge-tail"', '"/import-chapters"', '"/trash"',
    '"/outline/files/"', '"/outline/meta"', '"/lore/files/"',
  ];
  for (const token of tokens) assert.ok(js.includes(token), 'workbench.js must call ' + token);
  assert.match(js, /"DELETE"/);
  assert.match(js, /"PUT"/);
  assert.match(js, /X-Novel-Helper/);
});

test('mobile layout collapses to drawers and a fixed bottom selection bar', () => {
  assert.match(css, /@media \(max-width: 760px\)/);
  const mobile = css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mobile, /\.wb-left[\s\S]*?position:\s*fixed/);
  assert.match(mobile, /\.wb-right[\s\S]*?position:\s*fixed/);
  assert.match(mobile, /\.wb-bubble\s*\{[\s\S]*?display:\s*none/);
  assert.match(css, /\.wb-selbar[\s\S]*?position:\s*fixed/);
});

test('workbench has no inline event handlers and new files are LF-only', () => {
  assert.doesNotMatch(html, /\son(?:click|input|change|submit|keydown|keyup|mouseup|pointerup)=/i);
  for (const [name, text] of [['workbench.js', js], ['workbench.css', css]]) {
    assert.doesNotMatch(text, /\r/, name + ' must be LF-only');
    assert.doesNotMatch(text, /[ \t]+$/m, name + ' must not have trailing whitespace');
  }
});

function loadSharedCore() {
  const sandbox = { console, setTimeout, clearTimeout, TextDecoder, AbortController, ReadableStream, Promise };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(core, sandbox, { filename: 'workbench-core.js' });
  return sandbox.WorkbenchCore;
}

test('saving after undo includes the acknowledgment from an in-flight draft', async () => {
  const source = ['saveDraftNow', 'flushDraftNow', 'saveVersion'].map((name) => {
    const start = `  async function ${name}(`;
    return start + between(js, start, '\n  }') + '\n  }';
  }).join('\n');
  const state = {
    projectId: 'p', currentId: 1, chapterToken: 3, chapterReadToken: 5, dirty: true,
    draft: { exists: false, revision: 0, epoch: 0 },
    draftQueue: new (loadSharedCore().DraftQueue)(),
  };
  const els = { title: { value: 'Title' }, editor: { value: 'Temporary edit' } };
  let startDraft;
  const draftStarted = new Promise((resolve) => { startDraft = resolve; });
  let finishDraft;
  const draftFinished = new Promise((resolve) => { finishDraft = resolve; });
  let submitted;
  const ignore = () => {};
  const sandbox = {
    state, els, clearTimeout, enc: encodeURIComponent,
    updateEditorMeta: ignore, scheduleDraftSave: ignore, updateChapterBadge: ignore,
    chapterDetail: ignore, rememberDraftEpoch: ignore, newOpId: () => 'save-1',
    applySaveResponse: ignore, refreshChapterMeta: ignore, toast: ignore,
    signature: (title, content) => JSON.stringify([title, content]),
    draftPayload: (_title, content) => content,
    draftIdentityFrom: (draft) => draft,
    async putDraft(content) {
      startDraft(content);
      await draftFinished;
      return { draft: { exists: true, id: 'draft-1', revision: 2, epoch: 1 } };
    },
    async api(_path, _method, payload) {
      submitted = payload;
      return {};
    },
  };
  vm.runInNewContext(source, sandbox);
  const inFlight = sandbox.saveDraftNow();
  assert.equal(await draftStarted, 'Temporary edit');
  els.editor.value = 'Original';
  state.dirty = false;
  const versionSave = sandbox.saveVersion();
  finishDraft();
  await Promise.all([inFlight, versionSave]);
  assert.equal(submitted.content, 'Original');
  assert.equal(submitted.submitted_draft_id, 'draft-1');
  assert.equal(submitted.submitted_draft_revision, 2);
  assert.equal(state.chapterToken, 3);
  assert.equal(state.chapterReadToken, 6);
});

test('switching chapters waits if a formal save starts while flushing the draft', async () => {
  const start = '  async function openChapter(';
  const source = start + between(js, start, '\n  }') + '\n  }';
  const state = { projectId: 'p', currentId: 1, dirty: true, chapterToken: 4, chapterReadToken: 8 };
  let finishDraft;
  const draft = new Promise((resolve) => { finishDraft = resolve; });
  const messages = [];
  const sandbox = {
    state,
    flushDraftNow: () => draft,
    toast: (message) => messages.push(message),
  };
  vm.runInNewContext(source, sandbox);
  const switching = sandbox.openChapter(2);
  state.versionSavePending = true;
  finishDraft();
  await switching;
  assert.equal(state.chapterToken, 4);
  assert.equal(state.chapterReadToken, 8);
  assert.equal(state.currentId, 1);
  assert.equal(messages.length, 1);
});

function loadProjectSaveRace() {
  const source = ['loadProject', 'saveVersion'].map((name) => {
    const start = '  async function ' + name + '(';
    return start + between(js, start, '\n  }') + '\n  }';
  }).join('\n');
  const state = {
    projectId: 'first', currentId: 1, chapterToken: 4, chapterReadToken: 8, dirty: true,
    chapter: {}, projects: [{ id: 'second' }], chapters: [], outline: {}, lore: {},
    baseVersionId: 'old-version', baseSha: 'old-sha', draft: { exists: false, revision: 0, epoch: 0 },
  };
  const els = {
    project: { value: 'second' }, title: { value: 'Original title' },
    editor: { value: 'Original body' }, outlineText: {}, loreText: {}, banner: { hidden: false },
  };
  let finishDraft;
  const draft = new Promise((resolve) => { finishDraft = resolve; });
  const requests = [];
  const ignore = () => {};
  const sandbox = {
    state, els, flushDraftNow: () => draft, isEditorBusyComposing: () => false,
    localStorage: { setItem: ignore }, toast: ignore, banner: ignore, hideConflict: ignore,
    setText: ignore, clear: ignore, setView: ignore, startRoomStream: ignore, setEditorEmpty: ignore,
    updateEditorMeta: ignore, scheduleDraftSave: ignore, refreshChapterMeta: ignore,
    applySaveResponse: ignore, newOpId: () => 'formal-save', enc: encodeURIComponent,
    ApiError: class ApiError extends Error {},
    resetChapterState() {
      state.currentId = 0;
      state.chapterToken += 1;
      state.dirty = false;
      state.baseVersionId = '';
      state.baseSha = '';
      state.draft = { exists: false, epoch: 0, revision: 0 };
      els.title.value = '';
      els.editor.value = '';
    },
    async loadChapters() {},
    async api(path, method, payload) {
      requests.push({ path, method, payload });
      return {};
    },
  };
  vm.runInNewContext(source, sandbox);
  return { sandbox, state, els, finishDraft, requests };
}

test('switching projects leaves the editor in place when formal save starts during the same draft', async () => {
  const { sandbox, state, els, finishDraft, requests } = loadProjectSaveRace();
  const switching = sandbox.loadProject('second');
  const saving = sandbox.saveVersion();
  finishDraft();
  await Promise.all([switching, saving]);

  assert.equal(state.projectId, 'first');
  assert.equal(els.project.value, 'first');
  assert.equal(requests.length, 1);
  assert.equal(requests[0].path, '/api/projects/first/chapters/1');
  assert.equal(requests[0].payload.title, 'Original title');
  assert.equal(requests[0].payload.content, 'Original body');
  assert.equal(requests[0].payload.expected_version_id, 'old-version');
});

test('a project switch keeps new text typed while the draft was saving', async () => {
  const { sandbox, state, els, finishDraft, requests } = loadProjectSaveRace();
  const switching = sandbox.loadProject('second');
  els.editor.value = 'Typed while the first draft was saving';
  state.dirty = true;
  finishDraft();
  await switching;

  assert.equal(state.projectId, 'first');
  assert.equal(els.project.value, 'first');
  assert.equal(els.editor.value, 'Typed while the first draft was saving');
  assert.equal(requests.length, 0);
});

test('a project switch completes after the draft captures all editor changes', async () => {
  const { sandbox, state, finishDraft, requests } = loadProjectSaveRace();
  const switching = sandbox.loadProject('second');
  state.dirty = false;
  finishDraft();
  await switching;

  assert.equal(state.projectId, 'second');
  assert.equal(requests.length, 0);
});

test('a stale formal save does not send another editor or clear its save flags', async () => {
  const { sandbox, state, els, finishDraft, requests } = loadProjectSaveRace();
  const saving = sandbox.saveVersion();
  state.chapterToken += 1;
  state.versionSavePending = true;
  state.savingVersion = true;
  els.editor.value = 'Replacement editor';
  finishDraft();
  await saving;

  assert.equal(requests.length, 0);
  assert.equal(state.versionSavePending, true);
  assert.equal(state.savingVersion, true);
});

test('SSE parser honours retry: and 503 reconnects when retryOnError is enabled (D-10)', async () => {
  const Core = loadSharedCore();
  const parser = new Core.SseParser();
  parser.feed('retry: 2500\n\n');
  assert.equal(parser.retry, 2500, 'server retry field must be parsed');

  let attempts = 0;
  const errors = [];
  const connection = Core.connectEventStream({
    url: '/stream',
    retryDelayMs: 5,
    respectRetryField: false,
    retryOnError: true,
    fetchImpl: async () => {
      attempts += 1;
      if (attempts < 3) return { ok: false, status: 503, body: null };
      return { ok: true, status: 200, body: new ReadableStream({ start(controller) { controller.close(); } }) };
    },
    onError: (error) => errors.push(error),
  });
  await new Promise((resolve) => setTimeout(resolve, 80));
  assert.ok(attempts >= 2, '503 must schedule a reconnect instead of closing forever');
  assert.ok(errors.length >= 1);
  connection.close();
  assert.equal(connection.closed, true);
});

test('章节 GET 飞行期间输入不丢：dirty 先落草稿，blocked 先确认 (D-R4-03)', () => {
  const hooks = loadWorkbenchHooks();
  assert.equal(hooks.chapterArrivalAction(false, false), 'apply');
  assert.equal(hooks.chapterArrivalAction(true, false), 'flush');
  assert.equal(hooks.chapterArrivalAction(true, true), 'confirm');
});

test('blocked 草稿缺版本信息时不再承诺 Ctrl+S (D-R4-06)', () => {
  const hooks = loadWorkbenchHooks();
  const identity = { exists: true, baseVersionId: '', baseSha: '' };
  assert.equal(hooks.blockedDraftNeedsBase(identity, { version_id: 'v1' }), true);
  assert.equal(hooks.blockedDraftNeedsBase(
    { exists: true, baseVersionId: 'v1', baseSha: 'a'.repeat(64) }, { version_id: 'v1' },
  ), false, 'a known base version/hash may still use Ctrl+S');
  assert.equal(hooks.blockedDraftNeedsBase(identity, { version_id: '', sha256: '' }), false,
    'a chapter with no version metadata may still use the legacy first save');
  const message = hooks.blockedDraftMessage(identity, { version_id: 'v1' });
  assert.match(message, /无法直接保存/);
  assert.doesNotMatch(message, /可按 Ctrl\+S/);
  assert.match(hooks.blockedDraftMessage(
    { exists: true, baseVersionId: 'v1', baseSha: 'a'.repeat(64) }, { version_id: 'v1' },
  ), /Ctrl\+S/);
});

test('切章后批注 hint/按钮回到检测中状态 (D-02D)', () => {
  const reset = loadWorkbenchHooks().annotationProbeReset();
  assert.equal(reset.annotationsReady, false);
  assert.equal(reset.annotationProbed, false);
  assert.equal(Array.isArray(reset.remoteAnnotations), true);
  assert.equal(reset.remoteAnnotations.length, 0);
  assert.equal(reset.submitDisabled, true);
  assert.match(reset.hint, /正在检测批注接口/);
  assert.match(reset.submitTitle, /正在检测批注接口/);
  assert.match(js, /resetAnnotationProbe\(\)/);
  assert.match(js, /if \(state\.rightTab === "annotations"\) \{[\s\S]{0,80}probeAnnotationEndpoint\(\)/);
});

test('抽屉打开时 page head / mobile bar / dock 都进入 inert (D-04M)', () => {
  const selectors = loadWorkbenchHooks().backgroundInertSelectors();
  for (const selector of ['.sidebar', '.topbar', '.wb-page-head', '.wb-mobile-bar', '.mobile-dock', '#cw-web-dock']) {
    assert.ok(selectors.includes(selector), selector + ' must be inert while the drawer is open');
  }
  assert.match(js, /backgroundInertSelectors\(\)\.forEach/);
});

test('merge-tail 使用排序后的最后两章并提示断号 (D-R4-09)', () => {
  const hooks = loadWorkbenchHooks();
  assert.deepEqual({ ...hooks.mergeTailPair([{ id: 1 }, { id: 2 }]) }, { last: 2, previous: 1, adjacent: true });
  assert.deepEqual({ ...hooks.mergeTailPair([{ id: 2 }, { id: 1 }, { id: 3 }]) }, { last: 3, previous: 2, adjacent: true });
  assert.deepEqual({ ...hooks.mergeTailPair([{ id: 1 }, { id: 3 }]) }, { last: 3, previous: 1, adjacent: false });
  assert.deepEqual({ ...hooks.mergeTailPair([{ id: 1 }]) }, { last: 0, previous: 0, adjacent: false });
  const warning = hooks.mergeTailDraftMessage([
    { id: 1, draft: { exists: true } },
    { id: 2, draft: { exists: true } },
  ]);
  assert.match(warning, /合并目标章/);
  assert.match(warning, /会保留/);
  assert.match(js, /最后两章不连续/);
});

test('blocked + dirty 的 pending 章节必须先确认 (D-R4-07)', () => {
  const start = js.indexOf('async function commitPendingChapter');
  const end = js.indexOf('function setEditorEmpty', start);
  assert.ok(start >= 0 && end > start);
  const commit = js.slice(start, end);
  assert.match(commit, /state\.draftBlocked/);
  assert.match(commit, /window\.confirm/);
});

test('标题/大纲/设定的 IME 组合不会被自动保存截断 (D-IME2)', () => {
  assert.match(js, /on\(els\.title, "compositionstart"/);
  assert.match(js, /state\.composing \|\| state\.titleComposing/);
  const outline = js.slice(js.indexOf('async function saveOutlineFile'), js.indexOf('function renderOutlineMeta'));
  assert.match(outline, /state\.outlineComposing/);
  const lore = js.slice(js.indexOf('async function saveLoreFile'), js.indexOf('/* ----------------------------------------------------------------- search */'));
  assert.match(lore, /state\.loreComposing/);
});

test('更多菜单支持方向键进入与 Escape 收起 (D-ARIA1)', () => {
  assert.match(js, /function handleMoreMenuKeyDown/);
  assert.match(js, /els\.moreMenu\.querySelectorAll\('\[role="menuitem"\]:not\(\[disabled\]\)'\)/);
  assert.match(js, /event\.key === "Escape"/);
});

test('冲突载入/草稿响应都绑定发起时的章节 token (D-R4-01/D-R4-04/D-R4-05)', () => {
  const resolve = js.slice(js.indexOf('async function resolveConflict'),
    js.indexOf('/* ------------------------------------------------------------- selection */'));
  assert.ok(resolve.length > 2000);
  assert.match(resolve, /const chapterToken = state\.chapterToken/);
  assert.match(resolve, /fetchConflictDraftBase\(current, \{ chapterId: chapterId, projectId: projectId \}\)/);
  assert.ok((resolve.match(/stillCurrent\(\)/g) || []).length >= 2,
    'both reload and merge must re-check the chapter after their await');
  const reload = resolve.slice(resolve.indexOf('if (action === "reload")'), resolve.indexOf('if (action === "merge")'));
  assert.ok(reload.indexOf('setEditorValue') >= 0);
  assert.ok(reload.indexOf('state.draft = nextDraft') > reload.indexOf('setEditorValue'),
    'the editor write must succeed before the adopted draft identity is stored (D-R4-04)');

  const save = js.slice(js.indexOf('async function saveDraftNow'), js.indexOf('async function putDraft'));
  assert.match(save, /const chapterToken = state\.chapterToken/);
  assert.match(save, /chapterToken !== state\.chapterToken/);
  assert.match(save, /chapterId !== state\.currentId/);
});


test('761–767px stays on the desktop dock and desktop workbench layout (D-16)', () => {
  const overlapAt = css.indexOf('@media (min-width: 761px) and (max-width: 767px)');
  assert.ok(overlapAt >= 0, 'the 761–767px overlap must be handled explicitly');
  const overlap = css.slice(overlapAt);
  assert.match(overlap, /\.mobile-dock\s*\{[\s\S]*?display:\s*none/);
  assert.match(overlap, /main:not\(\.pair-shell\)\s*\{[\s\S]*?padding-bottom:\s*42px/);
  assert.match(css, /@media \(max-width: 760px\)/, 'workbench mobile breakpoint must end at 760px');
});

test('前后端 SSE 自回声抑制、切书元数据隔离与 author_confirmed 中文标签一致', () => {
  const client = read('client.js');
  const appJs = read('backend/manager/static/app.js');

  assert.match(js, /if \(kind === "draft_saved"[\s\S]*?detail\.draft_id === state\.draft\.id/);
  assert.match(js, /if \(kind === "chapter_saved"[\s\S]*?detail\.version_id === state\.baseVersionId/);
  assert.match(js, /const projectId = state\.projectId;[\s\S]*?if \(projectId !== state\.projectId\) return;/);

  assert.match(client, /preserveSameChapterText/);
  assert.match(client, /if \(kind === 'draft_saved'[\s\S]*?detail\.draft_id === identityRef\.current\.draft_id/);
  assert.match(client, /if \(kind === 'chapter_saved'[\s\S]*?detail\.version_id === baseRef\.current\.version_id/);
  assert.match(client, /author_confirmed[\s\S]*?作者已定稿/);
  assert.match(appJs, /"author_confirmed"\?"作者已定稿"/);
});
