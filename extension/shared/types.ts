import type { VideoPlatform, VideoTarget } from './video';

/**
 * [INPUT]: 无外部模块依赖
 * [OUTPUT]: Gemini 域名、模式键名、任务数据及侧栏、煤球与 Gemini 的消息协议
 * [POS]: extension/shared 的核心契约层，被 background、sidepanel 与内容脚本共用
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

export const GEMINI_ORIGIN = 'https://gemini.google.com';
export const GEMINI_APP_URL = 'https://gemini.google.com/app';
export const PENDING_JOB_STORAGE_KEY = 'pendingSummarizeJob';
export const PENDING_JOB_MAX_AGE_MS = 60_000;
export const WEBPAGE_MODE_STORAGE_KEY = 'lorelabWebpageSummaryMode';
export const YOUTUBE_MODE_STORAGE_KEY = 'lorelabYoutubeSummaryMode';
export const SUMMARY_MODE_KEYS = [YOUTUBE_MODE_STORAGE_KEY, WEBPAGE_MODE_STORAGE_KEY];

export const pageActionKey = (tabId: number) => `lorelabPageAction:${tabId}`;
export const dockSiteKey = (origin: string) => `lorelabDockHidden:${origin}`;

export const HOST_MESSAGE_SOURCE = 'gemini-sidepanel-host';
export const FRAME_MESSAGE_SOURCE = 'gemini-sidepanel-frame';
export const DOCK_CHAT_PORT = 'lorelab-dock-chat';

export type SummaryMode = 'gemini' | 'lorelab-local';
export type SummaryTargetKind = 'youtube' | 'webpage';
export type PagePanelAction = 'summarize' | 'chat';
export type ChatPanelAction = 'return-to-summary' | 'new-chat';

export interface ChatPanelState {
  newChatDisabled: boolean;
}

export interface PendingPageAction {
  id: string;
  action: PagePanelAction;
  url: string;
  panelPath?: string;
  createdAt: number;
}

export interface SummarizeJob {
  id: string;
  tabId?: number;
  panelPath?: string;
  url: string;
  title?: string;
  prompt: string;
  targetKind: SummaryTargetKind;
  mode: SummaryMode;
  createdAt: number;
}

export interface ActiveTabResult {
  tabId?: number;
  url: string | null;
  video: VideoTarget | null;
  listingPlatform: VideoPlatform | null;
  isSummarizableWebpage: boolean;
  title?: string;
  pageText?: string;
}

export type SummaryDispatchResult =
  | { ok: true; job?: SummarizeJob }
  | { ok: false; message: string; needsPageAccess?: boolean };

export type RuntimeMessage =
  | {
      type: 'VIDEO_CARD_SUMMARIZE_REQUEST';
      url: string;
      title?: string;
    }
  | {
      type: 'PENDING_JOB_AVAILABLE';
      job: SummarizeJob;
    }
  | {
      type: 'SUMMARY_ERROR_NOTICE';
      message: string;
      tabId?: number;
    }
  | {
      type: 'REGISTER_VIDEO_PANEL';
    }
  | {
      type: 'PAGE_PANEL_ACTION';
      action: PagePanelAction;
    }
  | {
      type: 'CLAIM_PAGE_PANEL_ACTION';
      tabId: number;
      id: string;
    }
  | {
      type: 'PANEL_CHAT_CONTROL';
      tabId: number;
      action?: ChatPanelAction;
    }
  | {
      type: 'CAPTURE_PAGE_TEXT';
      url: string;
      limit: number;
    }
  | {
      type: 'GET_ACTIVE_TAB';
      captureText?: boolean;
      tabId?: number;
    }
  | {
      type: 'START_LOCAL_SUMMARY';
      tabId: number;
    }
  | {
      type: 'SUMMARIZE_CURRENT';
      tabId?: number;
      mode?: SummaryMode;
      pageUrl?: string;
      video?: {
        url: string;
        title?: string;
        listing?: { tabId: number; pageUrl: string };
      };
    };

export type HostToFrameMessage =
  | {
      source: typeof HOST_MESSAGE_SOURCE;
      type: 'HOST_SET_THEME';
      dark: boolean;
    }
  | {
      source: typeof HOST_MESSAGE_SOURCE;
      type: 'HOST_INJECT_AND_SEND';
      jobId: string;
      prompt: string;
    };

export type FrameToHostMessage =
  | {
      source: typeof FRAME_MESSAGE_SOURCE;
      type: 'FRAME_READY';
    }
  | {
      source: typeof FRAME_MESSAGE_SOURCE;
      type: 'FRAME_SEND_RESULT';
      jobId: string;
      ok: boolean;
      reason?: string;
    };
