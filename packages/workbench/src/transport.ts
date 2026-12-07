/**
 * WorkbenchTransport 的 HTTP/SSE 实现。
 *
 * 路由按跨阶段接口协议 v1：会话、回合、运行控制、作者审批、快照、事件、
 * 能力、成本、价格与授权。错误一律解析为 v1 error envelope。
 */
import {
  type ApiErrorEnvelope,
  type ApprovalDecisionInput,
  type ApprovalReceiptDTO,
  type BookDTO,
  type CapabilitiesDTO,
  type ChapterCommitInput,
  type ChapterCommitReceiptDTO,
  type CostQuery,
  type CostBucketDTO,
  type CostReportDTO,
  type CreateSessionInput,
  type ErrorCode,
  type GrantDTO,
  type GrantRevokeInput,
  type PriceSaveReceiptDTO,
  type PriceUpsertInput,
  type RunControlInput,
  type RunControlReceiptDTO,
  type SessionDTO,
  type SessionSnapshotDTO,
  type SubmitTurnInput,
  type TurnAcceptedDTO,
  type TransportError,
  type Unsubscribe,
  type WorkbenchEvent,
  type WorkbenchTransport,
} from './types';

const RETRYABLE: ReadonlySet<string> = new Set(['capability_unavailable', 'rate_limited', 'internal_error']);

export class WorkbenchApiError extends Error {
  readonly code: ErrorCode;
  readonly retryable: boolean;
  readonly details: Record<string, unknown>;
  readonly opId: string | null;
  readonly status: number;

  constructor(envelope: ApiErrorEnvelope, status = 0) {
    super(envelope.message);
    this.name = 'WorkbenchApiError';
    this.code = envelope.code;
    this.retryable = envelope.retryable;
    this.details = envelope.details;
    this.opId = envelope.opId;
    this.status = status;
  }

  toEnvelope(): ApiErrorEnvelope {
    return {
      code: this.code,
      message: this.message,
      retryable: this.retryable,
      details: this.details,
      opId: this.opId,
    };
  }
}

export function parseErrorEnvelope(payload: unknown, status: number, fallbackOpId: string | null = null): ApiErrorEnvelope {
  if (payload && typeof payload === 'object') {
    const raw = payload as Record<string, unknown>;
    const code = typeof raw.code === 'string' ? (raw.code as ErrorCode) : 'internal_error';
    const message = typeof raw.message === 'string' ? raw.message : `请求失败（HTTP ${status}）`;
    const retryable = typeof raw.retryable === 'boolean' ? raw.retryable : RETRYABLE.has(code);
    const details = raw.details && typeof raw.details === 'object' ? (raw.details as Record<string, unknown>) : {};
    const opId = typeof raw.opId === 'string' ? raw.opId : fallbackOpId;
    return { code, message, retryable, details, opId };
  }
  return {
    code: 'internal_error',
    message: `请求失败（HTTP ${status}）`,
    retryable: true,
    details: {},
    opId: fallbackOpId,
  };
}

