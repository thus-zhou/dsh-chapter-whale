/**
 * 工作台动作层：把传输、订阅和本地界面态编排进单一 reducer。
 *
 * 所有异步结果在返回时都带发起时的 bookId/sessionId/generation；
 * reducer 拒收旧代次，避免切书后旧回包渲染到新书。
 */
import {
  EMPTY_CAPABILITIES,
  type ApprovalDecision,
  type ApprovalScopeChoice,
  type CanvasResourceDTO,
  type CanvasTarget,
  type CostQuery,
  type CreateSessionInput,
  type GrantDTO,
  type PriceUpsertInput,
  type SessionDTO,
  type SessionSnapshotDTO,
  type SubmitTurnInput,
  type Unsubscribe,
  type WorkbenchTransport,
} from './types';
import {
  EMPTY_DRAFT,
  errorText,
  initialState,
  isMetaCurrent,
  reducer,
  type Action,
  type LayoutMode,
  type LocalDraft,
  type OverlayState,
  type RequestMeta,
  type SettingsTab,
  type WorkbenchState,
} from './reducer';
import { toWorkbenchError, WorkbenchApiError } from './transport';

export interface WorkbenchStoreOptions {
  initialBookId?: string;
  loadSessionId?: (bookId: string) => string | null;
  saveSessionId?: (bookId: string, sessionId: string) => void;
  onError?: (error: unknown) => void;
}

const SESSION_KEY = 'chapterwhale.workbench.session';

function defaultLoadSession(bookId: string): string | null {
  try {
    return globalThis.localStorage?.getItem(`${SESSION_KEY}.${bookId}`) ?? null;
  } catch {
    return null;
  }
}

function defaultSaveSession(bookId: string, sessionId: string): void {
  try {
    globalThis.localStorage?.setItem(`${SESSION_KEY}.${bookId}`, sessionId);
  } catch {
    /* 隐私模式或沙箱下不持久化会话编号，不影响本次界面 */
  }
}

function newId(prefix: string): string {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi && typeof cryptoApi.randomUUID === 'function') {
    return `${prefix}-${cryptoApi.randomUUID()}`;
  }
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function layoutModeFor(width: number): LayoutMode {
  if (width >= 960) return 'wide';
  if (width >= 600) return 'medium';
  return 'narrow';
}

export class WorkbenchStore {
  readonly transport: WorkbenchTransport;
  private readonly options: WorkbenchStoreOptions;
  private state: WorkbenchState;
  private readonly listeners = new Set<() => void>();
  private unsubscribeEvents: Unsubscribe | null = null;
  private readonly sessionIds = new Map<string, string>();
  private activation = 0;
  private readonly pendingByBook = new Map<string, string>();
  private destroyed = false;

  constructor(transport: WorkbenchTransport, options: WorkbenchStoreOptions = {}) {
    this.transport = transport;
    this.options = options;
    this.state = initialState();
  }

  getState = (): WorkbenchState => this.state;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  dispatch = (action: Action): void => {
    const next = reducer(this.state, action);
    if (next === this.state) return;
    this.state = next;
    for (const listener of this.listeners) listener();
  };

  private meta(bookId = this.state.project.currentBookId): RequestMeta | null {
    const sessionId = this.state.project.sessionId;
    if (!sessionId) return null;
    return { sessionId, bookId, generation: this.state.project.generation };
  }

