/**
 * 码章鲸工作台 v1 数据传输对象。
 *
 * 结构以 docs/agent-refactor/契约/跨阶段接口与验收协议.md 与
 * contracts/v1/agent.schema.json 为准；服务端返回的业务错误统一使用
 * v1 error envelope，前端不得据此放行权限或金额。
 */

export type Currency = 'CNY' | 'USD';
export type RiskLevel = 'R0' | 'R1' | 'R2' | 'R3';
export type RunStatus =
  | 'queued'
  | 'running'
  | 'awaiting_approval'
  | 'waiting_dependency'
  | 'paused'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'needs_reconciliation';

export type ErrorCode =
  | 'invalid_request'
  | 'not_found'
  | 'forbidden'
  | 'approval_required'
  | 'scope_unenforceable'
  | 'stale_approval'
  | 'conflict'
  | 'revision_conflict'
  | 'idempotency_conflict'
  | 'resync_required'
  | 'needs_reconciliation'
  | 'budget_exceeded'
  | 'needs_login'
  | 'capability_unavailable'
  | 'rate_limited'
  | 'internal_error'
  | 'plugin_rejected'
  /** 客户端专用：服务端返回结构与 v1 契约不符，不得静默降级。 */
  | 'contract_mismatch';

/** 传输层错误的只读结构；WorkbenchApiError 在运行时实现它。 */
export interface TransportError extends ApiErrorEnvelope {}

export interface ApiErrorEnvelope {
  code: ErrorCode;
  message: string;
  retryable: boolean;
  details: Record<string, unknown>;
  opId: string | null;
}

export interface BookDTO {
  bookId: string;
  title: string;
  updatedAt: string;
  chapterCount: number;
  legacyAlias: string | null;
}

export interface SessionDTO {
  sessionId: string;
  scope: 'workspace' | 'book';
  bookId: string | null;
  label: string;
  sessionRev: number;
}

export interface CapabilitiesDTO {
  contractMajor: number;
  buildId: string;
  generation: string;
  hostVersion: string;
  available: {
    models: boolean;
    search: boolean;
    authorChannel: boolean;
    protectedInput: boolean;
    filePicker: boolean;
    notifications: boolean;
  };
  degraded: Array<{ capability: string; reason: string; fallback: string | null }>;
  pricing: {
    providers: Array<{
      providerId: string;
      label: string;
      models: Array<{ modelId: string; label: string; hasPriceHistory: boolean; priceRev?: number }>;
    }>;
  };
}

export interface AttachmentRef {
  ref: string;
  name: string;
  size: number;
}

export interface SelectionRef {
  text: string;
  resourceId: string;
  versionId: string | null;
}

export interface SubmitTurnInput {
  clientMessageId: string;
  text: string;
  attachmentRefs: string[];
  expectedSessionRev: number;
  /** 宿主扩展：作者在画布中选中的原文，仅随本次命令发送。 */
  selection?: SelectionRef;
}

export interface TurnAcceptedDTO {
  runId: string;
  messageId: string;
  sessionRev: number;
  state?: string;
  finalText?: string;
}

export type ControlAction = 'pause' | 'resume' | 'cancel' | 'amend';

export interface RunControlInput {
  opId: string;
  expectedRev: number;
  action: ControlAction;
  amendment?: string;
}

export interface RunControlReceiptDTO {
  runId: string;
  rev: number;
  status: RunStatus;
  amendedSteps: string[];
}

export type ApprovalDecision = 'approve_once' | 'approve_always' | 'deny';
export type ApprovalScopeChoice = 'once' | 'book' | 'tool' | 'job' | 'session';

export interface ApprovalDecisionInput {
  decision: ApprovalDecision;
  scopeChoice: ApprovalScopeChoice;
  expectedPolicyRev: number;
  /** 宿主扩展：由受信作者通道在提交瞬间签发的挑战，UI 组件不接触。 */
  challenge?: string;
  /** v1 服务端字段：受信传输把 challenge 映射到 nonce。 */
  nonce?: string;
}

export interface ApprovalReceiptDTO {
  approvalId: string;
  decision: ApprovalDecision;
  scopeChoice: ApprovalScopeChoice;
  policyRev: number;
  receiptId: string;
  decidedAt: string;
}

