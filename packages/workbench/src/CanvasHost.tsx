/** 画布宿主：唯一滚动区、固定/关闭/返回与五类资源分发。 */
import React from 'react';
import type { WorkbenchStore } from './store';
import type { WorkbenchState } from './reducer';
import { canvasResourceFor } from './reducer';
import { canvasKey, type CanvasKind } from './types';
import { ChapterCanvas } from './canvas/Chapter';
import { OutlineWorldCanvas } from './canvas/OutlineWorld';
import { CostCanvas } from './canvas/Cost';
import { InsightsCanvas } from './canvas/Insights';
import { RunReceiptCanvas } from './canvas/RunReceipt';

const KIND_LABEL: Record<CanvasKind, string> = {
  chapter: '章节与差异',
  outline_world: '大纲与世界资料',
  cost: '成本',
  insights: '番茄洞察',
  run_receipt: '任务与发布回执',
};

export function CanvasHost({
  store,
  state,
}: {
  store: WorkbenchStore;
  state: WorkbenchState;
}): React.ReactElement {
  const target = state.canvas.target;
  const resource = canvasResourceFor(state, target);
  const narrow = state.layout.mode === 'narrow';
  const title = target ? KIND_LABEL[target.kind] : '画布';
  const draft = target ? state.canvasDrafts[canvasKey(target)] : undefined;

  return (
    <div className="wb-canvas-inner" data-canvas-kind={target?.kind ?? 'empty'}>
      <header className="wb-canvas-head">
        {narrow ? (
          <button
            type="button"
            className="wb-btn wb-btn-small"
            data-action="canvas-back"
            aria-label="返回对话"
            onClick={() => store.mobileBack()}
          >
            ← 返回
          </button>
        ) : null}
        <div className="wb-canvas-title">
          <h2>{title}</h2>
          {target ? <span className="wb-muted wb-small">{target.resourceId}</span> : null}
          {draft?.dirty || state.canvas.dirty ? <span className="wb-pill wb-pill-dirty">未保存</span> : null}
        </div>
        <div className="wb-canvas-actions">
          {state.canvas.deferred ? (
            <button
              type="button"
              className="wb-btn wb-btn-small"
              data-action="take-deferred-canvas"
              onClick={() => store.takeDeferredCanvas()}
            >
              查看新结果
            </button>
          ) : null}
          {target ? (
            <button
              type="button"
              className="wb-btn wb-btn-small"
              data-action="pin-canvas"
              aria-pressed={state.canvas.pinned}
              title="固定后新结果不会自动替换当前画布"
              onClick={() => store.togglePin()}
            >
              {state.canvas.pinned ? '已固定' : '固定'}
            </button>
          ) : null}
          {target ? (
            <button
              type="button"
              className="wb-btn wb-btn-small"
              data-action="close-canvas"
              aria-label="关闭画布"
              onClick={() => store.closeCanvas()}
            >
              关闭
            </button>
          ) : null}
        </div>
      </header>
      <div className="wb-canvas-body" data-testid="canvas-body">
        {!target ? (
          <div className="wb-empty wb-canvas-empty">
            <h2>画布是空的</h2>
            <p className="wb-muted">长文、设定、成本与回执会在这里打开。</p>
            {state.project.currentBookId ? (
              <button
                type="button"
                className="wb-btn wb-btn-primary"
                data-action="open-cost"
                onClick={() =>
                  store.openCanvas({
                    kind: 'cost',
                    bookId: state.project.currentBookId!,
                    resourceId: 'cost',
                    versionId: null,
                    sourceMessageId: null,
                  })
                }
              >
                查看本章成本
              </button>
            ) : null}
          </div>
        ) : target.kind === 'cost' ? (
          <CostCanvas store={store} state={state} />
        ) : resource === null ? (
          <div className="wb-empty">
            <h2>资源尚未加载</h2>
            <p className="wb-muted">回到消息里重新打开，或等实时事件补齐内容。</p>
          </div>
        ) : resource.kind === 'chapter' ? (
          <ChapterCanvas resource={resource} target={target} store={store} state={state} />
        ) : resource.kind === 'outline_world' ? (
          <OutlineWorldCanvas resource={resource} />
        ) : resource.kind === 'insights' ? (
          <InsightsCanvas resource={resource} store={store} />
        ) : (
          <RunReceiptCanvas resource={resource} />
        )}
      </div>
    </div>
  );
}