  async bootstrap(): Promise<void> {
    this.dispatch({ type: 'BOOT_START' });
    try {
      const [capabilities, books] = await Promise.all([
        this.transport.getCapabilities(),
        this.transport.listBooks(),
      ]);
      this.dispatch({ type: 'BOOKS_LOADED', books, capabilities });
      if (books.length === 0) {
        this.dispatch({ type: 'NOTICE', text: '还没有作品。可以在对话里说“新开一本……”。', tone: 'info' });
        return;
      }
      const preferred = this.options.initialBookId;
      const bookId =
        preferred && books.some((book) => book.bookId === preferred)
          ? preferred
          : (books[0]?.bookId ?? null);
      if (bookId) await this.activateBook(bookId);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: 'BOOT_FAILED', error: errorText(api) });
    }
  }

  /** First-run path: create a book from the empty workbench and activate it. */
  async createBook(title: string): Promise<void> {
    const name = title.trim();
    if (!name) {
      this.dispatch({ type: 'NOTICE', text: '作品名不能为空', tone: 'error' });
      return;
    }
    if (!this.transport.createBook) {
      this.dispatch({ type: 'NOTICE', text: '当前宿主不支持新建作品', tone: 'error' });
      return;
    }
    try {
      const book = await this.transport.createBook({ title: name });
      this.dispatch({
        type: 'BOOKS_LOADED',
        books: [...this.state.project.books.filter((item) => item.bookId !== book.bookId), book],
        capabilities: this.state.project.capabilities ?? EMPTY_CAPABILITIES,
      });
      await this.activateBook(book.bookId);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: 'NOTICE', text: errorText(api), tone: 'error' });
    }
  }

  async selectBook(bookId: string): Promise<void> {
    if (bookId === this.state.project.currentBookId && this.state.project.sessionId) return;
    if (this.state.canvas.open && this.state.canvas.dirty) {
      this.dispatch({ type: 'OVERLAY_OPEN', overlay: { kind: 'book-switch-confirm', bookId } });
      return;
    }
    await this.activateBook(bookId);
  }

  /** 作者在“切书会丢弃未保存画布修改”确认框里确认后继续。 */
  async confirmBookSwitch(bookId: string): Promise<void> {
    const top = this.state.overlays[this.state.overlays.length - 1];
    if (top?.kind === 'book-switch-confirm') this.dispatch({ type: 'OVERLAY_CLOSE_TOP' });
    await this.activateBook(bookId);
  }

  private stopEvents(): void {
    if (this.unsubscribeEvents) {
      this.unsubscribeEvents();
      this.unsubscribeEvents = null;
    }
  }

  private async activateBook(bookId: string): Promise<void> {
    const generation = ++this.activation;
    this.stopEvents();
    this.dispatch({ type: 'BOOK_ACTIVATED', bookId, session: null, generation });
    if (this.destroyed) return;

    let sessionId = this.sessionIds.get(bookId) ?? this.options.loadSessionId?.(bookId) ?? null;
    let session: SessionDTO | null = sessionId
      ? { sessionId, scope: 'book', bookId, label: '码章鲸', sessionRev: 0 }
      : null;

    try {
      if (!session) {
        session = await this.transport.createSession({
          scope: 'book',
          bookId,
          clientRequestId: newId('session'),
          label: '码章鲸',
        });
      }
      if (generation !== this.activation || this.destroyed) return;
      if (session.bookId !== null && session.bookId !== bookId) {
        throw new WorkbenchApiError({
          code: 'forbidden',
          message: '会话不属于当前作品',
          retryable: false,
          details: { bookId, sessionBookId: session.bookId },
          opId: null,
        });
      }
      sessionId = session.sessionId;
      this.sessionIds.set(bookId, sessionId);
      this.options.saveSessionId?.(bookId, sessionId);
      this.dispatch({ type: 'SESSION_ACTIVATED', session });

      let snapshot: SessionSnapshotDTO;
      try {
        snapshot = await this.loadSnapshot(session.sessionId);
      } catch (error) {
        const api = toWorkbenchError(error);
        if (api.code !== 'not_found' && api.code !== 'forbidden') throw api;
        this.sessionIds.delete(bookId);
        const fresh = await this.transport.createSession({
          scope: 'book',
          bookId,
          clientRequestId: newId('session'),
          label: '码章鲸',
        });
        if (generation !== this.activation || this.destroyed) return;
        this.sessionIds.set(bookId, fresh.sessionId);
        this.options.saveSessionId?.(bookId, fresh.sessionId);
        this.dispatch({ type: 'SESSION_ACTIVATED', session: fresh });
        snapshot = await this.loadSnapshot(fresh.sessionId);
      }
      if (generation !== this.activation || this.destroyed) return;
      const meta = this.meta(bookId);
      if (!meta) return;
      this.dispatch({ type: 'SNAPSHOT', snapshot, meta });
      this.subscribeStream(meta, snapshot.asOfSeq);
      // 切书后授权与成本必须按新 bookId 重新取，不能沿用上一本的缓存。
      void this.loadGrants();
      void this.loadCosts();
    } catch (error) {
      if (generation !== this.activation || this.destroyed) return;
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: 'NOTICE', text: errorText(api), tone: 'error' });
    }
  }

  private async loadSnapshot(sessionId: string): Promise<SessionSnapshotDTO> {
    return this.transport.getSnapshot(sessionId);
  }

  private subscribeStream(meta: RequestMeta, cursor: number): void {
    this.stopEvents();
    let lastSeq = cursor;
    this.unsubscribeEvents = this.transport.subscribeEvents(
      meta.sessionId,
      cursor,
      (event) => {
        if (event.kind === 'persisted') lastSeq = Math.max(lastSeq, event.seq);
        let bookId = meta.bookId;
        if (event.kind === 'persisted' && event.bookId !== null) bookId = event.bookId;
        this.dispatch({
          type: 'EVENT',
          event,
          meta: { ...meta, bookId },
        });
      },
      (error) => {
        if (this.destroyed) return;
        if (!isMetaCurrent(this.state, meta)) return;
        if (error.code === 'resync_required') {
          void this.resync(meta);
          return;
        }
        // 重连由 HttpTransport 按 Last-Event-ID 指数退避处理；这里只报错。
        this.dispatch({ type: 'NOTICE', text: errorText(error), tone: 'error' });
      },
    );
  }

  private async resync(meta: RequestMeta): Promise<void> {
    if (!isMetaCurrent(this.state, meta)) return;
    this.dispatch({ type: 'TIMELINE_LOADING' });
    try {
      const snapshot = await this.loadSnapshot(meta.sessionId);
      if (!isMetaCurrent(this.state, meta)) return;
      this.dispatch({ type: 'SNAPSHOT', snapshot, meta });
      this.subscribeStream(meta, snapshot.asOfSeq);
    } catch (error) {
      this.dispatch({ type: 'TIMELINE_ERROR', error: errorText(toWorkbenchError(error)), meta });
    }
  }

  async submitTurn(textOverride?: string): Promise<void> {
    const { currentBookId } = this.state.project;
    const meta = this.meta();
    if (!currentBookId || !meta) return;
    const draft = this.state.drafts[currentBookId] ?? EMPTY_DRAFT(currentBookId);
    const text = (textOverride ?? draft.text).trim();
    if (!text) return;
    if (this.pendingByBook.has(currentBookId)) return;

    const clientMessageId = newId('msg');
    this.pendingByBook.set(currentBookId, clientMessageId);

    const selectionTarget = this.state.canvas.open ? this.state.canvas.target : null;
    const fromDraft = textOverride === undefined;
    const selection =
      fromDraft && draft.selectedText && selectionTarget && selectionTarget.bookId === currentBookId
        ? {
            text: draft.selectedText,
            resourceId: selectionTarget.resourceId,
            versionId: selectionTarget.versionId,
          }
        : undefined;

    const optimistic: import('./types').MessageDTO = {
      messageId: `local:${clientMessageId}`,
      clientMessageId,
      role: 'user',
      text,
      seq: 0,
      createdAt: new Date().toISOString(),
      status: 'pending',
      opId: null,
      cards: [],
    };

    this.dispatch({ type: 'OPTIMISTIC', message: optimistic, meta });
    // 显式传入文本（如“采纳建议”）不是编辑框里的草稿，不得清空作者未发送内容。
    if (fromDraft) this.dispatch({ type: 'DRAFT_CLEAR', bookId: currentBookId });

    const input: SubmitTurnInput = {
      clientMessageId,
      text,
      attachmentRefs: fromDraft ? draft.attachments.map((attachment) => attachment.ref) : [],
      expectedSessionRev: this.state.project.sessionRev,
      ...(selection ? { selection } : {}),
    };

    try {
      const accepted = await this.transport.submitTurn(meta.sessionId, input);
      this.dispatch({
        type: 'TURN_ACK',
        clientMessageId,
        messageId: accepted.messageId,
        runId: accepted.runId,
        sessionRev: accepted.sessionRev,
        finalText: accepted.finalText,
        meta,
      });
      // Turns are synchronous in the v1 host: the POST response is the
      // authoritative end state (messages, approval cards, run state).  The
      // SSE projection is incremental, so refresh once after the ack instead
      // of relying on a partial local append.
      void this.resync(meta);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({
        type: 'TURN_FAILED',
        clientMessageId,
        matchText: text,
        error: errorText(api),
        meta,
      });
    } finally {
      if (this.pendingByBook.get(currentBookId) === clientMessageId) {
        this.pendingByBook.delete(currentBookId);
      }
    }
  }

  async decideApproval(
    approvalId: string,
    decision: ApprovalDecision,
    scopeChoice: ApprovalScopeChoice,
  ): Promise<void> {
    const meta = this.meta();
    const approval = this.state.approvals[approvalId];
    if (!meta || !approval || approval.status !== 'pending') return;
    this.dispatch({ type: 'APPROVAL_SUBMITTING', approvalId });
    try {
      const receipt = await this.transport.decideApproval(approvalId, {
        decision,
        scopeChoice,
        expectedPolicyRev: approval.policyRev,
      });
      this.dispatch({ type: 'APPROVAL_DECIDED', receipt, meta });
      // Approving resumes the run synchronously on the server; fetch the
      // assistant message/run state rather than leaving the card resolved with
      // an empty transcript.
      void this.resync(meta);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: 'APPROVAL_SUBMITTING', approvalId: null });
      this.dispatch({ type: 'NOTICE', text: errorText(api), tone: 'error' });
      if (api.code === 'stale_approval') void this.resync(meta);
    }
  }

  async controlRun(action: 'pause' | 'resume' | 'cancel' | 'amend', amendment?: string): Promise<void> {
    const meta = this.meta();
    const run = this.state.activeRun.run;
    if (!meta || !run) return;
    this.dispatch({ type: 'RUN_CONTROL_SUBMITTING', value: true });
    try {
      const receipt = await this.transport.controlRun(run.runId, {
        opId: newId('op'),
        expectedRev: run.rev,
        action,
        ...(amendment ? { amendment } : {}),
      });
      this.dispatch({ type: 'RUN_CONTROL_DONE', receipt, meta });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: 'RUN_CONTROL_SUBMITTING', value: false });
      this.dispatch({ type: 'NOTICE', text: errorText(api), tone: 'error' });
    }
  }

  /** 用户从消息卡片/画布入口打开；未保存草稿或固定画布先确认。 */
  openCanvas(target: CanvasTarget): void {
    const meta = this.meta();
    if (!meta) return;
    const key = `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ''}`;
    const current = this.state.canvas.target;
    const currentKey = current
      ? `${current.kind}:${current.bookId}:${current.resourceId}:${current.versionId ?? ''}`
      : null;
    if (this.state.canvas.open && this.state.canvas.dirty && key !== currentKey) {
      this.dispatch({ type: 'OVERLAY_OPEN', overlay: { kind: 'canvas-open-confirm', target } });
      return;
    }
    this.dispatch({
      type: 'CANVAS_OPEN',
      target,
      mode: 'manual',
      resource: this.state.canvasResources[key] ?? null,
      meta,
    });
  }

  takeDeferredCanvas(): void {
    const meta = this.meta();
    if (!meta) return;
    this.dispatch({ type: 'CANVAS_DEFERRED_TAKE', meta });
  }

  closeCanvas(): void {
    if (this.state.canvas.open && this.state.canvas.dirty) {
      this.dispatch({ type: 'OVERLAY_OPEN', overlay: { kind: 'canvas-close-confirm' } });
      return;
    }
    this.dispatch({ type: 'CANVAS_CLOSE' });
  }

  forceCloseCanvas(): void {
    this.dispatch({ type: 'CANVAS_CLOSE' });
    this.dispatch({ type: 'OVERLAY_CLOSE_ALL' });
  }

  confirmCanvasOpen(target: CanvasTarget): void {
    const meta = this.meta();
    if (!meta) return;
    const key = `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ''}`;
    this.dispatch({
      type: 'CANVAS_OPEN',
      target,
      mode: 'manual',
      resource: this.state.canvasResources[key] ?? null,
      meta,
    });
    this.dispatch({ type: 'OVERLAY_CLOSE_TOP' });
  }

  togglePin(): void {
    this.dispatch({ type: 'CANVAS_PIN', pinned: !this.state.canvas.pinned });
  }

  editCanvas(text: string): void {
    this.dispatch({ type: 'CANVAS_EDIT', text });
  }

  async saveCanvas(): Promise<void> {
    const target = this.state.canvas.target;
    if (!target || target.kind !== 'chapter' || !this.transport.commitChapter) {
      this.dispatch({
        type: 'NOTICE',
        text: '当前宿主未提供版本提交通道，草稿仅保留在本机界面。',
        tone: 'warn',
      });
      return;
    }
    const resource = this.state.canvasResources[
      `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ''}`
    ];
    if (!resource || resource.kind !== 'chapter') return;
    const key = `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ''}`;
    const draft = this.state.canvasDrafts[key];
    try {
      const receipt = await this.transport.commitChapter({
        bookId: target.bookId,
        chapterId: resource.resourceId,
        opId: newId('op'),
        expectedVersionId: resource.versionId,
        draftEpoch: draft?.epoch ?? 0,
        text: draft?.text ?? resource.content,
      });
      this.dispatch({ type: 'CANVAS_SAVED', versionId: receipt.versionId });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.dispatch({ type: 'NOTICE', text: errorText(api), tone: 'error' });
    }
  }

  setDraft(text: string): void {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return;
    this.dispatch({ type: 'DRAFT_CHANGED', bookId, text });
  }

  setSelectedText(text: string): void {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return;
    this.dispatch({ type: 'DRAFT_CHANGED', bookId, selectedText: text });
  }

  setAttachments(attachments: LocalDraft['attachments']): void {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return;
    this.dispatch({ type: 'DRAFT_CHANGED', bookId, attachments });
  }

  draftForCurrentBook(): LocalDraft {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return EMPTY_DRAFT('');
    return this.state.drafts[bookId] ?? EMPTY_DRAFT(bookId);
  }

  setLayout(width: number): void {
    const mode = layoutModeFor(width);
    if (this.state.layout.width === width && this.state.layout.mode === mode) return;
    this.dispatch({ type: 'LAYOUT', width, mode });
  }

  setSplit(split: number): void {
    this.dispatch({ type: 'SPLIT', split });
  }

  setSlot(slot: 'chat' | 'canvas'): void {
    this.dispatch({ type: 'SLOT', slot });
  }

  mobileBack(): void {
    this.dispatch({ type: 'MOBILE_CANVAS', open: false });
    this.dispatch({ type: 'CANVAS_CLOSE' });
  }

  openSettings(tab: SettingsTab = 'models'): void {
    this.dispatch({ type: 'OVERLAY_OPEN', overlay: { kind: 'settings', tab } });
    this.dispatch({ type: 'SETTINGS_TAB', tab });
    if (tab === 'permissions') void this.loadGrants();
  }

  closeOverlay(): void {
    this.dispatch({ type: 'OVERLAY_CLOSE_TOP' });
  }

  setSettingsTab(tab: SettingsTab): void {
    this.dispatch({ type: 'SETTINGS_TAB', tab });
    if (tab === 'permissions') void this.loadGrants();
  }

  requestRevoke(grant: GrantDTO): void {
    this.dispatch({
      type: 'OVERLAY_OPEN',
      overlay: { kind: 'revoke-confirm', grantId: grant.grantId, grantLabel: grant.toolPattern },
    });
  }

  async confirmRevoke(grantId: string): Promise<void> {
    const grant = this.state.settings.grants.find((item) => item.grantId === grantId);
    if (!grant) return;
    this.dispatch({ type: 'OVERLAY_CLOSE_TOP' });
    this.dispatch({ type: 'GRANT_REVOKING', grantId });
    try {
      const updated = await this.transport.revokeGrant(grantId, {
        opId: newId('op'),
        expectedPolicyRev: grant.policyRev,
      });
      const merged: GrantDTO = {
        ...grant,
        ...updated,
        grantId,
        toolPattern: updated.toolPattern || grant.toolPattern,
        scope: updated.scope && Object.keys(updated.scope).length > 0 ? updated.scope : grant.scope,
        revokedAt: updated.revokedAt ?? new Date().toISOString(),
      };
      this.dispatch({ type: 'GRANT_REVOKED', grant: merged });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.dispatch({ type: 'GRANT_REVOKING', grantId: null });
      this.dispatch({ type: 'NOTICE', text: errorText(api), tone: 'error' });
    }
  }

  async loadGrants(): Promise<void> {
    const bookId = this.state.project.currentBookId ?? undefined;
    const generation = this.state.project.generation;
    this.dispatch({ type: 'GRANTS_LOADING' });
    try {
      const grants = await this.transport.listGrants(bookId);
      if (this.state.project.generation !== generation || (this.state.project.currentBookId ?? undefined) !== bookId) {
        return;
      }
      // The historical HTTP endpoint ignored bookId.  Never render another
      // book's grants even when connected to that older/custom transport.
      const visible = bookId ? grants.filter((grant) => grant.scope?.bookId === bookId) : grants;
      this.dispatch({ type: 'GRANTS_LOADED', grants: visible });
    } catch (error) {
      this.dispatch({ type: 'GRANTS_ERROR', error: errorText(toWorkbenchError(error)) });
    }
  }

  async loadCosts(query?: CostQuery): Promise<void> {
    const next = query ?? this.state.settings.costQuery;
    const bookId = this.state.project.currentBookId;
    const generation = this.state.project.generation;
    if (query) this.dispatch({ type: 'COST_QUERY', query });
    this.dispatch({ type: 'COSTS_LOADING' });
    try {
      const report = await this.transport.getCosts({
        ...next,
        ...(bookId ? { bookId } : {}),
      });
      if (this.state.project.generation !== generation || this.state.project.currentBookId !== bookId) {
        return;
      }
      this.dispatch({ type: 'COSTS_LOADED', report });
    } catch (error) {
      this.dispatch({ type: 'COSTS_ERROR', error: errorText(toWorkbenchError(error)) });
    }
  }

  async savePrice(providerId: string, input: Omit<PriceUpsertInput, 'opId'>): Promise<void> {
    this.dispatch({ type: 'PRICE_SAVING', value: true });
    try {
      const receipt = await this.transport.upsertPrice(providerId, { ...input, opId: newId('op') });
      this.dispatch({ type: 'PRICE_RECEIPT', receipt, error: null });
      this.dispatch({ type: 'NOTICE', text: receipt.message, tone: 'success' });
      const capabilities = await this.transport.getCapabilities();
      this.dispatch({ type: 'CAPABILITIES', capabilities });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.dispatch({ type: 'PRICE_RECEIPT', receipt: null, error: errorText(api) });
    }
  }

  markBriefRead(): void {
    this.dispatch({ type: 'BRIEF_READ', briefId: '' });
  }

  notify(text: string, tone: 'info' | 'success' | 'warn' | 'error' = 'info'): void {
    this.dispatch({ type: 'NOTICE', text, tone });
  }

  overlay(): OverlayState | null {
    return this.state.overlays[this.state.overlays.length - 1] ?? null;
  }

  destroy(): void {
    this.destroyed = true;
    this.activation += 1;
    this.stopEvents();
    this.listeners.clear();
  }
}
