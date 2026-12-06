/**
 * Cordis 风格挂载：同一元素只创建一个 React 根，多次 effect 通过引用计数复用；
 * 最终销毁时释放订阅、样式、快捷键和 React 根。
 */
import { mountWorkbench } from '../../workbench/dist/workbench.js';
import type { MountOptions, WorkbenchHandle } from '../../workbench/src/index';
import type { WorkbenchTransport } from '../../workbench/src/types';

export interface DshMountOptions extends MountOptions {
  /** 工作台样式表地址；DSH 客户端包内通常用相对 URL。 */
  cssHref?: string;
  /** 挂载完成回调，便于宿主上报槽位状态。 */
  onMounted?: (handle: WorkbenchHandle) => void;
}

export interface MountedWorkbench {
  refs: number;
  handle: WorkbenchHandle;
  dispose(): void;
}

export interface CordisLikeContext {
  effect?: (factory: () => void | (() => void)) => unknown;
  on?: (event: string, listener: () => void) => unknown;
}

export type MountFn = (
  el: HTMLElement,
  transport: WorkbenchTransport,
  options: MountOptions,
) => WorkbenchHandle;

const STYLE_ID = 'chapterwhale-workbench-styles';

export interface MountStats {
  mounts: number;
  unmounts: number;
  active: number;
  styleInjections: number;
}

export function createMountRegistry(mountFn: MountFn = mountWorkbench): {
  stats: MountStats;
  mount(el: HTMLElement, transport: WorkbenchTransport, options?: DshMountOptions): MountedWorkbench;
  entry(el: HTMLElement): MountedWorkbench | undefined;
} {
  const registry = new Map<HTMLElement, MountedWorkbench>();
  const stats: MountStats = { mounts: 0, unmounts: 0, active: 0, styleInjections: 0 };

  return {
    stats,
    mount(el, transport, options = {}) {
      const existing = registry.get(el);
      if (existing) {
        existing.refs += 1;
        return existing;
      }
      const handle = mountFn(el, transport, options);
      ensureWorkbenchStyles(options.cssHref ?? '', undefined, stats);
      stats.mounts += 1;
      stats.active += 1;
      options.onMounted?.(handle);

      const entry: MountedWorkbench = {
        refs: 1,
        handle,
        dispose(): void {
          if (entry.refs > 1) {
            entry.refs -= 1;
            return;
          }
          handle.unmount();
          registry.delete(el);
          stats.unmounts += 1;
          stats.active = Math.max(0, stats.active - 1);
        },
      };
      registry.set(el, entry);
      return entry;
    },
    entry(el) {
      return registry.get(el);
    },
  };
}

const defaultRegistry = createMountRegistry();

export const mountStats: MountStats = defaultRegistry.stats;

export function ensureWorkbenchStyles(
  href: string,
  doc: Document | undefined = typeof document === 'undefined' ? undefined : document,
  stats: MountStats = mountStats,
): void {
  if (!href || !doc) return;
  if (doc.getElementById(STYLE_ID)) return;
  const link = doc.createElement('link');
  link.id = STYLE_ID;
  link.rel = 'stylesheet';
  link.href = href;
  doc.head.appendChild(link);
  stats.styleInjections += 1;
}

/**
 * 幂等挂载：同一 el 第二次调用只增加引用计数，不会挂第二套 React 根。
 */
export function mountChapterWhale(
  el: HTMLElement,
  transport: WorkbenchTransport,
  options: DshMountOptions = {},
): MountedWorkbench {
  return defaultRegistry.mount(el, transport, options);
}

/**
 * Cordis 生命周期：ctx.effect 注册逆序释放；无 effect 时退回 dispose 事件。
 */
export function mountForContext(
  ctx: CordisLikeContext,
  el: HTMLElement,
  transport: WorkbenchTransport,
  options: DshMountOptions = {},
  registry: ReturnType<typeof createMountRegistry> = defaultRegistry,
): { dispose(): void } {
  let entry: MountedWorkbench | null = null;
  const setup = (): (() => void) => {
    entry = registry.mount(el, transport, options);
    return () => entry?.dispose();
  };
  if (typeof ctx.effect === 'function') {
    ctx.effect(setup);
  } else {
    entry = registry.mount(el, transport, options);
    ctx.on?.('dispose', () => entry?.dispose());
  }
  return {
    dispose(): void {
      entry?.dispose();
      entry = null;
    },
  };
}

export function mountedEntry(el: HTMLElement): MountedWorkbench | undefined {
  return defaultRegistry.entry(el);
}
