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
  /** 服务端 X-Author-Channel 凭据；未单独提供时与 sessionToken 同源。 */
  authorToken?: () => string | Promise<string>;
  fetchImpl?: typeof fetch;
}

/** host-dsh 需要 HttpTransport 的额外 headers 参数；dist 类型声明只暴露接口。 */
type HttpTransportLike = WorkbenchTransport & {
  decideApproval(
    approvalId: string,
    input: ApprovalDecisionInput,
    extraHeaders?: Record<string, string>,
  ): Promise<ApprovalReceiptDTO>;
};

export class DshTransport implements WorkbenchTransport {
  readonly kind = 'dsh';
  readonly channel: AuthorApprovalChannel;
  private readonly base: HttpTransportLike;
  private readonly authorToken: (() => string | Promise<string>) | null;

  constructor(options: DshTransportOptions) {
    this.channel = options.authorChannel ?? new AuthorApprovalChannel();
    this.authorToken = options.authorToken ?? options.sessionToken ?? null;
    this.base = new HttpTransport({
      baseUrl: options.baseUrl,
      ...(options.sessionToken ? { tokenProvider: options.sessionToken } : {}),
      ...(options.fetchImpl ? { fetchImpl: options.fetchImpl } : {}),
    }) as HttpTransportLike;
  }

  createSession(input: CreateSessionInput): Promise<SessionDTO> {
    return this.base.createSession(input);
  }

  listBooks(): Promise<BookDTO[]> {
    return this.base.listBooks();
  }

  createBook(input: { title: string }): Promise<BookDTO> {
    if (!this.base.createBook) return Promise.reject(new Error('当前宿主不支持新建作品'));
    return this.base.createBook(input);
  }

  submitTurn(sessionId: string, input: SubmitTurnInput): Promise<TurnAcceptedDTO> {
    return this.base.submitTurn(sessionId, input);
  }

  controlRun(runId: string, input: RunControlInput): Promise<RunControlReceiptDTO> {
    return this.base.controlRun(runId, input);
  }

  async decideApproval(approvalId: string, input: ApprovalDecisionInput): Promise<ApprovalReceiptDTO> {
    // The live SSE event signs a short-lived challenge.  A card restored from
    // a snapshot has no live challenge; the server-bound nonce in the
    // ApprovalDTO is then the only proof the card is real.  Either way the
    // author token is the actual server boundary.
    let challenge = input.nonce ?? input.challenge;
    if (!challenge) {
      challenge = this.channel.acquire(approvalId, input.expectedPolicyRev);
    }
    const headers: Record<string, string> = {};
    if (this.authorToken) headers['X-Author-Channel'] = await this.authorToken();
    const receipt = await this.base.decideApproval(
      approvalId,
      { ...input, challenge, nonce: challenge },
      headers,
    );
    try {
      this.channel.confirm(approvalId, challenge);
    } catch {
      // Snapshot nonce is not in the channel's live table; nothing to burn.
    }
    return receipt;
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
    return this.base.subscribeEvents(
      sessionId,
      cursor,
      (event: WorkbenchEvent) => {
        if (event.kind === 'persisted' && event.type === 'approval.requested') {
          const approval = event.payload.approval;
          this.channel.issue(approval.approvalId, approval.policyRev);
        }
        onEvent(event);
      },
      onError,
    );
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
