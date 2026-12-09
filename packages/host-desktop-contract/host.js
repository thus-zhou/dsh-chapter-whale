/**
 * 离线桌面宿主替身：只加载 packages/workbench/dist 的同一份构建产物。
 * 通过 window.__workbenchHost 暴露测试钩子；不实现任何真实桌面能力。
 */
import { mountWorkbench, FakeTransport, HttpTransport } from '../workbench/dist/workbench.js';
import { createWorld } from './fixture.js';

const params = new URLSearchParams(window.location.search);
const initialWidth = Number(params.get('width') ?? 1280);
const apiBase = params.get('api');
const panel = document.getElementById('panel');
if (!panel) throw new Error('缺少面板容器');

panel.style.width = `${initialWidth}px`;
const widthInput = document.getElementById('harness-width');
if (widthInput instanceof HTMLInputElement) widthInput.value = String(initialWidth);

const transport = apiBase
  ? new HttpTransport({
      baseUrl: apiBase,
      tokenProvider: () => window.__fixtureAuthorToken,
      reconnectBaseMs: 100,
      reconnectMaxMs: 800,
    })
  : new FakeTransport(createWorld(), {
      authorToken: crypto.randomUUID(),
      latencyMs: 60,
    });
let handle = mountWorkbench(panel, transport, {
  initialBookId: params.get('book') ?? 'book-a',
  authorChannelName: apiBase ? 'author-channel-http' : 'author-channel-fake',
});
let mountCalls = 1;
let ready = false;

handle.store.subscribe(() => {
  ready = handle.store.getState().project.status === 'ready';
  window.__workbenchHost.ready = ready;
});

function scene(kind) {
  const bookId = handle.store.getState().project.currentBookId ?? 'book-a';
  switch (kind) {
    case 'chapter':
      return { kind, bookId, resourceId: 'ch18', versionId: 'v1', sourceMessageId: 'msg-a2' };
    case 'outline_world':
      return { kind, bookId, resourceId: 'outline', versionId: null, sourceMessageId: null };
    case 'insights':
      return { kind, bookId, resourceId: 'briefs', versionId: null, sourceMessageId: 'msg-a4' };
    case 'run_receipt':
      return { kind, bookId, resourceId: 'run-18', versionId: null, sourceMessageId: null };
    default:
      return { kind: 'cost', bookId, resourceId: 'cost', versionId: null, sourceMessageId: null };
  }
}

window.__workbenchHost = {
  ready,
  transport,
  get handle() {
    return handle;
  },
  get mountCalls() {
    return mountCalls;
  },
  mount() {
    mountCalls += 1;
    handle = mountWorkbench(panel, transport, { initialBookId: 'book-a' });
    return mountCalls;
  },
  unmount() {
    handle.unmount();
    handle = null;
    return true;
  },
  setWidth(width) {
    panel.style.width = `${width}px`;
    if (widthInput instanceof HTMLInputElement) widthInput.value = String(width);
  },
  getState() {
    if (!handle) return null;
    const state = handle.store.getState();
    return {
      layout: state.layout,
      project: {
        currentBookId: state.project.currentBookId,
        sessionId: state.project.sessionId,
        generation: state.project.generation,
        status: state.project.status,
        books: state.project.books.map((book) => book.bookId),
      },
      timeline: {
        lastSeq: state.timeline.lastSeq,
        messages: state.timeline.messages.map((message) => ({
          messageId: message.messageId,
          clientMessageId: message.clientMessageId,
          role: message.role,
          text: message.text,
          status: message.status,
          cards: message.cards.map((card) => ({ kind: card.kind, opId: card.opId })),
        })),
      },
      canvas: state.canvas,
      drafts: state.drafts,
      approvals: state.approvals,
      unreadBriefs: state.unreadBriefs,
      overlays: state.overlays,
      settings: {
        grants: state.settings.grants,
        priceReceipt: state.settings.priceReceipt,
        priceError: state.settings.priceError,
        costs: state.settings.costs
          ? { totals: state.settings.costs.totals, groupBy: state.settings.costs.groupBy }
          : null,
      },
    };
  },
  selectBook(bookId) {
    return handle.store.selectBook(bookId);
  },
  confirmBookSwitch(bookId) {
    return handle.store.confirmBookSwitch(bookId);
  },
  submit(text) {
    return handle.store.submitTurn(text);
  },
  openCanvas(kind) {
    handle.store.openCanvas(scene(kind));
  },
  openSettings(tab = 'models') {
    handle.store.openSettings(tab);
  },
  closeOverlay() {
    handle.store.closeOverlay();
  },
  setSlot(slot) {
    handle.store.setSlot(slot);
  },
  holdResponses(value) {
    if ('setHold' in transport) transport.setHold(value);
    if (!value && 'release' in transport) transport.release();
  },
  releaseResponses() {
    if ('release' in transport) transport.release();
  },
  attemptModelApprovalDecision(approvalId = 'appr-1', decision = 'approve_once') {
    if (!('attemptModelDecision' in transport)) {
      return Promise.resolve({ ok: false, code: 'capability_unavailable', message: '当前传输没有模型通道' });
    }
    return transport
      .attemptModelDecision(approvalId, decision)
      .then(() => ({ ok: true, code: null, message: null }))
      .catch((error) => ({ ok: false, code: error.code ?? 'unknown', message: error.message }));
  },
  getTransportStats() {
    return 'stats' in transport ? { ...transport.stats } : {};
  },
  dom() {
    const root = panel.querySelector('.wb-root');
    if (!root) return null;
    const messages = [...root.querySelectorAll('[data-message-id]')].map((node) => ({
      messageId: node.getAttribute('data-message-id'),
      role: node.getAttribute('data-role'),
      text: node.querySelector('.wb-message-text')?.textContent ?? '',
      cards: [...node.querySelectorAll('[data-card]')].map((card) => card.getAttribute('data-card')),
    }));
    return {
      layout: root.getAttribute('data-layout'),
      width: root.getAttribute('data-width'),
      slot: root.getAttribute('data-slot'),
      mobileCanvas: root.getAttribute('data-mobile-canvas'),
      messages,
      activeLabel:
        document.activeElement instanceof HTMLElement
          ? (document.activeElement.getAttribute('aria-label') ??
            document.activeElement.textContent ??
            '')
          : '',
    };
  },
  getComposerValue() {
    const input = document.getElementById('wb-composer-input');
    return input instanceof HTMLTextAreaElement ? input.value : null;
  },
  setComposerValue(value) {
    const input = document.getElementById('wb-composer-input');
    if (!(input instanceof HTMLTextAreaElement)) return false;
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')?.set;
    setter?.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  },
  activeElement() {
    const active = document.activeElement;
    if (!(active instanceof HTMLElement)) return null;
    return {
      tag: active.tagName,
      label: active.getAttribute('aria-label'),
      action: active.getAttribute('data-action'),
      text: (active.textContent ?? '').trim().slice(0, 40),
    };
  },
};

if (widthInput instanceof HTMLInputElement) {
  widthInput.addEventListener('input', () => {
    const value = Number(widthInput.value);
    if (Number.isFinite(value) && value > 0) window.__workbenchHost.setWidth(value);
  });
}
document.getElementById('harness-unmount')?.addEventListener('click', () => window.__workbenchHost.unmount());
document.getElementById('harness-mount')?.addEventListener('click', () => window.__workbenchHost.mount());
