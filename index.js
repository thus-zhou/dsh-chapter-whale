/**
 * dsh-chapter-whale — Host half.
 *
 * Three jobs:
 *   1. Expose the 小说助手 manager (127.0.0.1:8765) on this origin so the native
 *      panel can call it without CORS.
 *   2. Start the manager silently when it is not running, then wait for readiness.
 *   3. Give the Agent a `novel_helper` tool over the same HTTP surface.
 *
 * Security model (see DETAIL.md §Security):
 *   gate 1  Host header must be a loopback authority — blocks DNS rebinding.
 *   gate 2  Origin / Sec-Fetch-Site must be same-origin — blocks cross-site writes.
 *   gate 3  Every plugin endpoint except `_session` needs a per-process bearer
 *           token. The token is handed out same-origin only, so a cross-site page
 *           can neither read it (no CORS) nor send it (custom header = preflight).
 *   gate 4  Only whitelisted method+path pairs may mutate the manager.
 *
 * The plugin itself writes nothing into the 小说助手 project; it only reads files
 * to report state and spawns the manager the user configured.
 */
import Schema from '@deepseek-ai/schemastery';
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { Agent as HttpAgent, request as httpRequest } from 'node:http';
import { Readable } from 'node:stream';
import {
  closeSync,
  existsSync,
  mkdirSync,
  openSync,
  readFileSync,
  readSync,
  readdirSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { spawn, spawnSync } from 'node:child_process';
import { join, resolve } from 'node:path';
import { managedRoot, managedPythonPath, runtimeAvailable, prepareManaged, managedEnvironment,
  readRunDescription, compareRunDescription, writeRunDescription, normalizePath,
  expectedManagerRelease, stopForUpgrade, restartSerialCoordinator } from './managed-runtime.mjs';
import { DshModelBridge } from './dsh-model-bridge.mjs';

const PLUGIN_ID = 'dsh-chapter-whale';
const ROUTE = '/novel-helper';
const SERVICE_PATH = `${ROUTE}/_service`;
const SESSION_PATH = `${ROUTE}/_session`;
const STOP_PATH = `${ROUTE}/_stop`;
const TOKEN_HEADER = 'x-novel-helper-token';
const API_VERSION = 1;

const STOP_WAIT_MS = 12_000;

const DEFAULT_PORT = 18765;
const PROBE_TIMEOUT_MS = 1800;
const DEFAULT_START_TIMEOUT_MS = 75_000;
const DEFAULT_UPSTREAM_TIMEOUT_MS = 180_000;
// 审计 C-40：manager 的全局上限是 32MB；插件端保持同一数值，避免
// 32–64MB 的上传先被代理接收、再被 manager 413。
const DEFAULT_MAX_BODY_BYTES = 32 * 1024 * 1024;

export const name = PLUGIN_ID;
export const inject = ['tools'];

/** Runtime configuration. Every field is optional; defaults live in resolveConfig. */
export const Config = Schema.object({
  rootDir: Schema.string().description(
    '高级选项：连接已有小说助手目录。普通用户留空，自动使用内置环境。',
  ),
  python: Schema.string().description(
    '高级选项：覆盖解释器。普通用户留空，使用内置 Python。',
  ),
  port: Schema.natural().min(1).max(65535).default(DEFAULT_PORT).description(
    'manager 监听端口（仅 127.0.0.1）。',
  ),
  autoStart: Schema.boolean().default(true).description('服务未运行时是否自动拉起 manager。'),
  allowLanStart: Schema.boolean().default(false).description(
    '拉起 manager 时是否传 --lan（仅在本机已配置设备配对时开启）。',
  ),
  startTimeoutMs: Schema.natural().min(1_000).max(600_000).default(DEFAULT_START_TIMEOUT_MS),
  stopOnDispose: Schema.boolean().default(false).description(
    '插件卸载/宿主退出时，是否停止本插件拉起的 manager（默认关闭：正在跑的长任务不应被 HMR 打断）。',
  ),
  upstreamTimeoutMs: Schema.natural().min(1_000).max(600_000).default(DEFAULT_UPSTREAM_TIMEOUT_MS),
  maxBodyBytes: Schema.natural().min(1_024).default(DEFAULT_MAX_BODY_BYTES),
  agentV1: Schema.boolean().default(true).description(
    '对话式 Agent：在码章鲸面板里直接和 AI 对话，由 AI 建书、写章、排日更。关闭后回退旧版按钮式工具。',
  ),
});

/* ------------------------------------------------------------------ config */

/** Candidate interpreter paths, most specific first. Cross-platform on purpose. */
function pythonCandidates(rootDir, platform = process.platform) {
  const local = platform === 'win32'
    ? [join(rootDir, '.venv', 'Scripts', 'python.exe'), join(rootDir, 'venv', 'Scripts', 'python.exe')]
    : [join(rootDir, '.venv', 'bin', 'python3'), join(rootDir, '.venv', 'bin', 'python')];
  return local;
}

function defaultPython(rootDir, platform = process.platform) {
  for (const candidate of pythonCandidates(rootDir, platform)) {
    try {
      if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
    } catch {
      /* ignore unreadable candidate */
    }
  }
  return platform === 'win32' ? 'python' : 'python3';
}

/**
 * Normalize and validate the plugin configuration.
 * @param config - raw Cordis row config.
 * @returns resolved runtime configuration.
 * @throws {Error} for out-of-range numbers or a configured rootDir that is not a directory.
 */
export function resolveConfig(config = {}) {
  const rawPort = config.port ?? DEFAULT_PORT;
  const port = Number(rawPort);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error(`${PLUGIN_ID}: port 必须是 1-65535 的整数，收到 ${String(rawPort)}`);
  }

  const rawRoot = typeof config.rootDir === 'string' ? config.rootDir.trim() : '';
  const rootDir = rawRoot ? resolve(rawRoot) : managedRoot();
  if (rawRoot) {
    let stat;
    try {
      stat = statSync(rootDir);
    } catch {
      throw new Error(`${PLUGIN_ID}: rootDir 不存在：${rootDir}`);
    }
    if (!stat.isDirectory()) throw new Error(`${PLUGIN_ID}: rootDir 不是目录：${rootDir}`);
  }

  const python = String(config.python || '').trim() || (rawRoot ? defaultPython(rootDir) : managedPythonPath(rootDir));
  const entry = join(rootDir, 'manager', 'app.py');

  return {
    port,
    managed: !rawRoot,
    rootDir,
    python,
    entry,
    configuredRoot: Boolean(rawRoot),
    entryExists: existsSync(entry),
    autoStart: config.autoStart !== false,
    allowLanStart: config.allowLanStart === true,
    startTimeoutMs: Number(config.startTimeoutMs) || DEFAULT_START_TIMEOUT_MS,
    stopOnDispose: config.stopOnDispose === true,
    upstreamTimeoutMs: Number(config.upstreamTimeoutMs) || DEFAULT_UPSTREAM_TIMEOUT_MS,
    maxBodyBytes: Number(config.maxBodyBytes) || DEFAULT_MAX_BODY_BYTES,
    agentV1: config.agentV1 !== false,
  };
}

function baseUrl(config) {
  return `http://127.0.0.1:${config.port}`;
}

/* --------------------------------------------------------- access control */

const LOOPBACK_AUTHORITIES = new Set(['127.0.0.1', 'localhost', '[::1]']);

/**
 * Read the hostname out of a Host header without trusting its port.
 * @param authority - raw `host` header value.
 * @returns lower-cased hostname, or undefined when the header is unusable.
 */
export function hostnameOf(authority) {
  if (typeof authority !== 'string') return undefined;
  const raw = authority.trim().toLowerCase();
  if (!raw) return undefined;
  if (raw.startsWith('[')) {
    const end = raw.indexOf(']');
    return end === -1 ? raw : raw.slice(0, end + 1);
  }
  const colon = raw.lastIndexOf(':');
  const hostname = colon === -1 ? raw : raw.slice(0, colon);
  return hostname || undefined;
}

/**
 * Gate 1: the request must address this machine by a loopback name.
 * Blocks DNS rebinding, where an attacker domain resolves to 127.0.0.1.
 */
export function isLoopbackAuthority(authority) {
  const hostname = hostnameOf(authority);
  return hostname !== undefined && LOOPBACK_AUTHORITIES.has(hostname);
}

/**
 * 审计 C-44 / P4-D05：Host 头可以被 LAN 客户端伪造成 127.0.0.1；真正的回环判定
 * 必须看套接字的对端地址，缺少 remoteAddress 时按 fail-closed 拒绝。
 */
export function isLoopbackRemote(request) {
  const address = request?.socket?.remoteAddress;
  if (address === undefined || address === null || address === '') return false;
  const normalized = String(address).replace(/^::ffff:/i, '');
  return normalized === '127.0.0.1' || normalized === '::1';
}

/**
 * Gate 2: browser-originated requests must be same-origin with the Host header.
 * Non-browser clients (no Origin, no Sec-Fetch-Site) pass; they are local
 * processes that could reach the manager port directly anyway.
 * @returns undefined when allowed, otherwise a machine-readable reason.
 */
