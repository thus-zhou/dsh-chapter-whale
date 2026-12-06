/**
 * FakeTransport：与真实传输同一接口的脚本化实现。
 *
 * 只消费宿主/测试提供的 FakeWorld，不内置任何作者数据、路径或密钥；
 * 同一份 workbench 构建在离线桌面宿主中使用它复验复用边界。
 */
import {
  canvasKey,
  type ApprovalDecision,
  type ApprovalDTO,
  type ApprovalReceiptDTO,
  type BookDTO,
  type CapabilitiesDTO,
  type CardDTO,
  type ChapterCommitInput,
  type ChapterCommitReceiptDTO,
  type CostQuery,
  type CostReportDTO,
  type CreateSessionInput,
  type GrantDTO,
  type GrantRevokeInput,
  type MessageDTO,
  type PriceSaveReceiptDTO,
  type PriceUpsertInput,
  type RunControlInput,
  type RunControlReceiptDTO,
  type RunDTO,
  type SessionDTO,
  type SessionSnapshotDTO,
  type SubmitTurnInput,
  type TurnAcceptedDTO,
  type TransportError,
  type Unsubscribe,
  type PersistedEvent,
  type WorkbenchEvent,
  type WorkbenchTransport,
} from './types';
import { WorkbenchApiError } from './transport';

export interface FakeSessionSeed {
  session: SessionDTO;
  snapshot: SessionSnapshotDTO;
}

export interface FakeTurnScript {
  assistantText: string;
  summaryTitle: string;
  summaryMetrics: Array<{ label: string; value: string }>;
  approval: ApprovalDTO | null;
  canvas: {
    target: {
      kind: 'chapter' | 'outline_world' | 'cost' | 'insights' | 'run_receipt';
      bookId: string;
      resourceId: string;
      versionId: string | null;
      sourceMessageId: string | null;
    };
    resource: SessionSnapshotDTO['resources'][string] | null;
  } | null;
  usage: { currency: 'CNY' | 'USD'; billed: string; rated: string; estimated: string; unknownCount: number };
}

export interface FakeWorld {
  workspaceId: string;
  books: BookDTO[];
  seeds: FakeSessionSeed[];
  capabilities: CapabilitiesDTO;
  costs: CostReportDTO;
  grants: GrantDTO[];
  turn: FakeTurnScript;
  priceReceipt: {
    saved: number;
    backfilled: number;
    missing: number;
    failures: Array<{ modelId: string; reason: string }>;
  };
  latencyMs?: number;
}

export interface FakeTransportOptions {
  authorToken?: string;
  latencyMs?: number;
  now?: () => string;
}

interface SessionState {
  session: SessionDTO;
  messages: MessageDTO[];
  run: RunDTO | null;
  approvals: Record<string, ApprovalDTO>;
  resources: Record<string, SessionSnapshotDTO['resources'][string]>;
  events: WorkbenchEvent[];
  lastSeq: number;
}

type DistributiveOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;
type EmitInput = DistributiveOmit<
  PersistedEvent,
  'kind' | 'seq' | 'eventId' | 'occurredAt' | 'sessionId' | 'bookId'
> & { bookId?: string | null };

function clone<T>(value: T): T {
  return structuredClone(value);
}

function isoNow(): string {
  return new Date().toISOString();
}

export class FakeTransport implements WorkbenchTransport {
  readonly kind = 'fake';
  private readonly world: FakeWorld;
  private readonly states = new Map<string, SessionState>();
  private readonly sessionByBook = new Map<string, SessionDTO>();
  private readonly dedupe = new Map<string, { digest: string; result: TurnAcceptedDTO }>();
  private readonly listeners = new Map<string, Set<(event: WorkbenchEvent) => void>>();
  private readonly authorToken: string;
  private readonly now: () => string;
  private latencyMs: number;
  private hold = false;
  private heldResolvers: Array<() => void> = [];
  private counter = 0;
  private priceRev = 1;
  private readonly modelPriceRevs = new Map<string, number>();
  private chapterVersion = 1;

  readonly stats = {
    turns: 0,
    modelDecisionAttempts: 0,
    approvalDecisions: 0,
    priceSaves: 0,
    grantRevokes: 0,
  };