export interface ApprovalDTO {
  approvalId: string;
  messageId: string;
  opId: string;
  operation: string;
  preview?: string;
  scope: string;
  destination: string;
  budget: string | null;
  risk: RiskLevel;
  policyRev: number;
  expiresAt: string | null;
  status: 'pending' | 'resolved';
  decision: ApprovalDecision | null;
  scopeChoice?: ApprovalScopeChoice | null;
  /** 服务端挑战：受信传输会映射为 nonce，UI 不显示。 */
  nonce?: string;
}

export type CanvasKind = 'chapter' | 'outline_world' | 'cost' | 'insights' | 'run_receipt';

export interface CanvasTarget {
  kind: CanvasKind;
  bookId: string;
  resourceId: string;
  versionId: string | null;
  sourceMessageId: string | null;
}

export interface ToolStepDTO {
  stepId: string;
  runId: string;
  toolId: string;
  status: 'started' | 'completed' | 'failed';
  summary: string;
  startedAt: string;
  finishedAt: string | null;
}

export interface UsageParts {
  attemptId: string;
  uncachedInput: number | null;
  cacheRead: number | null;
  cacheWrite: number | null;
  outputTotal: number | null;
  reasoning: number | null;
  reasoningIncludedInOutput: boolean | null;
  protocol: string;
  source: 'reported' | 'partial' | 'estimated' | 'unknown';
}

export interface RunDTO {
  runId: string;
  status: RunStatus;
  rev: number;
  phase: string;
  planRev: number;
  model: string | null;
  startedAt: string;
  updatedAt: string;
  stepCount: number;
}

export interface ProgressCardDTO {
  kind: 'progress';
  cardId: string;
  opId: string;
  runId: string;
  stage: string;
  bookTitle: string;
  chapterLabel: string | null;
  status: RunStatus;
  cancellable: boolean;
  amendable: boolean;
  recentResult: string | null;
}

export interface ApprovalCardDTO {
  kind: 'approval';
  cardId: string;
  opId: string;
  approvalId: string;
  operation: string;
  preview?: string;
  scope: string;
  destination: string;
  budget: string | null;
  risk: RiskLevel;
  policyRev: number;
  expiresAt: string | null;
  status: 'pending' | 'resolved';
  decision: ApprovalDecision | null;
}

export interface ConfirmChangeDTO {
  label: string;
  before: string;
  after: string;
}

export interface ConfirmCardDTO {
  kind: 'confirm';
  cardId: string;
  opId: string;
  summary: string;
  changes: ConfirmChangeDTO[];
  target: CanvasTarget | null;
}

export interface SummaryCardDTO {
  kind: 'summary';
  cardId: string;
  opId: string;
  title: string;
  metrics: Array<{ label: string; value: string }>;
  target: CanvasTarget | null;
}

export interface ConfigReceiptCardDTO {
  kind: 'config_receipt';
  cardId: string;
  opId: string;
  channel: string;
  before: string;
  after: string;
  cost: string | null;
  saved: number;
  backfilled: number;
  missing: number;
  failures: Array<{ modelId: string; reason: string }>;
}

export interface BriefCardDTO {
  kind: 'brief';
  cardId: string;
  opId: string;
  briefId: string;
  title: string;
  windowStart: string;
  windowEnd: string;
  sampleSize: number;
  summary: string;
  target: CanvasTarget;
}

export type CardDTO =
  | ProgressCardDTO
  | ApprovalCardDTO
  | ConfirmCardDTO
  | SummaryCardDTO
  | ConfigReceiptCardDTO
  | BriefCardDTO;

export interface MessageDTO {
  messageId: string;
  clientMessageId: string | null;
  role: 'user' | 'assistant' | 'system' | 'tool';
  text: string;
  seq: number;
  createdAt: string;
  status: 'pending' | 'accepted' | 'streaming' | 'completed' | 'failed';
  opId: string | null;
  cards: CardDTO[];
}

export interface ChapterResourceDTO {
  kind: 'chapter';
  resourceId: string;
  bookId: string;
  title: string;
  chapterLabel: string;
  versionId: string;
  content: string;
  selection: { text: string; start: number; end: number } | null;
  diff: { base: string; candidate: string; summary: string } | null;
}

