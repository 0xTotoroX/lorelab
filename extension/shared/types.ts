/**
 * [INPUT]: 标签页及视频识别结果
 * [OUTPUT]: 页面动作、总结与引用请求、提交前二次核对与发送结果
 * [POS]: 扩展各入口共用，跨页面动作只传来源，不带正文
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import type { VideoPlatform, VideoTarget } from './video';

export const GEMINI_ORIGIN = 'https://gemini.google.com';
export const GEMINI_APP_URL = GEMINI_ORIGIN + '/app';
export const PENDING_JOB_MAX_AGE_MS = 60_000;
export const CAPTION_CONSENT = 'lorelabShareBiliCaptions';
export const pageActionKey = (tabId: number) => `lorelabPageAction:${tabId}`;
export const dockSiteKey = (origin: string) => `lorelabDockHidden:${origin}`;

export const HOST_MESSAGE_SOURCE = 'gemini-sidepanel-host';
export const FRAME_MESSAGE_SOURCE = 'gemini-sidepanel-frame';
export const DOCK_CHAT_PORT = 'lorelab-dock-chat';

export type SummaryMode = 'gemini' | 'lorelab-local';
export type PagePanelAction = 'summarize' | 'chat' | 'regenerate' | 'local' | 'new-chat';
export type DockState = 'idle' | 'busy' | 'sent' | 'complete' | 'error';
export interface CardTarget { url: string; title?: string }

export interface PendingPageAction {
  id: string;
  action: PagePanelAction;
  url: string;
  video?: CardTarget;
  panelPath?: string;
  createdAt: number;
}

export interface ActiveTabResult {
  tabId: number;
  url: string | null;
  video: VideoTarget | null;
  listingPlatform: VideoPlatform | null;
  isSummarizableWebpage: boolean;
  title?: string;
}

export interface SummarySource extends CardTarget {
  kind: 'webpage' | VideoPlatform;
  tabId: number;
  pageUrl: string;
}

export type SummaryDispatchResult =
  | { ok: true; prompt?: string }
  | { ok: false; message: string; needsPageAccess?: boolean };

export type ReferenceMaterial = { ok: true; text?: string; title?: string } | { ok: false; message: string };
export type ReferenceRequest = { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_REFERENCE';
  id: string; action: 'pick' | 'allow' | 'prepare' | 'cancel' | 'sent'; route: string };
export type ReferenceUpdate = { source: typeof HOST_MESSAGE_SOURCE; type: 'HOST_REFERENCE'; id: string } & (
  | { state: 'ready' | 'consent'; label: string }
  | { state: 'content'; text: string }
  | { state: 'error'; message: string }
  | { state: 'reset' }
);

export type RuntimeMessage =
  | { type: 'VIDEO_CARD_SUMMARIZE_REQUEST'; url: string; title?: string }
  | { type: 'REGISTER_VIDEO_PANEL' }
  | { type: 'GET_DOCK_STATE' }
  | { type: 'PAGE_PANEL_ACTION'; action: PagePanelAction; tabId?: number; url?: string }
  | { type: 'CLAIM_PAGE_PANEL_ACTION'; tabId: number; id: string }
  | { type: 'CAPTURE_PAGE_TEXT'; url: string; limit: number; selectionOnly?: boolean }
  | { type: 'REFERENCE_MATERIAL'; source: SummarySource; selectionOnly: boolean; allowOnce?: boolean }
  | { type: 'GET_ACTIVE_TAB'; tabId?: number }
  | { type: 'SUMMARIZE_CURRENT'; source: SummarySource; mode: SummaryMode; id: string };

export type HostToFrameMessage =
  | ReferenceUpdate
  | { source: typeof HOST_MESSAGE_SOURCE; type: 'HOST_SET_THEME'; dark: boolean }
  | { source: typeof HOST_MESSAGE_SOURCE; type: 'HOST_CANCEL_SEND'; jobId: string }
  | { source: typeof HOST_MESSAGE_SOURCE; type: 'HOST_CONFIRM_SEND'; jobId: string }
  | { source: typeof HOST_MESSAGE_SOURCE; type: 'HOST_INJECT_AND_SEND'; jobId: string; prompt: string };

export type FrameToHostMessage =
  | ReferenceRequest
  | { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_READY' }
  | { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_DRAFT'; dirty: boolean }
  | { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_USER_EDIT' }
  | { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_PREPARED'; jobId: string }
  | { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_ROUTE'; url: string }
  | { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_THREAD'; jobId: string; url: string; answered: boolean }
  | { source: typeof FRAME_MESSAGE_SOURCE; type: 'FRAME_SEND_RESULT'; jobId: string; ok: boolean;
      reason?: string; retryFresh?: boolean };