export function originProblem(headers, authority) {
  const site = headers['sec-fetch-site'];
  if (typeof site === 'string' && site !== 'same-origin' && site !== 'none') {
    return 'cross-site-request';
  }
  const origin = headers.origin;
  if (origin === undefined) return undefined;
  if (origin === 'null') return 'opaque-origin';
  let parsed;
  try {
    parsed = new URL(String(origin));
  } catch {
    return 'malformed-origin';
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return 'unsupported-origin-scheme';
  const expected = String(authority || '').trim().toLowerCase();
  if (!expected || parsed.host.toLowerCase() !== expected) return 'cross-origin-request';
  return undefined;
}

/**
 * Gate 4: the mutation surface. Every entry below mirrors a manager route that
 * the panel legitimately calls; `:name` matches exactly one decoded segment.
 * Anything absent from this table is refused before a socket to the manager opens.
 */
const WRITE_ROUTES = [
  'POST /api/projects',
  'POST /api/projects/create',
  'POST /api/projects/:identity/chapters',
  'DELETE /api/projects/:identity/chapters/:chapter',
  'PUT /api/projects/:identity/chapters/:chapter',
  'PUT /api/projects/:identity/chapters/:chapter/draft',
  'DELETE /api/projects/:identity/chapters/:chapter/draft',
  'POST /api/projects/:identity/chapters/:chapter/quick-check',
  'POST /api/projects/:identity/chapters/:chapter/split',
  'POST /api/projects/:identity/chapters/merge-tail',
  'POST /api/projects/:identity/import-chapters',
  'POST /api/projects/:identity/trash/:entry/restore',
  'POST /api/projects/:identity/chapters/:chapter/author-confirm',
  'POST /api/projects/:identity/chapters/:chapter/author-confirm/clear-quality-veto',
  'DELETE /api/projects/:identity/chapters/:chapter/author-confirm',
  'POST /api/projects/:identity/chapters/:chapter/sync-memory',
  'PUT /api/projects/:identity/outline/files/:filename',
  'POST /api/projects/:identity/outline/files',
  'PUT /api/projects/:identity/outline/meta',
  'PUT /api/projects/:identity/lore/files/:filename',
  'POST /api/projects/:identity/backup',
  'POST /api/projects/:identity/rollback/export-legacy',
  'POST /api/projects/:identity/chapters/:chapter/annotations',
  'PATCH /api/projects/:identity/chapters/:chapter/annotations/:annotation',
  'DELETE /api/projects/:identity/chapters/:chapter/annotations/:annotation',
  'POST /api/projects/:identity/chapters/:chapter/annotations/run',
  'POST /api/projects/:identity/chapters/:chapter/annotations/:annotation/followup',
  'POST /api/projects/:identity/chapters/:chapter/revision/apply-hunks',
  'POST /api/projects/:identity/chapters/:chapter/revision/reject-hunks',
  'POST /api/projects/:identity/chapters/:chapter/revision/undo-apply',
  'POST /api/chief/messages',
  'POST /api/projects/:identity/chief/messages',
  'POST /api/projects/:identity/chief/topics',
  'POST /api/projects/:identity/chief/directives',
  'POST /api/projects/:identity/chief/route',
  'POST /api/projects/:identity/chief/commands',
  'POST /api/projects/:identity/approvals/:approval/resolve',
  'POST /api/projects/:identity/approvals/:approval/capability',
  'POST /api/projects/:identity/approvals/:approval/recreate',
  'POST /api/projects/:identity/costs/resolve-gaps',
  'POST /api/projects/:identity/directives/:directive/amend',
  'POST /api/projects/:identity/directives/:directive/amendments/:amendment/evaluate',
  'POST /api/projects/:identity/directives/:directive/amendments/:amendment/release',
  'POST /api/projects/:identity/directives/:directive/cancel',
  'POST /api/projects/:identity/tasks/:task/retry',
  'POST /api/projects/:identity/automation/pause',
  'POST /api/system/ai/pause',
  'POST /api/projects/:identity/world-state/facts',
  'POST /api/projects/:identity/book-directives/scan',
  'POST /api/projects/:identity/book-directives/:directive/execute',
  'POST /api/projects/:identity/directives/:directive/resume',
  'POST /api/projects/:identity/world/facts',
  'POST /api/projects/:identity/world/facts/:fact/ignore',
  'POST /api/projects/:identity/world/facts/:fact/confirm',
  'POST /api/projects/:identity/world/facts/:fact/reject',
  'POST /api/projects/:identity/world/cards',
  'POST /api/projects/:identity/world/extract',
  'POST /api/projects/:identity/world/causal-scan',
  'POST /api/projects/:identity/world/exemptions',
  'POST /api/projects/:identity/tasks',
  'POST /api/projects/:identity/tasks/claim',
  'POST /api/projects/:identity/tasks/pause',
  'POST /api/projects/:identity/tasks/resume',
  'POST /api/projects/:identity/tasks/recover',
  'POST /api/projects/:identity/tasks/:task/renew',
  'POST /api/projects/:identity/tasks/:task/commit',
  'POST /api/projects/:identity/tasks/:task/complete',
  'POST /api/projects/:identity/tasks/:task/fail',
  'POST /api/projects/:identity/quality/:chapter/review',
  'POST /api/projects/:identity/diagnostics/gc',
  'POST /api/projects/:identity/diagnostics/export',
  'POST /api/projects/:identity/diagnostics/heal',
  'POST /api/system/diagnostics/recover',
  'POST /api/projects/:identity/creative/chat',
  'POST /api/projects/:identity/creative/expand',
  'PUT /api/projects/:identity/creative',
  'POST /api/projects/:identity/memory/items',
  'PUT /api/projects/:identity/memory/items/:item',
  'POST /api/projects/:identity/memory/items/:item/archive',
  'PUT /api/projects/:identity/memory/items/:item/correct',
  'POST /api/projects/:identity/memory/candidates/:chapter/commit',
  'POST /api/projects/:identity/characters',
  'PUT /api/projects/:identity/characters/:person/correct',
  'POST /api/projects/:identity/characters/candidates/:chapter/commit',
  'POST /api/projects/:identity/foreshadow/:item/transition',
  'POST /api/projects/:identity/continuity/index',
  'POST /api/projects/:identity/continuity/rebuild',
  'POST /api/projects/:identity/memory/rebuild',
  'POST /api/projects/:identity/samples',
  'POST /api/projects/:identity/samples/:sample/learn',
  'POST /api/projects/:identity/samples/:sample/delete',
  'PUT /api/projects/:identity/style-profile',
  'POST /api/projects/:identity/style-profile/rebuild',
  'POST /api/projects/:identity/plan',
  'POST /api/projects/:identity/batches/:batch/resume',
  'POST /api/projects/:identity/batches/:batch/abandon',
  'POST /api/projects/:identity/chapters/:chapter/polish',
  'POST /api/projects/:identity/chapters/:chapter/review',
  'POST /api/projects/:identity/chapters/:chapter/approve-review',
  'POST /api/projects/:identity/chapters/:chapter/revision',
  'POST /api/projects/:identity/chapters/:chapter/revision/accept',
  'POST /api/projects/:identity/chapters/:chapter/revision/reject',
  'POST /api/projects/:identity/chapters/:chapter/restore',
  'PUT /api/projects/:identity/precheck/ignore',
  'POST /api/projects/:identity/precheck/action',
  'POST /api/projects/:identity/readers/preview',
  'POST /api/projects/:identity/readers/import',
  'DELETE /api/projects/:identity/readers/batches/:batch',
  'POST /api/projects/:identity/readers/comments',
  'POST /api/projects/:identity/readers/observations',
  'POST /api/projects/:identity/readers/observations/expire',
  'POST /api/projects/:identity/readers/observations/:card/action',
  'PUT /api/projects/:identity/browser/target',
  'POST /api/projects/:identity/browser/launch',
  'POST /api/projects/:identity/browser/stop',
  'POST /api/projects/:identity/browser/login',
  'POST /api/projects/:identity/browser/readonly',
  'POST /api/projects/:identity/browser/publish',
  'POST /api/projects/:identity/browser/publish/reconcile',
  'PUT /api/projects/:identity/publish/target',
  'POST /api/projects/:identity/publish/export',
  'POST /api/projects/:identity/publish/bind',
  'POST /api/projects/:identity/publish/authorize',
  'POST /api/projects/:identity/publish/submit',
  'POST /api/projects/:identity/publish/reconcile',
  'PUT /api/projects/:identity/outline',
  'POST /api/projects/:identity/generate',
  'POST /api/projects/:identity/stage',
  'POST /api/accounts/login',
  'POST /api/accounts/:name/confirm-login',
  'POST /api/publish',
  'POST /api/publish/preview',
  'POST /api/jobs',
  'PUT /api/jobs/:identity',
  'DELETE /api/jobs/:identity',
  'POST /api/jobs/:identity/run',
  'POST /api/jobs/:identity/recover',
  'POST /api/jobs/:identity/approve',
  'POST /api/jobs/:identity/schedule/preview',
  'POST /api/jobs/:identity/schedule/capability',
  'POST /api/jobs/:identity/schedule/apply',
  'POST /api/jobs/:identity/schedule/stop',
  'POST /api/jobs/:identity/schedule/resume',
  'POST /api/jobs/:identity/schedule/resolve',
  'POST /api/jobs/:identity/schedule/reconcile',
  'POST /api/jobs/:identity/notifications/resolve',
  'POST /api/notifications/recipients',
  'POST /api/notifications/recipients/:recipient/test',
  'DELETE /api/notifications/recipients/:recipient',
  'POST /api/notifications/outbox/:row/requeue',
  'POST /api/notifications/outbox/:row/resolve',
  'POST /api/operations/:identity/cancel',
  'PUT /api/ai',
  'PUT /api/ai/roles',
  'POST /api/ai/models',
  'POST /api/ai/test',
  'POST /api/ai/roles/:role/test',
  'POST /api/ai/roles/test',
  'POST /api/ai/providers',
  'PUT /api/ai/providers/:identity',
  'DELETE /api/ai/providers/:identity',
  'POST /api/ai/providers/:identity/models',
  'POST /api/ai/providers/:identity/test',
  'POST /api/ai/providers/:identity/reprice',
  'PUT /api/ai/bindings',
  'POST /api/ai/providers/migrate',
  'POST /api/ai/providers/dsh/import',
  'POST /api/ai/chatgpt/login',
  'PUT /api/ai/limits',
  'DELETE /api/ai/chatgpt',
  'POST /api/ai/openrouter/login',
  'DELETE /api/ai/openrouter',
  'POST /api/ai/free-channels/scan',
  'POST /api/ai/free-channels/import',
  'PUT /api/settings',
  'PUT /api/costs/pricing',
  'POST /api/free-model/start',
  'POST /api/free-model/refresh',
  'POST /api/free-model/rpc',
  'PUT /api/free-model/pool',
  'POST /api/access/code',
  'POST /api/access/pair',
  'POST /api/access/logout',
  'DELETE /api/access/devices/:identity',
].map((spec) => {
  const [method, pattern] = spec.split(' ');
  return { method, segments: pattern.split('/').filter(Boolean) };
});

function routeMatches(route, method, segments) {
  if (route.method !== method) return false;
  if (route.segments.length !== segments.length) return false;
  for (let index = 0; index < segments.length; index += 1) {
    const expected = route.segments[index];
    if (!expected.startsWith(':') && expected !== segments[index]) return false;
  }
  return true;
}

const AUTHOR_ROUTES = [
  '/api/chief/messages',
  '/api/projects/:identity/chief/messages',
  '/api/projects/:identity/approvals/:approval/resolve',
  '/api/projects/:identity/approvals/:approval/capability',
  '/api/projects/:identity/approvals/:approval/recreate',
  '/api/projects/:identity/costs/resolve-gaps',
  '/api/projects/:identity/chapters/:chapter/author-confirm/clear-quality-veto',
].map((path) => ({ method: 'POST', segments: path.split('/').filter(Boolean) }));

/**
 * @returns whether `method path` is a whitelisted mutation of the manager.
 */
export function allowsMutation(method, segments) {
  // v1 writes are authenticated by the author bearer token in the sub-app;
  // the proxy only decides whether the method+path shape may pass through.
  if (segments[0] === 'api' && segments[1] === 'v1') return !SAFE_METHODS.has(String(method).toUpperCase());
  return WRITE_ROUTES.some((route) => routeMatches(route, method, segments));
}

/** Reads are side-effect free in this manager; writes are never implicitly allowed. */
export function allowsRead(segments) {
  return segments.length >= 2 && segments[0] === 'api' && segments[1] !== '_service';
}

const SAFE_METHODS = new Set(['GET', 'HEAD']);

/* ------------------------------------------------------------------ policy */

/**
 * Turn a raw request target into the decoded segment list the policy matches on.
 * Rejects anything whose decoded form could address a different upstream path.
 * @returns segments, or a rejection reason.
 */
export function parseTarget(rawTarget) {
  const raw = String(rawTarget || '/');
  if (!raw.startsWith(`${ROUTE}/`) && raw !== ROUTE) return { error: 'outside-route' };
  if (raw.includes('#') || /[\r\n\0]/.test(raw)) return { error: 'invalid-target' };
  const queryAt = raw.indexOf('?');
  const pathname = queryAt === -1 ? raw : raw.slice(0, queryAt);
  const search = queryAt === -1 ? '' : raw.slice(queryAt);
  const suffix = pathname.slice(ROUTE.length) || '/';

  let decoded;
  try {
    decoded = decodeURIComponent(suffix);
  } catch {
    return { error: 'invalid-encoding' };
  }
  // Second check on the decoded form (audit item 14): separators and dot
  // segments that only appear after decoding are refused too.
  if (decoded.includes('\\')) return { error: 'backslash' };
  if (decoded.includes('\0')) return { error: 'nul-byte' };
  if (!decoded.startsWith('/')) return { error: 'bad-prefix' };
  const segments = decoded.split('/').slice(1);
  if (segments.some((part) => part === '' || part === '.' || part === '..')) {
    return { error: 'dot-segment' };
  }
  if (segments.some((part) => part.includes('%') || part.includes('?') || part.includes('#'))) {
    return { error: 'encoded-separator' };
  }
  return { segments, search, suffix };
}

/* ------------------------------------------------------------------ helpers */

const delay = (ms) => new Promise((done) => setTimeout(done, ms));

function logDir(config) {
  return join(config.rootDir, 'integration_data', 'manager-logs');
}

/** Last N characters of a log file, for honest failure reporting. */
function tailFile(path, limit = 4000) {
  try {
    const size = statSync(path).size;
    const start = Math.max(0, size - limit);
    const fd = openSync(path, 'r');
    try {
      const buffer = Buffer.alloc(Math.min(limit, size));
      readSync(fd, buffer, 0, buffer.length, start);
      return buffer.toString('utf8');
    } finally {
      closeSync(fd);
    }
  } catch {
    return '';
  }
}

function lastSpawnedLog(config) {
  try {
    const dir = logDir(config);
    if (!existsSync(dir)) return { out: '', err: '' };
    const files = readdirSync(dir)
      .filter((entry) => entry.endsWith('.plugin.err.log'))
      .sort();
    if (!files.length) return { out: '', err: '' };
    const newest = files[files.length - 1];
    return {
      name: newest,
      err: tailFile(join(dir, newest)),
      out: tailFile(join(dir, newest.replace('.plugin.err.log', '.plugin.out.log'))),
    };
  } catch {
    return { out: '', err: '' };
  }
}

function configHint(config) {
  if (config.managed) return runtimeAvailable() ? undefined : '安装包不完整，请安装包含运行环境的码章鲸发行包。';
  if (!config.configuredRoot && !config.entryExists) {
    return '未找到 manager/app.py：请在插件配置里填写 rootDir（小说助手 项目根目录）。';
  }
  if (!config.entryExists) {
    return `未找到启动入口 ${config.entry}：请确认 rootDir 指向小说助手项目根目录。`;
  }
  return undefined;
}

/* ------------------------------------------------------------- service probe */

async function probe(config, signal) {
  // Always ask the port first: a manager started outside DSH is perfectly valid,
  // and a missing rootDir only means *we* cannot start one ourselves.
  const hint = configHint(config);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
  const forwardAbort = () => controller.abort();
  signal?.addEventListener('abort', forwardAbort, { once: true });
  try {
    const response = await fetch(`${baseUrl(config)}/api/health`, {
      signal: controller.signal,
      headers: { accept: 'application/json' },
    });
    if (!response.ok) {
      return { running: false, httpStatus: response.status, error: hint, unconfigured: Boolean(hint), hint };
    }
    const body = await response.json();
    const running = body?.service === 'novel-helper-manager';
    if (running) {
      // 只认本工作区的实例：同端口上别的项目、别的发布服务都不是“我们的管理器”。
      // 但若只是上次记录的 startup_id 已过期（进程重启）或用户切换端口，应刷新描述而不是误判为外来进程。
      const currentDesc = readRunDescription(config.rootDir);
      const verdict = compareRunDescription(currentDesc, body, config.rootDir, config.port);
      if (!verdict.ok) {
        const sameRoot = !body?.root || normalizePath(body.root) === normalizePath(config.rootDir);
        const recoverable = verdict.kind === 'stale' || (verdict.kind === 'conflict' && sameRoot);
        if (recoverable) {
          try {
            writeRunDescription(config, body, {
              mode: body?.mode || currentDesc.mode || 'dsh_managed',
              owner: currentDesc.owner || 'plugin',
            });
          } catch {
            /* keep probe non-fatal if disk is read-only */
          }
        } else {
          return { running: false, foreign: true, kind: verdict.kind, health: body,
            error: verdict.message, hint };
        }
      }
    }
    // A manager started without the agent switch (older plugin build, or the
    // switch was off) must be restarted once, or every agent call 404s.
    const agentMissing = config.agentV1 && body?.agent_v1?.status === 'disabled';
    if (running && config.managed && (body.release_id !== expectedManagerRelease() || agentMissing)) {
      return { running: false, backendAlive: true, upgradeRequired: true, health: body, hint,
        error: '旧版后端仍在运行；将核验活动任务后安全升级，尚未就绪。' };
    }
    return { running, health: body, hint };
  } catch (error) {
    return {
      running: false,
      error: hint || String(error?.message || error),
      unconfigured: Boolean(hint),
      hint,
    };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', forwardAbort);
  }
}

let startingPromise = null;
/** The manager process *this* Host process spawned, if any. */
let spawnedChild = null;
/** Ownership metadata captured when this Host session's spawned manager became healthy. */
let spawnedMeta = null;

/** True only for the manager instance this Host process started (including Windows venv launcher children). */
function ownsService(pid, health, config) {
  if (!Number.isInteger(pid) || !spawnedChild || spawnedChild.exitCode !== null) return false;
  if (spawnedChild.pid === pid) return true;
  if (!spawnedMeta || spawnedMeta.child !== spawnedChild) return false;
  if (spawnedMeta.rootDir !== normalizePath(config.rootDir) || spawnedMeta.port !== config.port) return false;
  if (spawnedMeta.startupId && health?.startup_id && spawnedMeta.startupId !== health.startup_id) return false;
  return spawnedMeta.healthPid === pid;
}

function terminateSpawnedTree(child, healthPid, sig = 'SIGTERM') {
  if (!child) return;
  if (process.platform === 'win32') {
    const pids = [child.pid];
    if (Number.isInteger(healthPid) && healthPid !== child.pid) pids.push(healthPid);
    for (const target of pids) {
      if (!Number.isInteger(target) || target <= 0) continue;
      try {
        spawnSync('taskkill', ['/PID', String(target), '/T', '/F'], {
          stdio: 'ignore',
          windowsHide: true,
          timeout: 5000,
        });
      } catch {
        /* fallback below */
      }
    }
    try {
      if (child.exitCode === null) child.kill('SIGTERM');
    } catch {
      /* already exited */
    }
    return;
  }
  try {
    process.kill(-child.pid, sig);
  } catch {
    try {
      child.kill(sig);
    } catch {
      /* already exited */
    }
  }
  if (Number.isInteger(healthPid) && healthPid !== child.pid) {
    try {
      process.kill(healthPid, sig);
    } catch {
      /* already exited */
    }
  }
}

/** Report a rejected spawn/telemetry promise instead of letting it become an unhandled rejection. */
function swallow(promise, onError) {
  if (!promise || typeof promise.then !== 'function') return;
  promise.catch(onError);
}

async function ensureStarted(config, signal) {
  const current = await probe(config, signal);
  if (current.running) return { started: false, ...current };
  if (current.foreign) return { started: false, ...current };
  if (!config.autoStart) return { started: false, ...current, autoStart: false };
  if (startingPromise) return startingPromise;

  startingPromise = (async () => {
    if (current.upgradeRequired) {
      let stopped;
      try { stopped = await stopForUpgrade(config, current.health); }
      catch { stopped = { stopped: false, reason: '无法确认旧实例归属，请先从原启动器停止旧服务后重试' }; }
      if (!stopped.stopped) return { ...current, started: false, error: stopped.reason || '旧实例有活动任务，完成后重试升级' };
    }
    await prepareManaged(config);
    await restartSerialCoordinator(config);
    const hint = configHint(config);
    if (hint) return { started: false, error: hint, ...current };
    const dir = logDir(config);
    try {
      mkdirSync(dir, { recursive: true });
    } catch (error) {
      return { started: false, error: `无法创建日志目录：${String(error?.message || error)}`, ...current };
    }
    const stamp = new Date()
      .toISOString()
      .replace(/[-:]/g, '')
      .replace(/\..+/, '')
      .replace('T', '-');
    const outPath = join(dir, `${stamp}.plugin.out.log`);
    const errPath = join(dir, `${stamp}.plugin.err.log`);

    const args = ['-X', 'utf8', '-u', config.entry, '--port', String(config.port)];
    if (config.allowLanStart) args.push('--lan');

    let child;
    let fdOut = 0;
    let fdErr = 0;
    let spawnError = null;
    try {
      fdOut = openSync(outPath, 'a');
      fdErr = openSync(errPath, 'a');
      const childEnv = managedEnvironment(config);
      if (config.agentV1) childEnv.CW_AGENT_V1 = '1';
      if (config.agentAuthorToken) childEnv.CW_AUTHOR_TOKEN = config.agentAuthorToken;
      child = spawn(config.python, args, {
        cwd: config.rootDir,
        detached: true,
        windowsHide: true,
        stdio: ['ignore', fdOut, fdErr],
        env: childEnv,
      });
      // A missing interpreter emits 'error' asynchronously; without a listener the
      // whole Host process would see an unhandled 'error' event (audit F23).
      child.on('error', (error) => {
        spawnError = error;
      });
      child.once('exit', () => {
        if (spawnedChild === child) {
          spawnedChild = null;
          spawnedMeta = null;
        }
      });
      spawnedChild = child;
      child.unref();
    } catch (error) {
      return { started: false, error: `无法启动服务：${String(error?.message || error)}`, ...current };
    } finally {
      for (const fd of [fdOut, fdErr]) {
        try {
          if (fd) closeSync(fd);
        } catch {
          /* already closed */
        }
      }
    }
    // Track the process' lifetime without letting a rejection escape.
    swallow(child.exitCode === null ? new Promise((done) => child.once('exit', done)) : Promise.resolve(), () => {});

    const deadline = Date.now() + config.startTimeoutMs;
    const abortedResult = () => {
      // Do not leave a half-started detached worker behind: an aborted tool call
      // must not keep occupying the port until the full start timeout expires.
      terminateSpawnedTree(child, null);
      if (spawnedChild === child) {
        spawnedChild = null;
        spawnedMeta = null;
      }
      return { started: false, aborted: true, pid: child.pid };
    };
    while (Date.now() < deadline) {
      if (signal?.aborted) return abortedResult();
      await delay(600);
      // The wait itself can be aborted; check again before another probe.
      if (signal?.aborted) return abortedResult();
      if (spawnError) {
        const logs = lastSpawnedLog(config);
        return {
          started: false,
          error: `无法启动服务：${String(spawnError.message || spawnError)}`,
          logFile: logs.name || null,
          logTail: (logs.err || logs.out || '').slice(-3000),
        };
      }
      const state = await probe(config, signal);
      if (state.running) {
        spawnedMeta = {
          child,
          healthPid: Number.isInteger(state.health?.pid) ? state.health.pid : child.pid,
          startupId: state.health?.startup_id || null,
          rootDir: normalizePath(config.rootDir),
          port: config.port,
        };
        // 只有确认健康且属于本工作区后，才声明“插件持有这个实例”。
        let description = null;
        try {
          description = writeRunDescription(config, state.health || {}, { mode: 'dsh_managed', owner: 'plugin' });
        } catch (error) {
          return { started: true, pid: child.pid, descriptionError: String(error?.message || error), ...state };
        }
        return { started: true, pid: child.pid, description, ...state };
      }
      if (child.exitCode !== null) break;
    }
    if (signal?.aborted) return abortedResult();
    const logs = lastSpawnedLog(config);
    const died = child.exitCode !== null;
    if (!died) {
      terminateSpawnedTree(child, null);
      if (spawnedChild === child) {
        spawnedChild = null;
        spawnedMeta = null;
      }
    }
    return {
      started: false,
      pid: child.pid,
      exitCode: child.exitCode,
      error: died
        ? `服务进程已退出（exit ${child.exitCode}）`
        : `服务在 ${Math.round(config.startTimeoutMs / 1000)} 秒内未就绪`,
      logFile: logs.name || null,
      logTail: (logs.err || logs.out || '').slice(-3000),
    };
  })();

  try {
    return await startingPromise;
  } catch (error) {
    return { started: false, error: `启动失败：${String(error?.message || error)}`, ...current };
  } finally {
    startingPromise = null;
  }
}

/**
 * Stop the manager — but only the one this Host process started.
 *
 * A detached child survives the Host exiting (that is the point of `detached`),
 * so without an explicit stop the Python process outlives DSH forever. Killing
 * whatever answers on the port would be worse than leaking it: the manager may
 * be the user's own long-running publish worker. So ownership is decided by pid
 * identity against the child we spawned, never by "something is listening".
 */
async function stopService(config, signal) {
  const state = await probe(config, signal);
  if (state.foreign) {
    return {
      stopped: false,
      running: true,
      code: 'foreign-process',
      pid: Number.isInteger(state.health?.pid) ? state.health.pid : null,
      detail: state.error || '端口上的服务不属于当前工作区；插件不会停止其他工作区的服务',
    };
  }
  if (!state.running && !state.backendAlive) return { stopped: false, running: false, detail: '服务未在运行' };
  const pid = state.health?.pid;
  if (!Number.isInteger(pid)) {
    return { stopped: false, running: true, code: 'no-pid', detail: '健康检查没有返回 pid，无法判断归属' };
  }
  if (!ownsService(pid, state.health, config)) {
    if (config.managed && state.upgradeRequired) {
      const stopped = await stopForUpgrade(config, state.health, true).catch(() => ({ stopped:false }));
      return { stopped: Boolean(stopped.stopped), running: !stopped.stopped,
        detail: stopped.reason || (stopped.stopped ? '旧后端已停止，可重试升级' : '无法核验旧后端，请从原启动器停止') };
    }
    return {
      stopped: false,
      running: true,
      code: 'foreign-process',
      pid,
      detail: `pid ${pid} 不是本插件启动的进程；请用它自己的方式停止（插件不会去杀一个不属于自己的服务）`,
    };
  }
  try {
    terminateSpawnedTree(spawnedChild, pid);
  } catch (error) {
    return { stopped: false, running: true, pid, error: String(error?.message || error) };
  }
  const deadline = Date.now() + STOP_WAIT_MS;
  while (Date.now() < deadline) {
    await delay(350);
    const after = await probe(config, signal).catch(() => ({ running: true }));
    if (!after.running) {
      if (spawnedChild) {
        spawnedChild = null;
        spawnedMeta = null;
      }
      return { stopped: true, running: false, pid };
    }
    if (signal?.aborted) return { stopped: false, running: true, pid, aborted: true };
  }
  if (process.platform !== 'win32') {
    try {
      terminateSpawnedTree(spawnedChild, pid, 'SIGKILL');
    } catch {
      /* already exited or cannot escalate */
    }
    const killDeadline = Date.now() + 2000;
    while (Date.now() < killDeadline) {
      await delay(200);
      const afterKill = await probe(config, signal).catch(() => ({ running: true }));
      if (!afterKill.running) {
        if (spawnedChild) {
          spawnedChild = null;
          spawnedMeta = null;
        }
        return { stopped: true, running: false, pid, forced: true };
      }
      if (signal?.aborted) return { stopped: false, running: true, pid, aborted: true };
    }
  }
  return {
    stopped: false,
    running: true,
    pid,
    error: `已发送 SIGTERM${process.platform !== 'win32' ? ' 并尝试 SIGKILL 兜底' : ''}，但 ${Math.round(STOP_WAIT_MS / 1000)} 秒内仍未退出`,
  };
}

/* -------------------------------------------------------------------- proxy */

function readBody(request, limit) {
  return new Promise((done, fail) => {
    const chunks = [];
    let size = 0;
    let tooLarge = false;
    let ended = false;
    let failed = false;
    const abortRead = () => {
      if (ended || failed) return;
      failed = true;
      fail(Object.assign(new Error('请求连接已中断'), { name: 'AbortError' }));
    };
    request.on('data', (chunk) => {
      if (failed) return;
      size += chunk.length;
      if (size > limit) {
        // C-40 on Windows: rejecting and destroying while the client is still
        // writing produces ECONNRESET before the 413 reaches it.  Keep
        // consuming (without retaining bytes) and decide after 'end'; the
        // caller then writes 413 with connection: close.
        tooLarge = true;
        chunks.length = 0;
        return;
      }
      chunks.push(chunk);
    });
    request.on('end', () => {
      ended = true;
      if (failed) return;
      if (tooLarge) {
        failed = true;
        fail(new Error(`请求体超过 ${Math.round(limit / 1024 / 1024)}MB`));
      } else {
        done(Buffer.concat(chunks));
      }
    });
    request.on('aborted', abortRead);
    request.on('close', abortRead);
    request.on('error', (error) => {
      if (failed) return;
      failed = true;
      fail(error);
    });
  });
}

function sendJson(response, status, value, extraHeaders) {
  const body = JSON.stringify(value);
  response.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(body),
    'cache-control': 'no-store',
    'x-content-type-options': 'nosniff',
    'cross-origin-resource-policy': 'same-origin',
    vary: 'origin',
    ...extraHeaders,
  });
  response.end(body);
}

