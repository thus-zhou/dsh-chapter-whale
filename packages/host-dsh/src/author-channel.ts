/**
 * 作者审批通道：挑战令牌只存在于宿主进程内。
 * UI 通过 transport.decideApproval 间接消费；模型路径没有任何 API 能取得令牌。
 */
import { randomBytes } from 'node:crypto';

export type AuthorChannelErrorCode = 'forbidden' | 'stale_approval' | 'not_found';

export class AuthorChannelError extends Error {
  readonly code: AuthorChannelErrorCode;
  readonly retryable = false;
  readonly details: Record<string, unknown>;
  readonly opId: string | null = null;

  constructor(code: AuthorChannelErrorCode, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = 'AuthorChannelError';
    this.code = code;
    this.details = details;
  }

  toEnvelope(): {
    code: AuthorChannelErrorCode;
    message: string;
    retryable: boolean;
    details: Record<string, unknown>;
    opId: string | null;
  } {
    return {
      code: this.code,
      message: this.message,
      retryable: this.retryable,
      details: this.details,
      opId: this.opId,
    };
  }
}

interface PendingChallenge {
  token: string;
  expiresAt: number;
  policyRev: number;
  used: boolean;
}

export interface ApprovalChallengeDescriptor {
  approvalId: string;
  expiresAt: string;
}

export class AuthorApprovalChannel {
  private readonly pending = new Map<string, PendingChallenge>();
  private readonly now: () => number;
  private readonly ttlMs: number;
  private readonly issued = new Map<string, number>();
  modelAttempts = 0;

  constructor(options: { now?: () => number; ttlMs?: number } = {}) {
    this.now = options.now ?? Date.now;
    this.ttlMs = options.ttlMs ?? 120_000;
  }

  /**
   * 为一张待处理审批卡签发挑战。描述符不含令牌；
   * 同一 approval+policyRev 重复签发返回同一张未消费挑战。
   */
  issue(approvalId: string, policyRev: number): ApprovalChallengeDescriptor {
    const existing = this.pending.get(approvalId);
    if (existing && !existing.used && existing.policyRev === policyRev && existing.expiresAt > this.now()) {
      return { approvalId, expiresAt: new Date(existing.expiresAt).toISOString() };
    }
    const token = randomBytes(32).toString('base64url');
    const expiresAt = this.now() + this.ttlMs;
    this.pending.set(approvalId, { token, expiresAt, policyRev, used: false });
    this.issued.set(approvalId, policyRev);
    return { approvalId, expiresAt: new Date(expiresAt).toISOString() };
  }

  /**
   * 取得挑战令牌但不消费：请求成功（2xx）后再 confirm。
   * 网络失败或 5xx 不烧掉令牌，作者可以安全重试。
   */
  acquire(approvalId: string, expectedPolicyRev: number): string {
    return this.validate(approvalId, expectedPolicyRev).token;
  }

  /** 在收到 2xx 回执后把挑战标记为已使用。 */
  confirm(approvalId: string, token: string): void {
    const challenge = this.pending.get(approvalId);
    if (!challenge || challenge.token !== token) {
      throw new AuthorChannelError('forbidden', '审批挑战不存在或已失效', { approvalId });
    }
    challenge.used = true;
  }

  /** 只在可信 transport 内部调用；消费即失效，重复使用按 forbidden 处理。 */
  consume(approvalId: string, expectedPolicyRev: number): string {
    const token = this.acquire(approvalId, expectedPolicyRev);
    this.confirm(approvalId, token);
    return token;
  }

  private validate(approvalId: string, expectedPolicyRev: number): PendingChallenge {
    const challenge = this.pending.get(approvalId);
    if (!challenge) {
      throw new AuthorChannelError('forbidden', '审批挑战不存在或已失效', { approvalId });
    }
    if (challenge.used) {
      throw new AuthorChannelError('forbidden', '审批挑战已使用，不能重复提交', { approvalId });
    }
    if (challenge.expiresAt <= this.now()) {
      throw new AuthorChannelError('stale_approval', '审批挑战已过期，请刷新审批卡', { approvalId });
    }
    if (challenge.policyRev !== expectedPolicyRev) {
      throw new AuthorChannelError('stale_approval', '策略版本已变化，请刷新审批卡', {
        approvalId,
        expectedPolicyRev,
        actual: challenge.policyRev,
      });
    }
    return challenge;
  }

  hasPending(approvalId: string): boolean {
    const challenge = this.pending.get(approvalId);
    return Boolean(challenge && !challenge.used && challenge.expiresAt > this.now());
  }

  /** 任何模型路径的调用都只能到这里，永远拒绝，不泄露令牌。 */
  static modelDecide(): never {
    throw new AuthorChannelError('forbidden', '模型通道不能提交审批决定', { channel: 'model' });
  }

  /** 测试替身：记录一次模型尝试并走同一拒绝路径。 */
  attemptFromModel(): never {
    this.modelAttempts += 1;
    return AuthorApprovalChannel.modelDecide();
  }
}