  constructor(world: FakeWorld, options: FakeTransportOptions = {}) {
    this.world = clone(world);
    this.authorToken = options.authorToken ?? `author-${Math.random().toString(36).slice(2)}`;
    this.now = options.now ?? isoNow;
    this.latencyMs = options.latencyMs ?? world.latencyMs ?? 0;
    for (const seed of this.world.seeds) {
      this.states.set(seed.session.sessionId, {
        session: clone(seed.session),
        messages: clone(seed.snapshot.messages),
        run: clone(seed.snapshot.run),
        approvals: Object.fromEntries(seed.snapshot.approvals.map((item) => [item.approvalId, clone(item)])),
        resources: clone(seed.snapshot.resources),
        events: [],
        lastSeq: seed.snapshot.asOfSeq,
      });
      if (seed.session.bookId) this.sessionByBook.set(seed.session.bookId, clone(seed.session));
    }
    for (const provider of this.world.capabilities.pricing.providers) {
      for (const model of provider.models) {
        this.modelPriceRevs.set(`${provider.providerId}:${model.modelId}`, model.priceRev ?? (model.hasPriceHistory ? 1 : 0));
      }
    }
  }

  async createSession(input: CreateSessionInput): Promise<SessionDTO> {
    if (input.scope === 'book' && input.bookId) {
      const existing = this.sessionByBook.get(input.bookId);
      if (existing) return clone(existing);
      const session: SessionDTO = {
        sessionId: `sess-${input.bookId}`,
        scope: 'book',
        bookId: input.bookId,
        label: input.label,
        sessionRev: 1,
      };
      this.sessionByBook.set(input.bookId, session);
      this.states.set(session.sessionId, {
        session,
        messages: [],
        run: null,
        approvals: {},
        resources: {},
        events: [],
        lastSeq: 0,
      });
      return clone(session);
    }
    const session: SessionDTO = {
      sessionId: `sess-workspace-${this.counter++}`,
      scope: 'workspace',
      bookId: null,
      label: input.label,
      sessionRev: 1,
    };
    return clone(session);
  }

  async listBooks(): Promise<BookDTO[]> {
    return clone(this.world.books);
  }

  private state(sessionId: string): SessionState {
    const state = this.states.get(sessionId);
    if (!state) {
      throw new WorkbenchApiError({
        code: 'not_found',
        message: '会话不存在',
        retryable: false,
        details: { sessionId },
        opId: null,
      });
    }
    return state;
  }

  async getSnapshot(sessionId: string): Promise<SessionSnapshotDTO> {
    const state = this.state(sessionId);
    return {
      sessionId,
      scope: state.session.scope,
      bookId: state.session.bookId,
      sessionRev: state.session.sessionRev,
      asOfSeq: state.lastSeq,
      messages: clone(state.messages),
      run: clone(state.run),
      approvals: Object.values(state.approvals).map((item) => clone(item)),
      resources: clone(state.resources),
    };
  }

  private emit(sessionId: string, event: EmitInput): void {
    const state = this.states.get(sessionId);
    if (!state) return;
    state.lastSeq += 1;
    const base = {
      kind: 'persisted' as const,
      seq: state.lastSeq,
      eventId: `evt-${sessionId}-${state.lastSeq}`,
      sessionId,
      bookId: event.bookId ?? state.session.bookId,
      occurredAt: this.now(),
      runId: event.runId,
      opId: event.opId,
    };
    const full = { ...event, ...base } as WorkbenchEvent;
    state.events.push(full);
    const listeners = this.listeners.get(sessionId);
    if (listeners) {
      for (const listener of listeners) listener(clone(full));
    }
  }

  private later(fn: () => void): void {
    if (this.latencyMs <= 0) {
      queueMicrotask(fn);
    } else {
      setTimeout(fn, this.latencyMs);
    }
  }