function requestOnSocket(url, options, body, verifiedSocket, authorToken) {
  return new Promise((resolveRequest, reject) => {
    const upstream = httpRequest(url, options, resolveRequest);
    upstream.once('error', reject);
    upstream.once('socket', (socket) => {
      if (verifiedSocket && socket !== verifiedSocket) {
        upstream.destroy(new Error('已核验的作者通道连接已关闭'));
        return;
      }
      if (authorToken) upstream.setHeader('x-novel-author-token', authorToken);
      upstream.end(body);
    });
  });
}

async function verifiedAuthorRequest(config, target, options, body, authorToken) {
  const nonce = randomBytes(16).toString('hex');
  const health = await requestOnSocket(`${baseUrl(config)}/api/health?author_probe=${nonce}`, {
    agent: options.agent,
    signal: AbortSignal.any([options.signal, AbortSignal.timeout(PROBE_TIMEOUT_MS)]),
    headers: { accept: 'application/json' },
  });
  const socket = health.socket;
  const chunks = [];
  let size = 0;
  for await (const chunk of health) {
    size += chunk.length;
    if (size > 16 * 1024) throw new Error('作者通道健康响应过大');
    chunks.push(chunk);
  }
  const status = health.statusCode === 200 ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : null;
  const id = status?.startup_id;
  const proof = createHmac('sha256', authorToken)
    .update(`chapter-whale-author-probe-v1\n${id}\n${nonce}`).digest('hex');
  if (!socket || socket.destroyed || status?.service !== 'novel-helper-manager'
      || typeof id !== 'string' || !id || typeof status.root !== 'string'
      || normalizePath(status.root) !== normalizePath(config.rootDir) || Number(status.port) !== config.port
      || !tokenMatches(status.author_proof, proof)) {
    throw new Error('作者通道未通过本地管理器核验');
  }
  const incoming = await requestOnSocket(target, options, body, socket, authorToken);
  const withoutBody = [204, 205, 304].includes(incoming.statusCode);
  if (withoutBody) incoming.resume();
  return new Response(withoutBody ? null : Readable.toWeb(incoming), {
    status: incoming.statusCode,
    headers: incoming.headers,
  });
}

