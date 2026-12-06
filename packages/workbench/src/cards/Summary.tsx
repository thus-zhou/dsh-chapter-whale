/** 摘要卡：指标与“打开画布”，长结果不内联成整页。 */
import React from 'react';
import type { SummaryCardDTO } from '../types';
import type { WorkbenchStore } from '../store';

export function SummaryCard({ card, store }: { card: SummaryCardDTO; store: WorkbenchStore }): React.ReactElement {
  return (
    <section className="wb-card wb-card-summary" data-card="summary">
      <header className="wb-card-head">
        <h3>{card.title}</h3>
      </header>
      <dl className="wb-metrics">
        {card.metrics.map((metric) => (
          <div key={metric.label} className="wb-metric">
            <dt>{metric.label}</dt>
            <dd>{metric.value}</dd>
          </div>
        ))}
      </dl>
      {card.target ? (
        <div className="wb-card-actions">
          <button
            type="button"
            className="wb-btn wb-btn-small wb-btn-primary"
            data-action="open-canvas"
            onClick={() => store.openCanvas(card.target!)}
          >
            打开画布
          </button>
        </div>
      ) : null}
    </section>
  );
}
