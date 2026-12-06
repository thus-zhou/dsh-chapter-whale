/** 配置回执卡：前后值、通道、费用与保存/补算/仍缺计数。 */
import React from 'react';
import type { ConfigReceiptCardDTO } from '../types';
import type { WorkbenchStore } from '../store';

export function ConfigReceiptCard({
  card,
  store,
}: {
  card: ConfigReceiptCardDTO;
  store: WorkbenchStore;
}): React.ReactElement {
  return (
    <section className="wb-card wb-card-receipt" data-card="config_receipt">
      <header className="wb-card-head">
        <h3>配置回执</h3>
        <span className="wb-pill">{card.channel}</span>
      </header>
      <dl className="wb-kv">
        <dt>修改前</dt>
        <dd>{card.before}</dd>
        <dt>修改后</dt>
        <dd>{card.after}</dd>
        <dt>费用</dt>
        <dd>{card.cost ?? '本次未产生模型调用'}</dd>
      </dl>
      <p className="wb-card-note" data-receipt-counts="config">
        {`已保存 ${card.saved} 条；补算 ${card.backfilled} 条；仍缺 ${card.missing} 条`}
      </p>
      {card.failures.length > 0 ? (
        <ul className="wb-failures">
          {card.failures.map((failure) => (
            <li key={failure.modelId}>
              {failure.modelId}：{failure.reason}
            </li>
          ))}
        </ul>
      ) : null}
      {card.missing > 0 ? (
        <div className="wb-card-actions">
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="go-pricing"
            onClick={() => store.openSettings('models')}
          >
            去补价目
          </button>
        </div>
      ) : null}
    </section>
  );
}
