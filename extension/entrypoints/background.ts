/**
 * [INPUT]: Gemini 提示词、视频识别与本机消息会话
 * [OUTPUT]: 视频和网页总结调度、网页操作与侧栏绑定、快捷键
 * [POS]: extension/entrypoints 的后台调度中心，连接 video.content、commands 与 sidepanel
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  buildWebpageSummaryPrompt,
  buildYouTubeSummaryPrompt,
  isSummarizableWebpageUrl,
} from '../shared/prompt';
import { startLocalSummary, type LocalSummaryRequest } from '../shared/local-summary';
import { readPageText } from '../shared/page-text';
import {
  PENDING_JOB_STORAGE_KEY,
  PENDING_JOB_MAX_AGE_MS,
  WEBPAGE_MODE_STORAGE_KEY,
  YOUTUBE_MODE_STORAGE_KEY,
  pageActionKey,
  type ActiveTabResult,
  type PendingPageAction,
  type RuntimeMessage,
  type SummarizeJob,
  type SummaryDispatchResult,
  type SummaryMode,
} from '../shared/types';
import { getVideoListingPlatform, identifyVideo, type VideoPlatform } from '../shared/video';

const MAX_WEBPAGE_CAPTURE_CHARS = 8_000;
const pageActionWrites = new Map<number, Promise<unknown>>();

function updatePageAction<T>(tabId: number, update: () => Promise<T>): Promise<T> {
  const next = (pageActionWrites.get(tabId) ?? Promise.resolve()).catch(() => {}).then(update);
  pageActionWrites.set(tabId, next);
  return next.finally(() => {
    if (pageActionWrites.get(tabId) === next) pageActionWrites.delete(tabId);
  });
}

async function claimPageAction(tabId: number, id: string, panelUrl?: string): Promise<PendingPageAction | undefined> {
  const key = pageActionKey(tabId);
  const stored = await chrome.storage.session.get(key);
  const pending = stored[key] as PendingPageAction | undefined;
  if (pending?.id !== id || (pending.panelPath && chrome.runtime.getURL(pending.panelPath) !== panelUrl)) return;
  await chrome.storage.session.remove(key);
  if (Date.now() - pending.createdAt <= PENDING_JOB_MAX_AGE_MS) return pending;
}

function openSidePanelSync(tab?: chrome.tabs.Tab): void {
  if (tab?.id !== undefined) {
    void chrome.sidePanel.open({ tabId: tab.id }).catch(() => {});
    return;
  }
  if (tab?.windowId !== undefined) {
    void chrome.sidePanel.open({ windowId: tab.windowId }).catch(() => {});
  }
}

async function getStoredMode(key: string): Promise<SummaryMode> {
  try {
    const stored = await chrome.storage.local.get(key);
    const val = stored[key];
    return val === 'lorelab-local' ? 'lorelab-local' : 'gemini';
  } catch {
    return 'gemini';
  }
}

const MAX_LOCAL_BYTES = 200_000;

async function captureTabText(tabId: number | undefined, url: string, fullPage = false): Promise<string | undefined> {
  if (tabId === undefined) return;
  // 多读一个字符以识别超长正文，避免把截断的文章当作全文。
  const limit = fullPage ? MAX_LOCAL_BYTES + 1 : MAX_WEBPAGE_CAPTURE_CHARS;
  const response = await chrome.tabs?.sendMessage?.(tabId, { type: 'CAPTURE_PAGE_TEXT', url, limit } satisfies RuntimeMessage,
    { frameId: 0 }).catch(() => undefined) as { text?: string } | undefined;
  if (response) return response.text;

  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId },
      func: readPageText,
      args: [limit, url],
    });
    const text = results[0]?.result;
    return typeof text === 'string' && text.length > 0 ? text : undefined;
  } catch (error) {
    if (fullPage) throw error;
    return undefined;
  }
}

async function dispatchJob(job: SummarizeJob): Promise<SummarizeJob> {
  // Ego 可能同时保留全局侧栏和标签页专属侧栏，仅交给实际打开的那一个。
  if (job.tabId !== undefined) {
    const options = await chrome.sidePanel.getOptions({ tabId: job.tabId }).catch(() => undefined);
    job.panelPath = options?.path;
  }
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

function cleanVideoTitle(platform: VideoPlatform, title?: string): string | undefined {
  if (!title) return undefined;
  return platform === 'youtube'
    ? title.replace(/\s*-\s*YouTube$/, '').trim() || undefined
    : title.trim() || undefined;
}

async function queueVideoSummary(
  video: { platform: VideoPlatform; url: string },
  tabId: number | undefined,
  request: LocalSummaryRequest,
  options: { modeOverride?: SummaryMode; directReturn?: boolean } = {},
): Promise<SummaryDispatchResult> {
  const youtubeMode = options.modeOverride ?? (await getStoredMode(YOUTUBE_MODE_STORAGE_KEY));
  if (video.platform === 'bilibili' || youtubeMode === 'lorelab-local') {
    return startLocalSummary(video.url, request);
  }
  const job: SummarizeJob = {
    id: crypto.randomUUID(),
    tabId,
    url: video.url,
    title: request.title,
    prompt: buildYouTubeSummaryPrompt(video.url, request.title),
    targetKind: 'youtube',
    mode: 'gemini',
    createdAt: Date.now(),
  };
  if (options.directReturn) {
    return { ok: true, job };
  }
  await dispatchJob(job);
  return { ok: true };
}

async function queueSummarizeJob(
  tab: chrome.tabs.Tab,
  options: { modeOverride?: SummaryMode; directReturn?: boolean } = {},
): Promise<SummaryDispatchResult> {
  const rawUrl = tab.url ?? '';
  if (getVideoListingPlatform(rawUrl)) {
    return options.directReturn
      ? { ok: false, message: '请将鼠标移到视频封面，点击左上角小煤球总结。' }
      : { ok: true };
  }
  const video = identifyVideo(rawUrl);
  if (video) {
    if (video.url === null) return { ok: false, message: video.reason };
    const title = cleanVideoTitle(video.platform, tab.title);
    return queueVideoSummary(video, tab.id, { title }, options);
  }

  if (isSummarizableWebpageUrl(rawUrl)) {
    const cleanTitle = tab.title?.trim() || undefined;
    const mode = options.modeOverride ?? await getStoredMode(WEBPAGE_MODE_STORAGE_KEY);
    if (mode === 'lorelab-local') {
      let text: string | undefined;
      try {
        text = await captureTabText(tab.id, rawUrl, true);
      } catch {
        return { ok: false, needsPageAccess: true, message: '请允许读取本站正文，或按 Alt+Shift+Y 单次总结。' };
      }
      if (tab.id === undefined || !text) {
        return { ok: false, message: '未读到网页正文。请确认页面已加载，按 Alt+Shift+Y 重试。' };
      }
      if (new TextEncoder().encode(text).length > MAX_LOCAL_BYTES) {
        return { ok: false, message: '网页正文超过 LoreLab 单次总结上限（200 KB）。' };
      }
      return startLocalSummary(rawUrl, {
        title: cleanTitle || new URL(rawUrl).hostname, pageTabId: tab.id,
      }, text);
    }
    const pageText = await captureTabText(tab.id, rawUrl);
    const job: SummarizeJob = {
      id: crypto.randomUUID(),
      tabId: tab.id,
      url: rawUrl,
      title: cleanTitle,
      prompt: buildWebpageSummaryPrompt(rawUrl, cleanTitle, pageText),
      targetKind: 'webpage',
      mode: 'gemini',
      createdAt: Date.now(),
    };
    if (options.directReturn) {
      return { ok: true, job };
    }
    await dispatchJob(job);
    return { ok: true };
  }

  return { ok: false, message: '当前页面不支持总结。' };
}

function resolveTab(tabId?: number): Promise<chrome.tabs.Tab | undefined> {
  return tabId === undefined
    ? chrome.tabs.query({ active: true, lastFocusedWindow: true }).then(([tab]) => tab)
    : chrome.tabs.get(tabId);
}

export default defineBackground(() => {
  const configureSidePanelBehavior = () => {
    void chrome.sidePanel
      .setPanelBehavior({ openPanelOnActionClick: false })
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
        if (tabId === undefined || sender.frameId !== 0) return false;
        void chrome.sidePanel.setOptions({ tabId, path: `sidepanel.html?tabId=${tabId}` })
          .then(() => sendResponse({ ok: true }))
          .catch(() => sendResponse({ ok: false }));
        return true;
      }

      if (message.type === 'PAGE_PANEL_ACTION') {
        const tabId = sender.tab?.id;
        const url = sender.url;
        if (sender.frameId !== 0 || tabId === undefined || !url ||
            (!identifyVideo(url) && !isSummarizableWebpageUrl(url)) ||
            (message.action !== 'chat' && message.action !== 'summarize')) return false;

        // 直接响应网页按钮的用户手势，侧栏就绪后再领取动作。
        const opened = chrome.sidePanel.open({ tabId });
        void opened.then(() => updatePageAction(tabId, async () => {
          const options = await chrome.sidePanel.getOptions({ tabId });
          const pending: PendingPageAction = {
            id: crypto.randomUUID(), action: message.action, url,
            panelPath: options.path, createdAt: Date.now(),
          };
          await chrome.storage.session.set({ [pageActionKey(tabId)]: pending });
        })).then(() => sendResponse({ ok: true }))
          .catch(() => sendResponse({ ok: false, message: '无法打开 LoreLab 侧栏。' }));
        return true;
      }

      if (message.type === 'VIDEO_CARD_SUMMARIZE_REQUEST') {
        const tab = sender.tab;
        const target = typeof message.url === 'string' ? identifyVideo(message.url) : null;
        if (sender.frameId !== 0 || tab?.id === undefined || !tab.url || !target?.url ||
            target.platform !== getVideoListingPlatform(tab.url)) {
          sendResponse({ ok: false, message: '无法识别这张卡片的视频。' });
          return false;
        }
        // 先打开侧栏，再读取模式和调度任务，保留点击的用户手势。
        openSidePanelSync(tab);
        void queueVideoSummary(target, tab.id, {
          title: typeof message.title === 'string' ? message.title.trim().slice(0, 200) : undefined,
          listing: { tabId: tab.id, pageUrl: tab.url },
        }).then((result) => {
          if (!result.ok) {
            void chrome.runtime.sendMessage({
              type: 'SUMMARY_ERROR_NOTICE',
              message: result.message,
              tabId: tab.id,
            } satisfies RuntimeMessage).catch(() => {});
          }
          sendResponse(result);
        }).catch(() => sendResponse({ ok: false, message: '无法开始总结。' }));
        return true;
      }

      const fromSidePanel = sender.url?.split('?')[0] === chrome.runtime.getURL('sidepanel.html');
      if (message.type === 'CLAIM_PAGE_PANEL_ACTION' && fromSidePanel) {
        void updatePageAction(message.tabId, () => claimPageAction(message.tabId, message.id, sender.url))
          .then(sendResponse, () => sendResponse(undefined));
        return true;
      }
      if (message.type === 'START_LOCAL_SUMMARY' && fromSidePanel) {
        void chrome.tabs.get(message.tabId)
          .then((tab) => queueSummarizeJob(tab, { modeOverride: 'lorelab-local', directReturn: true }))
          .then(sendResponse)
          .catch(() => sendResponse({ ok: false, message: '无法读取当前页面，请重试。' }));
        return true;
      }

      if (message.type === 'SUMMARIZE_CURRENT' && fromSidePanel) {
        const modeOverride =
          message.mode === 'lorelab-local' || message.mode === 'gemini' ? message.mode : undefined;
        void resolveTab(message.tabId)
          .then(async (tab) => {
            if (message.video?.url) {
              const target = identifyVideo(message.video.url);
              if (!target) {
                sendResponse({ ok: false, message: '无法识别要总结的视频。' } satisfies SummaryDispatchResult);
                return;
              }
              if (target.url === null) {
                sendResponse({ ok: false, message: target.reason } satisfies SummaryDispatchResult);
                return;
              }
              const listing =
                tab?.id !== undefined && tab.url && getVideoListingPlatform(tab.url) === target.platform
                  ? { tabId: tab.id, pageUrl: tab.url }
                  : undefined;
              const result = await queueVideoSummary(
                target,
                tab?.id ?? message.tabId,
                {
                  title: message.video.title?.trim().slice(0, 200) || undefined,
                  listing,
                },
                { modeOverride, directReturn: true },
              );
              sendResponse(result);
              return;
            }
            if (!tab) {
              sendResponse({ ok: false, message: '无法读取当前标签页信息，请重试。' } satisfies SummaryDispatchResult);
              return;
            }
            if (message.pageUrl && message.pageUrl !== tab.url) {
              sendResponse({ ok: false, message: '当前网页已切换，请重新总结。' });
              return;
            }
            const result = await queueSummarizeJob(tab, { modeOverride, directReturn: true });
            sendResponse(result);
          })
          .catch(() =>
            sendResponse({ ok: false, message: '无法读取当前标签页信息，请重试。' } satisfies SummaryDispatchResult),
          );
        return true;
      }

      if (message.type === 'GET_ACTIVE_TAB' && fromSidePanel) {
        void resolveTab(message.tabId).then(async (active) => {
          const rawUrl = active?.url ?? null;
          const video = rawUrl ? identifyVideo(rawUrl) : null;
          const listingPlatform = rawUrl ? getVideoListingPlatform(rawUrl) : null;
          const isSummarizableWebpage = rawUrl !== null && !video && !listingPlatform && isSummarizableWebpageUrl(rawUrl);
          const result: ActiveTabResult = {
            tabId: active?.id,
            url: rawUrl,
            video,
            listingPlatform,
            isSummarizableWebpage,
            title: active?.title,
            pageText: isSummarizableWebpage && message.captureText ? await captureTabText(active?.id, rawUrl) : undefined,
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

    // 保留用户手势。列表页只打开侧栏，由用户在封面上选择视频。
    openSidePanelSync(tab);
    if (tab?.url) {
      void queueSummarizeJob(tab)
        .then((result) => {
          if (!result.ok) {
            void chrome.runtime.sendMessage({
              type: 'SUMMARY_ERROR_NOTICE',
              message: result.message,
              tabId: tab.id,
            } satisfies RuntimeMessage).catch(() => {});
          }
        })
        .catch(() => {});
    }
  });
});
