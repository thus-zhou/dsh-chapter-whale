/** 章节画布：可恢复局部草稿、差异对照与引用选区。 */
import React, { useRef } from 'react';
import type { ChapterResourceDTO, CanvasTarget } from '../types';
import { canvasKey } from '../types';
import type { WorkbenchStore } from '../store';
import type { WorkbenchState } from '../reducer';

export function ChapterCanvas({
  resource,
  target,
  store,
  state,
}: {
  resource: ChapterResourceDTO;
  target: CanvasTarget;
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const draft = state.canvasDrafts[canvasKey(target)];
  const value = draft?.text ?? resource.content;
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  return (
    <div className="wb-chapter" data-chapter-id={resource.resourceId}>
      <div className="wb-chapter-meta">
        <span>{resource.title}</span>
        <span className="wb-muted wb-small">版本 {resource.versionId}</span>
      </div>
      {resource.diff ? (
        <section className="wb-diff" aria-label="正文差异">
          <h3>{resource.diff.summary}</h3>
          <div className="wb-diff-columns">
            <div>
              <h4>原文</h4>
              <pre>{resource.diff.base}</pre>
            </div>
            <div>
              <h4>候选稿</h4>
              <pre>{resource.diff.candidate}</pre>
            </div>
          </div>
        </section>
      ) : null}
      <label className="wb-chapter-editor">
        <span>正文（局部草稿）</span>
        <textarea
          ref={textareaRef}
          aria-label="章节正文"
          value={value}
          rows={16}
          onChange={(event) => store.editCanvas(event.target.value)}
        />
      </label>
      <div className="wb-card-actions">
        <button
          type="button"
          className="wb-btn wb-btn-small"
          data-action="quote-selection"
          onClick={() => {
            const textarea = textareaRef.current;
            if (!textarea) return;
            const start = textarea.selectionStart ?? 0;
            const end = textarea.selectionEnd ?? start;
            const selected = value.slice(start, end).trim();
            if (!selected) {
              store.notify('先在正文里选中一段文字。', 'warn');
              return;
            }
            store.setSelectedText(selected);
            document.getElementById('wb-composer-input')?.focus();
            store.notify('已引用选区，发送时会随本次命令带上。', 'success');
          }}
        >
          引用选区
        </button>
        <button
          type="button"
          className="wb-btn wb-btn-small wb-btn-primary"
          data-action="save-chapter"
          onClick={() => void store.saveCanvas()}
        >
          保存草稿
        </button>
      </div>
    </div>
  );
}
