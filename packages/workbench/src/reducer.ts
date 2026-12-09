/**
 * 单一 reducer：所有跨域状态转换在此完成，组件只派发意图。
 *
 * 异步结果必须携带 RequestMeta（bookId/sessionId/generation），
 * 旧书、旧会话或旧代次的回包在 reducer 入口被丢弃。
 */
import {
  canvasKey,
  type ApiErrorEnvelope,
  type ApprovalDTO,
  type ApprovalReceiptDTO,
  type BookDTO,
  type CanvasKind,
  type CanvasResourceDTO,
  type CanvasTarget,
  type CapabilitiesDTO,
  type CardDTO,
  type CostQuery,
  type CostReportDTO,
  type GrantDTO,
  type MessageDTO,
  type PriceSaveReceiptDTO,
  type RunControlReceiptDTO,
  type RunDTO,
  type SessionDTO,
  type SessionSnapshotDTO,
  type ToolStepDTO,
  type UsageParts,
} from './types';
import type { WorkbenchApiError } from './transport';

export type LayoutMode = 'wide' | 'medium' | 'narrow';

export interface RequestMeta {
  sessionId: string;
  bookId: string | null;
  generation: number;
}

export interface LocalDraft {
  bookId: string;
  text: string;
  attachments: Array<{ ref: string; name: string; size: number }>;
  selectedText: string;
  updatedAt: number;
}

export interface CanvasState {
  open: boolean;
  target: CanvasTarget | null;
  dirty: boolean;
  pinned: boolean;
  deferred: CanvasTarget | null;
  deferredCount: number;
  mobileSubview: boolean;
}

export interface CanvasDraft {
  bookId: string;
  resourceId: string;
  text: string;
  dirty: boolean;
  epoch: number;
}

export interface LayoutState {
  width: number;
  mode: LayoutMode;
  split: number;
  slot: 'chat' | 'canvas';
}

export type SettingsTab = 'models' | 'permissions';

export interface SettingsState {
  tab: SettingsTab;
  savingPrice: boolean;
  priceReceipt: PriceSaveReceiptDTO | null;
  priceError: string | null;
  grants: GrantDTO[];
  grantsLoading: boolean;
  grantsError: string | null;
  revokingGrantId: string | null;
  costs: CostReportDTO | null;
  costsLoading: boolean;
  costsError: string | null;
  costQuery: CostQuery;
}

export type OverlayState =
  | { kind: 'settings'; tab: SettingsTab }
  | { kind: 'revoke-confirm'; grantId: string; grantLabel: string }
  | { kind: 'canvas-open-confirm'; target: CanvasTarget }
  | { kind: 'canvas-close-confirm' }
  | { kind: 'book-switch-confirm'; bookId: string };

export interface Notice {
  id: string;
  text: string;
  tone: 'info' | 'success' | 'warn' | 'error';
}

export interface WorkbenchState {
  project: {
    workspaceId: string;
    books: BookDTO[];
    currentBookId: string | null;
    sessionId: string | null;
    sessionRev: number;
    generation: number;
    capabilities: CapabilitiesDTO | null;
    status: 'idle' | 'loading' | 'ready' | 'error';
    error: string | null;
  };
  timeline: {
    messages: MessageDTO[];
    lastSeq: number;
    loadState: 'idle' | 'loading' | 'ready' | 'error';
    error: string | null;
  };
  activeRun: {
    run: RunDTO | null;
    steps: Record<string, ToolStepDTO>;
    usage: UsageParts | null;
  };
  approvals: Record<string, ApprovalDTO>;
  canvas: CanvasState;
  canvasResources: Record<string, CanvasResourceDTO>;
  canvasDrafts: Record<string, CanvasDraft>;
  drafts: Record<string, LocalDraft>;
  layout: LayoutState;
  overlays: OverlayState[];
  settings: SettingsState;
  notices: Notice[];
  noticeSeq: number;
  unreadBriefs: number;
  approvingApprovalId: string | null;
  controllingRun: boolean;
}

