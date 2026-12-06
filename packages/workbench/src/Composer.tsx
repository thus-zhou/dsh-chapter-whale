/** 输入区：文本、附件与画布选区；Enter 发送，IME 组合期间不拦截。 */
import React, { useRef } from 'react';
import type { WorkbenchStore } from './store';
import type { WorkbenchState } from './reducer';
import { attachmentFromFile } from './drafts';

export function Composer({
  store,
  state,
}: {
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const bookId = state.project.currentBookId;
  const draft = bookId ? state.drafts[bookId] : undefined;
  const text = draft?.text ?? '';
  const fileRef = useRef<HTMLInputElement | null>(null);
  const textRef = useRef<HTMLTextAreaElement | null>(null);
  const disabled = !bookId || state.project.sessionId === null;

  return (
    <form
      className="wb-composer"
      data-testid="composer"
      data-draft-book={bookId ?? ''}
      onSubmit={(event) => {
        event.preventDefault();
        void store.submitTurn();
      }}
    >
      {draft && draft.selectedText ? (
        <div className="wb-selection-chip" data-testid="selection-chip">
          <span>引用选区：{draft.selectedText.slice(0, 60)}</span>
          <button
            type="button"
            className="wb-btn wb-btn-icon"
            aria-label="移除引用选区"
            onClick={() => store.setSelectedText('')}
          >
            ×
          </button>
        </div>
      ) : null}
      {draft && draft.attachments.length > 0 ? (
        <ul className="wb-attachments" aria-label="附件">
          {draft.attachments.map((attachment) => (
            <li key={attachment.ref}>
              <span>{attachment.name}</span>
              <button
                type="button"
                className="wb-btn wb-btn-icon"
                aria-label={`移除附件 ${attachment.name}`}
                onClick={() =>
                  store.setAttachments(draft.attachments.filter((item) => item.ref !== attachment.ref))
                }
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="wb-composer-row">
        <textarea
          id="wb-composer-input"
          ref={textRef}
          className="wb-composer-input"
          aria-label="消息输入"
          placeholder="写下去，或输入一句指令…"
          rows={2}
          value={text}
          disabled={disabled}
          onChange={(event) => store.setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey) return;
            if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
            event.preventDefault();
            void store.submitTurn();
          }}
        />
        <div className="wb-composer-side">
          <input
            ref={fileRef}
            type="file"
            multiple
            className="wb-visually-hidden"
            aria-label="添加附件"
            tabIndex={-1}
            onChange={(event) => {
              const files = Array.from(event.target.files ?? []);
              if (files.length === 0 || !bookId) return;
              const base = state.drafts[bookId]?.attachments ?? [];
              store.setAttachments([
                ...base,
                ...files.map((file, index) => attachmentFromFile(file, base.length + index)),
              ]);
              event.target.value = '';
            }}
          />
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="attach"
            disabled={disabled}
            onClick={() => fileRef.current?.click()}
          >
            附件
          </button>
          <button
            type="submit"
            className="wb-btn wb-btn-primary"
            data-action="send"
            disabled={disabled || text.trim() === ''}
          >
            发送
          </button>
        </div>
      </div>
      <p className="wb-composer-hint">Enter 发送，Shift+Enter 换行；附件只保存引用，不上传正文。</p>
    </form>
  );
}
