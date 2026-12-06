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
}

export class HttpTransport implements WorkbenchTransport {
  readonly kind = 'http';
  private readonly baseUrl: string;
  private readonly tokenProvider: (() => string | Promise<string>) | null;
  private readonly fetchImpl: typeof fetch;

  constructor(options: HttpTransportOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, '');
    this.tokenProvider = options.tokenProvider ?? null;
    this.fetchImpl = options.fetchImpl ?? fetch.bind(globalThis);
  }

  private async headers(extra: Record<string, string> = {}): Promise<Record<string, string>> {
    const headers: Record<string, string> = { Accept: 'application/json', ...extra };
    if (this.tokenProvider) {
      const token = await this.tokenProvider();
      if (token) headers.Authorization = `Bearer ${token}`;
    }
    return headers;
  }

  private async request<T>(path: string, init: RequestInit, opId: string | null = null): Promise<T> {
    const headers = await this.headers({
      'Content-Type': 'application/json',
      ...(init.headers as Record<string, string> | undefined),
    });
    const response = await this.fetchImpl(`${this.baseUrl}${path}`, { ...init, headers });
    if (!response.ok) {
      let body: unknown = null;
      try {
        body = await response.json();
      } catch {
        body = null;
      }
      throw new WorkbenchApiError(parseErrorEnvelope(body, response.status, opId), response.status);
    }
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  createSession(input: CreateSessionInput): Promise<SessionDTO> {
    return this.request<SessionDTO>('/api/v1/sessions', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  }

  listBooks(): Promise<BookDTO[]> {
    return this.request<BookDTO[]>('/api/v1/books', { method: 'GET' });
  }

  submitTurn(sessionId: string, input: SubmitTurnInput): Promise<TurnAcceptedDTO> {
    return this.request<TurnAcceptedDTO>(`/api/v1/sessions/${encodeURIComponent(sessionId)}/turns`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  }

  controlRun(runId: string, input: RunControlInput): Promise<RunControlReceiptDTO> {
    return this.request<RunControlReceiptDTO>(`/api/v1/runs/${encodeURIComponent(runId)}/controls`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  }

  decideApproval(approvalId: string, input: ApprovalDecisionInput): Promise<ApprovalReceiptDTO> {
    return this.request<ApprovalReceiptDTO>(`/api/v1/approvals/${encodeURIComponent(approvalId)}/decision`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  }

  getSnapshot(sessionId: string): Promise<SessionSnapshotDTO> {
    return this.request<SessionSnapshotDTO>(`/api/v1/sessions/${encodeURIComponent(sessionId)}/snapshot`, {
      method: 'GET',
    });
  }

  subscribeEvents(
    sessionId: string,
    cursor: number,
    onEvent: (event: WorkbenchEvent) => void,
    onError?: (error: TransportError) => void,
  ): Unsubscribe {
    const controller = new AbortController();
    let closed = false;

    const run = async (): Promise<void> => {
      try {
        const headers = await this.headers({
          Accept: 'text/event-stream',
          'Last-Event-ID': String(cursor),
        });
        const response = await this.fetchImpl(`${this.baseUrl}/api/v1/sessions/${encodeURIComponent(sessionId)}/events`, {
          method: 'GET',
          headers,
          signal: controller.signal,
        });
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
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const { frames, rest } = extractSseFrames(buffer);
          buffer = rest;
          for (const frame of frames) {
            const event = decodeEventFrame(frame, sessionId);
            if (event) onEvent(event);
          }
        }
      } catch (error) {
        if (!closed && !controller.signal.aborted) {
          onError?.(toWorkbenchError(error));
        }
      }
    };

    void run();
    return () => {
      closed = true;
      controller.abort();
    };
  }

  getCapabilities(): Promise<CapabilitiesDTO> {
    return this.request<CapabilitiesDTO>('/api/v1/capabilities', { method: 'GET' });
  }

  getCosts(query: CostQuery): Promise<CostReportDTO> {
    const params = new URLSearchParams();
    if (query.bookId) params.set('bookId', query.bookId);
    if (query.chapterId) params.set('chapterId', query.chapterId);
    if (query.from) params.set('from', query.from);
    if (query.to) params.set('to', query.to);
    if (query.tz) params.set('tz', query.tz);
    params.set('groupBy', query.groupBy);
    return this.request<CostReportDTO>(`/api/v1/costs?${params.toString()}`, { method: 'GET' });
  }

  upsertPrice(providerId: string, input: PriceUpsertInput): Promise<PriceSaveReceiptDTO> {
    return this.request<PriceSaveReceiptDTO>(`/api/v1/providers/${encodeURIComponent(providerId)}/prices`, {
      method: 'PUT',
      body: JSON.stringify(input),
    }, input.opId);
  }

  listGrants(bookId?: string): Promise<GrantDTO[]> {
    const query = bookId ? `?bookId=${encodeURIComponent(bookId)}` : '';
    return this.request<GrantDTO[]>(`/api/v1/grants${query}`, { method: 'GET' });
  }

  revokeGrant(grantId: string, input: GrantRevokeInput): Promise<GrantDTO> {
    return this.request<GrantDTO>(`/api/v1/grants/${encodeURIComponent(grantId)}/revoke`, {
      method: 'POST',
      body: JSON.stringify(input),
    }, input.opId);
  }

  commitChapter(input: ChapterCommitInput): Promise<ChapterCommitReceiptDTO> {
    return this.request<ChapterCommitReceiptDTO>(
      `/api/v1/books/${encodeURIComponent(input.bookId)}/chapters/${encodeURIComponent(input.chapterId)}/commits`,
      { method: 'POST', body: JSON.stringify(input) },
      input.opId,
    );
  }
}