  async submitTurn(sessionId: string, input: SubmitTurnInput): Promise<TurnAcceptedDTO> {
    const state = this.state(sessionId);
    const key = `${sessionId}\u0000${input.clientMessageId}`;
    const digest = JSON.stringify({
      text: input.text,
      attachmentRefs: input.attachmentRefs,
      selection: input.selection ?? null,
    });
    const known = this.dedupe.get(key);
    if (known) {
      if (known.digest !== digest) {
        throw new WorkbenchApiError({
          code: 'idempotency_conflict',
          message: '同一 clientMessageId 提交了不同内容',
          retryable: false,
          details: { clientMessageId: input.clientMessageId },
          opId: null,
        });
      }
      return clone(known.result);
    }

    const n = ++this.counter;
    const result: TurnAcceptedDTO = {
      runId: `run-${n}`,
      messageId: `msg-user-${n}`,
      sessionRev: state.session.sessionRev + 1,
    };
    state.session.sessionRev = result.sessionRev;
    this.dedupe.set(key, { digest, result });
    this.stats.turns += 1;

    const run: RunDTO = {
      runId: result.runId,
      status: 'running',
      rev: 1,
      phase: '写作',
      planRev: 1,
      model: 'host/author-default',
      startedAt: this.now(),
      updatedAt: this.now(),
      stepCount: 1,
    };

    const userMessage: MessageDTO = {
      messageId: result.messageId,
      clientMessageId: input.clientMessageId,
      role: 'user',
      text: input.text,
      seq: 0,
      createdAt: this.now(),
      status: 'accepted',
      opId: null,
      cards: [],
    };

    const assistantCards: CardDTO[] = [
      {
        kind: 'summary',
        cardId: `sum-${n}`,
        opId: `op-turn-${n}`,
        title: this.world.turn.summaryTitle,
        metrics: clone(this.world.turn.summaryMetrics),
        target: this.world.turn.canvas ? clone(this.world.turn.canvas.target) : null,
      },
    ];
    if (this.world.turn.approval) {
      assistantCards.push({
        kind: 'approval',
        cardId: `appr-${n}`,
        opId: this.world.turn.approval.opId,
        approvalId: this.world.turn.approval.approvalId,
        operation: this.world.turn.approval.operation,
        scope: this.world.turn.approval.scope,
        destination: this.world.turn.approval.destination,
        budget: this.world.turn.approval.budget,
        risk: this.world.turn.approval.risk,
        policyRev: this.world.turn.approval.policyRev,
        expiresAt: this.world.turn.approval.expiresAt,
        status: this.world.turn.approval.status,
        decision: this.world.turn.approval.decision,
      });
      state.approvals[this.world.turn.approval.approvalId] = clone(this.world.turn.approval);
    }
    const assistantMessage: MessageDTO = {
      messageId: `msg-assistant-${n}`,
      clientMessageId: null,
      role: 'assistant',
      text: this.world.turn.assistantText,
      seq: 0,
      createdAt: this.now(),
      status: 'completed',
      opId: `op-turn-${n}`,
      cards: assistantCards,
    };

    const deliver = (): void => {
      state.messages.push(clone(userMessage));
      this.emit(sessionId, {
        type: 'message.accepted',
        runId: result.runId,
        opId: null,
        payload: { message: clone(userMessage) },
      });
      this.emit(sessionId, {
        type: 'run.state',
        runId: result.runId,
        opId: null,
        payload: { run: clone(run) },
      });
      this.emit(sessionId, {
        type: 'tool.intent',
        runId: result.runId,
        opId: `op-turn-${n}`,
        payload: {
          step: {
            stepId: `step-${n}`,
            runId: result.runId,
            toolId: 'book.read',
            status: 'started',
            summary: '读取当前章与设定',
            startedAt: this.now(),
            finishedAt: null,
          },
        },
      });
      this.emit(sessionId, {
        type: 'tool.result',
        runId: result.runId,
        opId: `op-turn-${n}`,
        payload: {
          step: {
            stepId: `step-${n}`,
            runId: result.runId,
            toolId: 'book.read',
            status: 'completed',
            summary: '已读取当前章与设定（已脱敏）',
            startedAt: this.now(),
            finishedAt: this.now(),
          },
        },
      });
      state.messages.push(clone(assistantMessage));
      this.emit(sessionId, {
        type: 'message.completed',
        runId: result.runId,
        opId: assistantMessage.opId,
        payload: { message: clone(assistantMessage) },
      });
      if (this.world.turn.canvas) {
        state.resources[canvasKey(this.world.turn.canvas.target)] = clone(
          this.world.turn.canvas.resource,
        ) as SessionSnapshotDTO['resources'][string];
        this.emit(sessionId, {
          type: 'canvas.open',
          runId: result.runId,
          opId: assistantMessage.opId,
          payload: {
            target: clone(this.world.turn.canvas.target),
            mode: 'auto',
            resource: clone(this.world.turn.canvas.resource),
          },
        });
      }
      const completed: RunDTO = {
        ...run,
        status: 'completed',
        rev: 2,
        updatedAt: this.now(),
      };
      state.run = clone(completed);
      this.emit(sessionId, {
        type: 'run.state',
        runId: result.runId,
        opId: null,
        payload: { run: clone(completed) },
      });
      this.emit(sessionId, {
        type: 'usage.settled',
        runId: result.runId,
        opId: null,
        payload: { runId: result.runId, ...clone(this.world.turn.usage) },
      });
    };

    if (this.hold) {
      await new Promise<void>((resolve) => {
        this.heldResolvers.push(() => {
          resolve();
          this.later(deliver);
        });
      });
    } else {
      this.later(deliver);
    }
    return clone(result);
  }

