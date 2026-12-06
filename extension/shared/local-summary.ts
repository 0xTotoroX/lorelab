/** Browser-side native messaging session and side-panel state. */

export const LOCAL_SUMMARY_STORAGE_KEY = 'lorelabLocalSummary';
const NATIVE_HOST = 'com.lorelab.local_summary';

type NativeEvent =
  | { phase: 'collecting' | 'summarizing' | 'validating'; title?: string }
  | { phase: 'complete'; title: string; markdown: string }
  | { phase: 'error'; message: string };

export type LocalSummaryState = NativeEvent & {
  url: string;
  tabId?: number;
  pageUrl?: string;
};

export type LocalSummaryStart = { ok: true } | { ok: false; message: string };

let runningUrl: string | undefined;
let storageWrites: Promise<void> = Promise.resolve();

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

export function startLocalSummary(url: string, tab?: chrome.tabs.Tab): LocalSummaryStart {
  if (runningUrl) {
    return runningUrl === url ? { ok: true } : { ok: false, message: '当前有视频正在总结，请稍后再试。' };
  }
  runningUrl = url;
  let completed = false;

  const publish = (event: NativeEvent) => {
    const state: LocalSummaryState = { ...event, url, tabId: tab?.id, pageUrl: tab?.url };
    storageWrites = storageWrites
      .then(() => chrome.storage.session.set({ [LOCAL_SUMMARY_STORAGE_KEY]: state }))
      .catch(() => {});
  };
  const finish = (event: NativeEvent) => {
    if (completed) return;
    completed = true;
    publish(event);
    runningUrl = undefined;
  };

  publish({ phase: 'collecting', title: tab?.url === url ? tab.title : undefined });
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
    port.postMessage({ url });
  } catch {
    finish({ phase: 'error', message: '无法启动 LoreLab 本地连接，请检查扩展安装。' });
  }
  return { ok: true };
}
