/**
 * DSH 传输：复用工作台 HTTP/SSE 实现，并在审批提交瞬间消费作者通道挑战。
 * 模型或普通工具路径没有 AuthorApprovalChannel 实例，无法伪造决定。
 */
import {
  type ApprovalDecisionInput,
  type ApprovalReceiptDTO,
  type BookDTO,
  type CapabilitiesDTO,
  type ChapterCommitInput,
  type ChapterCommitReceiptDTO,
  type CostQuery,
  type CostReportDTO,
  type CreateSessionInput,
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
  type Unsubscribe,
  type WorkbenchEvent,
  type WorkbenchTransport,
} from '../../workbench/src/types';
import { AuthorApprovalChannel } from './author-channel';
import { HttpTransport } from '../../workbench/dist/workbench.js';

export interface DshTransportOptions {
  baseUrl: string;
  authorChannel?: AuthorApprovalChannel;
  sessionToken?: () => string | Promise<string>;
  fetchImpl?: typeof fetch;
}

export class DshTransport implements WorkbenchTransport {
  readonly kind = 'dsh';
  readonly channel: AuthorApprovalChannel;
  private readonly base: WorkbenchTransport;

  constructor(options: DshTransportOptions) {
    this.channel = options.authorChannel ?? new AuthorApprovalChannel();
    this.base = new HttpTransport({
      baseUrl: options.baseUrl,
      ...(options.sessionToken ? { tokenProvider: options.sessionToken } : {}),
      ...(options.fetchImpl ? { fetchImpl: options.fetchImpl } : {}),
    });
  }

  createSession(input: CreateSessionInput): Promise<SessionDTO> {
    return this.base.createSession(input);
  }

  listBooks(): Promise<BookDTO[]> {
    return this.base.listBooks();
  }

  submitTurn(sessionId: string, input: SubmitTurnInput): Promise<TurnAcceptedDTO> {
    return this.base.submitTurn(sessionId, input);
  }

  controlRun(runId: string, input: RunControlInput): Promise<RunControlReceiptDTO> {
    return this.base.controlRun(runId, input);
  }

  async decideApproval(approvalId: string, input: ApprovalDecisionInput): Promise<ApprovalReceiptDTO> {
    const challenge = this.channel.consume(approvalId, input.expectedPolicyRev);
    return this.base.decideApproval(approvalId, { ...input, challenge });
  }

  getSnapshot(sessionId: string): Promise<SessionSnapshotDTO> {
    return this.base.getSnapshot(sessionId);
  }

  subscribeEvents(
    sessionId: string,
    cursor: number,
    onEvent: (event: WorkbenchEvent) => void,
    onError?: (error: import('../../workbench/src/types').TransportError) => void,
  ): Unsubscribe {
    return this.base.subscribeEvents(sessionId, cursor, onEvent, onError);
  }

  getCapabilities(): Promise<CapabilitiesDTO> {
    return this.base.getCapabilities();
  }

  getCosts(query: CostQuery): Promise<CostReportDTO> {
    return this.base.getCosts(query);
  }

  upsertPrice(providerId: string, input: PriceUpsertInput): Promise<PriceSaveReceiptDTO> {
    return this.base.upsertPrice(providerId, input);
  }

  listGrants(bookId?: string): Promise<GrantDTO[]> {
    return this.base.listGrants(bookId);
  }

  revokeGrant(grantId: string, input: GrantRevokeInput): Promise<GrantDTO> {
    return this.base.revokeGrant(grantId, input);
  }

  commitChapter?(input: ChapterCommitInput): Promise<ChapterCommitReceiptDTO>;

  /** 宿主收到 approval.requested 时签发，描述符可展示给 UI，令牌仍留在通道内。 */
  issueApprovalChallenge(approvalId: string, policyRev: number): { approvalId: string; expiresAt: string } {
    return this.channel.issue(approvalId, policyRev);
  }
}

export function createDshTransport(options: DshTransportOptions): DshTransport {
  return new DshTransport(options);
}
