/** 工作台根组件：唯一 OverlayHost、容器测宽、顶栏与三档布局。 */
import React, { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import type { WorkbenchStore } from './store';
import type { WorkbenchState } from './reducer';
import { announce, bindLiveRegion } from './accessibility';
import { Conversation } from './Conversation';
import { Composer } from './Composer';
import { CanvasHost } from './CanvasHost';
import { OverlayHost } from './OverlayHost';

export interface AppProps {
  store: WorkbenchStore;
}

function useWorkbench(store: WorkbenchStore): WorkbenchState {
  return useSyncExternalStore(store.subscribe, store.getState, store.getState);
}

export function App({ store }: AppProps): React.ReactElement {
  const state = useWorkbench(store);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const shellRef = useRef<HTMLDivElement | null>(null);
  const liveRef = useRef<HTMLDivElement | null>(null);
  const bootStarted = useRef(false);
  const overlay = state.overlays[state.overlays.length - 1] ?? null;
  const [creatingBook, setCreatingBook] = useState(false);
  const [newBookTitle, setNewBookTitle] = useState('');

  useEffect(() => {
    if (bootStarted.current) return;
    bootStarted.current = true;
    void store.bootstrap();
  }, [store]);

  useEffect(() => {
    bindLiveRegion(liveRef.current);
  }, []);

  useEffect(() => {
    const latest = state.notices[state.notices.length - 1];
    if (latest) announce(latest.text);
  }, [state.notices]);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return undefined;
    const measure = (): void => {
      const width = Math.round(root.getBoundingClientRect().width);
      if (width > 0) store.setLayout(width);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(root);
    return () => observer.disconnect();
  }, [store]);

  useEffect(() => {
    const shell = shellRef.current;
    if (!shell) return;
    if (overlay) {
      shell.setAttribute('inert', '');
      shell.setAttribute('aria-hidden', 'true');
    } else {
      shell.removeAttribute('inert');
      shell.removeAttribute('aria-hidden');
    }
  }, [overlay]);

  const { project, layout, canvas } = state;
  const mode = layout.mode;
  const mobileCanvas = mode === 'narrow' && canvas.mobileSubview;
  const chatVisible = mode === 'narrow' ? !mobileCanvas : !(mode === 'medium' && layout.slot === 'canvas');
  const canvasVisible =
    mode === 'wide' ? true : mode === 'medium' ? layout.slot === 'canvas' : canvas.mobileSubview;

  const bodyStyle = { '--wb-split': `${layout.split}%` } as React.CSSProperties;

  return (
    <div
      className="wb-root"
      ref={rootRef}
      data-layout={mode}
      data-width={layout.width}
      data-slot={layout.slot}
      data-mobile-canvas={mobileCanvas ? 'true' : 'false'}
      data-canvas-open={canvas.open ? 'true' : 'false'}
    >
      <div className="wb-shell" ref={shellRef}>
        <header className="wb-header">
          <div className="wb-brand" aria-label="码章鲸">
            <span className="wb-brand-mark" aria-hidden="true">鲸</span>
            <span className="wb-brand-name">码章鲸</span>
          </div>
          <label className="wb-book-select">
            <span className="wb-visually-hidden">当前作品</span>
            <select
              aria-label="当前作品"
              value={project.currentBookId ?? ''}
              onChange={(event) => {
                const next = event.target.value;
                if (next) void store.selectBook(next);
              }}
              disabled={project.books.length === 0}
            >
              {project.books.length === 0 ? <option value="">尚无作品</option> : null}
              {project.books.map((book) => (
                <option key={book.bookId} value={book.bookId}>
                  {book.title}
                </option>
              ))}
            </select>
          </label>
          {project.books.length === 0 ? (
            creatingBook ? (
              <form
                className="wb-new-book"
                onSubmit={(event) => {
                  event.preventDefault();
                  const title = newBookTitle.trim();
                  if (!title) return;
                  void store.createBook(title);
                  setCreatingBook(false);
                  setNewBookTitle('');
                }}
              >
                <input
                  autoFocus
                  aria-label="新作品名称"
                  data-testid="new-book-title"
                  placeholder="作品名"
                  value={newBookTitle}
                  onChange={(event) => setNewBookTitle(event.target.value)}
                />
                <button type="submit" className="wb-btn wb-btn-small" data-testid="create-book-submit">
                  创建
                </button>
              </form>
            ) : (
              <button
                type="button"
                className="wb-btn wb-btn-small"
                data-testid="create-first-book"
                onClick={() => setCreatingBook(true)}
              >
                新建作品
              </button>
            )
          ) : null}
          {state.unreadBriefs > 0 ? (
            <span className="wb-badge" data-testid="unread-briefs">
              {`${state.unreadBriefs} 条未读简报`}
            </span>
          ) : null}
          <div className="wb-header-spacer" />
          {canvas.deferred ? (
            <button
              type="button"
              className="wb-btn wb-btn-small"
              data-action="take-deferred"
              onClick={() => store.takeDeferredCanvas()}
            >
              查看新结果
            </button>
          ) : null}
          {mode === 'medium' ? (
            <div className="wb-segmented" role="group" aria-label="对话与画布切换">
              <button
                type="button"
                className="wb-btn wb-btn-small"
                data-action="slot-chat"
                aria-pressed={layout.slot === 'chat'}
                onClick={() => store.setSlot('chat')}
              >
                对话
              </button>
              <button
                type="button"
                className="wb-btn wb-btn-small"
                data-action="slot-canvas"
                aria-pressed={layout.slot === 'canvas'}
                onClick={() => store.setSlot('canvas')}
              >
                画布
              </button>
            </div>
          ) : null}
          {mode === 'narrow' ? (
            <button
              type="button"
              className="wb-btn wb-btn-small"
              data-action={mobileCanvas ? 'canvas-back' : 'open-canvas-panel'}
              onClick={() => (mobileCanvas ? store.mobileBack() : store.setSlot('canvas'))}
            >
              {mobileCanvas ? '返回对话' : '画布'}
            </button>
          ) : null}
          <button
            type="button"
            className="wb-btn wb-btn-small wb-settings-button"
            data-action="open-settings"
            aria-haspopup="dialog"
            onClick={() => store.openSettings('models')}
          >
            设置
          </button>
        </header>

        <div className="wb-body" style={bodyStyle}>
          <section className="wb-chat" aria-label="对话" hidden={!chatVisible}>
            <Conversation store={store} state={state} />
          </section>
          {mode === 'wide' ? (
            <div
              className="wb-splitter"
              role="separator"
              aria-orientation="vertical"
              aria-label="调整对话与画布宽度"
              aria-valuemin={30}
              aria-valuemax={70}
              aria-valuenow={Math.round(layout.split)}
              tabIndex={0}
              onKeyDown={(event) => {
                if (event.key === 'ArrowLeft') {
                  event.preventDefault();
                  store.setSplit(layout.split - 2);
                } else if (event.key === 'ArrowRight') {
                  event.preventDefault();
                  store.setSplit(layout.split + 2);
                }
              }}
              onPointerDown={(event) => {
                event.preventDefault();
                const body = (event.currentTarget as HTMLElement).parentElement;
                if (!body) return;
                const move = (moveEvent: PointerEvent): void => {
                  const rect = body.getBoundingClientRect();
                  if (rect.width <= 0) return;
                  const raw = ((moveEvent.clientX - rect.left) / rect.width) * 100;
                  const min = (360 / rect.width) * 100;
                  const max = 100 - (420 / rect.width) * 100;
                  store.setSplit(Math.max(min, Math.min(max, raw)));
                };
                const up = (): void => {
                  window.removeEventListener('pointermove', move);
                  window.removeEventListener('pointerup', up);
                };
                window.addEventListener('pointermove', move);
                window.addEventListener('pointerup', up);
              }}
            />
          ) : null}
          <section className="wb-canvas" aria-label="画布" hidden={!canvasVisible}>
            <CanvasHost store={store} state={state} />
          </section>
          {!mobileCanvas ? <Composer store={store} state={state} /> : null}
        </div>
      </div>

      <OverlayHost store={store} state={state} overlay={overlay} />
      <div className="wb-live" ref={liveRef} role="status" aria-live="polite" aria-atomic="true" />
      {state.notices.length > 0 ? (
        <div className="wb-notices" aria-label="提示">
          {state.notices.map((notice) => (
            <div key={notice.id} className="wb-notice" data-tone={notice.tone}>
              <span>{notice.text}</span>
              <button
                type="button"
                className="wb-btn wb-btn-icon"
                aria-label="关闭提示"
                onClick={() => store.dispatch({ type: 'NOTICE_CLEAR', id: notice.id })}
              >
                ×
              </button>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
