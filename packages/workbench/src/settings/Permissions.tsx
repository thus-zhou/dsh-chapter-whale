/** 权限策略：查看已记住的授权范围、期限与撤销入口。 */
import React from 'react';
import type { GrantDTO } from '../types';
import type { WorkbenchStore } from '../store';
import type { WorkbenchState } from '../reducer';
import { RISK_LABEL, scopeText } from '../labels';

export function Permissions({
  store,
  state,
}: {
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const { grantsLoading, grantsError } = state.settings;
  const bookId = state.project.currentBookId;
  // 即使传输层回包迟到，也绝不把上一本书的授权渲染到当前书。
  const grants = state.settings.grants.filter(
    (grant) => !bookId || !grant.scope.bookId || grant.scope.bookId === bookId,
  );

  return (
    <div className="wb-permissions">
      <h3>已记住的授权</h3>
      <p className="wb-muted wb-small">
        撤销会立即阻止尚未提交的调用；在途写入转为核验。模型不能自行扩大或授予范围。
      </p>
      {grantsLoading ? (
        <p className="wb-muted" role="status">
          正在读取授权…
        </p>
      ) : null}
      {grantsError ? <p className="wb-error-text">{grantsError}</p> : null}
      {!grantsLoading && grants.length === 0 ? (
        <p className="wb-muted">当前作品没有持久授权。首次操作会发授权卡。</p>
      ) : null}
      <ul className="wb-grants">
        {grants.map((grant) => (
          <li
            key={grant.grantId}
            className="wb-grant"
            data-grant-id={grant.grantId}
            data-grant-tool={grant.toolPattern}
            data-revoked={grant.revokedAt ? 'true' : 'false'}
          >
            <div className="wb-grant-head">
              <code>{grant.toolPattern}</code>
              <span className="wb-pill">{RISK_LABEL[grant.riskCeiling]}</span>
              <span className="wb-pill">{grant.effect === 'allow' ? '允许' : '拒绝'}</span>
              {grant.revokedAt ? <span className="wb-pill wb-pill-revoked">已撤销</span> : null}
            </div>
            <p className="wb-small">{scopeText(grant.scope as unknown as Record<string, unknown>)}</p>
            <p className="wb-muted wb-small">
              主体 {grant.subject}
              {grant.expiresAt ? ` · 至 ${grant.expiresAt}` : ' · 长期有效'}
              {grant.usesRemaining !== null ? ` · 剩余 ${grant.usesRemaining} 次` : ''}
            </p>
            <button
              type="button"
              className="wb-btn wb-btn-small wb-btn-danger"
              data-action="revoke-grant"
              disabled={Boolean(grant.revokedAt) || state.settings.revokingGrantId === grant.grantId}
              onClick={() => store.requestRevoke(grant)}
            >
              {grant.revokedAt ? '已撤销' : '撤销'}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function grantLabel(grant: GrantDTO | undefined, fallback: string): string {
  return grant ? grant.toolPattern : fallback;
}