export type Action =
  | { type: 'BOOT_START' }
  | { type: 'BOOT_FAILED'; error: string }
  | { type: 'BOOKS_LOADED'; books: BookDTO[]; capabilities: CapabilitiesDTO }
  | { type: 'BOOK_ACTIVATED'; bookId: string; session: SessionDTO | null; generation: number }
  | { type: 'SESSION_ACTIVATED'; session: SessionDTO }
  | { type: 'SNAPSHOT'; snapshot: SessionSnapshotDTO; meta: RequestMeta }
  | { type: 'TIMELINE_LOADING' }
  | { type: 'TIMELINE_ERROR'; error: string; meta: RequestMeta }
  | { type: 'OPTIMISTIC'; message: MessageDTO; meta: RequestMeta }
  | { type: 'TURN_ACK'; clientMessageId: string; messageId: string; runId: string; sessionRev: number; finalText?: string; meta: RequestMeta }
  | { type: 'TURN_FAILED'; clientMessageId: string; matchText: string; error: string; meta: RequestMeta }
  | { type: 'EVENT'; event: import('./types').WorkbenchEvent; meta: RequestMeta }
  | { type: 'APPROVAL_SUBMITTING'; approvalId: string | null }
  | { type: 'APPROVAL_DECIDED'; receipt: ApprovalReceiptDTO; meta: RequestMeta }
  | { type: 'RUN_CONTROL_SUBMITTING'; value: boolean }
  | { type: 'RUN_CONTROL_DONE'; receipt: RunControlReceiptDTO; meta: RequestMeta }
  | { type: 'CANVAS_OPEN'; target: CanvasTarget; mode: 'auto' | 'manual'; resource: CanvasResourceDTO | null; meta: RequestMeta }
  | { type: 'CANVAS_DEFERRED_TAKE'; meta: RequestMeta }
  | { type: 'CANVAS_CLOSE' }
  | { type: 'CANVAS_PIN'; pinned: boolean }
  | { type: 'CANVAS_EDIT'; text: string }
  | { type: 'CANVAS_SAVED'; versionId: string }
  | { type: 'DRAFT_CHANGED'; bookId: string; text?: string; attachments?: LocalDraft['attachments']; selectedText?: string }
  | { type: 'DRAFT_CLEAR'; bookId: string }
  | { type: 'DRAFT_RESTORE'; bookId: string; text: string }
  | { type: 'LAYOUT'; width: number; mode: LayoutMode }
  | { type: 'SPLIT'; split: number }
  | { type: 'SLOT'; slot: 'chat' | 'canvas' }
  | { type: 'MOBILE_CANVAS'; open: boolean }
  | { type: 'OVERLAY_OPEN'; overlay: OverlayState }
  | { type: 'OVERLAY_CLOSE_TOP' }
  | { type: 'OVERLAY_CLOSE_ALL' }
  | { type: 'SETTINGS_TAB'; tab: SettingsTab }
  | { type: 'PRICE_SAVING'; value: boolean }
  | { type: 'PRICE_RECEIPT'; receipt: PriceSaveReceiptDTO | null; error: string | null }
  | { type: 'GRANTS_LOADING' }
  | { type: 'GRANTS_LOADED'; grants: GrantDTO[] }
  | { type: 'GRANTS_ERROR'; error: string }
  | { type: 'GRANT_REVOKING'; grantId: string | null }
  | { type: 'GRANT_REVOKED'; grant: GrantDTO }
  | { type: 'COSTS_LOADING' }
  | { type: 'COSTS_LOADED'; report: CostReportDTO }
  | { type: 'COSTS_ERROR'; error: string }
  | { type: 'COST_QUERY'; query: CostQuery }
  | { type: 'CAPABILITIES'; capabilities: CapabilitiesDTO }
  | { type: 'NOTICE'; text: string; tone?: Notice['tone'] }
  | { type: 'NOTICE_CLEAR'; id: string }
  | { type: 'BRIEF_READ'; briefId: string };

export const EMPTY_DRAFT = (bookId: string): LocalDraft => ({
  bookId,
  text: '',
  attachments: [],
  selectedText: '',
  updatedAt: 0,
});

export function emptyCanvas(): CanvasState {
  return {
    open: false,
    target: null,
    dirty: false,
    pinned: false,
    deferred: null,
    deferredCount: 0,
    mobileSubview: false,
  };
}

export function initialState(workspaceId = ''): WorkbenchState {
  return {
    project: {
      workspaceId,
      books: [],
      currentBookId: null,
      sessionId: null,
      sessionRev: 0,
      generation: 0,
      capabilities: null,
      status: 'idle',
      error: null,
    },
    timeline: { messages: [], lastSeq: 0, loadState: 'idle', error: null },
    activeRun: { run: null, steps: {}, usage: null },
    approvals: {},
    canvas: emptyCanvas(),
    canvasResources: {},
    canvasDrafts: {},
    drafts: {},
    layout: { width: 0, mode: 'wide', split: 44, slot: 'chat' },
    overlays: [],
    settings: {
      tab: 'models',
      savingPrice: false,
      priceReceipt: null,
      priceError: null,
      grants: [],
      grantsLoading: false,
      grantsError: null,
      revokingGrantId: null,
      costs: null,
      costsLoading: false,
      costsError: null,
      costQuery: { groupBy: 'chapter' },
    },
    notices: [],
    noticeSeq: 0,
    unreadBriefs: 0,
    approvingApprovalId: null,
    controllingRun: false,
  };
}

