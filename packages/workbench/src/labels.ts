/** 中文界面标签的唯一映射，避免各卡片各自翻译。 */
import type { ApprovalDecision, RiskLevel, RunStatus } from './types';

export const RUN_STATUS_LABEL: Record<RunStatus, string> = {
  queued: '排队中',
  running: '进行中',
  awaiting_approval: '等待授权',
  waiting_dependency: '等待依赖',
  paused: '已暂停',
  completed: '已完成',
  failed: '失败',
  cancelled: '已取消',
  needs_reconciliation: '待核验',
};

export const RISK_LABEL: Record<RiskLevel, string> = {
  R0: 'R0 只读',
  R1: 'R1 本地写入',
  R2: 'R2 外发/计费',
  R3: 'R3 系统权限',
};

export const DECISION_LABEL: Record<ApprovalDecision, string> = {
  approve_once: '已批准（仅本次）',
  approve_always: '已批准（持续）',
  deny: '已拒绝',
};

export function formatWindow(start: string, end: string): string {
  const formatter = new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
  const parse = (value: string): Date | null => {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  };
  const from = parse(start);
  const to = parse(end);
  if (!from || !to) return `${start} 至 ${end}`;
  return `${formatter.format(from)} 至 ${formatter.format(to)}`;
}

export function scopeText(scope: Record<string, unknown>): string {
  const parts: string[] = [];
  const pick = (key: string, label: string): void => {
    const value = scope[key];
    if (typeof value === 'string' && value) parts.push(`${label} ${value}`);
  };
  pick('bookId', '作品');
  pick('chapterId', '章节');
  pick('accountId', '账号');
  pick('remoteBookId', '远端书');
  const roots = scope.rootIds;
  if (Array.isArray(roots) && roots.length > 0) parts.push(`目录 ${roots.join('、')}`);
  const providers = scope.providerIds;
  if (Array.isArray(providers) && providers.length > 0) parts.push(`供应商 ${providers.join('、')}`);
  return parts.length > 0 ? parts.join(' · ') : '工作区范围';
}