export interface OutlineWorldResourceDTO {
  kind: 'outline_world';
  resourceId: string;
  bookId: string;
  title: string;
  outline: Array<{ nodeId: string; title: string; depth: number; summary: string }>;
  characters: Array<{ characterId: string; name: string; role: string; note: string }>;
}

export interface InsightsResourceDTO {
  kind: 'insights';
  resourceId: string;
  bookId: string;
  title: string;
  windowStart: string;
  windowEnd: string;
  sampleSize: number;
  briefs: Array<{
    briefId: string;
    title: string;
    summary: string;
    evidence: Array<{ evidenceId: string; label: string; excerpt: string; sourceRef: string }>;
  }>;
}

export interface RunReceiptResourceDTO {
  kind: 'run_receipt';
  resourceId: string;
  bookId: string;
  title: string;
  runId: string;
  status: RunStatus;
  steps: ToolStepDTO[];
  effects: Array<{ effectId: string; label: string; state: string; receiptRef: string | null }>;
}

export type CanvasResourceDTO =
  | ChapterResourceDTO
  | OutlineWorldResourceDTO
  | InsightsResourceDTO
  | RunReceiptResourceDTO;

export interface SessionSnapshotDTO {
  sessionId: string;
  scope: 'workspace' | 'book';
  bookId: string | null;
  sessionRev: number;
  asOfSeq: number;
  messages: MessageDTO[];
  run: RunDTO | null;
  approvals: ApprovalDTO[];
  resources: Record<string, CanvasResourceDTO>;
}

export interface CostQuery {
  bookId?: string;
  chapterId?: string;
  from?: string;
  to?: string;
  tz?: string;
  limit?: number;
  cursor?: string | null;
  groupBy: 'day' | 'book' | 'chapter' | 'model' | 'scene';
}

export interface CostBucketDTO {
  key: string;
  label: string;
  currency: Currency;
  billed: string;
  rated: string;
  estimated: string;
  unknownCount: number;
}

export interface CostReportDTO {
  asOf: string;
  groupBy: CostQuery['groupBy'];
  totals: CostBucketDTO[];
  groups: CostBucketDTO[];
  nextCursor: string | null;
}

export interface PriceUpsertInput {
  opId: string;
  modelId: string;
  /** 必须是当前价目版本；首次报价为 0，由 capabilities 的 priceRev 提供。 */
  expectedRev: number;
  effectiveFromUtc: string;
  currency: Currency;
  input: string;
  output: string;
  cacheRead: string | null;
  cacheWrite: string | null;
  reasoning: string | null;
  inheritInputFor: Array<'cacheRead' | 'cacheWrite'>;
}

export interface PriceSaveReceiptDTO {
  priceId: string;
  providerId: string;
  modelId: string;
  rev: number;
  saved: number;
  backfilled: number;
  missing: number;
  failures: Array<{ modelId: string; reason: string }>;
  message: string;
}

export interface ExecutionScopeDTO {
  workspaceId: string;
  bookId?: string;
  accountId?: string;
  remoteBookId?: string;
  chapterId?: string;
  rootIds?: string[];
  domainIds?: string[];
  providerIds?: string[];
  scheduleId?: string;
}

export interface GrantDTO {
  grantId: string;
  subject: string;
  effect: 'allow' | 'deny';
  toolPattern: string;
  riskCeiling: RiskLevel;
  scope: ExecutionScopeDTO;
  scheduleId?: string;
  constraints: Record<string, string | number | boolean | string[]>;
  expiresAt: string | null;
  usesRemaining: number | null;
  policyRev: number;
  revokedAt: string | null;
}

export interface GrantRevokeInput {
  opId: string;
  expectedPolicyRev: number;
}

export interface ChapterCommitInput {
  bookId: string;
  chapterId: string;
  opId: string;
  expectedVersionId: string;
  draftEpoch: number;
  text: string;
}

export interface ChapterCommitReceiptDTO {
  versionId: string;
  bodySha256: string;
  pendingRebuild: string[];
}

