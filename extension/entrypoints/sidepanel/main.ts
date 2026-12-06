/**
 * [INPUT]: Gemini 提示词、后台本地总结状态及当前标签页
 * [OUTPUT]: 当前来源与总结视图、按需加载的 Gemini 对话及任务发送
 * [POS]: extension/entrypoints/sidepanel 的主控制器，与 background 和 gemini.content 协同工作
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  buildWebpageSummaryPrompt,
  buildYouTubeSummaryPrompt,
} from '../../shared/prompt';
import {
  getLocalSummaryForTab,
  LOCAL_SUMMARY_STORAGE_KEY,
  type LocalSummaryStart,
  type LocalSummaryState,
} from '../../shared/local-summary';
import { identifyVideo } from '../../shared/video';
import {
  FRAME_MESSAGE_SOURCE,
  GEMINI_APP_URL,
  GEMINI_ORIGIN,
  HOST_MESSAGE_SOURCE,
  PENDING_JOB_MAX_AGE_MS,
  PENDING_JOB_STORAGE_KEY,
  YOUTUBE_MODE_STORAGE_KEY,
  type ActiveTabResult,
  type FrameToHostMessage,
  type HostToFrameMessage,
  type RuntimeMessage,
  type SummarizeJob,
  type YouTubeSummaryMode,
} from '../../shared/types';
import { renderSummaryMarkdown } from './summary-markdown';

type StatusKind = 'info' | 'success' | 'error';

const READY_TIMEOUT_MS = 15_000;
const SEND_TIMEOUT_MS = 18_000;
const tabParam = new URLSearchParams(window.location.search).get('tabId');
const panelTabId = tabParam && /^\d+$/.test(tabParam) ? Number(tabParam) : undefined;

const summarizeBtn = document.getElementById(
  'summarize-btn',
) as HTMLButtonElement;
const modeSwitcher = document.getElementById('mode-switcher') as HTMLDivElement;
const newChatBtn = document.getElementById('new-chat-btn') as HTMLButtonElement;
const modeGeminiBtn = document.getElementById(
  'mode-gemini',
) as HTMLButtonElement;
const modeLocalBtn = document.getElementById('mode-local') as HTMLButtonElement;
const statusBar = document.getElementById('status-bar') as HTMLDivElement;
const statusText = document.getElementById('status-text') as HTMLSpanElement;
const statusCloseBtn = document.getElementById(
  'status-close-btn',
) as HTMLButtonElement;
const geminiPane = document.getElementById('gemini-pane') as HTMLElement;
const toolbar = document.querySelector<HTMLElement>('.toolbar')!;
const summaryView = document.querySelector<HTMLButtonElement>('#summary-view')!;
const chatView = document.querySelector<HTMLButtonElement>('#chat-view')!;
const summaryPane = document.querySelector<HTMLElement>('#summary-pane')!;
const sourceTitle = document.querySelector<HTMLElement>('#source-title')!;
const sourceDetail = document.querySelector<HTMLElement>('#source-detail')!;
const actionLabel = document.querySelector<HTMLElement>('#action-label')!;
const localStatus = document.getElementById('local-status') as HTMLParagraphElement;
const localResult = document.getElementById('local-result') as HTMLElement;
const localSource = document.getElementById('local-source') as HTMLAnchorElement;
const geminiFrame = document.getElementById(
  'gemini-frame',
) as HTMLIFrameElement;

let frameReady = false;
let currentMode: YouTubeSummaryMode = 'gemini';
let statusHideTimer: ReturnType<typeof setTimeout> | null = null;
let activeTab: ActiveTabResult | undefined;
let localSummary: LocalSummaryState | undefined;
let refreshingTab = 0;
let startingSummary = false;
let renderedMarkdown = '';
const handledJobIds = new Set<string>();
const jobQueue: SummarizeJob[] = [];
let drainingQueue = false;

const readyWaiters = new Set<() => void>();
const sendWaiters = new Map<
  string,
  (result: { ok: boolean; reason?: string }) => void
>();

function clearStatusTimer(): void {
  if (statusHideTimer !== null) {
    clearTimeout(statusHideTimer);
    statusHideTimer = null;
  }
}

function hideStatus(): void {
  clearStatusTimer();
  statusBar.hidden = true;
}

function showStatus(
  message: string,
  kind: StatusKind,
  autoHideMs?: number,
): void {
  clearStatusTimer();
  statusBar.dataset.kind = kind;
  statusText.textContent = message;
  statusBar.hidden = false;
  if (autoHideMs !== undefined) {
    statusHideTimer = setTimeout(hideStatus, autoHideMs);
  }
}

function applyModeState(mode: YouTubeSummaryMode): void {
  currentMode = mode;
  modeGeminiBtn.setAttribute('aria-pressed', String(mode === 'gemini'));
  modeLocalBtn.setAttribute('aria-pressed', String(mode === 'lorelab-local'));
}

function showChat(open: boolean): void {
  summaryPane.hidden = open || !activeTab;
  geminiPane.hidden = !open;
  newChatBtn.hidden = !open;
  summaryView.setAttribute('aria-pressed', String(!open));
  chatView.setAttribute('aria-pressed', String(open));
  if (open && !geminiFrame.hasAttribute('src')) geminiFrame.src = GEMINI_APP_URL;
}

function refreshPanel(): void {
  if (!activeTab) return;
  const { video, listingPlatform: listing, isSummarizableWebpage } = activeTab;
  const platform = video?.platform ?? listing;
  const local = platform === 'bilibili' || (platform === 'youtube' && currentMode === 'lorelab-local');
  const state = local ? getLocalSummaryForTab(localSummary, activeTab) : undefined;
  const target = listing && state ? identifyVideo(state.url) : video;
  const part = target?.platform === 'bilibili' && target.url ? target.part : 1;
  const blocked = video?.url === null ? video.reason : undefined;
  const phase = state?.phase;
  const running = phase === 'collecting' || phase === 'summarizing' || phase === 'validating';
  const complete = state?.phase === 'complete';
  const unsupported = !platform && !isSummarizableWebpage;

  toolbar.hidden = platform === 'bilibili';
  showChat(!toolbar.hidden && !geminiPane.hidden);
  modeSwitcher.hidden = platform !== 'youtube';
  summarizeBtn.hidden = Boolean(listing || blocked || unsupported || running);
  summarizeBtn.disabled = startingSummary || (!local && drainingQueue);
  newChatBtn.disabled = drainingQueue;
  actionLabel.textContent = part > 1 ? `总结第 ${part} P` : video ? '总结视频' : '总结当前页';
  if (complete) actionLabel.textContent = '重新总结';

  summaryPane.dataset.phase = blocked ? 'error' : phase ?? 'idle';
  localStatus.hidden = !blocked && (!phase || complete);
  const messages = {
    collecting: part > 1 ? `正在采集第 ${part} P 字幕…` : '正在采集视频字幕…',
    summarizing: '正在生成总结…',
    validating: '正在核对总结…',
  };
  localStatus.textContent = blocked ?? (state?.phase === 'error' ? state.message : running ? messages[phase] : '');

  const title = state?.title || activeTab.title?.replace(/\s*[-_]\s*(YouTube|哔哩哔哩_bilibili)$/, '').trim();
  const site = platform === 'youtube' ? 'YouTube' : platform === 'bilibili' ? '哔哩哔哩'
    : isSummarizableWebpage && activeTab.url ? new URL(activeTab.url).hostname : '';
  sourceTitle.textContent = title || site;
  const provider = platform === 'bilibili' ? '本地' : 'Gemini';
  sourceDetail.textContent = [site, part > 1 ? `第 ${part} P` : '', platform === 'youtube' ? '' : provider]
    .filter(Boolean).join(' · ');
  if (listing && !state) {
    sourceTitle.textContent = '选择要总结的视频';
    sourceDetail.textContent = '鼠标移到封面，点击左上角的小煤球';
  } else if (unsupported) {
    sourceTitle.textContent = '当前页面无法总结';
    sourceDetail.textContent = '请打开网页或视频';
  }

  localResult.hidden = !complete;
  localSource.hidden = !complete;
  if (complete) {
    // 默认模板已补齐原标题，侧栏的来源区只展示一次。
    const heading = `# ${state.title}\n`;
    const body = state.markdown.startsWith(heading) ? state.markdown.slice(heading.length) : state.markdown;
    if (renderedMarkdown !== body) {
      localResult.replaceChildren(renderSummaryMarkdown(body));
      renderedMarkdown = body;
      summaryPane.scrollTop = 0;
    }
    localSource.href = state.url;
  }
}

async function setYouTubeMode(mode: YouTubeSummaryMode): Promise<void> {
  applyModeState(mode);
  hideStatus();
  refreshPanel();
  await chrome?.storage?.local
    ?.set({ [YOUTUBE_MODE_STORAGE_KEY]: mode })
    .catch(() => {});
  if (typeof chrome?.runtime?.sendMessage === 'function') {
    void refreshActiveTabContext();
  }
}

async function refreshActiveTabContext(): Promise<void> {
  if (typeof chrome?.runtime?.sendMessage !== 'function') {
    return;
  }
  const revision = ++refreshingTab;
  try {
    const res = (await chrome.runtime.sendMessage({
      type: 'GET_ACTIVE_TAB',
      tabId: panelTabId,
    } satisfies RuntimeMessage)) as ActiveTabResult | undefined;

    if (revision !== refreshingTab) return;
    if (res) {
      const previousUrl = activeTab?.video?.url ?? activeTab?.url;
      if (activeTab && (activeTab.tabId !== res.tabId || previousUrl !== (res.video?.url ?? res.url))) {
        showChat(false);
        hideStatus();
        summaryPane.scrollTop = 0;
      }
      activeTab = res;
      refreshPanel();
      return;
    }
  } catch {
    // 短暂断连时保留已经显示的结果。
  }
  if (!activeTab && revision === refreshingTab) {
    toolbar.hidden = false;
    showStatus('无法读取当前标签页，请重新打开侧栏。', 'error');
  }
}

function postToFrame(msg: HostToFrameMessage): void {
  geminiFrame.contentWindow?.postMessage(msg, GEMINI_ORIGIN);
}

function markFrameReady(): void {
  frameReady = true;
  for (const resolve of readyWaiters) {
    resolve();
  }
  readyWaiters.clear();
}

function waitForFrameReady(timeoutMs = READY_TIMEOUT_MS): Promise<boolean> {
  if (frameReady) {
    return Promise.resolve(true);
  }

  return new Promise((resolve) => {
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let timeoutTimer: ReturnType<typeof setTimeout> | null = null;

    const cleanup = () => {
      if (pingTimer !== null) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
      if (timeoutTimer !== null) {
        clearTimeout(timeoutTimer);
        timeoutTimer = null;
      }
      readyWaiters.delete(onReady);
    };

    const onReady = () => {
      cleanup();
      resolve(true);
    };

    readyWaiters.add(onReady);
    postToFrame({ source: HOST_MESSAGE_SOURCE, type: 'HOST_PING_READY' });

    pingTimer = setInterval(() => {
      if (frameReady) {
        onReady();
        return;
      }
      postToFrame({ source: HOST_MESSAGE_SOURCE, type: 'HOST_PING_READY' });
    }, 350);

    timeoutTimer = setTimeout(() => {
      cleanup();
      resolve(false);
    }, timeoutMs);
  });
}

function dispatchToFrame(
  job: SummarizeJob,
  timeoutMs = SEND_TIMEOUT_MS,
): Promise<{ ok: boolean; reason?: string }> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      sendWaiters.delete(job.id);
      resolve({ ok: false, reason: '等待 Gemini 响应超时' });
    }, timeoutMs);

    sendWaiters.set(job.id, (result) => {
      clearTimeout(timer);
      resolve(result);
    });

    postToFrame({
      source: HOST_MESSAGE_SOURCE,
      type: 'HOST_INJECT_AND_SEND',
      jobId: job.id,
      prompt: job.prompt,
    });
  });
}

async function copyFallback(prompt: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(prompt);
    return true;
  } catch {
    return false;
  }
}

async function processJob(job: SummarizeJob): Promise<void> {
  showStatus('正在发送至 Gemini…', 'info');

  const ready = await waitForFrameReady();
  if (!ready) {
    const copied = await copyFallback(job.prompt);
    const hint = copied
      ? 'Gemini 页面尚未就绪，已将总结提示词复制到剪贴板，请直接粘贴发送。'
      : 'Gemini 页面尚未就绪，请检查登录状态后重试。';
    showStatus(hint, 'error');
    return;
  }

  const result = await dispatchToFrame(job);
  if (result.ok) {
    showStatus('已发送至 Gemini', 'success', 2000);
    return;
  }

  const copied = await copyFallback(job.prompt);
  const detail = result.reason ? `（${result.reason}）` : '';
  const hint = copied
    ? `自动发送未完成${detail}。提示词已复制，请先检查对话，再按需粘贴。`
    : `自动发送未完成${detail}，请检查对话后重试。`;
  showStatus(hint, 'error');
}

async function drainQueue(): Promise<void> {
  if (drainingQueue) {
    return;
  }
  drainingQueue = true;
  refreshPanel();
  try {
    while (jobQueue.length > 0) {
      const next = jobQueue.shift();
      if (next) {
        await processJob(next);
      }
    }
  } finally {
    drainingQueue = false;
    refreshPanel();
  }
}

function enqueueJob(job: SummarizeJob): void {
  if (!job?.id || job.mode !== 'gemini' || handledJobIds.has(job.id)) {
    return;
  }
  if (Date.now() - job.createdAt > PENDING_JOB_MAX_AGE_MS) {
    return;
  }

  const contextTabId = panelTabId ?? activeTab?.tabId;
  if (job.panelPath && chrome.runtime.getURL(job.panelPath) !== window.location.href) return;
  if (job.tabId !== undefined && contextTabId !== undefined && job.tabId !== contextTabId) return;

  showChat(true);
  handledJobIds.add(job.id);
  jobQueue.push(job);
  void chrome?.storage?.session
    ?.remove(PENDING_JOB_STORAGE_KEY)
    .catch(() => {});
  void drainQueue();
}

// 严格校验来自扩展内嵌 Gemini iframe 的消息
window.addEventListener('message', (event: MessageEvent<unknown>) => {
  if (
    event.origin !== GEMINI_ORIGIN ||
    event.source !== geminiFrame.contentWindow
  ) {
    return;
  }

  const data = event.data as Partial<FrameToHostMessage> | null;
  if (!data || data.source !== FRAME_MESSAGE_SOURCE) {
    return;
  }

  if (data.type === 'FRAME_READY') {
    markFrameReady();
    return;
  }

  if (data.type === 'FRAME_SEND_RESULT' && typeof data.jobId === 'string') {
    const waiter = sendWaiters.get(data.jobId);
    if (waiter) {
      sendWaiters.delete(data.jobId);
      waiter({ ok: Boolean(data.ok), reason: data.reason });
    }
  }
});

geminiFrame.addEventListener('load', () => {
  postToFrame({ source: HOST_MESSAGE_SOURCE, type: 'HOST_PING_READY' });
});

summaryView.addEventListener('click', () => showChat(false));
chatView.addEventListener('click', () => showChat(true));
statusCloseBtn.addEventListener('click', hideStatus);

modeGeminiBtn.addEventListener('click', () => {
  void setYouTubeMode('gemini');
});

modeLocalBtn.addEventListener('click', () => {
  void setYouTubeMode('lorelab-local');
});

summarizeBtn.addEventListener('click', async () => {
  startingSummary = true;
  hideStatus();
  refreshPanel();
  try {
    const res = (await chrome.runtime.sendMessage({
      type: 'GET_ACTIVE_TAB',
      tabId: panelTabId,
      captureText: true,
    } satisfies RuntimeMessage)) as ActiveTabResult | undefined;

    if (res) activeTab = res;
    if (res?.video) {
      const video = res.video;
      if (!video.url) return;
      if (video.platform === 'bilibili' || currentMode === 'lorelab-local') {
        if (res.tabId === undefined) throw new Error('Missing video tab');
        const started = (await chrome.runtime.sendMessage({
          type: 'START_LOCAL_SUMMARY',
          tabId: res.tabId,
        } satisfies RuntimeMessage)) as LocalSummaryStart | undefined;
        if (!started?.ok) showStatus(started?.message ?? '无法开始本地总结。', 'error');
        return;
      }
      const cleanTitle =
        res.title?.replace(/\s*-\s*YouTube$/, '').trim() || undefined;
      enqueueJob({
        id: crypto.randomUUID(),
        url: video.url,
        title: cleanTitle,
        prompt: buildYouTubeSummaryPrompt(video.url, cleanTitle),
        targetKind: 'youtube',
        mode: 'gemini',
        createdAt: Date.now(),
      });
      return;
    }

    if (res?.isSummarizableWebpage && res.url) {
      const cleanTitle = res.title?.trim() || undefined;
      enqueueJob({
        id: crypto.randomUUID(),
        url: res.url,
        title: cleanTitle,
        prompt: buildWebpageSummaryPrompt(res.url, cleanTitle, res.pageText),
        targetKind: 'webpage',
        mode: 'gemini',
        createdAt: Date.now(),
      });
      return;
    }

    showStatus('当前页面不支持总结。', 'info', 3000);
  } catch {
    showStatus('无法读取当前标签页信息，请重试', 'error');
  } finally {
    startingSummary = false;
    refreshPanel();
  }
});

newChatBtn.addEventListener('click', () => {
  frameReady = false;
  hideStatus();
  // 先置空再恢复地址，确保即使当前停留在 /app 也强制开启全新会话
  geminiFrame.src = 'about:blank';
  queueMicrotask(() => {
    geminiFrame.src = GEMINI_APP_URL;
  });
});

chrome?.runtime?.onMessage?.addListener((message: RuntimeMessage) => {
  if (message?.type === 'PENDING_JOB_AVAILABLE' && message.job) {
    enqueueJob(message.job);
  }
});

chrome?.storage?.onChanged?.addListener((changes, areaName) => {
  if (areaName === 'session') {
    if (LOCAL_SUMMARY_STORAGE_KEY in changes) {
      localSummary = changes[LOCAL_SUMMARY_STORAGE_KEY].newValue as LocalSummaryState | undefined;
      if (getLocalSummaryForTab(localSummary, activeTab)?.phase === 'collecting') showChat(false);
      refreshPanel();
    }
    const entry = changes[PENDING_JOB_STORAGE_KEY];
    if (entry?.newValue) {
      enqueueJob(entry.newValue as SummarizeJob);
    }
    return;
  }

  if (areaName === 'local') {
    const modeEntry = changes[YOUTUBE_MODE_STORAGE_KEY];
    if (modeEntry?.newValue !== undefined) {
      const nextMode: YouTubeSummaryMode =
        modeEntry.newValue === 'lorelab-local' ? 'lorelab-local' : 'gemini';
      applyModeState(nextMode);
      refreshPanel();
      void refreshActiveTabContext();
    }
  }
});

chrome?.tabs?.onActivated?.addListener(() => {
  void refreshActiveTabContext();
});

chrome?.tabs?.onUpdated?.addListener((tabId, changeInfo) => {
  const currentTabId = panelTabId ?? activeTab?.tabId;
  if (currentTabId !== undefined && currentTabId !== tabId) return;
  if (changeInfo.url || changeInfo.title || changeInfo.status === 'complete') {
    void refreshActiveTabContext();
  }
});

if (chrome?.storage?.local) {
  void chrome.storage.local
    .get(YOUTUBE_MODE_STORAGE_KEY)
    .then((stored) => {
      const saved = stored[YOUTUBE_MODE_STORAGE_KEY];
      applyModeState(saved === 'lorelab-local' ? 'lorelab-local' : 'gemini');
      refreshPanel();
      void refreshActiveTabContext();
    })
    .catch(() => {
      void refreshActiveTabContext();
    });
} else {
  void refreshActiveTabContext();
}

if (chrome?.storage?.session) {
  void chrome.storage.session
    .get([PENDING_JOB_STORAGE_KEY, LOCAL_SUMMARY_STORAGE_KEY])
    .then((stored) => {
      localSummary = stored[LOCAL_SUMMARY_STORAGE_KEY] as LocalSummaryState | undefined;
      refreshPanel();
      const pending = stored[PENDING_JOB_STORAGE_KEY] as
        | SummarizeJob
        | undefined;
      if (pending) {
        enqueueJob(pending);
      }
    })
    .catch(() => {});
}
