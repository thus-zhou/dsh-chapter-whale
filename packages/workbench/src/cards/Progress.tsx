/** 进度卡：当前书、章、阶段、最近结果与暂停/改令/取消。 */
import React, { useState } from 'react';
import type { ProgressCardDTO } from '../types';
import type { WorkbenchStore } from '../store';
import type { WorkbenchState } from '../reducer';
import { RUN_STATUS_LABEL } from '../labels';

export function ProgressCard({
  card,
  store,
  state,
}: {
  card: ProgressCardDTO;
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const [amendOpen, setAmendOpen] = useState(false);
  const [amendment, setAmendment] = useState('');
  const run = state.activeRun.run?.runId === card.runId ? state.activeRun.run : null;
  const status = run?.status ?? card.status;
  const busy = state.controllingRun;

  return (
    <section className="wb-card wb-card-progress" data-card="progress" data-run-id={card.runId}>
      <header className="wb-card-head">
        <h3>任务进度</h3>
        <span className="wb-pill" data-status={status}>
          {RUN_STATUS_LABEL[status]}
        </span>
      </header>
      <dl className="wb-kv">
        <dt>作品</dt>
        <dd>{card.bookTitle}</dd>
        {card.chapterLabel ? (
          <>
            <dt>章节</dt>
            <dd>{card.chapterLabel}</dd>
          </>
        ) : null}
        <dt>阶段</dt>
        <dd>{run?.phase ?? card.stage}</dd>
      </dl>
      {card.recentResult ? <p className="wb-card-note">{card.recentResult}</p> : null}
      <div className="wb-card-actions">
        {status === 'running' && card.cancellable ? (
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="pause-run"
            disabled={busy}
            onClick={() => void store.controlRun('pause')}
          >
            暂停
          </button>
        ) : null}
        {status === 'paused' ? (
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="resume-run"
            disabled={busy}
            onClick={() => void store.controlRun('resume')}
          >
            继续
          </button>
        ) : null}
        {card.cancellable && status !== 'completed' && status !== 'cancelled' ? (
          <button
            type="button"
            className="wb-btn wb-btn-small wb-btn-danger"
            data-action="cancel-run"
            disabled={busy}
            onClick={() => void store.controlRun('cancel')}
          >
            取消
          </button>
        ) : null}
        {card.amendable && status !== 'completed' && status !== 'cancelled' ? (
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="amend-run"
            aria-expanded={amendOpen}
            onClick={() => setAmendOpen((value) => !value)}
          >
            改令
          </button>
        ) : null}
      </div>
      {amendOpen ? (
        <form
          className="wb-inline-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (!amendment.trim()) return;
            void store.controlRun('amend', amendment.trim());
            setAmendment('');
            setAmendOpen(false);
          }}
        >
          <label>
            <span>新的指令</span>
            <input
              value={amendment}
              onChange={(event) => setAmendment(event.target.value)}
              placeholder="例如：先改第二段，保留线索"
              data-field="amendment"
            />
          </label>
          <button type="submit" className="wb-btn wb-btn-small wb-btn-primary" disabled={busy}>
            提交改令
          </button>
        </form>
      ) : null}
    </section>
  );
}