interface EventBase {
  kind: 'persisted';
  seq: number;
  eventId: string;
  sessionId: string;
  bookId: string | null;
  runId: string | null;
  opId: string | null;
  occurredAt: string;
}

export type PersistedEvent = EventBase &
  (
    | { type: 'message.accepted'; payload: { message: MessageDTO } }
    | { type: 'message.completed'; payload: { message: MessageDTO } }
    | { type: 'message.delta'; payload: { runId: string; text: string } }
    | { type: 'run.state'; payload: { run: RunDTO } }
    | { type: 'tool.intent'; payload: { step: ToolStepDTO } }
    | { type: 'tool.result'; payload: { step: ToolStepDTO } }
    | { type: 'approval.requested'; payload: { approval: ApprovalDTO } }
    | {
        type: 'approval.resolved';
        payload: { approvalId: string; decision: ApprovalDecision; receipt: ApprovalReceiptDTO };
      }
    | { type: 'canvas.open'; payload: { target: CanvasTarget; mode: 'auto' | 'user'; resource: CanvasResourceDTO | null } }
    | { type: 'config.receipt'; payload: { messageId: string; card: ConfigReceiptCardDTO } }
    | {
        type: 'usage.settled';
        payload: { runId: string; currency: Currency; billed: string; rated: string; estimated: string; unknownCount: number };
      }
    | { type: 'brief.ready'; payload: { message: MessageDTO; briefId: string } }
    | { type: 'publication.state'; payload: { state: string; detail: string } }
    | { type: 'job.state'; payload: { jobId: string; state: string; nextRunAt: string | null } }
  );

/**
 * 流式增量只存在于传输层，带 seq 的持久事件才进入历史。
 * 断线重连时丢弃增量、按快照 asOfSeq 与后续持久事件重建。
 */
export interface TransientDeltaEvent {
  kind: 'delta';
  type: 'message.delta';
  sessionId: string;
  bookId: string | null;
  messageId: string;
  runId: string | null;
  text: string;
}

export type WorkbenchEvent = PersistedEvent | TransientDeltaEvent;

export type Unsubscribe = () => void;

export interface CreateSessionInput {
  scope: 'workspace' | 'book';
  bookId: string | null;
  clientRequestId: string;
  label: string;
}

/** 工作台唯一依赖的服务端接口。实现方负责把 v1 错误封装为 WorkbenchApiError。 */
export interface WorkbenchTransport {
  readonly kind: string;
  createSession(input: CreateSessionInput): Promise<SessionDTO>;
  listBooks(): Promise<BookDTO[]>;
  createBook?(input: { title: string }): Promise<BookDTO>;
  submitTurn(sessionId: string, input: SubmitTurnInput): Promise<TurnAcceptedDTO>;
  controlRun(runId: string, input: RunControlInput): Promise<RunControlReceiptDTO>;
  decideApproval(approvalId: string, input: ApprovalDecisionInput): Promise<ApprovalReceiptDTO>;
  getSnapshot(sessionId: string): Promise<SessionSnapshotDTO>;
  subscribeEvents(
    sessionId: string,
    cursor: number,
    onEvent: (event: WorkbenchEvent) => void,
    onError?: (error: TransportError) => void,
  ): Unsubscribe;
  getCapabilities(): Promise<CapabilitiesDTO>;
  getCosts(query: CostQuery): Promise<CostReportDTO>;
  upsertPrice(providerId: string, input: PriceUpsertInput): Promise<PriceSaveReceiptDTO>;
  listGrants(bookId?: string): Promise<GrantDTO[]>;
  revokeGrant(grantId: string, input: GrantRevokeInput): Promise<GrantDTO>;
  commitChapter?(input: ChapterCommitInput): Promise<ChapterCommitReceiptDTO>;
}

export function canvasKey(target: CanvasTarget): string {
  return `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ''}`;
}

export const EMPTY_CAPABILITIES: CapabilitiesDTO = {
  contractMajor: 1,
  buildId: 'unavailable',
  generation: 'unavailable',
  hostVersion: 'unavailable',
  available: {
    models: false,
    search: false,
    authorChannel: false,
    protectedInput: false,
    filePicker: false,
    notifications: false,
  },
  degraded: [],
  pricing: { providers: [] },
};
