/**
 * [INPUT]: 依赖 shared/prompt 的提示词/指令构建与网页校验、shared/youtube 的 URL 规范化、shared/types 的任务与消息协议
 * [OUTPUT]: 注册 MV3 Service Worker（sidePanel 行为配置、双模式 YouTube 与网页任务调度、Alt+Shift+Y 快捷键）
 * [POS]: extension/entrypoints 的后台调度中心，连接 youtube.content、commands 与 sidepanel
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  buildWebpageSummaryPrompt,
  buildYouTubeLocalCommand,
  buildYouTubeSummaryPrompt,
  isSummarizableWebpageUrl,
} from '../shared/prompt';
import {
  PENDING_JOB_STORAGE_KEY,
  YOUTUBE_MODE_STORAGE_KEY,
  type ActiveTabResult,
  type RuntimeMessage,
  type SummarizeJob,
  type YouTubeSummaryMode,
} from '../shared/types';
import { normalizeYouTubeUrl } from '../shared/youtube';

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

async function queueSummarizeJob(
  rawUrl: string,
  title?: string,
  requestedMode?: YouTubeSummaryMode,
  tabId?: number,
): Promise<SummarizeJob | null> {
  const normalizedYouTubeUrl = normalizeYouTubeUrl(rawUrl);
  if (normalizedYouTubeUrl) {
    const mode = requestedMode ?? (await getStoredYouTubeMode());
    const cleanTitle = title?.replace(/\s*-\s*YouTube$/, '').trim() || undefined;
    const prompt =
      mode === 'lorelab-local'
        ? buildYouTubeLocalCommand(normalizedYouTubeUrl, cleanTitle)
        : buildYouTubeSummaryPrompt(normalizedYouTubeUrl, cleanTitle);

    return dispatchJob({
      id: crypto.randomUUID(),
      url: normalizedYouTubeUrl,
      title: cleanTitle,
      prompt,
      targetKind: 'youtube',
      mode,
      createdAt: Date.now(),
    });
  }

  if (isSummarizableWebpageUrl(rawUrl)) {
    const cleanTitle = title?.trim() || undefined;
    const pageText = await captureTabText(tabId);
    return dispatchJob({
      id: crypto.randomUUID(),
      url: rawUrl,
      title: cleanTitle,
      prompt: buildWebpageSummaryPrompt(rawUrl, cleanTitle, pageText),
      targetKind: 'webpage',
      mode: 'gemini',
      createdAt: Date.now(),
    });
  }

  return null;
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

      if (message.type === 'YOUTUBE_SUMMARIZE_REQUEST') {
        // 必须在任何 await 前同步调用 open，以保留用户手势令牌
        openSidePanelSync(sender.tab);
        void queueSummarizeJob(
          message.url,
          message.title,
          message.mode,
          sender.tab?.id,
        ).then((job) => {
          sendResponse({ ok: Boolean(job) });
        });
        return true;
      }

      if (message.type === 'GET_ACTIVE_TAB') {
        void chrome.tabs
          .query({ active: true, lastFocusedWindow: true })
          .then(async (tabs) => {
            const active = tabs[0];
            const rawUrl = active?.url ?? null;
            const normalizedYouTubeUrl = rawUrl
              ? normalizeYouTubeUrl(rawUrl)
              : null;
            const isYouTube = normalizedYouTubeUrl !== null;
            const isSummarizableWebpage =
              !isYouTube && rawUrl !== null && isSummarizableWebpageUrl(rawUrl);

            const pageText = isSummarizableWebpage
              ? await captureTabText(active?.id)
              : undefined;

            const result: ActiveTabResult = {
              url: rawUrl,
              normalizedYouTubeUrl,
              isYouTube,
              isSummarizableWebpage,
              title: active?.title,
              pageText,
            };
            sendResponse(result);
          });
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
      void queueSummarizeJob(tab.url, tab.title, undefined, tab.id);
    }
  });
});