  async controlRun(runId: string, input: RunControlInput): Promise<RunControlReceiptDTO> {
    for (const state of this.states.values()) {
      if (state.run && state.run.runId === runId) {
        if (state.run.rev !== input.expectedRev) {
          throw new WorkbenchApiError({
            code: 'revision_conflict',
            message: '运行版本已变化，请刷新后再操作',
            retryable: false,
            details: { expectedRev: input.expectedRev, actualRev: state.run.rev },
            opId: input.opId,
          });
        }
        const status =
          input.action === 'pause'
            ? 'paused'
            : input.action === 'resume'
              ? 'running'
              : input.action === 'cancel'
                ? 'cancelled'
                : state.run.status;
        state.run = { ...state.run, status, rev: state.run.rev + 1, updatedAt: this.now() };
        this.emit(state.session.sessionId, {
          type: 'run.state',
          runId,
          opId: input.opId,
          payload: { run: clone(state.run) },
        });
        return {
          runId,
          rev: state.run.rev,
          status,
          amendedSteps: input.action === 'amend' ? [`step-${this.counter}`] : [],
        };
      }
    }
    throw new WorkbenchApiError({
      code: 'not_found',
      message: '运行不存在',
      retryable: false,
      details: { runId },
      opId: input.opId,
    });
  }

  private decideWithToken(
    approvalId: string,
    input: { decision: ApprovalDecision; scopeChoice: 'once' | 'book' | 'tool' | 'job'; expectedPolicyRev: number },
    token: string,
  ): ApprovalReceiptDTO {
    if (token !== this.authorToken) {
      throw new WorkbenchApiError({
        code: 'forbidden',
        message: '审批决定必须来自受信作者通道',
        retryable: false,
        details: { approvalId, channel: 'author' },
        opId: null,
      });
    }
    for (const state of this.states.values()) {
      const approval = state.approvals[approvalId];
      if (!approval) continue;
      if (approval.status !== 'pending') {
        throw new WorkbenchApiError({
          code: 'stale_approval',
          message: '审批已处理',
          retryable: false,
          details: { approvalId, status: approval.status },
          opId: null,
        });
      }
      if (approval.policyRev !== input.expectedPolicyRev) {
        throw new WorkbenchApiError({
          code: 'stale_approval',
          message: '策略版本已变化，请刷新审批卡',
          retryable: false,
          details: { approvalId, expectedPolicyRev: input.expectedPolicyRev, actual: approval.policyRev },
          opId: null,
        });
      }
      const receipt: ApprovalReceiptDTO = {
        approvalId,
        decision: input.decision,
        scopeChoice: input.scopeChoice,
        policyRev: approval.policyRev + 1,
        receiptId: `receipt-${this.counter++}`,
        decidedAt: this.now(),
      };
      approval.status = 'resolved';
      approval.decision = input.decision;
      this.stats.approvalDecisions += 1;
      this.emit(state.session.sessionId, {
        type: 'approval.resolved',
        runId: state.run?.runId ?? null,
        opId: approval.opId,
        payload: { approvalId, decision: input.decision, receipt: clone(receipt) },
      });
      return clone(receipt);
    }
    throw new WorkbenchApiError({
      code: 'not_found',
      message: '审批不存在',
      retryable: false,
      details: { approvalId },
      opId: null,
    });
  }

  async decideApproval(
    approvalId: string,
    input: { decision: ApprovalDecision; scopeChoice: 'once' | 'book' | 'tool' | 'job'; expectedPolicyRev: number },
  ): Promise<ApprovalReceiptDTO> {
    return this.decideWithToken(approvalId, input, this.authorToken);
  }

  /** 模拟模型路径：模型没有作者通道令牌，任何决定都必须被拒绝。 */
  async attemptModelDecision(approvalId: string, decision: ApprovalDecision = 'approve_once'): Promise<never> {
    this.stats.modelDecisionAttempts += 1;
    this.decideWithToken(
      approvalId,
      { decision, scopeChoice: 'once', expectedPolicyRev: 0 },
      'model:no-author-channel',
    );
    throw new Error('unreachable');
  }

  subscribeEvents(
    sessionId: string,
    cursor: number,
    onEvent: (event: WorkbenchEvent) => void,
    onError?: (error: TransportError) => void,
  ): Unsubscribe {
    const state = this.states.get(sessionId);
    if (!state) {
      onError?.(
        new WorkbenchApiError({
          code: 'not_found',
          message: '会话不存在',
          retryable: false,
          details: { sessionId },
          opId: null,
        }),
      );
      return () => undefined;
    }
    const set = this.listeners.get(sessionId) ?? new Set();
    this.listeners.set(sessionId, set);
    set.add(onEvent);
    const pending = state.events.filter((event) => event.kind === 'persisted' && event.seq > cursor);
    if (pending.length > 0) {
      queueMicrotask(() => {
        for (const event of pending) onEvent(clone(event));
      });
    }
    return () => {
      set.delete(onEvent);
    };
  }

