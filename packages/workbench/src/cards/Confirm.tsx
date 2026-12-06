/** 确认卡：说明改动、前后值与差异入口；关闭只是折叠卡片。 */
import React, { useState } from 'react';
import type { ConfirmCardDTO } from '../types';
import type { WorkbenchStore } from '../store';

export function ConfirmCard({ card, store }: { card: ConfirmCardDTO; store: WorkbenchStore }): React.ReactElement {
  const [dismissed, setDismissed] = useState(false);
  if (dismissed) {
    return (
      <section className="wb-card wb-card-collapsed" data-card="confirm">
        <p className="wb-muted">改动确认卡已折叠。</p>
        <button type="button" className="wb-btn wb-btn-small" onClick={() => setDismissed(false)}>
          展开
        </button>
      </section>
    );
  }
  return (
    <section className="wb-card wb-card-confirm" data-card="confirm">
      <header className="wb-card-head">
        <h3>请确认改动</h3>
      </header>
      <p className="wb-card-title">{card.summary}</p>
      <ul className="wb-changes">
        {card.changes.map((change) => (
          <li key={change.label}>
            <span className="wb-change-label">{change.label}</span>
            <span className="wb-change-before">{change.before}</span>
            <span aria-hidden="true">→</span>
            <span className="wb-change-after">{change.after}</span>
          </li>
        ))}
      </ul>
      <div className="wb-card-actions">
        {card.target ? (
          <button
            type="button"
            className="wb-btn wb-btn-small wb-btn-primary"
            data-action="open-diff"
            onClick={() => store.openCanvas(card.target!)}
          >
            查看差异
          </button>
        ) : null}
        <button type="button" className="wb-btn wb-btn-small" data-action="dismiss-confirm" onClick={() => setDismissed(true)}>
          已了解
        </button>
      </div>
    </section>
  );
}