export function isMetaCurrent(state: WorkbenchState, meta: RequestMeta): boolean {
  if (state.project.sessionId !== meta.sessionId) return false;
  if (state.project.generation !== meta.generation) return false;
  if (meta.bookId !== null && state.project.currentBookId !== meta.bookId) return false;
  return true;
}

function withNotice(state: WorkbenchState, text: string, tone: Notice['tone'] = 'info'): WorkbenchState {
  const id = `n-${state.noticeSeq + 1}`;
  return {
    ...state,
    noticeSeq: state.noticeSeq + 1,
    notices: [...state.notices.slice(-2), { id, text, tone }],
  };
}

function cardKey(messageId: string, card: CardDTO): string {
  return `${messageId}::${card.opId}`;
}

export function mergeCards(existing: CardDTO[], incoming: CardDTO[]): CardDTO[] {
  const map = new Map<string, CardDTO>();
  for (const card of existing) map.set(`${card.opId}::${card.kind}`, card);
  for (const card of incoming) map.set(`${card.opId}::${card.kind}`, card);
  return [...map.values()];
}

function mergeMessage(messages: MessageDTO[], incoming: MessageDTO, seq: number): MessageDTO[] {
  const next = incoming.seq > 0 ? incoming : { ...incoming, seq };
  const byClient =
    next.clientMessageId !== null
      ? messages.findIndex((message) => message.clientMessageId === next.clientMessageId)
      : -1;
  const byId = messages.findIndex((message) => message.messageId === next.messageId);
  const index = byClient >= 0 ? byClient : byId;
  if (index < 0) return [...messages, next];
  const copy = messages.slice();
  const previous = copy[index];
  if (!previous) return [...messages, next];
  const merged: MessageDTO = {
    ...previous,
    ...next,
    seq: next.seq > 0 ? next.seq : previous.seq,
    cards: mergeCards(previous.cards, next.cards),
  };
  copy[index] = merged;
  return copy.filter((message, position) => position === index || message.messageId !== merged.messageId);
}

function approvalCard(approval: ApprovalDTO): CardDTO {
  return {
    kind: 'approval',
    cardId: `card-${approval.approvalId}`,
    opId: approval.opId,
    approvalId: approval.approvalId,
    operation: approval.operation,
    preview: approval.preview,
    scope: approval.scope,
    destination: approval.destination,
    budget: approval.budget,
    risk: approval.risk,
    policyRev: approval.policyRev,
    expiresAt: approval.expiresAt,
    status: approval.status,
    decision: approval.decision,
  };
}

function upsertCard(messages: MessageDTO[], messageId: string, card: CardDTO, seq: number): MessageDTO[] {
  const index = messages.findIndex((message) => message.messageId === messageId);
  if (index < 0) {
    const placeholder: MessageDTO = {
      messageId,
      clientMessageId: null,
      role: 'assistant',
      text: '',
      seq,
      createdAt: new Date().toISOString(),
      status: 'completed',
      opId: card.opId,
      cards: [card],
    };
    return [...messages, placeholder];
  }
  const copy = messages.slice();
  const message = copy[index];
  if (!message) return messages;
  const cards = message.cards.slice();
  const key = cardKey(messageId, card);
  const existing = cards.findIndex((item) => cardKey(messageId, item) === key);
  if (existing >= 0) cards[existing] = card;
  else cards.push(card);
  copy[index] = { ...message, cards };
  return copy;
}

function updateProgress(messages: MessageDTO[], run: RunDTO): MessageDTO[] {
  return messages.map((message) => {
    if (!message.cards.some((card) => card.kind === 'progress' && card.runId === run.runId)) return message;
    return {
      ...message,
      cards: message.cards.map((card) =>
        card.kind === 'progress' && card.runId === run.runId ? { ...card, status: run.status, stage: run.phase } : card,
      ),
    };
  });
}

function sameBook(state: WorkbenchState, target: CanvasTarget): boolean {
  return state.project.currentBookId !== null && target.bookId === state.project.currentBookId;
}

