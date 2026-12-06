/** 对话时间线：消息、流式文本与六类卡片。卡片主键为 messageId+opId。 */
import React, { useEffect, useRef } from 'react';
import type { WorkbenchStore } from './store';
import type { WorkbenchState } from './reducer';
import type { CardDTO, MessageDTO } from './types';
import { ProgressCard } from './cards/Progress';
import { ApprovalCard } from './cards/Approval';
import { ConfirmCard } from './cards/Confirm';
import { SummaryCard } from './cards/Summary';
import { ConfigReceiptCard } from './cards/ConfigReceipt';
import { BriefCard } from './cards/Brief';

export interface ConversationProps {
  store: WorkbenchStore;
  state: WorkbenchState;
}

export function CardView({
  card,
  message,
  store,
  state,
}: {
  card: CardDTO;
  message: MessageDTO;
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  switch (card.kind) {
    case 'progress':
      return <ProgressCard card={card} store={store} state={state} />;
    case 'approval':
      return <ApprovalCard card={card} store={store} state={state} />;
    case 'confirm':
      return <ConfirmCard card={card} store={store} />;
    case 'summary':
      return <SummaryCard card={card} store={store} />;
    case 'config_receipt':
      return <ConfigReceiptCard card={card} store={store} />;
    case 'brief':
      return <BriefCard card={card} store={store} message={message} />;
    default:
      return <div />;
  }
}

export function Conversation({ store, state }: ConversationProps): React.ReactElement {
  const { messages } = state.timeline;
  const scrollerRef = useRef<HTMLDivElement | null>(null);
  const lastCount = useRef(0);

  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;
    const nearBottom =
      scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 160 ||
      messages.length >= lastCount.current;
    lastCount.current = messages.length;
    if (nearBottom && messages.length > 0) {
      scroller.scrollTop = scroller.scrollHeight;
    }
  }, [messages]);

  return (
    <div className="wb-messages" ref={scrollerRef} data-testid="messages">
      {state.project.status === 'loading' && messages.length === 0 ? (
        <p className="wb-muted wb-loading" role="status">
          正在打开会话…
        </p>
      ) : null}
      {state.canvas.deferred ? (
        <div className="wb-deferred" role="status">
          <span>有新结果在等待查看，当前画布未保存或被固定。</span>
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="take-deferred-inline"
            onClick={() => store.takeDeferredCanvas()}
          >
            查看
          </button>
        </div>
      ) : null}
      {messages.length === 0 && state.project.status !== 'loading' ? (
        <div className="wb-empty">
          <h2>从一句话开始</h2>
          <p className="wb-muted">例如：“按原定节奏写第 18 章，晚八点发到番茄。”</p>
          <p className="wb-muted">也可以说“给这本书定价并看本章成本”。长结果会进入右侧画布。</p>
        </div>
      ) : null}
      {messages.map((message) => (
        <article
          key={message.messageId}
          className="wb-message"
          data-message-id={message.messageId}
          data-role={message.role}
          data-op-id={message.opId ?? ''}
          data-status={message.status}
          aria-label={message.role === 'user' ? '作者消息' : '码章鲸消息'}
        >
          <header className="wb-message-head">
            <span className="wb-message-author">{message.role === 'user' ? '作者' : '码章鲸'}</span>
            {message.status === 'pending' ? <span className="wb-muted">发送中…</span> : null}
            {message.status === 'streaming' ? <span className="wb-muted">正在写…</span> : null}
            {message.status === 'failed' ? <span className="wb-error-text">发送失败</span> : null}
          </header>
          {message.text ? <p className="wb-message-text">{message.text}</p> : null}
          {message.cards.length > 0 ? (
            <div className="wb-cards">
              {message.cards.map((card) => (
                <CardView
                  key={`${message.messageId}:${card.opId}:${card.kind}`}
                  card={card}
                  message={message}
                  store={store}
                  state={state}
                />
              ))}
            </div>
          ) : null}
        </article>
      ))}
      {state.timeline.loadState === 'loading' ? (
        <p className="wb-muted" role="status">
          正在同步历史…
        </p>
      ) : null}
    </div>
  );
}
