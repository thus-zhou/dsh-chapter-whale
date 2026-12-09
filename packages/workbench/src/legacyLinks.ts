/**
 * 旧深链过渡入口：把旧 Web 控制台的 book/chapter/cost 链接解析成
 * 工作台的书、会话、资源定位。新 UI 不靠旧路由签发权限。
 */
import type { CanvasKind, CanvasTarget } from './types';

export interface LegacyLink {
  bookId: string | null;
  resourceId: string | null;
  kind: CanvasKind | null;
  raw: URL;
}

const KIND_BY_SEGMENT: Record<string, CanvasKind> = {
  chapter: 'chapter',
  chapters: 'chapter',
  outline: 'outline_world',
  world: 'outline_world',
  costs: 'cost',
  cost: 'cost',
  insights: 'insights',
  run: 'run_receipt',
  runs: 'run_receipt',
};

export function parseLegacyLink(input: string, base = 'https://legacy.invalid'): LegacyLink | null {
  let baseUrl: URL;
  try {
    baseUrl = new URL(base);
  } catch {
    return null;
  }
  const raw = input.trim();
  if (raw === '') return null;
  // 旧深链只接受本地/相对入口：外部绝对 URL（含协议相对 //host）一律拒绝，
  // 避免把工作台当成开放重定向或把外部页面当成授权入口。
  const hasScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(raw);
  if (hasScheme && !/^(https?|file):/i.test(raw)) return null;
  if (/^\/\//.test(raw)) return null;

  let url: URL;
  try {
    url = new URL(raw, baseUrl);
  } catch {
    return null;
  }
  if (url.username || url.password) return null;
  if (url.protocol === 'file:') {
    if (baseUrl.protocol !== 'file:') return null;
  } else if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    return null;
  } else if (url.origin !== baseUrl.origin) {
    return null;
  }
  const params = url.searchParams;
  const bookId = params.get('book') ?? params.get('bookId') ?? null;
  const hashPath = url.hash.replace(/^#\/?/, '');
  const segments = hashPath.split('/').filter(Boolean);
  let kind: CanvasKind | null = null;
  let resourceId: string | null = null;
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index];
    if (!segment) continue;
    const mapped = KIND_BY_SEGMENT[segment];
    if (mapped) {
      kind = mapped;
      resourceId = segments[index + 1] ?? null;
      break;
    }
  }
  if (!resourceId) resourceId = params.get('chapter') ?? params.get('chapterId') ?? null;
  if (!kind && params.has('costs')) kind = 'cost';
  if (!bookId && !kind && !resourceId) return null;
  return { bookId, resourceId, kind, raw: url };
}

export function targetFromLegacy(link: LegacyLink, bookId: string): CanvasTarget | null {
  if (!link.kind || !link.resourceId) return null;
  return {
    kind: link.kind,
    bookId,
    resourceId: link.resourceId,
    versionId: null,
    sourceMessageId: null,
  };
}

/** 旧入口不支持的操作明确说明，而不是静默落到新首页。 */
export function legacyLinkNotice(link: LegacyLink): string {
  if (!link.kind) return '旧链接已解析到当前作品，请从会话继续。';
  return '旧链接已映射到工作台画布；权限与模型设置需在设置入口重新确认。';
}