function applyCanvasOpen(
  state: WorkbenchState,
  target: CanvasTarget,
  mode: 'auto' | 'manual',
  resource: CanvasResourceDTO | null,
): WorkbenchState {
  if (!sameBook(state, target)) {
    return withNotice(state, '该结果属于另一本书，已保留在对应会话，不会在当前书打开。', 'warn');
  }
  const resources = resource
    ? { ...state.canvasResources, [canvasKey(target)]: resource }
    : state.canvasResources;
  const blocking = state.canvas.open && (state.canvas.dirty || state.canvas.pinned);
  if (mode === 'auto' && blocking) {
    return {
      ...state,
      canvasResources: resources,
      canvas: {
        ...state.canvas,
        deferred: target,
        deferredCount: state.canvas.deferredCount + 1,
      },
    };
  }
  const nextLayout: LayoutState =
    state.layout.mode === 'medium'
      ? { ...state.layout, slot: 'canvas' }
      : state.layout;
  return {
    ...state,
    canvasResources: resources,
    layout: nextLayout,
    canvas: {
      ...state.canvas,
      open: true,
      target,
      dirty: false,
      deferred: null,
      deferredCount: 0,
      mobileSubview: state.layout.mode === 'narrow' ? true : state.canvas.mobileSubview,
    },
  };
}

function approveCard(card: CardDTO, approvalId: string, decision: ApprovalReceiptDTO): CardDTO | null {
  if (card.kind !== 'approval' || card.approvalId !== approvalId) return null;
  return { ...card, status: 'resolved', decision: decision.decision };
}

