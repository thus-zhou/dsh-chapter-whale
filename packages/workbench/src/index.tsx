/**
 * 工作台入口：同一份 ESM 构建供 DSH 插件与离线桌面宿主加载。
 * 产物包含 React 18，宿主无需再提供第二套 hooks。
 */
import { createRoot, type Root } from 'react-dom/client';
import { App } from './App';
import { WorkbenchStore, type WorkbenchStoreOptions } from './store';
import type { WorkbenchTransport } from './types';
import './styles.css';

export { FakeTransport } from './fakeTransport';
export type { FakeWorld, FakeTurnScript, FakeTransportOptions } from './fakeTransport';
export { WorkbenchStore, layoutModeFor } from './store';
export type { WorkbenchStoreOptions } from './store';
export { HttpTransport, WorkbenchApiError, extractSseFrames, decodeEventFrame } from './transport';
export { initialState, reducer } from './reducer';
export type { WorkbenchState, Action, LocalDraft } from './reducer';
export * from './types';

export const WORKBENCH_VERSION = '0.1.0';

export interface MountOptions extends WorkbenchStoreOptions {
  /** 宿主通道名，仅用于界面文案，不承载凭据。 */
  authorChannelName?: string;
}

export interface WorkbenchHandle {
  store: WorkbenchStore;
  transport: WorkbenchTransport;
  unmount(): void;
}

const MOUNTED = new WeakMap<Element, WorkbenchHandle>();

export function mountWorkbench(
  el: HTMLElement,
  transport: WorkbenchTransport,
  options: MountOptions = {},
): WorkbenchHandle {
  const existing = MOUNTED.get(el);
  if (existing) return existing;

  const store = new WorkbenchStore(transport, options);
  const root: Root = createRoot(el);
  root.render(<App store={store} />);
  el.setAttribute('data-workbench', 'mounted');
  el.setAttribute('data-author-channel', options.authorChannelName ?? 'author');

  let unmounted = false;
  const handle: WorkbenchHandle = {
    store,
    transport,
    unmount(): void {
      if (unmounted) return;
      unmounted = true;
      root.unmount();
      store.destroy();
      el.removeAttribute('data-workbench');
      el.removeAttribute('data-author-channel');
      MOUNTED.delete(el);
    },
  };
  MOUNTED.set(el, handle);
  return handle;
}
