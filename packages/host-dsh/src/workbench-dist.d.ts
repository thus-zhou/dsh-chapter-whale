/**
 * workbench dist 没有单独发布 .d.ts；宿主只使用两个导出。
 * 这里用最小环境声明把它们接到工作台源码类型上。
 */
declare module '*/workbench/dist/workbench.js' {
  import type { WorkbenchTransport } from '../../workbench/src/types';
  import type { MountOptions, WorkbenchHandle } from '../../workbench/src/index';

  export function mountWorkbench(
    el: HTMLElement,
    transport: WorkbenchTransport,
    options?: MountOptions,
  ): WorkbenchHandle;

  export const HttpTransport: new (options: {
    baseUrl: string;
    tokenProvider?: () => string | Promise<string>;
    fetchImpl?: typeof fetch;
  }) => WorkbenchTransport;
}