export function reducer(state: WorkbenchState, action: Action): WorkbenchState {
  switch (action.type) {
    case 'BOOT_START':
      return { ...state, project: { ...state.project, status: 'loading', error: null } };

    case 'BOOT_FAILED':
      return withNotice(
        { ...state, project: { ...state.project, status: 'error', error: action.error } },
        action.error,
        'error',
      );

    case 'BOOKS_LOADED': {
      const current =
        state.project.currentBookId && action.books.some((book) => book.bookId === state.project.currentBookId)
          ? state.project.currentBookId
          : (action.books[0]?.bookId ?? null);
      return {
        ...state,
        project: {
          ...state.project,
          books: action.books,
          capabilities: action.capabilities,
          currentBookId: current,
          status: action.books.length === 0 ? 'ready' : 'loading',
        },
      };
    }

    case 'BOOK_ACTIVATED': {
      return {
        ...state,
        project: {
          ...state.project,
          currentBookId: action.bookId,
          sessionId: action.session?.sessionId ?? null,
          sessionRev: action.session?.sessionRev ?? 0,
          generation: action.generation,
          status: action.session ? 'loading' : 'loading',
          error: null,
        },
        timeline: { messages: [], lastSeq: 0, loadState: 'idle', error: null },
        activeRun: { run: null, steps: {}, usage: null },
        approvals: {},
        canvas: emptyCanvas(),
        canvasResources: {},
        canvasDrafts: {},
        overlays: [],
        layout: { ...state.layout, slot: 'chat' },
        unreadBriefs: 0,
        settings: {
          ...state.settings,
          grants: [],
          grantsLoading: false,
          grantsError: null,
          revokingGrantId: null,
          costs: null,
          costsLoading: false,
          costsError: null,
          priceReceipt: null,
          priceError: null,
        },
      };
    }

    case 'SESSION_ACTIVATED':
      return {
        ...state,
        project: {
          ...state.project,
          sessionId: action.session.sessionId,
          sessionRev: action.session.sessionRev,
        },
      };

    case 'SNAPSHOT': {
      if (!isMetaCurrent(state, action.meta)) return state;
      const snapshot = action.snapshot;
      if (snapshot.sessionId && snapshot.sessionId !== state.project.sessionId) return state;
      const approvals: Record<string, ApprovalDTO> = {};
      for (const approval of snapshot.approvals ?? []) approvals[approval.approvalId] = approval;
      let messages = snapshot.messages ?? [];
      for (const approval of snapshot.approvals ?? []) {
        messages = upsertCard(messages, approval.messageId, approvalCard(approval), snapshot.asOfSeq ?? 0);
      }
      return {
        ...state,
        project: {
          ...state.project,
          sessionRev: snapshot.sessionRev ?? state.project.sessionRev,
          status: 'ready',
          error: null,
        },
        timeline: {
          messages,
          lastSeq: snapshot.asOfSeq ?? state.timeline.lastSeq,
          loadState: 'ready',
          error: null,
        },
        activeRun: { run: snapshot.run ?? null, steps: {}, usage: null },
        approvals,
        canvasResources: { ...state.canvasResources, ...(snapshot.resources ?? {}) },
      };
    }

    case 'TIMELINE_LOADING':
      return { ...state, timeline: { ...state.timeline, loadState: 'loading' } };

    case 'TIMELINE_ERROR':
      if (!isMetaCurrent(state, action.meta)) return state;
      return withNotice(
        { ...state, timeline: { ...state.timeline, loadState: 'error', error: action.error } },
        action.error,
        'error',
      );

    case 'OPTIMISTIC':
      if (!isMetaCurrent(state, action.meta)) return state;
      return {
        ...state,
        timeline: {
          ...state.timeline,
          messages: [...state.timeline.messages, action.message],
        },
      };

    case 'TURN_ACK': {
      if (!isMetaCurrent(state, action.meta)) return state;
      let found = false;
      const messages = state.timeline.messages
        .map((message) => {
          if (message.clientMessageId !== action.clientMessageId) return message;
          found = true;
          return { ...message, messageId: action.messageId, status: 'accepted' as const };
        })
        .filter(
          (message, index, list) =>
            list.findIndex((candidate) => candidate.messageId === message.messageId) === index,
        );
      const committed = found ? messages : state.timeline.messages;
      // Do not synthesize an assistant message here: the POST response is a
      // transport ack, while the canonical message arrives in the snapshot or
      // the message.completed event.  A synthetic row both duplicated the reply
      // and advanced the SSE cursor past a real event.
      const withReply = committed;
      return {
        ...state,
        project: { ...state.project, sessionRev: action.sessionRev },
        timeline: {
          ...state.timeline,
          messages: withReply,
          lastSeq: state.timeline.lastSeq,
        },
        activeRun: {
          ...state.activeRun,
          run: state.activeRun.run ?? {
            runId: action.runId,
            status: 'running',
            rev: 0,
            phase: '排队',
            planRev: 0,
            model: null,
            startedAt: new Date().toISOString(),
            updatedAt: new Date().toISOString(),
            stepCount: 0,
          },
        },
      };
    }

    case 'TURN_FAILED': {
      if (!isMetaCurrent(state, action.meta)) return state;
      const next = {
        ...state,
        timeline: {
          ...state.timeline,
          messages: state.timeline.messages.filter(
            (message) => message.clientMessageId !== action.clientMessageId,
          ),
        },
      };
      const draft = next.drafts[action.meta.bookId ?? ''];
      if (draft && draft.text === '') {
        next.drafts = {
          ...next.drafts,
          [draft.bookId]: { ...draft, text: action.matchText, updatedAt: Date.now() },
        };
      }
      return withNotice(next, action.error, 'error');
    }

    case 'EVENT': {
      if (!isMetaCurrent(state, action.meta)) return state;
      const event = action.event;
      if (event.kind === 'delta') {
        if (event.sessionId !== state.project.sessionId) return state;
        if (event.bookId !== null && event.bookId !== state.project.currentBookId) return state;
        const index = state.timeline.messages.findIndex((message) => message.messageId === event.messageId);
        if (index < 0) {
          const message: MessageDTO = {
            messageId: event.messageId,
            clientMessageId: null,
            role: 'assistant',
            text: event.text,
            seq: 0,
            createdAt: new Date().toISOString(),
            status: 'streaming',
            opId: null,
            cards: [],
          };
          return {
            ...state,
            timeline: { ...state.timeline, messages: [...state.timeline.messages, message] },
          };
        }
        const messages = state.timeline.messages.slice();
        const message = messages[index];
        if (!message) return state;
        messages[index] = { ...message, text: message.text + event.text, status: 'streaming' };
        return { ...state, timeline: { ...state.timeline, messages } };
      }

      if (event.seq <= state.timeline.lastSeq) return state;
      const base: WorkbenchState = {
        ...state,
        timeline: { ...state.timeline, lastSeq: event.seq },
      };
      const seq = event.seq;
      switch (event.type) {
        case 'message.accepted':
        case 'message.completed': {
          const message = event.payload.message;
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: mergeMessage(base.timeline.messages, message, seq),
            },
          };
        }
        case 'message.delta': {
          const { runId, text } = event.payload;
          if (!text) return base;
          const messageId = `assistant:${runId}`;
          const existing = base.timeline.messages.find((message) => message.messageId === messageId);
          if (existing) {
            return {
              ...base,
              timeline: {
                ...base.timeline,
                messages: base.timeline.messages.map((message) =>
                  message.messageId === messageId ? { ...message, text: message.text + text } : message,
                ),
              },
            };
          }
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: [
                ...base.timeline.messages,
                {
                  messageId,
                  clientMessageId: null,
                  role: 'assistant' as const,
                  text,
                  seq,
                  createdAt: event.occurredAt,
                  status: 'streaming' as const,
                  opId: null,
                  cards: [],
                },
              ],
            },
          };
        }
        case 'run.state':
          return {
            ...base,
            activeRun: { ...base.activeRun, run: event.payload.run },
            timeline: {
              ...base.timeline,
              messages: updateProgress(base.timeline.messages, event.payload.run),
            },
          };
        case 'tool.intent':
        case 'tool.result': {
          const step = event.payload.step;
          return {
            ...base,
            activeRun: { ...base.activeRun, steps: { ...base.activeRun.steps, [step.stepId]: step } },
            timeline: {
              ...base.timeline,
              messages: updateProgressCards(base.timeline.messages, event.runId, step.summary),
            },
          };
        }
        case 'approval.requested': {
          const approval = event.payload.approval;
          const approvals = { ...base.approvals, [approval.approvalId]: approval };
          const card: CardDTO = {
            kind: 'approval',
            cardId: `card-${approval.approvalId}`,
            opId: approval.opId,
            approvalId: approval.approvalId,
            operation: approval.operation,
            scope: approval.scope,
            destination: approval.destination,
            budget: approval.budget,
            risk: approval.risk,
            policyRev: approval.policyRev,
            expiresAt: approval.expiresAt,
            status: approval.status,
            decision: approval.decision,
          };
          return {
            ...base,
            approvals,
            timeline: {
              ...base.timeline,
              messages: upsertCard(base.timeline.messages, approval.messageId, card, seq),
            },
          };
        }
        case 'approval.resolved': {
          const { approvalId, receipt } = event.payload;
          const existing = base.approvals[approvalId];
          if (!existing) return base;
          const approvals = {
            ...base.approvals,
            [approvalId]: { ...existing, status: 'resolved' as const, decision: receipt.decision },
          };
          const messages = base.timeline.messages.map((message) => ({
            ...message,
            cards: message.cards.map(
              (card) => approveCard(card, approvalId, receipt) ?? card,
            ),
          }));
          return { ...base, approvals, timeline: { ...base.timeline, messages } };
        }
        case 'canvas.open': {
          const { target, mode, resource } = event.payload;
          const opened = applyCanvasOpen(base, target, mode === 'auto' ? 'auto' : 'manual', resource);
          return opened;
        }
        case 'config.receipt':
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: upsertCard(base.timeline.messages, event.payload.messageId, event.payload.card, seq),
            },
          };
        case 'usage.settled': {
          const payload = event.payload;
          return {
            ...base,
            activeRun: {
              ...base.activeRun,
              usage: {
                attemptId: `run:${payload.runId}`,
                uncachedInput: null,
                cacheRead: null,
                cacheWrite: null,
                outputTotal: null,
                reasoning: null,
                reasoningIncludedInOutput: null,
                protocol: 'aggregate',
                source: 'reported',
              },
              run: base.activeRun.run
                ? { ...base.activeRun.run, status: base.activeRun.run.status }
                : base.activeRun.run,
            },
          };
        }
        case 'brief.ready': {
          const message = event.payload.message;
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: mergeMessage(base.timeline.messages, message, seq),
            },
            unreadBriefs: base.unreadBriefs + 1,
          };
        }
        case 'publication.state':
        case 'job.state':
          return withNotice(base, event.type === 'publication.state' ? event.payload.detail : '任务状态已更新', 'info');
        default:
          return base;
      }
    }

    case 'APPROVAL_SUBMITTING':
      return { ...state, approvingApprovalId: action.approvalId };

    case 'APPROVAL_DECIDED': {
      if (!isMetaCurrent(state, action.meta)) return state;
      const existing = state.approvals[action.receipt.approvalId];
      if (!existing) return state;
      const approvals = {
        ...state.approvals,
        [action.receipt.approvalId]: {
          ...existing,
          status: 'resolved' as const,
          decision: action.receipt.decision,
          policyRev: action.receipt.policyRev,
        },
      };
      const messages = state.timeline.messages.map((message) => ({
        ...message,
        cards: message.cards.map((card) => approveCard(card, action.receipt.approvalId, action.receipt) ?? card),
      }));
      return withNotice(
        {
          ...state,
          approvals,
          approvingApprovalId: null,
          timeline: { ...state.timeline, messages },
        },
        action.receipt.decision === 'deny' ? '已拒绝本次操作' : '已记录审批决定',
        'success',
      );
    }

    case 'RUN_CONTROL_SUBMITTING':
      return { ...state, controllingRun: action.value };

    case 'RUN_CONTROL_DONE': {
      if (!isMetaCurrent(state, action.meta)) return state;
      return withNotice(
        {
          ...state,
          controllingRun: false,
          activeRun: state.activeRun.run
            ? {
                ...state.activeRun,
                run: { ...state.activeRun.run, rev: action.receipt.rev, status: action.receipt.status },
              }
            : state.activeRun,
        },
        action.receipt.status === 'cancelled' ? '已取消运行' : '运行状态已更新',
        'success',
      );
    }

    case 'CANVAS_OPEN': {
      if (!isMetaCurrent(state, action.meta)) return state;
      return applyCanvasOpen(state, action.target, action.mode, action.resource);
    }

    case 'CANVAS_DEFERRED_TAKE': {
      if (!isMetaCurrent(state, action.meta)) return state;
      const target = state.canvas.deferred;
      if (!target) return state;
      return applyCanvasOpen(state, target, 'manual', state.canvasResources[canvasKey(target)] ?? null);
    }

    case 'CANVAS_CLOSE':
      return {
        ...state,
        canvas: { ...emptyCanvas(), pinned: state.canvas.pinned },
        layout: { ...state.layout, slot: 'chat' },
      };

    case 'CANVAS_PIN':
      return { ...state, canvas: { ...state.canvas, pinned: action.pinned } };

    case 'CANVAS_EDIT': {
      const target = state.canvas.target;
      if (!target) return state;
      const key = canvasKey(target);
      const previous = state.canvasDrafts[key];
      return {
        ...state,
        canvas: { ...state.canvas, dirty: true },
        canvasDrafts: {
          ...state.canvasDrafts,
          [key]: {
            bookId: target.bookId,
            resourceId: target.resourceId,
            text: action.text,
            dirty: true,
            epoch: (previous?.epoch ?? 0) + 1,
          },
        },
      };
    }

    case 'CANVAS_SAVED': {
      const target = state.canvas.target;
      if (!target) return state;
      const key = canvasKey(target);
      const draft = state.canvasDrafts[key];
      return withNotice(
        {
          ...state,
          canvas: { ...state.canvas, dirty: false },
          canvasDrafts: draft
            ? { ...state.canvasDrafts, [key]: { ...draft, dirty: false } }
            : state.canvasDrafts,
          canvasResources: state.canvasResources[key]
            ? {
                ...state.canvasResources,
                [key]: { ...state.canvasResources[key], versionId: action.versionId } as CanvasResourceDTO,
              }
            : state.canvasResources,
        },
        '已生成新版本并记录正文摘要',
        'success',
      );
    }

    case 'DRAFT_CHANGED': {
      const previous = state.drafts[action.bookId] ?? EMPTY_DRAFT(action.bookId);
      return {
        ...state,
        drafts: {
          ...state.drafts,
          [action.bookId]: {
            ...previous,
            text: action.text ?? previous.text,
            attachments: action.attachments ?? previous.attachments,
            selectedText: action.selectedText ?? previous.selectedText,
            updatedAt: Date.now(),
          },
        },
      };
    }

    case 'DRAFT_CLEAR': {
      const previous = state.drafts[action.bookId];
      if (!previous) return state;
      return {
        ...state,
        drafts: {
          ...state.drafts,
          [action.bookId]: { ...previous, text: '', attachments: [], selectedText: '', updatedAt: Date.now() },
        },
      };
    }

    case 'DRAFT_RESTORE': {
      const previous = state.drafts[action.bookId] ?? EMPTY_DRAFT(action.bookId);
      return {
        ...state,
        drafts: {
          ...state.drafts,
          [action.bookId]: { ...previous, text: action.text, updatedAt: Date.now() },
        },
      };
    }

    case 'LAYOUT':
      return {
        ...state,
        layout: {
          ...state.layout,
          width: action.width,
          mode: action.mode,
          slot: action.mode === 'narrow' ? 'chat' : state.layout.slot,
        },
      };

    case 'SPLIT':
      return { ...state, layout: { ...state.layout, split: Math.max(30, Math.min(70, action.split)) } };

    case 'SLOT':
      return {
        ...state,
        layout: { ...state.layout, slot: action.slot },
        canvas:
          state.layout.mode === 'narrow'
            ? { ...state.canvas, mobileSubview: action.slot === 'canvas' }
            : state.canvas,
      };

    case 'MOBILE_CANVAS':
      return { ...state, canvas: { ...state.canvas, mobileSubview: action.open } };

    case 'OVERLAY_OPEN':
      return { ...state, overlays: [...state.overlays, action.overlay] };

    case 'OVERLAY_CLOSE_TOP':
      return { ...state, overlays: state.overlays.slice(0, -1) };

    case 'OVERLAY_CLOSE_ALL':
      return { ...state, overlays: [] };

    case 'SETTINGS_TAB':
      return {
        ...state,
        settings: { ...state.settings, tab: action.tab },
        overlays: state.overlays.map((overlay) =>
          overlay.kind === 'settings' ? { ...overlay, tab: action.tab } : overlay,
        ),
      };

    case 'PRICE_SAVING':
      return { ...state, settings: { ...state.settings, savingPrice: action.value, priceError: null } };

    case 'PRICE_RECEIPT':
      return {
        ...state,
        settings: {
          ...state.settings,
          savingPrice: false,
          priceReceipt: action.receipt,
          priceError: action.error,
        },
      };

    case 'GRANTS_LOADING':
      return { ...state, settings: { ...state.settings, grantsLoading: true, grantsError: null } };

    case 'GRANTS_LOADED':
      return { ...state, settings: { ...state.settings, grants: action.grants, grantsLoading: false } };

    case 'GRANTS_ERROR':
      return {
        ...state,
        settings: { ...state.settings, grantsLoading: false, grantsError: action.error },
      };

    case 'GRANT_REVOKING':
      return { ...state, settings: { ...state.settings, revokingGrantId: action.grantId } };

    case 'GRANT_REVOKED':
      return withNotice(
        {
          ...state,
          settings: {
            ...state.settings,
            revokingGrantId: null,
            grants: state.settings.grants.map((grant) =>
              grant.grantId === action.grant.grantId ? action.grant : grant,
            ),
          },
        },
        '已撤销授权，尚未提交的调用将被阻止',
        'success',
      );

    case 'COSTS_LOADING':
      return { ...state, settings: { ...state.settings, costsLoading: true, costsError: null } };

    case 'COSTS_LOADED':
      return { ...state, settings: { ...state.settings, costs: action.report, costsLoading: false } };

    case 'COSTS_ERROR':
      return { ...state, settings: { ...state.settings, costsLoading: false, costsError: action.error } };

    case 'COST_QUERY':
      return { ...state, settings: { ...state.settings, costQuery: action.query } };

    case 'CAPABILITIES':
      return { ...state, project: { ...state.project, capabilities: action.capabilities } };

    case 'NOTICE':
      return withNotice(state, action.text, action.tone);

    case 'NOTICE_CLEAR':
      return { ...state, notices: state.notices.filter((notice) => notice.id !== action.id) };

    case 'BRIEF_READ':
      return { ...state, unreadBriefs: Math.max(0, state.unreadBriefs - 1) };

    default: {
      const _never: never = action;
      return _never;
    }
  }
}