async function forward(request, response, config, context, targetPath, search) {
  const method = (request.method || 'GET').toUpperCase();
  const headers = { accept: request.headers.accept || 'application/json, text/plain, */*' };
  const contentType = request.headers['content-type'];
  if (contentType) headers['content-type'] = contentType;
  // SSE reconnects carry Last-Event-ID; the manager replays events after it.
  const lastEventId = request.headers['last-event-id'];
  if (typeof lastEventId === 'string' && lastEventId) headers['last-event-id'] = lastEventId;
  // v1 author routes authenticate with the caller's bearer token; dropping it
  // at the proxy made every proxied workbench request look anonymous.
  const authorization = request.headers.authorization;
  if (typeof authorization === 'string' && authorization) headers.authorization = authorization;
  // The panel itself is the author's UI (it already proved the plugin token at
  // gate 3), so its agent calls carry the author token without ever exposing
  // it to page script.  Model tools never reach this path: assertToolPath
  // refuses /api/v1 for them.
  const isAgentPath = context.segments[0] === 'api' && context.segments[1] === 'v1';
  const agentToken = process.env.CW_AUTHOR_TOKEN || config.agentAuthorToken;
  if (isAgentPath && agentToken && !headers.authorization) headers.authorization = `Bearer ${agentToken}`;
  const authorChannel = request.headers['x-author-channel'];
  if (typeof authorChannel === 'string' && authorChannel) headers['x-author-channel'] = authorChannel;
  // The manager refuses writes without its own marker. The marker is not a
  // credential: gate 4 already decided this exact method+path may mutate, and
  // gate 3 authenticated the caller. Only mutations carry it upstream.
  if (!SAFE_METHODS.has(method)) {
    headers['x-novel-helper'] = '1';
  }
  const authorRoute = AUTHOR_ROUTES.some((route) => routeMatches(route, method, context.segments));
  const authorToken = authorRoute ? process.env.CHAPTER_WHALE_AUTHOR_TOKEN : null;
  if (authorRoute) {
    headers['x-novel-author'] = '1';
  }

  // 审计 C-41：监听器必须在 await readBody 之前注册。Node 26 在请求体
  // 读完时立即触发 request 'close'，旧实现注册太晚，客户端断开后上游仍跑。
  const controller = new AbortController();
  const abortAll = () => {
    if (!response.writableEnded) controller.abort();
  };
  request.once?.('aborted', abortAll);
  response.once?.('close', abortAll);
  let body;
  let timer = null;
  let authorAgent;
  try {
    if (!SAFE_METHODS.has(method)) {
      try {
        body = await readBody(request, config.maxBodyBytes);
      } catch (error) {
        const detail = String(error?.message || error || '读取请求体失败');
        const tooLarge = detail.includes('超过');
        // 审计 C-40：先写 413 并结束响应，再关闭请求，客户端才会收到 JSON。
        sendJson(response, tooLarge ? 413 : 400, { detail },
          tooLarge ? { connection: 'close' } : undefined);
        // The body has already been drained to 'end' for chunked uploads;
        // do not destroy the socket here or Windows turns the 413 into RST.
        return;
      }
    }

    timer = setTimeout(() => controller.abort(), config.upstreamTimeoutMs);
    const target = `${baseUrl(config)}${targetPath}${search}`;
    if (authorToken) authorAgent = new HttpAgent({ keepAlive: true, maxSockets: 1, maxFreeSockets: 1 });
    const upstream = authorAgent ? await verifiedAuthorRequest(config, target, {
      method, headers, signal: controller.signal, agent: authorAgent,
    }, body, authorToken) : await fetch(target, {
      method,
      headers,
      body,
      signal: controller.signal,
      redirect: 'manual',
    });
    const upstreamType = String(upstream.headers.get('content-type') || '').toLowerCase();
    // Event streams must never be buffered: a 40-second chapter preview would
    // otherwise arrive as one blob after the upstream timeout.
    if (upstream.status === 200 && upstreamType.includes('text/event-stream') && upstream.body) {
      clearTimeout(timer);
      response.writeHead(upstream.status, {
        'content-type': upstream.headers.get('content-type') || 'text/event-stream; charset=utf-8',
        'cache-control': 'no-store',
        'x-content-type-options': 'nosniff',
        'cross-origin-resource-policy': 'same-origin',
        'x-accel-buffering': 'no',
        connection: 'keep-alive',
        vary: 'origin',
      });
      if (typeof response.flushHeaders === 'function') response.flushHeaders();
      const reader = upstream.body.getReader();
      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          if (!value || !value.byteLength) continue;
          const chunk = Buffer.from(value);
          if (!response.write(chunk)) {
            await new Promise((resolveDrain) => {
              const doneDrain = () => { response.off?.('drain', doneDrain); resolveDrain(); };
              response.once?.('drain', doneDrain) || resolveDrain();
              setTimeout(resolveDrain, 1000);
            });
          }
        }
      } catch (error) {
        if (error?.name !== 'AbortError') {
          try { response.write(`event: error\ndata: ${JSON.stringify({ detail: String(error?.message || error) })}\n\n`); } catch {}
        }
      } finally {
        try { await reader.cancel(); } catch {}
        response.end();
      }
      return;
    }
    const buffer = Buffer.from(await upstream.arrayBuffer());
    const noBodyStatus = [204, 205, 304].includes(upstream.status);
    const headersOut = {
      'cache-control': 'no-store',
      'x-content-type-options': 'nosniff',
      'cross-origin-resource-policy': 'same-origin',
      vary: 'origin',
    };
    if (!noBodyStatus) {
      headersOut['content-type'] = upstream.headers.get('content-type') || 'application/json; charset=utf-8';
      const upstreamLength = method === 'HEAD' ? upstream.headers.get('content-length') : null;
      headersOut['content-length'] = upstreamLength ?? buffer.length;
    }
    response.writeHead(upstream.status, headersOut);
    response.end(method === 'HEAD' || noBodyStatus ? undefined : buffer);
  } catch (error) {
    const aborted = error?.name === 'AbortError';
    sendJson(response, aborted ? 504 : 502, {
      detail: aborted
        ? `请求超时（${Math.round(config.upstreamTimeoutMs / 1000)} 秒）；服务可能正在执行长任务`
        : `无法连接小说助手服务：${String(error?.message || error)}`,
      service_down: true,
    });
  } finally {
    if (timer) clearTimeout(timer);
    authorAgent?.destroy();
    request.off?.('aborted', abortAll);
    response.off?.('close', abortAll);
  }
}

