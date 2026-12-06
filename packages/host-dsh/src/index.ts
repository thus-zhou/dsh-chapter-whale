/** DSH 宿主包入口：挂载、传输与作者审批通道。 */
export {
  mountChapterWhale,
  mountForContext,
  mountedEntry,
  ensureWorkbenchStyles,
  createMountRegistry,
  mountStats,
} from './mount';
export type { DshMountOptions, MountedWorkbench, CordisLikeContext, MountFn, MountStats } from './mount';
export { DshTransport, createDshTransport } from './transport';
export type { DshTransportOptions } from './transport';
export { AuthorApprovalChannel, AuthorChannelError } from './author-channel';
export type { ApprovalChallengeDescriptor } from './author-channel';
export type { WorkbenchTransport } from '../../workbench/src/types';
