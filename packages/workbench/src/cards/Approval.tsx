/** 授权卡：操作、范围、目的地、预算与三种作者决定。 */
import React from 'react';
import type { ApprovalCardDTO } from '../types';
import type { WorkbenchStore } from '../store';
import type { WorkbenchState } from '../reducer';
import { DECISION_LABEL, RISK_LABEL } from '../labels';

export function ApprovalCard({
  card,
  store,
  state,
}: {
  card: ApprovalCardDTO;
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const live = state.approvals[card.approvalId];
  const status = live?.status ?? card.status;
  const decision = live?.decision ?? card.decision;
  const busy = state.approvingApprovalId === card.approvalId;
  const pending = status === 'pending';

  return (
    <section className="wb-card wb-card-approval" data-card="approval" data-approval-id={card.approvalId}
             role="alert" aria-live="assertive">
      <header className="wb-card-head">
        <h3>需要你的授权</h3>
        <span className="wb-pill wb-pill-risk">{RISK_LABEL[card.risk]}</span>
      </header>
      <p className="wb-card-title">{card.operation}</p>
      {card.preview && card.preview !== card.operation ? (
        <pre className="wb-card-preview" data-approval-preview>{card.preview}</pre>
      ) : null}
      <dl className="wb-kv">
        <dt>范围</dt>
        <dd>{card.scope}</dd>
        <dt>发往</dt>
        <dd>{card.destination}</dd>
        <dt>预算</dt>
        <dd>{card.budget ?? '本次无额外费用'}</dd>
      </dl>
      {pending ? (
        <div className="wb-card-actions">
          <button
            type="button"
            className="wb-btn wb-btn-small wb-btn-primary"
            data-action="approve-once"
            disabled={busy}
            onClick={() => void store.decideApproval(card.approvalId, 'approve_once', 'once')}
          >
            仅本次允许
          </button>
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="approve-always"
            disabled={busy}
            onClick={() => void store.decideApproval(card.approvalId, 'approve_always', 'book')}
          >
            此作品以后允许
          </button>
          <button
            type="button"
            className="wb-btn wb-btn-small wb-btn-danger"
            data-action="deny"
            disabled={busy}
            onClick={() => void store.decideApproval(card.approvalId, 'deny', 'once')}
          >
            拒绝
          </button>
        </div>
      ) : (
        <p className="wb-card-note" data-approval-status="resolved">
          {decision ? DECISION_LABEL[decision] : '已处理'}
        </p>
      )}
      {card.expiresAt ? <p className="wb-muted wb-small">有效期至 {card.expiresAt}</p> : null}
    </section>
  );
}
