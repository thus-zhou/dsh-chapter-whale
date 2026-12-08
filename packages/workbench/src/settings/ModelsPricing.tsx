/** 模型与成本设置：为没有历史价目的模型手动新增单价，回执给出保存/补算/仍缺计数。 */
import React, { useState } from 'react';
import type { Currency } from '../types';
import type { WorkbenchStore } from '../store';
import type { WorkbenchState } from '../reducer';

const DECIMAL = /^(0|[1-9][0-9]*)(\.[0-9]{1,12})?$/;

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function PriceRow({
  providerId,
  providerLabel,
  modelId,
  modelLabel,
  store,
  saving,
  expectedRev,
}: {
  providerId: string;
  providerLabel: string;
  modelId: string;
  modelLabel: string;
  store: WorkbenchStore;
  saving: boolean;
  expectedRev: number;
}): React.ReactElement {
  const [currency, setCurrency] = useState<Currency>('CNY');
  const [input, setInput] = useState('');
  const [output, setOutput] = useState('');
  const [cacheRead, setCacheRead] = useState('');
  const [cacheWrite, setCacheWrite] = useState('');
  const [reasoning, setReasoning] = useState('');
  const [effective, setEffective] = useState(today());
  const [localError, setLocalError] = useState<string | null>(null);

  const save = (): void => {
    if (!DECIMAL.test(input) || !DECIMAL.test(output)) {
      setLocalError('输入与输出单价必须是十进制字符串，例如 2 或 8.5。');
      return;
    }
    for (const value of [cacheRead, cacheWrite, reasoning]) {
      if (value !== '' && !DECIMAL.test(value)) {
        setLocalError('缓存与推理单价留空表示未知，填写时必须是十进制字符串。');
        return;
      }
    }
    setLocalError(null);
    void store.savePrice(providerId, {
      modelId,
      expectedRev,
      effectiveFromUtc: `${effective}T00:00:00Z`,
      currency,
      input,
      output,
      cacheRead: cacheRead === '' ? null : cacheRead,
      cacheWrite: cacheWrite === '' ? null : cacheWrite,
      reasoning: reasoning === '' ? null : reasoning,
      inheritInputFor: [],
    });
  };

  return (
    <form
      className="wb-price-row"
      data-price-model={modelId}
      data-provider-id={providerId}
      aria-label={`为 ${modelLabel} 新增价目`}
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <div className="wb-price-head">
        <div className="wb-price-ident">
          <strong>{providerLabel}</strong>
          <span className="wb-muted wb-small">{modelLabel}</span>
        </div>
        <code className="wb-price-model-code">{modelId}</code>
      </div>
      <div className="wb-price-grid">
        <label className="wb-price-field">
          <span>币种</span>
          <select value={currency} onChange={(event) => setCurrency(event.target.value as Currency)} data-field="currency">
            <option value="CNY">CNY</option>
            <option value="USD">USD</option>
          </select>
        </label>
        <label className="wb-price-field">
          <span>输入 / 百万</span>
          <input inputMode="decimal" placeholder="例如 2.0" value={input} onChange={(event) => setInput(event.target.value)} data-field="input" />
        </label>
        <label className="wb-price-field">
          <span>输出 / 百万</span>
          <input inputMode="decimal" placeholder="例如 8.0" value={output} onChange={(event) => setOutput(event.target.value)} data-field="output" />
        </label>
        <label className="wb-price-field">
          <span>缓存读</span>
          <input inputMode="decimal" placeholder="留空表示未知" value={cacheRead} onChange={(event) => setCacheRead(event.target.value)} data-field="cacheRead" />
        </label>
        <label className="wb-price-field">
          <span>缓存写</span>
          <input inputMode="decimal" placeholder="留空表示未知" value={cacheWrite} onChange={(event) => setCacheWrite(event.target.value)} data-field="cacheWrite" />
        </label>
        <label className="wb-price-field">
          <span>推理</span>
          <input inputMode="decimal" placeholder="留空表示未知" value={reasoning} onChange={(event) => setReasoning(event.target.value)} data-field="reasoning" />
        </label>
        <label className="wb-price-field wb-price-field-date">
          <span>生效日期</span>
          <input type="date" value={effective} onChange={(event) => setEffective(event.target.value)} data-field="effectiveFrom" />
        </label>
      </div>
      <div className="wb-price-foot">
        {localError ? (
          <p className="wb-error-text wb-small">{localError}</p>
        ) : (
          <span className="wb-muted wb-small">单位：元 / 美元每百万 Token</span>
        )}
        <button type="submit" className="wb-btn wb-btn-small wb-btn-primary" data-action="save-price" disabled={saving}>
          保存价目
        </button>
      </div>
    </form>
  );
}

export function ModelsPricing({
  store,
  state,
}: {
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const providers = state.project.capabilities?.pricing?.providers ?? [];
  const priceRevFor = (providerId: string, model: { modelId: string; hasPriceHistory: boolean; priceRev?: number }): number => {
    const receipt = state.settings.priceReceipt;
    if (receipt && receipt.providerId === providerId && receipt.modelId === model.modelId) {
      return receipt.rev;
    }
    if (typeof model.priceRev === 'number') return model.priceRev;
    return model.hasPriceHistory ? 1 : 0;
  };
  const missing = providers.flatMap((provider) =>
    provider.models
      .filter((model) => !model.hasPriceHistory)
      .map((model) => ({ provider, model })),
  );
  const priced = providers.flatMap((provider) =>
    provider.models
      .filter((model) => model.hasPriceHistory)
      .map((model) => ({ provider, model })),
  );
  const { priceReceipt, priceError, savingPrice } = state.settings;

  return (
    <div className="wb-pricing">
      <section aria-label="无历史价目的模型">
        <h3>无历史价目的模型</h3>
        <p className="wb-muted wb-small">
          新模型即使没有任何调用记录也可以直接新增报价；保存结果回到会话与设置回执。
        </p>
        {missing.length === 0 ? (
          <p className="wb-muted" data-testid="no-missing-prices">
            当前绑定模型都已有价目。
          </p>
        ) : (
          <div className="wb-price-list">
            {missing.map(({ provider, model }) => (
              <PriceRow
                key={`${provider.providerId}:${model.modelId}`}
                providerId={provider.providerId}
                providerLabel={provider.label}
                modelId={model.modelId}
                modelLabel={model.label}
                store={store}
                saving={savingPrice}
                expectedRev={priceRevFor(provider.providerId, model)}
              />
            ))}
          </div>
        )}
      </section>

      {priced.length > 0 ? (
        <section aria-label="已有价目">
          <h3>已有历史价目</h3>
          <ul className="wb-priced-list">
            {priced.map(({ provider, model }) => (
              <li key={`${provider.providerId}:${model.modelId}`}>
                <span>{provider.label}</span>
                <code>{model.modelId}</code>
                <span className="wb-pill">已计价</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {priceReceipt ? (
        <div className="wb-receipt-box" role="status" data-price-receipt>
          <p>
            {`已保存 ${priceReceipt.saved} 条；补算 ${priceReceipt.backfilled} 条；仍缺 ${priceReceipt.missing} 条`}
          </p>
          <p className="wb-muted wb-small">
            {priceReceipt.providerId} / {priceReceipt.modelId} · 版本 {priceReceipt.rev}
          </p>
          {priceReceipt.failures.length > 0 ? (
            <ul className="wb-failures">
              {priceReceipt.failures.map((failure) => (
                <li key={failure.modelId}>
                  {failure.modelId}：{failure.reason}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      {priceError ? <p className="wb-error-text">{priceError}</p> : null}
    </div>
  );
}
