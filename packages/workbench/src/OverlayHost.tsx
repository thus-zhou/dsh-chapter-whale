/** 唯一 OverlayHost：同一时间只绘制一个模态，Esc 逐层关闭、焦点锁与焦点归还。 */
import React, { useEffect, useRef } from 'react';
import type { WorkbenchStore } from './store';
import type { OverlayState, WorkbenchState } from './reducer';
import { announce, createFocusTrap, focusFirst, focusableWithin } from './accessibility';
import { ModelsPricing } from './settings/ModelsPricing';
import { Permissions } from './settings/Permissions';

export function OverlayHost({
  store,
  state,
  overlay,
}: {
  store: WorkbenchStore;
  state: WorkbenchState;
  overlay: OverlayState | null;
}): React.ReactElement {
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const focusStack = useRef<HTMLElement[]>([]);
  const lastFocused = useRef<HTMLElement | null>(null);
  const depthRef = useRef(0);
  const depth = state.overlays.length;

  useEffect(() => {
    if (depth > depthRef.current) {
      const active = document.activeElement;
      const candidate =
        active instanceof HTMLElement && active !== document.body
          ? active
          : lastFocused.current;
      if (candidate) focusStack.current.push(candidate);
      if (dialogRef.current) {
        focusFirst(dialogRef.current);
        announce(
          overlay?.kind === 'settings'
            ? '设置已打开'
            : overlay?.kind === 'revoke-confirm'
              ? '撤销确认已打开'
              : '确认对话框已打开',
        );
      }
    } else if (depth < depthRef.current) {
      const previous = focusStack.current.pop();
      // 父组件的 inert 清理在子 effect 之后执行；延后一帧再归还焦点，
      // 否则浏览器会拒绝聚焦仍在 inert 子树里的按钮。
      window.setTimeout(() => {
        const action = previous?.getAttribute('data-action') ?? null;
        let target: HTMLElement | null = previous && previous.isConnected ? previous : null;
        if (!target && action && dialogRef.current) {
          target = dialogRef.current.querySelector<HTMLElement>(`[data-action="${action}"]`);
        }
        if (!target && dialogRef.current) {
          target = focusableWithin(dialogRef.current)[0] ?? null;
        }
        target?.focus();
      }, 0);
    }
    depthRef.current = depth;
  }, [depth, overlay]);

  useEffect(() => {
    if (!overlay) return undefined;
    const focusHandler = (event: FocusEvent): void => {
      if (event.target instanceof HTMLElement && dialogRef.current?.contains(event.target)) {
        lastFocused.current = event.target;
      }
    };
    document.addEventListener('focusin', focusHandler);
    const handler = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        store.closeOverlay();
        return;
      }
      if (event.key === 'Tab' && dialogRef.current) {
        createFocusTrap(dialogRef.current).onKeyDown(event);
      }
    };
    document.addEventListener('keydown', handler, true);
    return () => {
      document.removeEventListener('keydown', handler, true);
      document.removeEventListener('focusin', focusHandler);
    };
  }, [overlay, store]);

  return (
    <div className="wb-overlay-host" data-overlay-host>
      {overlay ? (
        <div
          className="wb-overlay-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) store.closeOverlay();
          }}
        >
          <div
            className="wb-overlay"
            role="dialog"
            aria-modal="true"
            aria-labelledby="wb-overlay-title"
            ref={dialogRef}
            data-overlay-kind={overlay.kind}
          >
            {overlay.kind === 'settings' ? (
              <SettingsDialog store={store} state={state} tab={overlay.tab} />
            ) : overlay.kind === 'revoke-confirm' ? (
              <div className="wb-dialog wb-dialog-small">
                <h2 id="wb-overlay-title">撤销授权</h2>
                <p>
                  确定撤销 <code>{overlay.grantLabel}</code>？撤销后未提交的调用会被阻止，在途写入转为核验。
                </p>
                <div className="wb-card-actions">
                  <button type="button" className="wb-btn" data-action="cancel-revoke" onClick={() => store.closeOverlay()}>
                    取消
                  </button>
                  <button
                    type="button"
                    className="wb-btn wb-btn-danger"
                    data-action="confirm-revoke"
                    data-autofocus
                    onClick={() => void store.confirmRevoke(overlay.grantId)}
                  >
                    确认撤销
                  </button>
                </div>
              </div>
            ) : overlay.kind === 'canvas-open-confirm' ? (
              <div className="wb-dialog wb-dialog-small">
                <h2 id="wb-overlay-title">当前画布有未保存修改</h2>
                <p>打开新结果会离开当前编辑位置。可以先继续编辑，或放弃修改并打开新结果。</p>
                <div className="wb-card-actions">
                  <button type="button" className="wb-btn" data-autofocus onClick={() => store.closeOverlay()}>
                    继续编辑
                  </button>
                  <button
                    type="button"
                    className="wb-btn wb-btn-danger"
                    data-action="discard-and-open"
                    onClick={() => store.confirmCanvasOpen(overlay.target)}
                  >
                    放弃并打开
                  </button>
                </div>
              </div>
            ) : overlay.kind === 'book-switch-confirm' ? (
              <div className="wb-dialog wb-dialog-small">
                <h2 id="wb-overlay-title">切换作品会丢弃未保存的画布修改</h2>
                <p>当前章节草稿还没有保存。留在本作品继续编辑，或放弃修改并切换到另一本书。</p>
                <div className="wb-card-actions">
                  <button type="button" className="wb-btn" data-action="cancel-book-switch" data-autofocus onClick={() => store.closeOverlay()}>
                    继续编辑
                  </button>
                  <button
                    type="button"
                    className="wb-btn wb-btn-danger"
                    data-action="confirm-book-switch"
                    onClick={() => void store.confirmBookSwitch(overlay.bookId)}
                  >
                    放弃并切换
                  </button>
                </div>
              </div>
            ) : (
              <div className="wb-dialog wb-dialog-small">
                <h2 id="wb-overlay-title">关闭画布？</h2>
                <p>当前章节草稿还没有保存。关闭后草稿仍保留在本机，重新打开可继续。</p>
                <div className="wb-card-actions">
                  <button type="button" className="wb-btn" data-autofocus onClick={() => store.closeOverlay()}>
                    继续编辑
                  </button>
                  <button type="button" className="wb-btn wb-btn-danger" data-action="discard-canvas" onClick={() => store.forceCloseCanvas()}>
                    关闭画布
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function SettingsDialog({
  store,
  state,
  tab,
}: {
  store: WorkbenchStore;
  state: WorkbenchState;
  tab: 'models' | 'permissions';
}): React.ReactElement {
  return (
    <div className="wb-dialog wb-settings-dialog">
      <header className="wb-dialog-head">
        <h2 id="wb-overlay-title">设置</h2>
        <button
          type="button"
          className="wb-btn wb-btn-icon"
          aria-label="关闭设置"
          data-action="close-settings"
          onClick={() => store.closeOverlay()}
        >
          ×
        </button>
      </header>
      <div className="wb-tabs" role="tablist" aria-label="设置分类">
        <button
          type="button"
          role="tab"
          id="wb-tab-models"
          aria-selected={tab === 'models'}
          aria-controls="wb-panel-models"
          data-tab="models"
          data-autofocus
          className="wb-btn"
          onClick={() => store.setSettingsTab('models')}
        >
          模型与成本
        </button>
        <button
          type="button"
          role="tab"
          id="wb-tab-permissions"
          aria-selected={tab === 'permissions'}
          aria-controls="wb-panel-permissions"
          data-tab="permissions"
          className="wb-btn"
          onClick={() => store.setSettingsTab('permissions')}
        >
          权限策略
        </button>
      </div>
      <div
        className="wb-settings-body"
        role="tabpanel"
        id={tab === 'models' ? 'wb-panel-models' : 'wb-panel-permissions'}
        aria-labelledby={tab === 'models' ? 'wb-tab-models' : 'wb-tab-permissions'}
      >
        {tab === 'models' ? <ModelsPricing store={store} state={state} /> : <Permissions store={store} state={state} />}
      </div>
    </div>
  );
}
