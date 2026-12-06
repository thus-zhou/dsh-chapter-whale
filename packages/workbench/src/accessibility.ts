/**
 * 可访问性工具：焦点陷阱、焦点还原、读屏通知与 reduced-motion 检测。
 * 所有弹层共用同一套实现，避免每个模态各自处理 Esc 与焦点。
 */

export const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[contenteditable="true"]',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

export function focusableWithin(container: HTMLElement): HTMLElement[] {
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
    (element) => element.offsetParent !== null || element === document.activeElement,
  );
}

export interface FocusTrapHandlers {
  onKeyDown(event: KeyboardEvent): void;
}

/**
 * 在容器内循环 Tab，Shift+Tab 从首项回末项。
 * 返回的事件处理器由 OverlayHost 绑定在 document 上。
 */
export function createFocusTrap(container: HTMLElement): FocusTrapHandlers {
  return {
    onKeyDown(event: KeyboardEvent): void {
      if (event.key !== 'Tab') return;
      const items = focusableWithin(container);
      if (items.length === 0) {
        event.preventDefault();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      if (!first || !last) return;
      const active = document.activeElement as HTMLElement | null;
      if (event.shiftKey) {
        if (active === first || !container.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !container.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    },
  };
}

export function focusFirst(container: HTMLElement): void {
  const target =
    container.querySelector<HTMLElement>('[data-autofocus]') ??
    focusableWithin(container)[0] ??
    container;
  if (target === container) {
    container.setAttribute('tabindex', '-1');
  }
  target.focus({ preventScroll: false });
}

let liveRegion: HTMLElement | null = null;

export function bindLiveRegion(element: HTMLElement | null): void {
  liveRegion = element;
}

export function announce(message: string): void {
  if (!liveRegion) return;
  liveRegion.textContent = '';
  // 同一文本重复播报需要清空后重新写入，避免读屏合并。
  window.setTimeout(() => {
    if (liveRegion) liveRegion.textContent = message;
  }, 30);
}

export function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}