/* ------------------------------------------------------------------- routes */

function tokenMatches(actual, expected) {
  if (typeof actual !== 'string') return false;
  const actualBuf = Buffer.from(actual);
  const expectedBuf = Buffer.from(expected);
  if (actualBuf.length !== expectedBuf.length) return false;
  return timingSafeEqual(actualBuf, expectedBuf);
}

/**
 * Build the single route handler. Exported so the test harness can drive it with
 * a fake request/response pair, without a running Web host.
 */
export function createHandler(config, token) {
  return async function handle(request, response) {
    const method = (request.method || 'GET').toUpperCase();
    const authority = request.headers.host;

    if (method === 'OPTIONS') {
      // No CORS is ever granted: a preflight fails, so a cross-origin page can
      // never attach the token header.
      sendJson(response, 403, { detail: '不允许跨站请求' });
      return;
    }
    if (!isLoopbackRemote(request)) {
      sendJson(response, 403, { detail: '只接受本机回环地址访问', code: 'loopback-remote-required' });
      return;
    }
    if (!isLoopbackAuthority(authority)) {
      sendJson(response, 403, { detail: '只接受本机回环地址访问' });
      return;
    }
    const problem = originProblem(request.headers, authority);
    if (problem) {
      sendJson(response, 403, { detail: '拒绝跨站请求', reason: problem });
      return;
    }

    const parsed = parseTarget(request.url);
    if (parsed.error) {
      sendJson(response, parsed.error === 'outside-route' ? 404 : 400, { detail: `路径不被接受：${parsed.error}` });
      return;
    }
    const { segments, search, suffix } = parsed;
    const isSession = segments.length === 1 && segments[0] === '_session';
    if (isSession) {
      if (method !== 'GET' && method !== 'HEAD') {
        sendJson(response, 405, { detail: '只支持 GET' });
        return;
      }
      sendJson(response, 200, {
        plugin: PLUGIN_ID,
        apiVersion: API_VERSION,
        route: ROUTE,
        token,
      });
      return;
    }

    if (!tokenMatches(request.headers[TOKEN_HEADER], token)) {
      sendJson(response, 401, { detail: '缺少或错误的插件令牌', code: 'plugin-token-required' });
      return;
    }

    const isService = (segments.length === 1 && segments[0] === '_service')
      || (segments.length === 2 && segments[0] === 'api' && segments[1] === '_service');
    if (isService) {
      if (method === 'POST') {
        const result = await ensureStarted(config);
        if (result.running && config.hostModels) {
          try { await config.hostModels.sync((...args) => requestUpstream(config, ...args)); }
          catch { /* The AI page exposes a retry without blocking the writing library. */ }
        }
        sendJson(response, 200, { ok: Boolean(result.running), ...redactService(result), port: config.port });
        return;
      }
      if (method !== 'GET' && method !== 'HEAD') {
        sendJson(response, 405, { detail: '只支持 GET 与 POST' });
        return;
      }
      const state = await probe(config);
      const logs = lastSpawnedLog(config);
      sendJson(response, 200, {
        ok: Boolean(state.running),
        running: Boolean(state.running),
        upgradeRequired: Boolean(state.upgradeRequired),
        backendAlive: Boolean(state.backendAlive || state.running),
        httpStatus: state.httpStatus ?? null,
        service: state.health
          ? {
            service: state.health.service,
            release_id: state.health.release_id,
            pid: state.health.pid,
            started_at: state.health.started_at,
          }
          : null,
        error: state.unconfigured ? null : state.error || null,
        hint: configHint(config) || null,
        autoStart: config.autoStart,
        port: config.port,
        logFile: logs.name || null,
        logTail: (logs.err || '').slice(-1500) || null,
      });
      return;
    }

    const isStop = (segments.length === 1 && segments[0] === '_stop')
      || (segments.length === 2 && segments[0] === 'api' && segments[1] === '_stop');
    if (isStop) {
      if (method !== 'POST') {
        sendJson(response, 405, { detail: '只支持 POST' });
        return;
      }
      const result = await stopService(config);
      sendJson(response, result.stopped ? 200 : result.code === 'foreign-process' ? 409 : 200, {
        ok: Boolean(result.stopped),
        ...result,
      });
      return;
    }

    if (!suffix.startsWith('/api/')) {
      sendJson(response, 404, { detail: '请从侧边栏「小说助手」面板访问' });
      return;
    }

    if (suffix === '/api/ai/host-models' && ['GET', 'POST'].includes(method)) {
      try {
        const result = config.hostModels
          ? await config.hostModels.sync((...args) => requestUpstream(config, ...args), method === 'POST')
          : { available: false, models: [], errors: [], detail: 'DSH 模型服务未启用' };
        sendJson(response, 200, result);
      } catch (error) { sendJson(response, 502, { detail: error.message }); }
      return;
    }
    if (method === 'GET' && ['/api/ai/providers', '/api/overview'].includes(suffix) && config.hostModels) {
      try { await config.hostModels.sync((...args) => requestUpstream(config, ...args)); }
      catch { /* Manual providers remain accessible when the host catalog is unavailable. */ }
    } else if (method === 'POST' && config.hostModels && /^\/api\/v1\/(sessions\/[^/]+\/(turns|fork)|runs\/[^/]+\/controls|approvals\/|plans\/|questions\/|queue\/|models\/test)/.test(suffix)) {
      // Agent v1 turns run "follow DSH" models through the bridge. Its loopback
      // port and token are new on every DSH start while the backend may keep
      // running, so re-point the provider before any turn can call a model.
      // sync() is cached and only writes when the port/token changed.
      try { await config.hostModels.sync((...args) => requestUpstream(config, ...args)); }
      catch { /* The turn reports its own model error. */ }
    } else if (method === 'POST' && config.hostModels && !config.hostModels.syncedProvider
        && (/^\/api\/ai\/(test|roles\/)/.test(suffix) || /^\/api\/projects\/[^/]+\/(plan|generate|stage|batches\/[^/]+\/resume|creative\/(chat|expand)|samples\/[^/]+\/learn|(style-profile|memory|continuity)\/rebuild|quality\/\d+\/review|chapters\/\d+\/(polish|review|revision|annotations\/run|annotations\/[^/]+\/followup|sync-memory)|chief\/messages|book-directives\/.*|tasks\/[^/]+\/retry|directives\/[^/]+\/amend|world-state\/facts)/.test(suffix) || /^\/api\/chief\/messages$/.test(suffix) || /^\/api\/jobs\/[^/]+\/(run|recover|approve)$/.test(suffix))) {
      try { await config.hostModels.sync((...args) => requestUpstream(config, ...args)); }
      catch { /* Keep explicit provider errors visible if host catalog is absent. */ }
    }
    if (SAFE_METHODS.has(method)) {
      if (!allowsRead(segments)) {
        sendJson(response, 404, { detail: `未代理的路径：${suffix}` });
        return;
      }
    } else if (!allowsMutation(method, segments)) {
      sendJson(response, 403, {
        detail: `${method} ${suffix} 不在允许的写操作白名单内`,
        code: 'mutation-not-allowed',
      });
      return;
    }

    await forward(request, response, config, { method, segments }, suffix, search);
  };
}

