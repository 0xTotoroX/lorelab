/**
 * [INPUT]: Gemini 提示词、视频识别与本机消息会话
 * [OUTPUT]: 视频与网页总结调度、侧栏绑定和快捷键
 * [POS]: extension/entrypoints 的后台调度中心，连接 video.content、commands 与 sidepanel
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  buildWebpageSummaryPrompt,
  buildYouTubeSummaryPrompt,
  isSummarizableWebpageUrl,
} from '../shared/prompt';
import { startLocalSummary, type LocalSummaryStart } from '../shared/local-summary';
import {
  PENDING_JOB_STORAGE_KEY,
  YOUTUBE_MODE_STORAGE_KEY,
  type ActiveTabResult,
  type RuntimeMessage,
  type SummarizeJob,
  type YouTubeSummaryMode,
} from '../shared/types';
import { identifyVideo, isBilibiliListing } from '../shared/video';

const MAX_WEBPAGE_CAPTURE_CHARS = 8_000;

function openSidePanelSync(tab?: chrome.tabs.Tab): void {
  if (tab?.id !== undefined) {
    void chrome.sidePanel.open({ tabId: tab.id }).catch(() => {});
    return;
  }
  if (tab?.windowId !== undefined) {
    void chrome.sidePanel.open({ windowId: tab.windowId }).catch(() => {});
  }
}

async function getStoredYouTubeMode(): Promise<YouTubeSummaryMode> {
  try {
    const stored = await chrome.storage.local.get(YOUTUBE_MODE_STORAGE_KEY);
    const val = stored[YOUTUBE_MODE_STORAGE_KEY];
    return val === 'lorelab-local' ? 'lorelab-local' : 'gemini';
  } catch {
    return 'gemini';
  }
}

async function captureTabText(tabId?: number): Promise<string | undefined> {
  if (tabId === undefined) {
    return undefined;
  }
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId },
      func: (limit: number) =>
        document.body?.innerText?.trim().slice(0, limit) || undefined,
      args: [MAX_WEBPAGE_CAPTURE_CHARS],
    });
    const text = results[0]?.result;
    return typeof text === 'string' && text.length > 0 ? text : undefined;
  } catch {
    return undefined;
  }
}

async function dispatchJob(job: SummarizeJob): Promise<SummarizeJob> {
  await chrome.storage.session.set({ [PENDING_JOB_STORAGE_KEY]: job });
  // 侧边栏尚未完成挂载时 sendMessage 会抛错，忽略即可，挂载后会自动读取 session storage
  await chrome.runtime
    .sendMessage({
      type: 'PENDING_JOB_AVAILABLE',
      job,
    } satisfies RuntimeMessage)
    .catch(() => {});
  return job;
}

async function queueSummarizeJob(tab: chrome.tabs.Tab): Promise<LocalSummaryStart> {
  const rawUrl = tab.url ?? '';
  if (isBilibiliListing(rawUrl)) return { ok: true };
  const video = identifyVideo(rawUrl);
  if (video) {
    if (video.url === null) return { ok: false, message: video.reason };
    if (video.platform === 'bilibili' || (await getStoredYouTubeMode()) === 'lorelab-local') {
      return startLocalSummary(video.url, tab);
    }

    const cleanTitle = tab.title?.replace(/\s*-\s*YouTube$/, '').trim() || undefined;
    await dispatchJob({
      id: crypto.randomUUID(),
      tabId: tab.id,
      url: video.url,
      title: cleanTitle,
      prompt: buildYouTubeSummaryPrompt(video.url, cleanTitle),
      targetKind: 'youtube',
      mode: 'gemini',
      createdAt: Date.now(),
    });
    return { ok: true };
  }

  if (isSummarizableWebpageUrl(rawUrl)) {
    const cleanTitle = tab.title?.trim() || undefined;
    const pageText = await captureTabText(tab.id);
    await dispatchJob({
      id: crypto.randomUUID(),
      tabId: tab.id,
      url: rawUrl,
      title: cleanTitle,
      prompt: buildWebpageSummaryPrompt(rawUrl, cleanTitle, pageText),
      targetKind: 'webpage',
      mode: 'gemini',
      createdAt: Date.now(),
    });
    return { ok: true };
  }

  return { ok: false, message: '当前页面不支持总结。' };
}

export default defineBackground(() => {
  const configureSidePanelBehavior = () => {
    void chrome.sidePanel
      .setPanelBehavior({ openPanelOnActionClick: true })
      .catch(() => {});
  };

  configureSidePanelBehavior();
  chrome.runtime.onInstalled.addListener(configureSidePanelBehavior);

  chrome.runtime.onMessage.addListener(
    (message: RuntimeMessage, sender, sendResponse) => {
      if (!message || typeof message !== 'object') {
        return false;
      }

      if (message.type === 'REGISTER_VIDEO_PANEL') {
        const tabId = sender.tab?.id;
        if (tabId === undefined) return false;
        void chrome.sidePanel.setOptions({ tabId, path: `sidepanel.html?tabId=${tabId}` })
          .then(() => sendResponse({ ok: true }))
          .catch(() => sendResponse({ ok: false }));
        return true;
      }

      if (message.type === 'VIDEO_SUMMARIZE_REQUEST' && sender.tab?.url && identifyVideo(sender.tab.url)) {
        // 必须在任何 await 前同步调用 open，以保留用户手势令牌
        openSidePanelSync(sender.tab);
        void queueSummarizeJob(sender.tab).then(sendResponse).catch(() => sendResponse({ ok: false }));
        return true;
      }

      if (message.type === 'BILIBILI_CARD_SUMMARIZE_REQUEST') {
        const tab = sender.tab;
        const target = typeof message.url === 'string' ? identifyVideo(message.url) : null;
        if (sender.frameId !== 0 || tab?.id === undefined || !tab.url || !isBilibiliListing(tab.url) ||
            target?.platform !== 'bilibili' || !target.url) {
          sendResponse({ ok: false, message: '无法识别这张卡片的视频。' });
          return false;
        }
        openSidePanelSync(tab);
        sendResponse(startLocalSummary(target.url, {
          title: typeof message.title === 'string' ? message.title.trim().slice(0, 200) : undefined,
          listing: { tabId: tab.id, pageUrl: tab.url },
        }));
        return false;
      }

      const fromSidePanel = sender.url?.split('?')[0] === chrome.runtime.getURL('sidepanel.html');
      if (message.type === 'START_LOCAL_SUMMARY' && fromSidePanel) {
        void chrome.tabs.get(message.tabId).then((tab) => {
          const video = tab.url ? identifyVideo(tab.url) : null;
          if (video?.url) {
            sendResponse(startLocalSummary(video.url, tab));
          } else {
            const message = video?.url === null ? video.reason : '请打开要总结的视频。';
            sendResponse({ ok: false, message });
          }
        }).catch(() => sendResponse({ ok: false, message: '无法读取当前视频，请重试。' }));
        return true;
      }

      if (message.type === 'GET_ACTIVE_TAB' && fromSidePanel) {
        const activeTab = message.tabId === undefined
          ? chrome.tabs.query({ active: true, lastFocusedWindow: true }).then(([tab]) => tab)
          : chrome.tabs.get(message.tabId);
        void activeTab.then(async (active) => {
          const rawUrl = active?.url ?? null;
          const video = rawUrl ? identifyVideo(rawUrl) : null;
          const listing = rawUrl !== null && isBilibiliListing(rawUrl);
          const isSummarizableWebpage = rawUrl !== null && !video && !listing && isSummarizableWebpageUrl(rawUrl);
          const result: ActiveTabResult = {
            tabId: active?.id,
            url: rawUrl,
            video,
            isBilibiliListing: listing,
            isSummarizableWebpage,
            title: active?.title,
            pageText: isSummarizableWebpage ? await captureTabText(active?.id) : undefined,
          };
          sendResponse(result);
        }).catch(() => sendResponse(undefined));
        return true;
      }

      return false;
    },
  );

  chrome.commands.onCommand.addListener((command, tab) => {
    if (command !== 'summarize-current-video') {
      return;
    }

    // 同步触发侧边栏打开，随后将当前 YouTube 视频或普通网页写入任务队列
    openSidePanelSync(tab);
    if (tab?.url) {
      void queueSummarizeJob(tab).catch(() => {});
    }
  });
});