export function toWorkbenchError(error: unknown, fallbackOpId: string | null = null): WorkbenchApiError {
  if (error instanceof WorkbenchApiError) return error;
  if (error instanceof Error) {
    return new WorkbenchApiError(
      { code: 'internal_error', message: error.message, retryable: true, details: {}, opId: fallbackOpId },
      0,
    );
  }
  return new WorkbenchApiError(
    { code: 'internal_error', message: '未知错误', retryable: true, details: {}, opId: fallbackOpId },
    0,
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

export function contractMismatch(message: string, details: Record<string, unknown> = {}): WorkbenchApiError {
  return new WorkbenchApiError(
    { code: 'contract_mismatch', message, retryable: false, details, opId: null },
    0,
  );
}

function asString(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

/** 真实服务端的会话字段是 revision；客户端 DTO 统一用 sessionRev。 */
function sessionRevOf(value: Record<string, unknown>): number {
  return asNumber(value.sessionRev, asNumber(value.revision, 0));
}

/** 把 journal.snapshot 的 {session, asOfSeq, messages} 展平成工作台 DTO。 */
export function normalizeSnapshot(payload: unknown): SessionSnapshotDTO {
  if (!isRecord(payload)) {
    throw contractMismatch('会话快照不是对象', { received: typeof payload });
  }
  const session = isRecord(payload.session) ? payload.session : payload;
  const rawMessages = payload.messages;
  if (!Array.isArray(rawMessages)) {
    throw contractMismatch('会话快照缺少消息数组', { keys: Object.keys(payload) });
  }
  const messages = rawMessages.map((item, index): SessionSnapshotDTO['messages'][number] => {
    if (!isRecord(item)) {
      throw contractMismatch('快照消息不是对象', { index });
    }
    const role = item.role;
    const status = item.status;
    return {
      messageId: asString(item.messageId, `snapshot-message-${index}`),
      clientMessageId: typeof item.clientMessageId === 'string' ? item.clientMessageId : null,
      role: role === 'user' || role === 'assistant' || role === 'system' || role === 'tool' ? role : 'assistant',
      text: asString(item.text),
      seq: asNumber(item.seq, index + 1),
      createdAt: asString(item.createdAt, asString(item.createdUtc)),
      status:
        status === 'pending' || status === 'accepted' || status === 'streaming' || status === 'failed'
          ? status
          : 'completed',
      opId: typeof item.opId === 'string' ? item.opId : null,
      cards: Array.isArray(item.cards) ? item.cards : [],
    };
  });
  const approvals = Array.isArray(payload.approvals) ? payload.approvals : [];
  const resources = isRecord(payload.resources) ? payload.resources : {};
  return {
    sessionId: asString(session.sessionId),
    scope: session.scope === 'workspace' ? 'workspace' : 'book',
    bookId: typeof session.bookId === 'string' ? session.bookId : null,
    sessionRev: sessionRevOf(session),
    asOfSeq: asNumber(payload.asOfSeq),
    messages,
    run: isRecord(payload.run) ? (payload.run as unknown as SessionSnapshotDTO['run']) : null,
    approvals: approvals as SessionSnapshotDTO['approvals'],
    resources: resources as SessionSnapshotDTO['resources'],
  };
}

function flattenCostGroups(rawGroups: unknown[], unknownCount: number, totals = false): CostBucketDTO[] {
  const result: CostBucketDTO[] = [];
  let unknownAssigned = false;
  for (const rawGroup of rawGroups) {
    if (!isRecord(rawGroup) || !isRecord(rawGroup.byCurrency)) continue;
    const group = asString(rawGroup.group, 'unattributed');
    for (const [currency, rawBucket] of Object.entries(rawGroup.byCurrency)) {
      if (!isRecord(rawBucket)) continue;
      const billed = Number(rawBucket.billed ?? 0);
      const rated = Number(rawBucket.rated ?? 0);
      const estimated = Number(rawBucket.estimated ?? 0);
      result.push({
        key: totals ? currency : group,
        label: totals ? currency : group,
        currency: currency as CostBucketDTO['currency'],
        billed: String(Number.isFinite(billed) ? billed : 0),
        rated: String(Number.isFinite(rated) ? rated : 0),
        estimated: String(Number.isFinite(estimated) ? estimated : 0),
        unknownCount: unknownAssigned ? 0 : unknownCount,
      });
      unknownAssigned = true;
    }
  }
  return result;
}

/**
 * 兼容工作台报表形状与 UsageLedger.costs 的真实形状：
 * 服务端返回 {groupBy, groups:[{group, byCurrency}], totals, totalsComplete}。
 */
export function normalizeCostReport(payload: unknown, groupBy: CostQuery['groupBy']): CostReportDTO {
  if (!isRecord(payload)) {
    throw contractMismatch('成本报表不是对象', { received: typeof payload });
  }
  const truncated = payload.truncated === true || typeof payload.nextCursor === 'string';
  if (truncated && payload.totalsComplete !== true) {
    throw contractMismatch('成本明细已分页，响应缺少完整 totals；拒绝把当前页冒充总额', {
      nextCursor: asString(payload.nextCursor), totalsComplete: payload.totalsComplete === true,
    });
  }
  if (Array.isArray(payload.totals) && Array.isArray(payload.groups)) {
    const groupedTotals = payload.totals.some((item) => isRecord(item) && isRecord(item.byCurrency));
    const groupedGroups = payload.groups.some((item) => isRecord(item) && isRecord(item.byCurrency));
    return {
      asOf: asString(payload.asOf, new Date().toISOString()),
      groupBy: (payload.groupBy as CostQuery['groupBy']) ?? groupBy,
      totals: groupedTotals
        ? flattenCostGroups(payload.totals, asNumber(payload.unknownCount), true)
        : payload.totals as CostReportDTO['totals'],
      groups: groupedGroups
        ? flattenCostGroups(payload.groups, asNumber(payload.pageUnknownCount))
        : payload.groups as CostReportDTO['groups'],
      nextCursor: typeof payload.nextCursor === 'string' ? payload.nextCursor : null,
    };
  }
  if (!Array.isArray(payload.groups)) {
    throw contractMismatch('成本报表缺少 groups', { keys: Object.keys(payload) });
  }
  const totals = new Map<string, { billed: number; rated: number; estimated: number }>();
  const groups: CostReportDTO['groups'] = [];
  const unknownCount = asNumber(payload.unknownCount);
  let unknownAssigned = false;
  for (const rawGroup of payload.groups) {
    if (!isRecord(rawGroup) || !isRecord(rawGroup.byCurrency)) continue;
    const key = asString(rawGroup.group, 'unattributed');
    for (const [currency, rawBucket] of Object.entries(rawGroup.byCurrency)) {
      if (!isRecord(rawBucket)) continue;
      const billed = Number(rawBucket.billed ?? 0);
      const rated = Number(rawBucket.rated ?? 0);
      const estimated = Number(rawBucket.estimated ?? 0);
      const bucket = totals.get(currency) ?? { billed: 0, rated: 0, estimated: 0 };
      bucket.billed += Number.isFinite(billed) ? billed : 0;
      bucket.rated += Number.isFinite(rated) ? rated : 0;
      bucket.estimated += Number.isFinite(estimated) ? estimated : 0;
      totals.set(currency, bucket);
      groups.push({
        key,
        label: key,
        currency: currency as CostReportDTO['groups'][number]['currency'],
        billed: String(billed),
        rated: String(rated),
        estimated: String(estimated),
        unknownCount: unknownAssigned ? 0 : unknownCount,
      });
      unknownAssigned = true;
    }
  }
  let firstCurrency = true;
  return {
    asOf: asString(payload.asOf, new Date().toISOString()),
    groupBy: (payload.groupBy as CostQuery['groupBy']) ?? groupBy,
    totals: [...totals.entries()].map(([currency, bucket]) => {
      const entry = {
        key: currency,
        label: currency,
        currency: currency as CostReportDTO['totals'][number]['currency'],
        billed: String(bucket.billed),
        rated: String(bucket.rated),
        estimated: String(bucket.estimated),
        unknownCount: firstCurrency ? unknownCount : 0,
      };
      firstCurrency = false;
      return entry;
    }),
    groups,
    nextCursor: typeof payload.nextCursor === 'string' ? payload.nextCursor : null,
  };
}


export interface SseFrame {
  id: string | null;
  event: string | null;
  data: string;
}

/** 从流缓冲中切出完整 SSE 帧，返回未完成的尾段。兼容 CRLF。 */
export function extractSseFrames(buffer: string): { frames: SseFrame[]; rest: string } {
  const normalized = buffer.replace(/\r\n/g, '\n');
  const blocks = normalized.split('\n\n');
  const rest = blocks.pop() ?? '';
  const frames: SseFrame[] = [];
  for (const block of blocks) {
    if (block.trim() === '') continue;
    let id: string | null = null;
    let event: string | null = null;
    const dataLines: string[] = [];
    for (const line of block.split('\n')) {
      if (line.startsWith(':')) continue;
      const colon = line.indexOf(':');
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? '' : line.slice(colon + 1);
      if (value.startsWith(' ')) value = value.slice(1);
      if (field === 'id') id = value;
      else if (field === 'event') event = value;
      else if (field === 'data') dataLines.push(value);
    }
    if (dataLines.length > 0) frames.push({ id, event, data: dataLines.join('\n') });
  }
  return { frames, rest };
}

export function decodeEventFrame(frame: SseFrame, sessionId: string): WorkbenchEvent | null {
  let raw: unknown;
  try {
    raw = JSON.parse(frame.data);
  } catch {
    return null;
  }
  if (!raw || typeof raw !== 'object') return null;
  const value = raw as Record<string, unknown>;
  if (value.type === 'message.delta') {
    return {
      kind: 'delta',
      type: 'message.delta',
      sessionId,
      bookId: typeof value.bookId === 'string' ? value.bookId : null,
      messageId: String(value.messageId ?? ''),
      runId: typeof value.runId === 'string' ? value.runId : null,
      text: String(value.text ?? ''),
    };
  }
  const seq = frame.id !== null && frame.id !== '' ? Number(frame.id) : Number(value.seq);
  if (!Number.isFinite(seq) || seq <= 0) return null;
  return { ...(value as unknown as WorkbenchEvent), kind: 'persisted', seq } as WorkbenchEvent;
}

export interface HttpTransportOptions {
  baseUrl: string;
  tokenProvider?: () => string | Promise<string>;
  fetchImpl?: typeof fetch;
  /** 非 SSE 请求的总超时；流式订阅不使用此上限。 */
  requestTimeoutMs?: number;
  /** SSE 断流后的重连基数与上限，测试可缩短。 */
  reconnectBaseMs?: number;
  reconnectMaxMs?: number;
}

export class HttpTransport implements WorkbenchTransport {
  readonly kind = 'http';
  private readonly baseUrl: string;
  private readonly tokenProvider: (() => string | Promise<string>) | null;
  private readonly fetchImpl: typeof fetch;
  private readonly reconnectBaseMs: number;
  private readonly reconnectMaxMs: number;
  private readonly requestTimeoutMs: number;
  private authToken: string | null = null;
  private authTokenPromise: Promise<string> | null = null;

  constructor(options: HttpTransportOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, '');
    this.tokenProvider = options.tokenProvider ?? null;
    this.fetchImpl = options.fetchImpl ?? fetch.bind(globalThis);
    this.reconnectBaseMs = Math.max(1, options.reconnectBaseMs ?? 1000);
    this.reconnectMaxMs = Math.max(this.reconnectBaseMs, options.reconnectMaxMs ?? 30_000);
    this.requestTimeoutMs = Math.max(1, options.requestTimeoutMs ?? 30_000);
  }

  private async fetchWithTimeout(url: string, init: RequestInit): Promise<Response> {
    const controller = new AbortController();
    const upstream = init.signal ?? null;
    const forwardAbort = () => controller.abort(upstream?.reason);
    if (upstream?.aborted) forwardAbort();
    else upstream?.addEventListener('abort', forwardAbort, { once: true });
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_resolve, reject) => {
      timer = setTimeout(() => {
        const error = new WorkbenchApiError({
          code: 'capability_unavailable', message: `HTTP 请求超时（${this.requestTimeoutMs}ms）`,
          retryable: true, details: { timeoutMs: this.requestTimeoutMs }, opId: null,
        });
        controller.abort(error);
        reject(error);
      }, this.requestTimeoutMs);
    });
    try {
      return await Promise.race([
        this.fetchImpl(url, { ...init, signal: controller.signal }),
        timeout,
      ]);
    } finally {
      if (timer !== undefined) clearTimeout(timer);
      upstream?.removeEventListener('abort', forwardAbort);
    }
  }

  /**
   * tokenProvider 未配置时，从宿主的 loopback 会话入口取作者令牌并缓存。
   * 取不到时返回明确 403，而不是让每个路由各自 403 后静默失败。
   */
  private async resolveToken(): Promise<string | null> {
    if (this.tokenProvider) {
      const token = await this.tokenProvider();
      return token || null;
    }
    if (this.authToken) return this.authToken;
    if (!this.authTokenPromise) {
      this.authTokenPromise = (async () => {
        const response = await this.fetchWithTimeout(`${this.baseUrl}/api/v1/auth/session`, {
          method: 'GET',
          headers: { Accept: 'application/json' },
        });
        let body: unknown = null;
        try {
          body = await response.json();
        } catch {
          body = null;
        }
        if (!response.ok) {
          throw new WorkbenchApiError(
            {
              code: 'forbidden',
              message: `无法取得作者会话令牌（HTTP ${response.status}）`,
              retryable: false,
              details: { status: response.status, path: '/api/v1/auth/session' },
              opId: null,
            },
            response.status,
          );
        }
        const token = isRecord(body) && typeof body.token === 'string' ? body.token : '';
        if (!token) {
          throw new WorkbenchApiError(
            {
              code: 'forbidden',
              message: '作者会话入口没有返回 token',
              retryable: false,
              details: { path: '/api/v1/auth/session' },
              opId: null,
            },
            response.status,
          );
        }
        this.authToken = token;
        return token;
      })().finally(() => {
        this.authTokenPromise = null;
      });
    }
    return this.authTokenPromise;
  }

  private async headers(extra: Record<string, string> = {}): Promise<Record<string, string>> {
    const headers: Record<string, string> = { Accept: 'application/json', 'X-Novel-Helper': '1', ...extra };
    const hasAuthorHeader = Object.keys(extra).some((key) => key.toLowerCase() === 'x-author-channel');
    // 审批已带作者通道头时，不再强依赖 auth/session 引导。
    const token = hasAuthorHeader && !this.tokenProvider ? null : await this.resolveToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    return headers;
  }

  private async request<T>(path: string, init: RequestInit, opId: string | null = null,
                           allowTokenRefresh = true): Promise<T> {
    const headers = await this.headers({
      'Content-Type': 'application/json',
      ...(init.headers as Record<string, string> | undefined),
    });
    const response = await this.fetchWithTimeout(`${this.baseUrl}${path}`, { ...init, headers });
    if (!response.ok) {
      let body: unknown = null;
      try {
        body = await response.json();
      } catch {
        body = null;
      }
      const explicitAuthor = Object.keys((init.headers as Record<string, string> | undefined) ?? {})
        .some((key) => key.toLowerCase() === 'x-author-channel');
      if (response.status === 403 && allowTokenRefresh && !this.tokenProvider && !explicitAuthor) {
        // The manager rotates its author token on restart; a cached token is
        // stale forever unless a 403 forces exactly one re-bootstrap.
        this.authToken = null;
        return this.request<T>(path, init, opId, false);
      }
      throw new WorkbenchApiError(parseErrorEnvelope(body, response.status, opId), response.status);
    }
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  async createSession(input: CreateSessionInput): Promise<SessionDTO> {
    const raw = await this.request<unknown>('/api/v1/sessions', {
      method: 'POST',
      body: JSON.stringify(input),
    });
    if (!isRecord(raw) || typeof raw.sessionId !== 'string') {
      throw contractMismatch('创建会话返回结构不符合契约', { received: raw });
    }
    return {
      sessionId: raw.sessionId,
      scope: raw.scope === 'workspace' ? 'workspace' : 'book',
      bookId: typeof raw.bookId === 'string' ? raw.bookId : null,
      label: asString(raw.label),
      sessionRev: sessionRevOf(raw),
    };
  }

  async listBooks(): Promise<BookDTO[]> {
    const raw = await this.request<unknown>('/api/v1/books', { method: 'GET' });
    const items = Array.isArray(raw) ? raw : isRecord(raw) && Array.isArray(raw.books) ? raw.books : null;
    if (items === null) {
      throw contractMismatch('GET /books 必须返回数组或 {books: []}', {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw,
      });
    }
    return items.map((item, index) => {
      if (!isRecord(item) || typeof item.bookId !== 'string' || typeof item.title !== 'string') {
        throw contractMismatch('书籍条目缺少 bookId/title', { index, received: item });
      }
      return {
        bookId: item.bookId,
        title: item.title,
        updatedAt: asString(item.updatedAt),
        chapterCount: asNumber(item.chapterCount),
        legacyAlias: typeof item.legacyAlias === 'string' ? item.legacyAlias : null,
      };
    });
  }

  async createBook(input: { title: string }): Promise<BookDTO> {
    const raw = await this.request<unknown>('/api/v1/books', {
      method: 'POST',
      body: JSON.stringify({ title: input.title }),
    });
    if (!isRecord(raw) || typeof raw.bookId !== 'string' || typeof raw.title !== 'string') {
      throw contractMismatch('POST /books 必须返回 {bookId,title}', {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw,
      });
    }
    return {
      bookId: raw.bookId, title: raw.title, updatedAt: asString(raw.updatedAt),
      chapterCount: asNumber(raw.chapterCount), legacyAlias: typeof raw.legacyAlias === 'string' ? raw.legacyAlias : null,
    };
  }

  async submitTurn(sessionId: string, input: SubmitTurnInput): Promise<TurnAcceptedDTO> {
    const raw = await this.request<unknown>(`/api/v1/sessions/${encodeURIComponent(sessionId)}/turns`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
    if (!isRecord(raw) || typeof raw.runId !== 'string' || typeof raw.messageId !== 'string') {
      throw contractMismatch('POST /turns 必须返回 runId/messageId', {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw,
      });
    }
    return {
      runId: raw.runId,
      messageId: raw.messageId,
      sessionRev: asNumber(raw.sessionRev),
      state: typeof raw.state === 'string' ? raw.state : undefined,
      finalText: typeof raw.finalText === 'string' ? raw.finalText : undefined,
    };
  }

  controlRun(runId: string, input: RunControlInput): Promise<RunControlReceiptDTO> {
    return this.request<RunControlReceiptDTO>(`/api/v1/runs/${encodeURIComponent(runId)}/controls`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  }

  async decideApproval(
    approvalId: string,
    input: ApprovalDecisionInput,
    extraHeaders: Record<string, string> = {},
  ): Promise<ApprovalReceiptDTO> {
    const nonce = input.nonce ?? input.challenge;
    // 服务端词汇是 allow/deny；UI/契约词汇是 approve_once/approve_always/deny。
    const body = {
      ...input,
      decision: input.decision === 'deny' ? 'deny' : 'allow',
      ...(nonce ? { nonce } : {}),
    };
    const headers = { ...extraHeaders };
    if (!Object.keys(headers).some((key) => key.toLowerCase() === 'x-author-channel')) {
      const token = await this.resolveToken();
      if (token) headers['X-Author-Channel'] = token;
    }
    return this.request<unknown>(`/api/v1/approvals/${encodeURIComponent(approvalId)}/decision`, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
    }).then((raw) => {
      const record = isRecord(raw) ? raw : {};
      const denied = record.decision === 'deny';
      return {
        approvalId: asString(record.approvalId, approvalId),
        decision: denied ? 'deny' : input.decision,
        scopeChoice: record.scopeChoice === 'book' || record.scopeChoice === 'tool' || record.scopeChoice === 'job'
          ? record.scopeChoice
          : input.scopeChoice,
        policyRev: asNumber(record.policyRev, input.expectedPolicyRev + 1),
        receiptId: asString(record.receiptId, `receipt-${approvalId}`),
        decidedAt: asString(record.decidedAt, new Date().toISOString()),
      };
    });
  }

  async getSnapshot(sessionId: string): Promise<SessionSnapshotDTO> {
    const raw = await this.request<unknown>(`/api/v1/sessions/${encodeURIComponent(sessionId)}/snapshot`, {
      method: 'GET',
    });
    return normalizeSnapshot(raw);
  }

  subscribeEvents(
    sessionId: string,
    cursor: number,
    onEvent: (event: WorkbenchEvent) => void,
    onError?: (error: TransportError) => void,
  ): Unsubscribe {
    const controller = new AbortController();
    let closed = false;
    let lastSeq = Math.max(0, Math.trunc(cursor));
    let retries = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const readOnce = async (): Promise<void> => {
      const headers = await this.headers({
        Accept: 'text/event-stream',
        'Last-Event-ID': String(lastSeq),
      });
      const response = await this.fetchImpl(
        `${this.baseUrl}/api/v1/sessions/${encodeURIComponent(sessionId)}/events?after=${lastSeq}`,
        { method: 'GET', headers, signal: controller.signal },
      );
      if (!response.ok || !response.body) {
        let body: unknown = null;
        try {
          body = await response.json();
        } catch {
          body = null;
        }
        throw new WorkbenchApiError(parseErrorEnvelope(body, response.status), response.status);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) return;
        buffer += decoder.decode(value, { stream: true });
        const { frames, rest } = extractSseFrames(buffer);
        buffer = rest;
        for (const frame of frames) {
          const event = decodeEventFrame(frame, sessionId);
          if (!event) continue;
          if (event.kind === 'persisted' && event.seq > lastSeq) lastSeq = event.seq;
          retries = 0;
          onEvent(event);
        }
      }
    };

    const run = async (): Promise<void> => {
      while (!closed) {
        try {
          await readOnce();
          retries = 0;
        } catch (error) {
          if (closed || controller.signal.aborted) return;
          const api = toWorkbenchError(error);
          onError?.(api);
          // 4xx 契约错误无法靠重连恢复；游标过期由 store 走快照重建。
          if (!api.retryable) return;
        }
        if (closed) return;
        const delay = Math.min(this.reconnectMaxMs, this.reconnectBaseMs * 2 ** retries);
        retries += 1;
        await new Promise<void>((resolve) => {
          timer = setTimeout(resolve, delay);
        });
        timer = null;
        if (closed) return;
      }
    };

    void run();
    return () => {
      closed = true;
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      controller.abort();
    };
  }

  async getCapabilities(): Promise<CapabilitiesDTO> {
    const raw = await this.request<unknown>('/api/v1/capabilities', { method: 'GET' });
    if (!isRecord(raw)) {
      throw contractMismatch('能力描述不是对象', { received: typeof raw });
    }
    const available = isRecord(raw.available) ? raw.available : {};
    const pricing = isRecord(raw.pricing) ? raw.pricing : {};
    const providers = Array.isArray(pricing.providers) ? pricing.providers : [];
    return {
      contractMajor: asNumber(raw.contractMajor, 1),
      buildId: asString(raw.buildId, 'unavailable'),
      generation: asString(raw.generation, 'unavailable'),
      hostVersion: asString(raw.hostVersion, 'unavailable'),
      available: {
        models: Boolean(available.models && available.models !== 'unavailable'),
        search: Boolean(available.search && available.search !== 'unavailable'),
        authorChannel: Boolean(available.authorChannel),
        protectedInput: Boolean(available.protectedInput),
        filePicker: Boolean(available.filePicker),
        notifications: Boolean(available.notifications),
      },
      degraded: Array.isArray(raw.degraded) ? (raw.degraded as CapabilitiesDTO['degraded']) : [],
      pricing: {
        providers: providers
          .filter(isRecord)
          .map((provider) => ({
            providerId: asString(provider.providerId),
            label: asString(provider.label, asString(provider.providerId)),
            models: (Array.isArray(provider.models) ? provider.models : [])
              .filter(isRecord)
              .map((model) => ({
                modelId: asString(model.modelId),
                label: asString(model.label, asString(model.modelId)),
                hasPriceHistory: Boolean(model.hasPriceHistory),
                ...(typeof model.priceRev === 'number' ? { priceRev: model.priceRev } : {}),
              })),
          })),
      },
    };
  }

  getCosts(query: CostQuery): Promise<CostReportDTO> {
    const params = new URLSearchParams();
    if (query.bookId) params.set('bookId', query.bookId);
    if (query.chapterId) params.set('chapterId', query.chapterId);
    // 服务端参数是 fromUtc/toUtc；from/to 只作为客户端查询字段。
    if (query.from) params.set('fromUtc', query.from);
    if (query.to) params.set('toUtc', query.to);
    if (query.tz) params.set('tz', query.tz);
    params.set('limit', String(query.limit ?? 5000));
    if (query.cursor) params.set('cursor', query.cursor);
    params.set('groupBy', query.groupBy);
    return this.request<unknown>(`/api/v1/costs?${params.toString()}`, { method: 'GET' }).then((raw) =>
      normalizeCostReport(raw, query.groupBy),
    );
  }

  async upsertPrice(providerId: string, input: PriceUpsertInput): Promise<PriceSaveReceiptDTO> {
    const raw = await this.request<unknown>(`/api/v1/providers/${encodeURIComponent(providerId)}/prices`, {
      method: 'PUT',
      body: JSON.stringify(input),
    }, input.opId);
    const record = isRecord(raw) ? raw : {};
    const rev = asNumber(record.rev, input.expectedRev + 1);
    return {
      priceId: asString(record.priceId),
      providerId: asString(record.providerId, providerId),
      modelId: asString(record.modelId, input.modelId),
      rev,
      saved: asNumber(record.saved, 1),
      backfilled: asNumber(record.backfilled, 0),
      missing: asNumber(record.missing, 0),
      failures: Array.isArray(record.failures) ? (record.failures as PriceSaveReceiptDTO['failures']) : [],
      message: asString(record.message, `已保存 1 条；补算 0 条；仍缺 0 条`),
    };
  }

  async listGrants(bookId?: string): Promise<GrantDTO[]> {
    const query = bookId ? `?bookId=${encodeURIComponent(bookId)}` : '';
    const raw = await this.request<unknown>(`/api/v1/grants${query}`, { method: 'GET' });
    const items = Array.isArray(raw) ? raw : isRecord(raw) && Array.isArray(raw.grants) ? raw.grants : null;
    if (items === null) {
      throw contractMismatch('GET /grants 必须返回数组或 {grants: []}', {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw,
      });
    }
    return items as GrantDTO[];
  }

  async revokeGrant(grantId: string, input: GrantRevokeInput): Promise<GrantDTO> {
    const raw = await this.request<unknown>(`/api/v1/grants/${encodeURIComponent(grantId)}/revoke`, {
      method: 'POST',
      body: JSON.stringify(input),
    }, input.opId);
    const record = isRecord(raw) ? raw : {};
    return {
      grantId: asString(record.grantId, grantId),
      subject: asString(record.subject),
      effect: record.effect === 'deny' ? 'deny' : 'allow',
      toolPattern: asString(record.toolPattern),
      riskCeiling: 'R0',
      scope: isRecord(record.scope) ? (record.scope as unknown as GrantDTO['scope']) : { workspaceId: '' },
      constraints: {},
      expiresAt: typeof record.expiresAt === 'string' ? record.expiresAt : null,
      usesRemaining: null,
      policyRev: asNumber(record.policyRev, input.expectedPolicyRev + 1),
      revokedAt: record.revoked === false ? null : new Date().toISOString(),
    };
  }

  commitChapter(input: ChapterCommitInput): Promise<ChapterCommitReceiptDTO> {
    return this.request<ChapterCommitReceiptDTO>(
      `/api/v1/books/${encodeURIComponent(input.bookId)}/chapters/${encodeURIComponent(input.chapterId)}/commits`,
      { method: 'POST', body: JSON.stringify(input) },
      input.opId,
    );
  }
}
