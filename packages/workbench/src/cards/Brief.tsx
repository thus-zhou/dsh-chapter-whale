/** 简报卡：时间窗、样本量、证据与采纳；不覆盖作者当前稿。 */
import React from 'react';
import type { BriefCardDTO, MessageDTO } from '../types';
import type { WorkbenchStore } from '../store';
import { formatWindow } from '../labels';

export function BriefCard({
  card,
  store,
  message,
}: {
  card: BriefCardDTO;
  store: WorkbenchStore;
  message: MessageDTO;
}): React.ReactElement {
  const unread = message.status !== 'completed' || store.getState().unreadBriefs > 0;
  return (
    <section className="wb-card wb-card-brief" data-card="brief" data-brief-id={card.briefId}>
      <header className="wb-card-head">
        <h3>{card.title}</h3>
        {unread ? <span className="wb-pill wb-pill-unread">未读</span> : null}
      </header>
      <p className="wb-muted wb-small">
        {formatWindow(card.windowStart, card.windowEnd)} · 样本 {card.sampleSize} 条
      </p>
      <p className="wb-card-note">{card.summary}</p>
      <div className="wb-card-actions">
        <button
          type="button"
          className="wb-btn wb-btn-small"
          data-action="brief-evidence"
          onClick={() => {
            store.openCanvas(card.target);
            store.markBriefRead();
          }}
        >
          查看证据
        </button>
        <button
          type="button"
          className="wb-btn wb-btn-small wb-btn-primary"
          data-action="brief-adopt"
          onClick={() => {
            store.markBriefRead();
            void store.submitTurn(`采纳简报 ${card.briefId} 的建议，先给我一份可审阅的改动提案。`);
          }}
        >
          采纳建议
        </button>
      </div>
    </section>
  );
}