/** Strip machine paths from the HTTP face of the service endpoint. */
function redactService(result) {
  const { rootDir, python, entry, ...rest } = result;
  return rest;
}

function installRoutes(ctx, config, token) {
  ctx.inject(['webServer'], (scoped) => {
    const server = scoped.webServer ?? scoped.get?.('webServer');
    if (!server || typeof server.register !== 'function') return;
    const disposers = [];
    disposers.push(
      server.register({ kind: 'prefix', path: ROUTE, handler: createHandler(config, token) }),
    );
    scoped.effect(
      () => () => {
        for (const dispose of disposers) {
          try {
            dispose();
          } catch {
            /* already gone */
          }
        }
      },
      'novel-helper: routes',
    );
  });
}

/* --------------------------------------------------------------------- tool */

function textRender(_args, value) {
  return [{ type: 'text', text: JSON.stringify(value, null, 1) }];
}

/** Read one upstream JSON document, honouring both the timeout and the caller's signal. */
async function requestUpstream(config, method, path, body, signal) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), config.upstreamTimeoutMs);
  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', forwardAbort, { once: true });
  }
  try {
    const headers = { accept: 'application/json' };
    let payload;
    if (method !== 'GET' && method !== 'HEAD') {
      headers['content-type'] = 'application/json';
      headers['x-novel-helper'] = '1';
      payload = JSON.stringify(body ?? {});
    }
    if (path.startsWith('/api/v1/')) {
      const token = process.env.CW_AUTHOR_TOKEN || config.agentAuthorToken || cachedAuthorToken;
      if (token) headers.authorization = `Bearer ${token}`;
    }
    const configuredToken = process.env.CW_AUTHOR_TOKEN || config.agentAuthorToken;
    const doFetch = async (extraHeaders = {}) => fetch(`${baseUrl(config)}${path}`, {
      method,
      headers: { ...headers, ...extraHeaders },
      body: payload,
      signal: controller.signal,
    });
    let response = await doFetch();
    if (response.status === 403 && path.startsWith('/api/v1/') && !configuredToken) {
      cachedAuthorToken = null;
      const token = await authorToken(config);
      if (token) response = await doFetch({ authorization: `Bearer ${token}` });
    }
    const text = await response.text();
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
    return { response, parsed };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', forwardAbort);
  }
}