function updateProgressCards(
  messages: MessageDTO[],
  runId: string | null,
  summary: string,
): MessageDTO[] {
  if (runId === null) return messages;
  return messages.map((message) => {
    if (!message.cards.some((card) => card.kind === 'progress' && card.runId === runId)) return message;
    return {
      ...message,
      cards: message.cards.map((card) =>
        card.kind === 'progress' && card.runId === runId ? { ...card, recentResult: summary } : card,
      ),
    };
  });
}

/** 便于组件展示的默认草稿（不写入另一个书的草稿表）。 */
export function draftFor(state: WorkbenchState, bookId: string | null): LocalDraft {
  if (!bookId) return EMPTY_DRAFT('');
  return state.drafts[bookId] ?? EMPTY_DRAFT(bookId);
}

export function canvasResourceFor(state: WorkbenchState, target: CanvasTarget | null): CanvasResourceDTO | null {
  if (!target) return null;
  return state.canvasResources[canvasKey(target)] ?? null;
}

export function isCanvasVisible(state: WorkbenchState): boolean {
  if (!state.canvas.open) {
    return state.layout.mode !== 'wide' && state.layout.slot === 'canvas';
  }
  if (state.layout.mode === 'wide') return true;
  if (state.layout.mode === 'medium') return state.layout.slot === 'canvas';
  return state.canvas.mobileSubview;
}

