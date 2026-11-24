/**
 * [INPUT]: 依赖 shared/prompt 的 buildYouTubeSummaryPrompt、shared/youtube 的 normalizeYouTubeUrl、shared/types 的任务与消息协议
 * [OUTPUT]: 注册 MV3 Service Worker（sidePanel 行为配置、消息调度与 Alt+Shift+Y 快捷键监听）
 * [POS]: extension/entrypoints 的后台调度中心，连接 youtube.content、commands 与 sidepanel
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { buildYouTubeSummaryPrompt } from '../shared/prompt';
import {
  PENDING_JOB_STORAGE_KEY,
  type ActiveTabResult,
  type RuntimeMessage,
  type SummarizeJob,
} from '../shared/types';
import { normalizeYouTubeUrl } from '../shared/youtube';

function openSidePanelSync(tab?: chrome.tabs.Tab): void {
  if (tab?.id !== undefined) {
    void chrome.sidePanel.open({ tabId: tab.id }).catch(() => {});
    return;
  }
  if (tab?.windowId !== undefined) {
    void chrome.sidePanel.open({ windowId: tab.windowId }).catch(() => {});
  }
}

async function queueSummarizeJob(
  rawUrl: string,
  title?: string,
): Promise<SummarizeJob | null> {
  const normalizedUrl = normalizeYouTubeUrl(rawUrl);
  if (!normalizedUrl) {
    return null;
  }

  const cleanTitle = title?.trim() || undefined;
  const job: SummarizeJob = {
    id: crypto.randomUUID(),
    url: normalizedUrl,
    title: cleanTitle,
    prompt: buildYouTubeSummaryPrompt(normalizedUrl, cleanTitle),
    createdAt: Date.now(),
  };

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
        void queueSummarizeJob(message.url, message.title).then((job) => {
          sendResponse({ ok: Boolean(job) });
        });
        return true;
      }

      if (message.type === 'GET_ACTIVE_YOUTUBE_TAB') {
        void chrome.tabs
          .query({ active: true, lastFocusedWindow: true })
          .then((tabs) => {
            const active = tabs[0];
            const rawUrl = active?.url ?? null;
            const normalizedUrl = rawUrl ? normalizeYouTubeUrl(rawUrl) : null;
            const result: ActiveTabResult = {
              url: rawUrl,
              normalizedUrl,
              title: active?.title,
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

    // 同步触发侧边栏打开，随后将当前 YouTube 视频写入任务队列
    openSidePanelSync(tab);
    if (tab?.url) {
      void queueSummarizeJob(tab.url, tab.title);
    }
  });
});