let cachedAuthorToken = null;
async function authorToken(config) {
  if (process.env.CW_AUTHOR_TOKEN || config.agentAuthorToken) {
    return process.env.CW_AUTHOR_TOKEN || config.agentAuthorToken;
  }
  if (cachedAuthorToken) return cachedAuthorToken;
  try {
    const response = await fetch(`${baseUrl(config)}/api/v1/auth/session`, {
      headers: { accept: 'application/json', 'x-novel-helper': '1' },
    });
    if (response.ok) {
      const body = await response.json();
      if (body && typeof body.token === 'string') cachedAuthorToken = body.token;
    }
  } catch {
    // Leave the token empty; the server will return a clear 403.
  }
  return cachedAuthorToken;
}

function assertToolPath(path, method) {
  if (typeof path !== 'string' || !path.startsWith('/api/')) throw new Error('path 必须以 /api/ 开头');
  if (path.includes('#') || /[\r\n\0]/.test(path)) {
    throw new Error('path 不允许包含片段标识、换行或空字节');
  }
  const queryAt = path.indexOf('?');
  const pathname = queryAt === -1 ? path : path.slice(0, queryAt);
  // Decode pathname only (never split '?' after decodeURIComponent, or `%3f`
  // would truncate `/../` segments before validation while fetch still sends them).
  let decoded;
  try {
    decoded = decodeURIComponent(pathname);
  } catch {
    throw new Error('path 不是合法的 URL 编码');
  }
  if (decoded.includes('\\') || decoded.includes('\0')) {
    throw new Error('path 不允许包含反斜杠或空字节');
  }
  // The legacy free-form tool is not an agent-v1 client.  v1 access goes only
  // through chapter_whale_run, whose fixed session/turn methods are checked by
  // the Python author-channel boundary.  In particular, never let a model turn
  // auth/session into a token oracle or mint arbitrary v1 writes.
  if (decoded === '/api/v1' || decoded.startsWith('/api/v1/')) {
    throw new Error('agent v1 路径禁止经通用工具访问，请使用 chapter_whale_run 语义工具');
  }
  if (!decoded.startsWith('/')) {
    throw new Error('path 必须以 /api/ 开头');
  }
  const segments = decoded.split('/').slice(1);
  if (segments.some((part) => part === '.' || part === '..' || part === '')) {
    throw new Error('path 不允许包含上级目录引用或空段');
  }
  if (segments.some((part) => part.includes('%') || part.includes('?') || part.includes('#'))) {
    throw new Error('path 不允许包含二次编码或查询分隔符');
  }
  // The model must never be able to cast an approval, control a run, revoke a
  // grant or apply a config proposal, even when the host approved the wrapper
  // tool.  Those are author decisions, not ordinary API writes.
  const authorOnly = /^\/api\/v1\/(approvals\/|runs\/[^/]+\/controls$|sessions\/[^/]+\/(?:rewind|activate)$|grants\/|config\/|queue\/|plans\/|questions\/)/.test(decoded)
    || /^\/api\/v1\/providers\/[^/]+\/prices$/.test(decoded)
    || /^\/api\/v1\/books\/[^/]+\/publications\/author-approve$/.test(decoded)
    || /^\/api\/v1\/config\/proposals\/[^/]+\/apply$/.test(decoded);
  if (authorOnly) {
    throw new Error('该路径属于作者审批/控制面，模型工具不可提交');
  }
  if (method === 'GET') {
    if (!allowsRead(segments)) throw new Error(`不支持的读取路径：${path}`);
  } else if (!allowsMutation(method, segments)) {
    throw new Error(
      `${method} ${path} 不在写操作白名单内。可先调用 action=status 查看状态，或改用面板完成该操作。`,
    );
  }
  return segments;
}

/**
 * P3/P5 candidate entry: a semantic tool that speaks the v1 turn protocol.
 * It never invents paths; the backend decides what the turn may do, and every
 * side effect still goes through the Python policy engine.
 */
export function makeAgentTool(ctx, config) {
  const sessions = new Map();
  const postJson = async (path, body, signal) => {
    // A turn may call a "follow DSH" model: point the backend at this DSH
    // process's bridge port/token first (both change on every DSH start).
    if (config.hostModels && typeof config.hostModels.sync === 'function') {
      try { await config.hostModels.sync((...args) => requestUpstream(config, ...args)); }
      catch { /* Explicit provider errors stay visible on the turn itself. */ }
    }
    const { response, parsed } = await requestUpstream(config, 'POST', path, body, signal);
    if (!response.ok) {
      const detail = parsed && typeof parsed === 'object'
        ? (parsed.detail || parsed.message || parsed.code || '')
        : '';
      throw new Error(`${response.status} ${detail || '请求失败'}`);
    }
    return parsed;
  };
  const getJson = async (path, signal) => {
    const { response, parsed } = await requestUpstream(config, 'GET', path, undefined, signal);
    if (!response.ok) throw new Error(`${response.status} ${parsed?.message || parsed?.code || '请求失败'}`);
    return parsed;
  };
  const waitForTurn = async (sessionId, accepted, signal) => {
    let turn = accepted;
    const deadline = Date.now() + Math.max(1000, config.upstreamTimeoutMs || 120_000);
    while (turn.state === 'queued' || turn.state === 'running') {
      if (Date.now() >= deadline) return turn;
      await new Promise((resolve) => setTimeout(resolve, 50));
      if (signal?.aborted) throw signal.reason || new Error('aborted');
      const snapshot = await getJson(`/api/v1/sessions/${encodeURIComponent(sessionId)}/snapshot`, signal);
      const status = snapshot?.run?.status;
      if (typeof status === 'string') turn = { ...turn, state: status };
      if (Array.isArray(snapshot?.approvals) && snapshot.approvals.length > 0) {
        turn.approval = snapshot.approvals[0];
      }
      if (['completed', 'failed', 'cancelled', 'needs_reconciliation'].includes(turn.state)) {
        const message = [...(snapshot?.messages || [])].reverse().find((item) => item?.role === 'assistant');
        turn.finalText = typeof message?.text === 'string' ? message.text : (turn.finalText || '');
      }
    }
    return turn;
  };
  return {
    name: 'chapter_whale_run',
    description:
      '码章鲸对话式 Agent：用一句自然语言让 Agent 读写当前作品。首次修改需要作者在面板授权；'
      + '结果不确定的对外发布必须先对账。',
    parameters: {
      type: 'object',
      properties: {
        bookId: { type: 'string', description: '作品 ID；缺省使用最近一次会话的作品' },
        text: { type: 'string', description: '作者原话' },
        sessionId: { type: 'string', description: '已有会话 ID（可选）' },
        clientMessageId: {
          type: 'string',
          description: '调用方生成的回合幂等键；网络或宿主重试必须复用同一值（可选）',
        },
      },
      required: ['text'],
      additionalProperties: false,
    },
    output: { schema: { type: 'object', additionalProperties: true }, render: textRender },
    async execute(args, exec) {
      const signal = exec?.signal;
      let sessionId = args?.sessionId || (args?.bookId ? sessions.get(args.bookId) : undefined);
      if (!sessionId) {
        const created = await postJson('/api/v1/sessions', { bookId: args?.bookId || '' }, signal);
        sessionId = created.sessionId;
        if (created.bookId || args?.bookId) sessions.set(created.bookId || args.bookId, sessionId);
      }
      const text = String(args?.text || '');
      let clientMessageId = args?.clientMessageId;
      if (clientMessageId !== undefined
          && (typeof clientMessageId !== 'string' || !clientMessageId.trim() || clientMessageId.length > 200)) {
        throw new Error('clientMessageId 必须是 1–200 字符的非空字符串');
      }
      if (!clientMessageId) {
        const hostCallId = exec?.toolCallId || exec?.callId || exec?.id || '';
        const digest = createHash('sha256').update(JSON.stringify({
          sessionId, bookId: args?.bookId || '', text, hostCallId,
        })).digest('hex').slice(0, 40);
        clientMessageId = `dsh-${digest}`;
      }
      const accepted = await postJson(`/api/v1/sessions/${encodeURIComponent(sessionId)}/turns`, {
        clientMessageId,
        text,
      }, signal);
      const turn = await waitForTurn(sessionId, accepted, signal);
      const pending = turn.approval || null;
      return {
        ok: true,
        sessionId,
        runId: turn.runId,
        state: turn.state,
        finalText: turn.finalText || '',
        // The model may see that an approval exists, never the decision token.
        approval: pending ? {
          approvalId: pending.approvalId,
          toolId: pending.toolId,
          operation: pending.operation,
          risk: pending.risk,
          expiresAt: pending.expiresAt,
        } : null,
      };
    },
  };
}

