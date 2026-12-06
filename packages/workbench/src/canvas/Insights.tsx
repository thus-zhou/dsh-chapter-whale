/** 洞察画布：评论/榜单简报、时间窗、样本量与证据原文。 */
import React from 'react';
import type { InsightsResourceDTO } from '../types';
import type { WorkbenchStore } from '../store';
import { formatWindow } from '../labels';

export function InsightsCanvas({
  resource,
  store,
}: {
  resource: InsightsResourceDTO;
  store: WorkbenchStore;
}): React.ReactElement {
  return (
    <div className="wb-insights">
      <header className="wb-insights-head">
        <h3>{resource.title}</h3>
        <p className="wb-muted wb-small">
          {formatWindow(resource.windowStart, resource.windowEnd)} · 样本 {resource.sampleSize} 条
        </p>
      </header>
      {resource.briefs.map((brief) => (
        <article key={brief.briefId} className="wb-brief" data-brief-id={brief.briefId}>
          <h4>{brief.title}</h4>
          <p className="wb-card-note">{brief.summary}</p>
          <ul className="wb-evidence">
            {brief.evidence.map((item) => (
              <li key={item.evidenceId} data-evidence-id={item.evidenceId}>
                <span className="wb-pill">{item.label}</span>
                <blockquote>{item.excerpt}</blockquote>
                <cite>{item.sourceRef}</cite>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="adopt-brief"
            onClick={() => void store.submitTurn(`采纳简报 ${brief.briefId}，先给我一份可审阅的改纲提案。`)}
          >
            采纳为改纲提案
          </button>
        </article>
      ))}
    </div>
  );
}
