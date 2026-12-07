// src/mount.ts
import { mountWorkbench } from "../../workbench/dist/workbench.js";
var STYLE_ID = "chapterwhale-workbench-styles";
function createMountRegistry(mountFn = mountWorkbench) {
  const registry = /* @__PURE__ */ new Map();
  const stats = { mounts: 0, unmounts: 0, active: 0, styleInjections: 0 };
  return {
    stats,
    mount(el, transport, options = {}) {
      const existing = registry.get(el);
      if (existing) {
        existing.refs += 1;
        return existing;
      }
      const handle = mountFn(el, transport, options);
      ensureWorkbenchStyles(options.cssHref ?? "", void 0, stats);
      stats.mounts += 1;
      stats.active += 1;
      options.onMounted?.(handle);
      const entry = {
        refs: 1,
        handle,
        dispose() {
          if (entry.refs > 1) {
            entry.refs -= 1;
            return;
          }
          handle.unmount();
          registry.delete(el);
          stats.unmounts += 1;
          stats.active = Math.max(0, stats.active - 1);
        }
      };
      registry.set(el, entry);
      return entry;
    },
    entry(el) {
      return registry.get(el);
    }
  };
}
var defaultRegistry = createMountRegistry();
var mountStats = defaultRegistry.stats;
function ensureWorkbenchStyles(href, doc = typeof document === "undefined" ? void 0 : document, stats = mountStats) {
  if (!href || !doc) return;
  if (doc.getElementById(STYLE_ID)) return;
  const link = doc.createElement("link");
  link.id = STYLE_ID;
  link.rel = "stylesheet";
  link.href = href;
  doc.head.appendChild(link);
  stats.styleInjections += 1;
}
function mountChapterWhale(el, transport, options = {}) {
  return defaultRegistry.mount(el, transport, options);
}
function mountForContext(ctx, el, transport, options = {}, registry = defaultRegistry) {
  let entry = null;
  const setup = () => {
    entry = registry.mount(el, transport, options);
    return () => entry?.dispose();
  };
  if (typeof ctx.effect === "function") {
    ctx.effect(setup);
  } else {
    entry = registry.mount(el, transport, options);
    ctx.on?.("dispose", () => entry?.dispose());
  }
  return {
    dispose() {
      entry?.dispose();
      entry = null;
    }
  };
}
function mountedEntry(el) {
  return defaultRegistry.entry(el);
}

// src/author-channel.ts
import { randomBytes } from "node:crypto";
var AuthorChannelError = class extends Error {
  code;
  retryable = false;
  details;
  opId = null;
  constructor(code, message, details = {}) {
    super(message);
    this.name = "AuthorChannelError";
    this.code = code;
    this.details = details;
  }
  toEnvelope() {
    return {
      code: this.code,
      message: this.message,
      retryable: this.retryable,
      details: this.details,
      opId: this.opId
    };
  }
};
var AuthorApprovalChannel = class _AuthorApprovalChannel {
  pending = /* @__PURE__ */ new Map();
  now;
  ttlMs;
  issued = /* @__PURE__ */ new Map();
  modelAttempts = 0;
  constructor(options = {}) {
    this.now = options.now ?? Date.now;
    this.ttlMs = options.ttlMs ?? 12e4;
  }
  /**
   * 为一张待处理审批卡签发挑战。描述符不含令牌；
   * 同一 approval+policyRev 重复签发返回同一张未消费挑战。
   */
  issue(approvalId, policyRev) {
    const existing = this.pending.get(approvalId);
    if (existing && !existing.used && existing.policyRev === policyRev && existing.expiresAt > this.now()) {
      return { approvalId, expiresAt: new Date(existing.expiresAt).toISOString() };
    }
    const token = randomBytes(32).toString("base64url");
    const expiresAt = this.now() + this.ttlMs;
    this.pending.set(approvalId, { token, expiresAt, policyRev, used: false });
    this.issued.set(approvalId, policyRev);
    return { approvalId, expiresAt: new Date(expiresAt).toISOString() };
  }
  /**
   * 取得挑战令牌但不消费：请求成功（2xx）后再 confirm。
   * 网络失败或 5xx 不烧掉令牌，作者可以安全重试。
   */
  acquire(approvalId, expectedPolicyRev) {
    return this.validate(approvalId, expectedPolicyRev).token;
  }
  /** 在收到 2xx 回执后把挑战标记为已使用。 */
  confirm(approvalId, token) {
    const challenge = this.pending.get(approvalId);
    if (!challenge || challenge.token !== token) {
      throw new AuthorChannelError("forbidden", "\u5BA1\u6279\u6311\u6218\u4E0D\u5B58\u5728\u6216\u5DF2\u5931\u6548", { approvalId });
    }
    challenge.used = true;
  }
  /** 只在可信 transport 内部调用；消费即失效，重复使用按 forbidden 处理。 */
  consume(approvalId, expectedPolicyRev) {
    const token = this.acquire(approvalId, expectedPolicyRev);
    this.confirm(approvalId, token);
    return token;
  }
  validate(approvalId, expectedPolicyRev) {
    const challenge = this.pending.get(approvalId);
    if (!challenge) {
      throw new AuthorChannelError("forbidden", "\u5BA1\u6279\u6311\u6218\u4E0D\u5B58\u5728\u6216\u5DF2\u5931\u6548", { approvalId });
    }
    if (challenge.used) {
      throw new AuthorChannelError("forbidden", "\u5BA1\u6279\u6311\u6218\u5DF2\u4F7F\u7528\uFF0C\u4E0D\u80FD\u91CD\u590D\u63D0\u4EA4", { approvalId });
    }
    if (challenge.expiresAt <= this.now()) {
      throw new AuthorChannelError("stale_approval", "\u5BA1\u6279\u6311\u6218\u5DF2\u8FC7\u671F\uFF0C\u8BF7\u5237\u65B0\u5BA1\u6279\u5361", { approvalId });
    }
    if (challenge.policyRev !== expectedPolicyRev) {
      throw new AuthorChannelError("stale_approval", "\u7B56\u7565\u7248\u672C\u5DF2\u53D8\u5316\uFF0C\u8BF7\u5237\u65B0\u5BA1\u6279\u5361", {
        approvalId,
        expectedPolicyRev,
        actual: challenge.policyRev
      });
    }
    return challenge;
  }
  hasPending(approvalId) {
    const challenge = this.pending.get(approvalId);
    return Boolean(challenge && !challenge.used && challenge.expiresAt > this.now());
  }
  /** 任何模型路径的调用都只能到这里，永远拒绝，不泄露令牌。 */
  static modelDecide() {
    throw new AuthorChannelError("forbidden", "\u6A21\u578B\u901A\u9053\u4E0D\u80FD\u63D0\u4EA4\u5BA1\u6279\u51B3\u5B9A", { channel: "model" });
  }
  /** 测试替身：记录一次模型尝试并走同一拒绝路径。 */
  attemptFromModel() {
    this.modelAttempts += 1;
    return _AuthorApprovalChannel.modelDecide();
  }
};