function makeTool(ctx, config) {
  return {
    name: 'chapter_whale',
    description:
      '码章鲸：查看作品、章节和任务。action=status 查看总览，get 读取 API，post 提交经用户确认的操作（confirm=true）。',
    parameters: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['status', 'get', 'post', 'put', 'delete'] },
        path: {
          type: 'string',
          description: 'API 路径，例如 /api/overview 或 /api/projects/<id>/chapters',
        },
        body: { type: 'object', description: '写操作时的 JSON 请求体' },
        confirm: {
          type: 'boolean',
          description: '写操作时必须为 true：表示已确认这次写操作。',
        },
      },
      required: ['action'],
      additionalProperties: false,
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: textRender,
    },
    async execute(args, exec) {
      const action = args?.action;
      const signal = exec?.signal;
      if (action === 'status') {
        const state = await probe(config, signal);
        const result = {
          running: Boolean(state.running),
          port: config.port,
          rootDir: config.rootDir,
          python: config.python,
          entry: config.entry,
          health: state.health || null,
          error: state.error || null,
          hint: state.unconfigured ? configHint(config) : undefined,
        };
        if (state.running) {
          try {
            const { parsed } = await requestUpstream(config, 'GET', '/api/overview', undefined, signal);
            const overview = parsed;
            result.overview = {
              projects: overview.projects,
              accounts: overview.accounts,
              queue: overview.queue,
              diagnostics: overview.diagnostics,
              jobs: (overview.jobs || []).map((job) => ({
                id: job.id,
                name: job.name,
                enabled: job.enabled,
                last_status: job.last_status,
                last_message: job.last_message,
                cycle_status: job.cycle?.status ?? null,
                cycle_stage: job.cycle?.stage ?? null,
                current_chapter: job.cycle?.current_chapter ?? null,
              })),
            };
          } catch (error) {
            result.overviewError = String(error?.message || error);
          }
        }
        return result;
      }

      const path = String(args?.path || '');
      const method = action === 'post' ? 'POST' : action === 'put' ? 'PUT' : action === 'delete' ? 'DELETE' : 'GET';
      assertToolPath(path, method);

      if (method !== 'GET') {
        if (args?.confirm !== true) {
          throw new Error(`写操作需要确认：请传 confirm=true 后再执行 ${path}`);
        }
        const approval = await requestApproval(ctx, exec, path);
        if (!approval.allowed) throw new Error(`写操作未获批准：${approval.reason || approval.outcome}`);
      }

      // P04: the bridge provider lives on a loopback port + random token that only
      // exist after the host adapter was synced. A write that generates must therefore
      // point the host at the live port/token *before* it is dispatched; a stale port
      // would answer 401 and burn the chapter. Reads (action=status, GET) stay free.
      if (modelTriggeringPath(method, path)) {
        const models = config.hostModels;
        if (models && typeof models.sync === 'function') {
          try {
            // Reuses DshModelBridge.sync (it already coalesces concurrent callers).
            await models.sync((...call) => requestUpstream(config, ...call));
          } catch (error) {
            const detail = String(error?.message || error);
            // Independent reason: the agent must report a synced-host problem, not a
            // backend 4xx/5xx, and must not retry against the old endpoint.
            return { ok: false, error: `模型桥同步失败：${detail}`, reason_code: 'bridge_sync_failed' };
          }
        }
      }

      const { response, parsed } = await requestUpstream(config, method, path, args?.body, signal);
      if (!response.ok) {
        const detail = parsed && typeof parsed === 'object'
          ? (parsed.detail || parsed.message || (parsed.code ? String(parsed.code) : ''))
          : typeof parsed === 'string'
            ? parsed.slice(0, 800)
            : '';
        throw new Error(`${response.status} ${detail || '请求失败'}`);
      }
      return { ok: true, status: response.status, data: parsed };
    },
  };
}

/**
 * P04: does this allowed call need the host's model route refreshed before dispatch?
 *
 * Every non-GET call that passed `assertToolPath` is a user-approved write, and any
 * write can start model work (generate, stage, plan, polish/review/revision, batch
 * resume, creative chat/expand, sample learn, style-profile/memory/continuity rebuild,
 * job create/update/run/recover/approve, ai/role tests). Syncing is a cheap config PUT
 * with a 60s cache upstream, so writes sync and reads never do: `action=status`, GET
 * overviews and any other read must not trigger a paid model call or rebind an
 * independent provider.
 */
function modelTriggeringPath(method, path) {
  const verb = String(method || '').toUpperCase();
  if (verb === 'GET' || verb === 'HEAD') return false;
  return String(path || '').startsWith('/api/');
}

/**
 * Ask the Host approval service when one is attached. A host without the service
 * (or outside a turn) still needs the explicit `confirm` flag from the caller.
 */
async function requestApproval(ctx, exec, path) {
  const approval = ctx.get?.('approval');
  if (!approval || typeof approval.request !== 'function') return { allowed: false, outcome: 'no-service', reason: '请在码章鲸面板确认并执行此操作' };
  try {
    const outcome = await approval.request({
      agent: exec?.agent,
      toolName: 'chapter_whale',
      callId: exec?.callId,
      reason: `码章鲸：${path}`,
      signal: exec?.signal,
    });
    return { allowed: outcome === 'allowed-once', outcome, reason: outcome };
  } catch (error) {
    return { allowed: false, outcome: 'unavailable', reason: '确认服务暂不可用，请在码章鲸面板操作' };
  }
}

/** Read or create the workspace's agent author token (owner-only file). */
export function persistentAgentToken(rootDir) {
  const file = join(rootDir, 'integration_data', '.agent-author-token');
  try {
    const value = readFileSync(file, 'utf8').trim();
    if (/^[A-Za-z0-9_-]{32,128}$/.test(value)) return value;
  } catch {
    /* first run */
  }
  const value = randomBytes(32).toString('base64url');
  try {
    mkdirSync(join(rootDir, 'integration_data'), { recursive: true });
    writeFileSync(file, `${value}\n`, { encoding: 'utf8', mode: 0o600 });
  } catch {
    /* read-only workspace: fall back to a per-process token */
  }
  return value;
}

/* -------------------------------------------------------------------- apply */

export function apply(ctx, config = {}) {
  const resolved = resolveConfig(config);
  const token = randomBytes(24).toString('base64url');
  ctx.inject(['llm'], (scoped) => {
    const bridge = new DshModelBridge(scoped);
    resolved.hostModels = bridge;
    scoped.effect(() => () => {
      if (resolved.hostModels === bridge) delete resolved.hostModels;
      bridge.close();
    }, 'chapter-whale: host models');
  });
  installRoutes(ctx, resolved, token);
  if (resolved.agentV1 && !process.env.CW_AUTHOR_TOKEN) {
    // The host and its spawned manager share this high-entropy value through
    // the child environment.  It is never registered as a model-visible tool
    // argument or returned by an anonymous auth/session endpoint.  It is kept
    // in the workspace so a manager that outlives a DSH restart (it is
    // detached on purpose) still accepts the next host's calls.
    resolved.agentAuthorToken = persistentAgentToken(resolved.rootDir);
  }
  if (!resolved.agentV1) {
    ctx.effect(() => {
      const dispose = ctx.tools.register(makeTool(ctx, resolved));
      return typeof dispose === 'function' ? dispose : () => {};
    }, 'novel-helper: tool');
  }
  if (resolved.agentV1) {
    ctx.effect(() => {
      const dispose = ctx.tools.register(makeAgentTool(ctx, resolved));
      return typeof dispose === 'function' ? dispose : () => {};
    }, 'novel-helper: agent v1 tool');
  }
  if (resolved.stopOnDispose) {
    // Opt-in: a plugin reload during a publish run must not SIGTERM the worker.
    ctx.effect(
      () => () => {
        if (spawnedChild && spawnedChild.exitCode === null) terminateSpawnedTree(spawnedChild, spawnedMeta?.healthPid);
      },
      'novel-helper: stop on dispose',
    );
  }
}

export default { name, inject, Config, apply, resolveConfig };

/** Stable surface for the package's own test harness. */
export const __internals = {
  PLUGIN_ID,
  ROUTE,
  SERVICE_PATH,
  SESSION_PATH,
  TOKEN_HEADER,
  WRITE_ROUTES,
  allowsMutation,
  allowsRead,
  assertToolPath,
  makeTool,
  makeAgentTool,
  parseTarget,
  originProblem,
  isLoopbackAuthority,
  isLoopbackRemote,
  hostnameOf,
  redactService,
  ensureStarted,
};
