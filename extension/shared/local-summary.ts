/** Browser-side native messaging session and side-panel state. */

import type { ActiveTabResult } from './types';

export const LOCAL_SUMMARY_STORAGE_KEY = 'lorelabLocalSummary';
const NATIVE_HOST = 'com.lorelab.local_summary';

type NativeEvent =
  | { phase: 'collecting' | 'summarizing' | 'validating'; title?: string }
  | { phase: 'complete'; title: string; markdown: string }
  | { phase: 'error'; message: string };

export interface LocalSummaryRequest {
  title?: string;
  pageTabId?: number;
  listing?: { tabId: number; pageUrl: string };
}

export type LocalSummaryState = NativeEvent & LocalSummaryRequest & {
  url: string;
};

export type LocalSummaryStart = { ok: true } | { ok: false; message: string };

let running: Pick<LocalSummaryRequest, 'listing' | 'pageTabId'> & { url: string } | undefined;
let storageWrites: Promise<void> = Promise.resolve();

export function getLocalSummaryForTab(state?: LocalSummaryState, tab?: ActiveTabResult): LocalSummaryState | undefined {
  if (!state || !tab) return undefined;
  if (tab.video?.url === state.url) return state;
  if (tab.isSummarizableWebpage && tab.url === state.url && tab.tabId !== undefined &&
      state.pageTabId === tab.tabId) return state;
  if (tab.listingPlatform && state.listing?.tabId === tab.tabId && state.listing?.pageUrl === tab.url) return state;
  return undefined;
}

function isNativeEvent(value: unknown): value is NativeEvent {
  if (!value || typeof value !== 'object') return false;
  const event = value as Record<string, unknown>;
  switch (event.phase) {
    case 'collecting':
    case 'summarizing':
    case 'validating':
      return event.title === undefined || typeof event.title === 'string';
    case 'complete':
      return typeof event.title === 'string' && typeof event.markdown === 'string' && event.markdown.length > 0;
    case 'error':
      return typeof event.message === 'string';
    default:
      return false;
  }
}

export function startLocalSummary(
  url: string,
  request: LocalSummaryRequest = {},
  pageText?: string,
): LocalSummaryStart {
  if (running) {
    const sameTarget = running.url === url && running.pageTabId === request.pageTabId &&
      running.listing?.tabId === request.listing?.tabId &&
      running.listing?.pageUrl === request.listing?.pageUrl;
    return sameTarget ? { ok: true } : { ok: false, message: '已有总结正在进行，请稍后再试。' };
  }
  running = { url, listing: request.listing, pageTabId: request.pageTabId };
  let completed = false;

  const publish = (event: NativeEvent) => {
    const state: LocalSummaryState = { ...request, ...event, url };
    storageWrites = storageWrites
      .then(() => chrome.storage.session.set({ [LOCAL_SUMMARY_STORAGE_KEY]: state }))
      .catch(() => {});
  };
  const finish = (event: NativeEvent) => {
    if (completed) return;
    completed = true;
    publish(event);
    running = undefined;
  };

  publish({ phase: 'collecting' });
  try {
    const port = chrome.runtime.connectNative(NATIVE_HOST);
    port.onMessage.addListener((event: unknown) => {
      if (completed || !isNativeEvent(event)) return;
      if (event.phase === 'complete' || event.phase === 'error') {
        finish(event);
        port.disconnect();
      } else {
        publish(event);
      }
    });
    port.onDisconnect.addListener(() => {
      const detail = chrome.runtime.lastError?.message ?? '';
      const message = /not found|forbidden|access/i.test(detail)
        ? '浏览器找不到 LoreLab 本地连接，请按扩展安装说明登记后重试。'
        : 'LoreLab 本地连接中断，请重试。';
      finish({ phase: 'error', message });
    });
    // 网页正文只交给原生主机，状态广播保留标题和来源标识。
    port.postMessage(pageText === undefined ? { url } : { url, title: request.title, text: pageText });
  } catch {
    finish({ phase: 'error', message: '无法启动 LoreLab 本地连接，请检查扩展安装。' });
  }
  return { ok: true };
}