// src/transport.ts
import { HttpTransport } from "../../workbench/dist/workbench.js";
var DshTransport = class {
  kind = "dsh";
  channel;
  base;
  authorToken;
  constructor(options) {
    this.channel = options.authorChannel ?? new AuthorApprovalChannel();
    this.authorToken = options.authorToken ?? options.sessionToken ?? null;
    this.base = new HttpTransport({
      baseUrl: options.baseUrl,
      ...options.sessionToken ? { tokenProvider: options.sessionToken } : {},
      ...options.fetchImpl ? { fetchImpl: options.fetchImpl } : {}
    });
  }
  createSession(input) {
    return this.base.createSession(input);
  }
  listBooks() {
    return this.base.listBooks();
  }
  createBook(input) {
    if (!this.base.createBook) return Promise.reject(new Error("\u5F53\u524D\u5BBF\u4E3B\u4E0D\u652F\u6301\u65B0\u5EFA\u4F5C\u54C1"));
    return this.base.createBook(input);
  }
  submitTurn(sessionId, input) {
    return this.base.submitTurn(sessionId, input);
  }
  controlRun(runId, input) {
    return this.base.controlRun(runId, input);
  }
  async decideApproval(approvalId, input) {
    let challenge = input.nonce ?? input.challenge;
    if (!challenge) {
      challenge = this.channel.acquire(approvalId, input.expectedPolicyRev);
    }
    const headers = {};
    if (this.authorToken) headers["X-Author-Channel"] = await this.authorToken();
    const receipt = await this.base.decideApproval(
      approvalId,
      { ...input, challenge, nonce: challenge },
      headers
    );
    try {
      this.channel.confirm(approvalId, challenge);
    } catch {
    }
    return receipt;
  }
  getSnapshot(sessionId) {
    return this.base.getSnapshot(sessionId);
  }
  subscribeEvents(sessionId, cursor, onEvent, onError) {
    return this.base.subscribeEvents(
      sessionId,
      cursor,
      (event) => {
        if (event.kind === "persisted" && event.type === "approval.requested") {
          const approval = event.payload.approval;
          this.channel.issue(approval.approvalId, approval.policyRev);
        }
        onEvent(event);
      },
      onError
    );
  }
  getCapabilities() {
    return this.base.getCapabilities();
  }
  getCosts(query) {
    return this.base.getCosts(query);
  }
  upsertPrice(providerId, input) {
    return this.base.upsertPrice(providerId, input);
  }
  listGrants(bookId) {
    return this.base.listGrants(bookId);
  }
  revokeGrant(grantId, input) {
    return this.base.revokeGrant(grantId, input);
  }
  /** 宿主收到 approval.requested 时签发，描述符可展示给 UI，令牌仍留在通道内。 */
  issueApprovalChallenge(approvalId, policyRev) {
    return this.channel.issue(approvalId, policyRev);
  }
};
function createDshTransport(options) {
  return new DshTransport(options);
}
export {
  AuthorApprovalChannel,
  AuthorChannelError,
  DshTransport,
  createDshTransport,
  createMountRegistry,
  ensureWorkbenchStyles,
  mountChapterWhale,
  mountForContext,
  mountStats,
  mountedEntry
};
