/** 成本画布：按书、章、日期、分组查看分币种口径，不把估算与实扣相加。 */
import React, { useEffect, useState } from 'react';
import type { WorkbenchStore } from '../store';
import type { WorkbenchState } from '../reducer';
import type { CostQuery } from '../types';

export function CostCanvas({
  store,
  state,
}: {
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const { costs, costsLoading, costsError, costQuery } = state.settings;
  const [groupBy, setGroupBy] = useState<CostQuery['groupBy']>(costQuery.groupBy);
  const [chapterId, setChapterId] = useState(costQuery.chapterId ?? '');
  const [from, setFrom] = useState(costQuery.from ?? '');
  const [to, setTo] = useState(costQuery.to ?? '');

  useEffect(() => {
    void store.loadCosts();
    // 只在画布首次挂载时取默认报表，筛选由按钮触发。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refresh = (): void => {
    void store.loadCosts({
      groupBy,
      ...(chapterId ? { chapterId } : {}),
      ...(from ? { from } : {}),
      ...(to ? { to } : {}),
    });
  };

  return (
    <div className="wb-cost">
      <form
        className="wb-cost-filters"
        aria-label="成本筛选"
        onSubmit={(event) => {
          event.preventDefault();
          refresh();
        }}
      >
        <label>
          <span>分组</span>
          <select
            value={groupBy}
            aria-label="成本分组"
            onChange={(event) => setGroupBy(event.target.value as CostQuery['groupBy'])}
          >
            <option value="chapter">按章节</option>
            <option value="book">按作品</option>
            <option value="day">按日期</option>
            <option value="model">按模型</option>
            <option value="scene">按场景</option>
          </select>
        </label>
        <label>
          <span>章节</span>
          <input value={chapterId} onChange={(event) => setChapterId(event.target.value)} placeholder="可选" aria-label="章节筛选" />
        </label>
        <label>
          <span>开始</span>
          <input type="date" value={from} onChange={(event) => setFrom(event.target.value)} aria-label="开始日期" />
        </label>
        <label>
          <span>结束</span>
          <input type="date" value={to} onChange={(event) => setTo(event.target.value)} aria-label="结束日期" />
        </label>
        <button type="submit" className="wb-btn wb-btn-small wb-btn-primary" data-action="refresh-costs">
          刷新
        </button>
      </form>

      {costsLoading ? (
        <p className="wb-muted" role="status">
          正在读取账本…
        </p>
      ) : null}
      {costsError ? <p className="wb-error-text">{costsError}</p> : null}

      {costs ? (
        <>
          <section className="wb-cost-totals" aria-label="合计">
            <h3>分币种合计</h3>
            {costs.totals.length === 0 ? <p className="wb-muted">所选范围没有计费记录。</p> : null}
            <div className="wb-cost-currency-grid">
              {costs.totals.map((total) => (
                <article key={`${total.key}-${total.currency}`} className="wb-currency" data-currency={total.currency}>
                  <h4>{total.currency}</h4>
                  <dl className="wb-kv">
                    <dt>已实扣</dt>
                    <dd>{total.billed}</dd>
                    <dt>按价目计算</dt>
                    <dd>{total.rated}</dd>
                    <dt>估算</dt>
                    <dd>{total.estimated}</dd>
                    <dt>未知笔数</dt>
                    <dd data-unknown-count={total.unknownCount}>{total.unknownCount}</dd>
                  </dl>
                </article>
              ))}
            </div>
          </section>
          <section aria-label="分组明细">
            <h3>按{costs.groupBy === 'chapter' ? '章节' : costs.groupBy === 'book' ? '作品' : costs.groupBy === 'day' ? '日期' : costs.groupBy === 'model' ? '模型' : '场景'}分组</h3>
            <table className="wb-table">
              <thead>
                <tr>
                  <th scope="col">分组</th>
                  <th scope="col">币种</th>
                  <th scope="col">已实扣</th>
                  <th scope="col">按价目</th>
                  <th scope="col">估算</th>
                  <th scope="col">未知</th>
                </tr>
              </thead>
              <tbody>
                {costs.groups.map((group) => (
                  <tr key={`${group.key}-${group.currency}`}>
                    <th scope="row">{group.label}</th>
                    <td>{group.currency}</td>
                    <td>{group.billed}</td>
                    <td>{group.rated}</td>
                    <td>{group.estimated}</td>
                    <td>{group.unknownCount}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      ) : null}
    </div>
  );
}
