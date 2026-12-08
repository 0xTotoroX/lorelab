/**
 * [INPUT]: 后台任务调度、本地总结状态、当前标签页、Gemini 普通标签页的账号路径与内嵌对话的专用消息端口
 * [OUTPUT]: 侧栏总结与全高 Gemini 对话，连接网页煤球的对话操作
 * [POS]: extension/entrypoints/sidepanel 的主控制器，与 background 和 gemini.content 协同工作
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  getLocalSummaryForTab,
  LOCAL_SUMMARY_STORAGE_KEY,
  type LocalSummaryState,
} from '../../shared/local-summary';
import { identifyVideo } from '../../shared/video';
import {
  DOCK_CHAT_PORT,
  type ChatPanelState,
  FRAME_MESSAGE_SOURCE,
  GEMINI_APP_URL,
  GEMINI_ORIGIN,
  HOST_MESSAGE_SOURCE,
  PENDING_JOB_MAX_AGE_MS,
  PENDING_JOB_STORAGE_KEY,
  pageActionKey,
  type PendingPageAction,
  WEBPAGE_MODE_STORAGE_KEY,
  YOUTUBE_MODE_STORAGE_KEY,
  type ActiveTabResult,
  type FrameToHostMessage,
  type HostToFrameMessage,
  type RuntimeMessage,
  type SummarizeJob,
  type SummaryDispatchResult,
  type SummaryMode,
} from '../../shared/types';
import { renderSummaryMarkdown } from './summary-markdown';

type StatusKind = 'info' | 'success' | 'error';

const READY_TIMEOUT_MS = 15_000;
const SEND_TIMEOUT_MS = 18_000;
const GEMINI_ACCOUNT_SESSION_KEY = 'gemini-browser-app-url';
const tabParam = new URLSearchParams(window.location.search).get('tabId');
const panelTabId = tabParam && /^\d+$/.test(tabParam) ? Number(tabParam) : undefined;

const localSourceLabel = document.getElementById('local-source-label') as HTMLSpanElement;
const summaryControls = document.getElementById('summary-controls') as HTMLDivElement;
const startSummaryBtn = document.getElementById('start-summary-btn') as HTMLButtonElement;
const openChatBtn = document.getElementById('open-chat-btn') as HTMLButtonElement;
const statusBar = document.getElementById('status-bar') as HTMLDivElement;
const statusText = document.getElementById('status-text') as HTMLSpanElement;
const grantSite = document.getElementById('grant-site') as HTMLButtonElement;
const statusCloseBtn = document.getElementById('status-close-btn') as HTMLButtonElement;
const geminiPane = document.getElementById('gemini-pane') as HTMLElement;
const summaryPane = document.getElementById('summary-pane') as HTMLElement;
const sourceTitle = document.getElementById('source-title') as HTMLElement;
const sourceDetail = document.getElementById('source-detail') as HTMLElement;
const localStatus = document.getElementById('local-status') as HTMLParagraphElement;
const localResult = document.getElementById('local-result') as HTMLElement;
const localSource = document.getElementById('local-source') as HTMLAnchorElement;
let geminiFrame = document.getElementById('gemini-frame') as HTMLIFrameElement;

let framePort: MessagePort | undefined;
let dockChatPort: chrome.runtime.Port | undefined;
const modes: Record<string, SummaryMode> = {
  [YOUTUBE_MODE_STORAGE_KEY]: 'gemini',
  [WEBPAGE_MODE_STORAGE_KEY]: 'gemini',
};
let statusHideTimer: ReturnType<typeof setTimeout> | null = null;
let activeTab: ActiveTabResult | undefined;
let localSummary: LocalSummaryState | undefined;
let refreshingTab = 0;
let startingSummary = false;
let canStartSummary = false;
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
  grantSite.hidden = true;
  statusBar.dataset.kind = kind;
  statusText.textContent = message;
  statusBar.hidden = false;
  if (autoHideMs !== undefined) {
    statusHideTimer = setTimeout(hideStatus, autoHideMs);
  }
}

function selectedMode(tab?: ActiveTabResult): SummaryMode | undefined {
  const platform = tab?.video?.platform ?? tab?.listingPlatform;
  if (platform === 'youtube') return modes[YOUTUBE_MODE_STORAGE_KEY];
  if (platform === 'bilibili') return 'lorelab-local';
  if (tab?.isSummarizableWebpage) return modes[WEBPAGE_MODE_STORAGE_KEY];
}

function engineLabel(mode: SummaryMode | null): string {
  if (mode === 'lorelab-local') return 'LoreLab';
  if (mode === 'gemini') return 'Gemini';
  return '无可用引擎';
}

function showChat(open: boolean): void {
  summaryPane.hidden = open || !activeTab;
  geminiPane.hidden = !open;
  if (!open) {
    dockChatPort?.disconnect();
    dockChatPort = undefined;
    return;
  }

  const tabId = panelTabId ?? activeTab?.tabId;
  if (tabId === undefined) return;
  if (!dockChatPort) {
    const port = chrome.tabs.connect(tabId, { name: DOCK_CHAT_PORT, frameId: 0 });
    dockChatPort = port;
    port.onMessage.addListener((action: unknown) => {
      if (dockChatPort === port) runChatAction(action);
    });
    port.onDisconnect.addListener(() => {
      // 未注入煤球时由工具栏弹窗提供相同的操作。
      void chrome.runtime.lastError;
      if (dockChatPort === port) dockChatPort = undefined;
    });
  }
  dockChatPort.postMessage({ newChatDisabled: drainingQueue } satisfies ChatPanelState);
}

function runChatAction(action: unknown): boolean {
  if (geminiPane.hidden) return false;
  if (action === 'return-to-summary') {
    showChat(false);
    hideStatus();
    openChatBtn.focus();
    return true;
  }
  if (action === 'new-chat' && !drainingQueue) {
    hideStatus();
    void loadGeminiFrame('new');
    return true;
  }
  return false;
}

function openChat(): void {
  showChat(true);
  if (!drainingQueue) void loadGeminiFrame('open');
}

function geminiAppUrl(url: string | undefined): string | undefined {
  const page = url && URL.parse(url);
  if (!page || page.origin !== GEMINI_ORIGIN) return;

  const route = /^(?:\/u\/(\d+))?\/app(?:\/|$)/.exec(page.pathname);
  if (!route) return;

  const account = route[1] ?? page.searchParams.get('authuser');
  return account && /^\d+$/.test(account) ? `${GEMINI_ORIGIN}/u/${account}/app` : GEMINI_APP_URL;
}

async function preferredGeminiAppUrl(): Promise<string> {
  const tabs = await chrome.tabs.query({ url: `${GEMINI_ORIGIN}/*` }).catch(() => []);
  const orderedTabs = tabs.sort((a, b) =>
    (b.lastAccessed ?? 0) - (a.lastAccessed ?? 0) || Number(b.active) - Number(a.active));
  for (const tab of orderedTabs) {
    const url = geminiAppUrl(tab.url);
    if (url) {
      await chrome.storage.session.set({ [GEMINI_ACCOUNT_SESSION_KEY]: url }).catch(() => {});
      return url;
    }
  }
  const session = await chrome.storage.session.get(GEMINI_ACCOUNT_SESSION_KEY).catch(() => ({}));
  const previous = (session as Record<string, unknown>)[GEMINI_ACCOUNT_SESSION_KEY];
  return (typeof previous === 'string' && geminiAppUrl(previous)) || GEMINI_APP_URL;
}

async function loadGeminiFrame(action: 'open' | 'new' | 'summarize'): Promise<void> {
  const appUrl = await preferredGeminiAppUrl();
  if (action !== 'summarize' && (drainingQueue || geminiPane.hidden)) return;
  const currentUrl = geminiFrame.getAttribute('src');
  if (!currentUrl) {
    geminiFrame.src = appUrl;
    return;
  }
  if (currentUrl === appUrl && action !== 'new') return;

  // 新窗口有独立的消息来源，旧会话迟到的握手会被忽略。
  framePort?.close();
  framePort = undefined;
  const next = geminiFrame.cloneNode(false) as HTMLIFrameElement;
  next.src = appUrl;
  geminiFrame.replaceWith(next);
  geminiFrame = next;
}

function refreshPanel(): void {
  if (!activeTab) {
    return;
  }

  const { video, listingPlatform: listing, isSummarizableWebpage } = activeTab;
  const platform = video?.platform ?? listing;
  const mode = selectedMode(activeTab);
  const local = mode === 'lorelab-local';
  const state = local ? getLocalSummaryForTab(localSummary, activeTab) : undefined;
  const target = listing && state ? identifyVideo(state.url) : video;
  const part = target?.platform === 'bilibili' && target.url ? target.part : 1;
  const blocked = video?.url === null ? video.reason : undefined;
  const phase = state?.phase;
  const running = phase === 'collecting' || phase === 'summarizing' || phase === 'validating';
  const complete = state?.phase === 'complete';
  const unsupported = !platform && !isSummarizableWebpage;
  const listingNeedsPick = Boolean(listing && !state);
  const busy = startingSummary || running || drainingQueue;

  showChat(!geminiPane.hidden);
  canStartSummary = !blocked && !listingNeedsPick && !unsupported && !busy;
  summaryControls.hidden = unsupported;
  startSummaryBtn.hidden = Boolean(blocked) || listingNeedsPick;
  startSummaryBtn.disabled = !canStartSummary;
  startSummaryBtn.textContent = isSummarizableWebpage ? '总结网页' : part > 1 ? `总结第 ${part} P` : '总结视频';

  summaryPane.dataset.phase = blocked ? 'error' : phase ?? 'idle';
  localStatus.hidden = !blocked && (!phase || complete);
  const messages = {
    collecting: isSummarizableWebpage ? '正在提取网页正文…' : part > 1 ? `正在采集第 ${part} P 字幕…` : '正在采集视频字幕…',
    summarizing: '正在生成总结…',
    validating: '正在核对总结…',
  };
  localStatus.textContent =
    blocked ?? (state?.phase === 'error' ? state.message : running ? messages[phase] : '');

  const title =
    state?.title || activeTab.title?.replace(/\s*[-_]\s*(YouTube|哔哩哔哩_bilibili)$/, '').trim();
  const site =
    platform === 'youtube'
      ? 'YouTube'
      : platform === 'bilibili'
        ? '哔哩哔哩'
        : isSummarizableWebpage && activeTab.url
          ? new URL(activeTab.url).hostname
          : '';
  sourceTitle.textContent = title || site;
  const provider = mode ? engineLabel(mode) : '';
  sourceDetail.textContent = [site, part > 1 ? `第 ${part} P` : '', provider]
    .filter(Boolean)
    .join(' · ');
  if (listingNeedsPick) {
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
    localSourceLabel.textContent = isSummarizableWebpage ? '查看原网页' : '查看原视频';
    localSource.href = state.url;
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
      void checkPageAction(res);
      return;
    }
  } catch {
    // 短暂断连时保留已经显示的结果。
  }
  if (!activeTab && revision === refreshingTab) {
    showStatus('无法读取当前标签页，请重新打开侧栏。', 'error');
  }
}

const colorPreference = window.matchMedia('(prefers-color-scheme: dark)');
function syncFrameTheme(): void {
  framePort?.postMessage({
    source: HOST_MESSAGE_SOURCE,
    type: 'HOST_SET_THEME',
    dark: colorPreference.matches,
  } satisfies HostToFrameMessage);
}
colorPreference.addEventListener('change', syncFrameTheme);

function waitForFrameReady(timeoutMs = READY_TIMEOUT_MS): Promise<boolean> {
  if (framePort) return Promise.resolve(true);
  return new Promise((resolve) => {
    const onReady = () => {
      clearTimeout(timer);
      resolve(true);
    };
    const timer = setTimeout(() => {
      readyWaiters.delete(onReady);
      resolve(false);
    }, timeoutMs);
    readyWaiters.add(onReady);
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

    framePort?.postMessage({
      source: HOST_MESSAGE_SOURCE,
      type: 'HOST_INJECT_AND_SEND',
      jobId: job.id,
      prompt: job.prompt,
    } satisfies HostToFrameMessage);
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

  await loadGeminiFrame('summarize');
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

// 只接受当前 iframe 主动交接的端口，空白页和后续跳转的文档都收不到提示词。
window.addEventListener('message', (event: MessageEvent<unknown>) => {
  if (event.origin !== GEMINI_ORIGIN || !event.source || event.source !== geminiFrame.contentWindow) return;
  const data = event.data as Partial<FrameToHostMessage> | null;
  const port = event.ports[0];
  if (data?.source !== FRAME_MESSAGE_SOURCE || data.type !== 'FRAME_READY' || !port) return;

  framePort?.close();
  framePort = port;
  port.addEventListener('close', () => {
    if (framePort === port) framePort = undefined;
  });
  port.onmessage = (reply: MessageEvent<unknown>) => {
    const result = reply.data as Partial<FrameToHostMessage> | null;
    if (port !== framePort || result?.source !== FRAME_MESSAGE_SOURCE) return;
    if (result.type !== 'FRAME_SEND_RESULT' || typeof result.jobId !== 'string' || typeof result.ok !== 'boolean') return;
    const waiter = sendWaiters.get(result.jobId);
    if (waiter) {
      sendWaiters.delete(result.jobId);
      waiter({ ok: result.ok, reason: result.reason });
    }
  };
  syncFrameTheme();
  for (const resolve of readyWaiters) resolve();
  readyWaiters.clear();
});

startSummaryBtn.addEventListener('click', () => { void startSummary(); });
openChatBtn.addEventListener('click', openChat);

async function handlePageAction(tab: ActiveTabResult, pending?: PendingPageAction): Promise<void> {
  if (tab.tabId === undefined || !pending?.id || pending.url !== tab.url) return;
  if (pending.panelPath && chrome.runtime.getURL(pending.panelPath) !== location.href) return;
  const action = (await chrome.runtime.sendMessage({
    type: 'CLAIM_PAGE_PANEL_ACTION', tabId: tab.tabId, id: pending.id,
  } satisfies RuntimeMessage).catch(() => undefined)) as PendingPageAction | undefined;
  if (!action || activeTab?.tabId !== tab.tabId || activeTab?.url !== action.url) return;

  if (action.action === 'chat') {
    openChat();
    return;
  }
  showChat(false);
  refreshPanel();
  await startSummary();
}

async function checkPageAction(tab: ActiveTabResult): Promise<void> {
  if (tab.tabId === undefined) return;
  const key = pageActionKey(tab.tabId);
  const stored = await chrome.storage.session.get(key).catch(() => undefined);
  if (activeTab?.tabId === tab.tabId && activeTab?.url === tab.url) {
    await handlePageAction(tab, stored?.[key] as PendingPageAction | undefined);
  }
}

statusCloseBtn.addEventListener('click', hideStatus);

grantSite.addEventListener('click', async () => {
  if (!activeTab?.isSummarizableWebpage || !activeTab.url) return;
  const { tabId, url } = activeTab;
  const { protocol, hostname } = new URL(url);
  const allowed = await chrome.permissions.request({ origins: [protocol + '//' + hostname + '/*'] })
    .catch(() => false);
  if (activeTab?.tabId !== tabId || activeTab?.url !== url) return;
  if (allowed && selectedMode(activeTab) === 'lorelab-local') {
    void startSummary();
  } else {
    hideStatus();
  }
});

async function startSummary(): Promise<void> {
  if (!canStartSummary) return;
  startingSummary = true;
  showStatus('正在准备总结…', 'info');
  refreshPanel();
  try {
    const mode = selectedMode(activeTab);
    const listingState =
      activeTab?.listingPlatform && mode === 'lorelab-local'
        ? getLocalSummaryForTab(localSummary, activeTab)
        : undefined;
    const result = (await chrome.runtime.sendMessage({
      type: 'SUMMARIZE_CURRENT',
      tabId: panelTabId ?? activeTab?.tabId,
      mode,
      pageUrl: activeTab?.isSummarizableWebpage ? activeTab.url ?? undefined : undefined,
      video: listingState
        ? { url: listingState.url, title: listingState.title, listing: listingState.listing }
        : undefined,
    } satisfies RuntimeMessage)) as SummaryDispatchResult | undefined;

    if (!result?.ok) {
      showStatus(result?.message ?? '无法开始总结，请重试。', 'error');
      grantSite.hidden = !result?.needsPageAccess;
      return;
    }
    if (result.job) {
      enqueueJob(result.job);
      return;
    }
    showChat(false);
    hideStatus();
  } catch {
    showStatus('无法读取当前标签页信息，请重试', 'error');
  } finally {
    startingSummary = false;
    refreshPanel();
  }
}

chrome?.runtime?.onMessage?.addListener((message: RuntimeMessage, sender, sendResponse) => {
  if (message?.type === 'PANEL_CHAT_CONTROL' && sender.url === chrome.runtime.getURL('popup.html') &&
      message.tabId === (panelTabId ?? activeTab?.tabId) && !geminiPane.hidden) {
    if (message.action) sendResponse(runChatAction(message.action));
    else sendResponse({ newChatDisabled: drainingQueue } satisfies ChatPanelState);
    return;
  }
  if (message?.type === 'PENDING_JOB_AVAILABLE' && message.job) {
    enqueueJob(message.job);
    return;
  }
  if (message?.type === 'SUMMARY_ERROR_NOTICE' && typeof message.message === 'string') {
    const contextTabId = panelTabId ?? activeTab?.tabId;
    if (message.tabId !== undefined && contextTabId !== undefined && message.tabId !== contextTabId) {
      return;
    }
    showStatus(message.message, 'error');
  }
});

chrome?.storage?.onChanged?.addListener((changes, areaName) => {
  if (areaName === 'session') {
    if (activeTab?.tabId !== undefined) {
      const pending = changes[pageActionKey(activeTab.tabId)]?.newValue as PendingPageAction | undefined;
      if (pending) void handlePageAction(activeTab, pending);
    }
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
    for (const key of Object.keys(modes)) {
      if (key in changes) {
        modes[key] = changes[key].newValue === 'lorelab-local' ? 'lorelab-local' : 'gemini';
        refreshPanel();
      }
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
    .get(Object.keys(modes))
    .then((stored) => {
      for (const key of Object.keys(modes)) {
        modes[key] = stored[key] === 'lorelab-local' ? 'lorelab-local' : 'gemini';
      }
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
