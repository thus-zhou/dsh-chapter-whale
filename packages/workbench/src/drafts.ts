/**
 * 本地草稿只保存界面态：按 bookId 分表，切书不迁移、不覆盖另一本书。
 * 不写账本、不写策略，提交仍以 clientMessageId 由服务端去重。
 */
import type { LocalDraft } from './reducer';

export function draftKey(bookId: string): string {
  return `draft:${bookId}`;
}

export function updateDraft(draft: LocalDraft, patch: Partial<Omit<LocalDraft, 'bookId'>>): LocalDraft {
  return { ...draft, ...patch, bookId: draft.bookId, updatedAt: Date.now() };
}

export function attachmentFromFile(file: File, index: number): { ref: string; name: string; size: number } {
  return {
    ref: `file:${index}:${file.name}`,
    name: file.name,
    size: file.size,
  };
}

export function draftIsEmpty(draft: LocalDraft): boolean {
  return draft.text.trim() === '' && draft.attachments.length === 0 && draft.selectedText === '';
}

/** 会话投影里同一 clientMessageId 只应出现一次；用于断言与清理旧回包。 */
export function dedupeClientMessages<T extends { clientMessageId: string | null }>(messages: T[]): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const message of messages) {
    if (message.clientMessageId) {
      if (seen.has(message.clientMessageId)) continue;
      seen.add(message.clientMessageId);
    }
    result.push(message);
  }
  return result;
}
