/** 运行/发布回执画布：步骤、状态与外部效果，区分已送审、预约、核验与待对账。 */
import React from 'react';
import type { RunReceiptResourceDTO } from '../types';
import { RUN_STATUS_LABEL } from '../labels';

export function RunReceiptCanvas({ resource }: { resource: RunReceiptResourceDTO }): React.ReactElement {
  return (
    <div className="wb-receipt">
      <p>
        <span className="wb-pill" data-status={resource.status}>
          {RUN_STATUS_LABEL[resource.status]}
        </span>
        <span className="wb-muted wb-small">运行 {resource.runId}</span>
      </p>
      <section aria-label="步骤">
        <h3>步骤</h3>
        <ol className="wb-steps">
          {resource.steps.map((step) => (
            <li key={step.stepId} data-step-status={step.status}>
              <span className="wb-step-tool">{step.toolId}</span>
              <span className="wb-muted">{step.summary}</span>
              <span className="wb-small">{step.status === 'completed' ? '完成' : step.status === 'failed' ? '失败' : '进行中'}</span>
            </li>
          ))}
        </ol>
      </section>
      <section aria-label="外部效果">
        <h3>外部效果</h3>
        {resource.effects.length === 0 ? <p className="wb-muted">本次没有外部写入。</p> : null}
        <ul className="wb-effects">
          {resource.effects.map((effect) => (
            <li key={effect.effectId} data-effect-state={effect.state}>
              <span>{effect.label}</span>
              <span className="wb-pill">{effect.state}</span>
              {effect.receiptRef ? <code>{effect.receiptRef}</code> : null}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