export function errorText(error: WorkbenchApiError | ApiErrorEnvelope | string): string {
  if (typeof error === 'string') return error;
  const code = 'code' in error ? error.code : 'internal_error';
  const message = 'message' in error ? error.message : '请求失败';
  const map: Record<string, string> = {
    approval_required: '需要作者批准后才能继续。',
    stale_approval: '审批或策略版本已变化，请刷新后重试。',
    forbidden: '当前通道无权执行该操作。',
    resync_required: '会话事件游标已过期，正在按快照重建。',
    contract_mismatch: '服务端返回的数据结构不符合 v1 契约，请更新宿主或服务端。',
    capability_unavailable: '宿主能力暂不可用，请检查模型或搜索连接。',
    needs_login: '账号登录已失效，请重新登录。',
    budget_exceeded: '预算已用尽，请调整预算或范围。',
    idempotency_conflict: '同一消息编号提交了不同内容，请重新发送。',
    revision_conflict: '版本已变化，请刷新后再操作。',
    needs_reconciliation: '外部效果待核验，请勿重复提交。',
  };
  // 鉴权引导失败时保留传输层的明确原因，不要把 403 折叠成泛化文案。
  if (code === 'forbidden' && message.includes('作者会话令牌')) return message;
  return map[code] ?? message;
}

export type CanvasKindName = CanvasKind;