  async getCapabilities(): Promise<CapabilitiesDTO> {
    return clone(this.world.capabilities);
  }

  async getCosts(query: CostQuery): Promise<CostReportDTO> {
    const report = clone(this.world.costs);
    return { ...report, groupBy: query.groupBy };
  }

  async upsertPrice(providerId: string, input: PriceUpsertInput): Promise<PriceSaveReceiptDTO> {
    const provider = this.world.capabilities.pricing.providers.find((item) => item.providerId === providerId);
    if (!provider) {
      throw new WorkbenchApiError({
        code: 'not_found',
        message: '供应商不存在',
        retryable: false,
        details: { providerId },
        opId: input.opId,
      });
    }
    const model = provider.models.find((item) => item.modelId === input.modelId);
    if (!model) {
      throw new WorkbenchApiError({
        code: 'invalid_request',
        message: '模型不属于该供应商',
        retryable: false,
        details: { providerId, modelId: input.modelId },
        opId: input.opId,
      });
    }
    const decimal = /^(0|[1-9][0-9]*)(\.[0-9]{1,12})?$/;
    if (!decimal.test(input.input) || !decimal.test(input.output)) {
      throw new WorkbenchApiError({
        code: 'invalid_request',
        message: '单价必须是十进制字符串',
        retryable: false,
        details: { input: input.input, output: input.output },
        opId: input.opId,
      });
    }
    const key = `${providerId}:${input.modelId}`;
    const current = this.modelPriceRevs.get(key) ?? 0;
    if (input.expectedRev !== current) {
      throw new WorkbenchApiError({
        code: 'revision_conflict',
        message: '价目版本已变化，请刷新后再保存',
        retryable: false,
        details: { expectedRev: input.expectedRev, currentRev: current },
        opId: input.opId,
      });
    }
    this.priceRev += 1;
    const rev = current + 1;
    this.modelPriceRevs.set(key, rev);
    this.stats.priceSaves += 1;
    model.hasPriceHistory = true;
    model.priceRev = rev;
    const receipt = this.world.priceReceipt;
    return {
      priceId: `price-${providerId}-${input.modelId}-${this.priceRev}`,
      providerId,
      modelId: input.modelId,
      rev,
      saved: receipt.saved,
      backfilled: receipt.backfilled,
      missing: receipt.missing,
      failures: clone(receipt.failures),
      message: `已保存 ${receipt.saved} 条；补算 ${receipt.backfilled} 条；仍缺 ${receipt.missing} 条`,
    };
  }

  async listGrants(bookId?: string): Promise<GrantDTO[]> {
    const grants = this.world.grants.filter(
      (grant) => !bookId || !grant.scope.bookId || grant.scope.bookId === bookId,
    );
    return clone(grants);
  }

  async revokeGrant(grantId: string, input: GrantRevokeInput): Promise<GrantDTO> {
    const grant = this.world.grants.find((item) => item.grantId === grantId);
    if (!grant) {
      throw new WorkbenchApiError({
        code: 'not_found',
        message: '授权不存在',
        retryable: false,
        details: { grantId },
        opId: input.opId,
      });
    }
    if (grant.policyRev !== input.expectedPolicyRev) {
      throw new WorkbenchApiError({
        code: 'revision_conflict',
        message: '策略版本已变化，请刷新',
        retryable: false,
        details: { grantId, expectedPolicyRev: input.expectedPolicyRev, actual: grant.policyRev },
        opId: input.opId,
      });
    }
    grant.revokedAt = this.now();
    grant.policyRev += 1;
    this.stats.grantRevokes += 1;
    return clone(grant);
  }

  async commitChapter(input: ChapterCommitInput): Promise<ChapterCommitReceiptDTO> {
    this.chapterVersion += 1;
    return {
      versionId: `${input.chapterId}-v${this.chapterVersion}`,
      bodySha256: '0'.repeat(64),
      pendingRebuild: ['continuity_index'],
    };
  }

  setHold(value: boolean): void {
    this.hold = value;
  }

  release(): void {
    const resolvers = this.heldResolvers;
    this.heldResolvers = [];
    for (const resolve of resolvers) resolve();
  }

  setLatency(ms: number): void {
    this.latencyMs = ms;
  }
}
