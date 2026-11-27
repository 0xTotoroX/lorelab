/**
 * [INPUT]: 依赖 shared/prompt 的提示词与指令构建器、shared/types 的任务/模式/消息契约
 * [OUTPUT]: 驱动侧边栏上下文自适应单行操作条（YouTube 内联双模式切换 / 网页总结）、本地指令交接与 Gemini iframe 握手发送
 * [POS]: extension/entrypoints/sidepanel 的主控制器，与 background 和 gemini.content 协同工作
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  buildWebpageSummaryPrompt,
  buildYouTubeLocalCommand,
  buildYouTubeSummaryPrompt,
} from '../../shared/prompt';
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

type StatusKind = 'info' | 'success' | 'error';

const READY_TIMEOUT_MS = 15_000;
const SEND_TIMEOUT_MS = 14_000;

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
const handoffBar = document.getElementById(
  'local-handoff-bar',
) as HTMLDivElement;
const handoffText = document.getElementById(
  'local-handoff-text',
) as HTMLSpanElement;
const handoffRecopyBtn = document.getElementById(
  'local-recopy-btn',
) as HTMLButtonElement;
const handoffFallbackBtn = document.getElementById(
  'local-fallback-gemini-btn',
) as HTMLButtonElement;
const handoffCloseBtn = document.getElementById(
  'local-close-btn',
) as HTMLButtonElement;
const geminiFrame = document.getElementById(
  'gemini-frame',
) as HTMLIFrameElement;

let frameReady = false;
let currentMode: YouTubeSummaryMode = 'gemini';
let statusHideTimer: ReturnType<typeof setTimeout> | null = null;
let lastLocalJob: SummarizeJob | null = null;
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

function hideHandoffBar(): void {
  handoffBar.hidden = true;
}

function showHandoffBar(message: string): void {
  handoffText.textContent = message;
  handoffBar.hidden = false;
}

function applyModeState(mode: YouTubeSummaryMode): void {
  currentMode = mode;
  modeGeminiBtn.setAttribute('aria-pressed', String(mode === 'gemini'));
  modeLocalBtn.setAttribute('aria-pressed', String(mode === 'lorelab-local'));
}

function updateToolbarForContext(
  isYouTube: boolean,
  mode: YouTubeSummaryMode = currentMode,
): void {
  modeSwitcher.hidden = !isYouTube;
  if (isYouTube) {
    summarizeBtn.textContent =
      mode === 'lorelab-local' ? '复制本地指令' : '总结视频';
    return;
  }
  summarizeBtn.textContent = '总结当前页';
}

async function setYouTubeMode(mode: YouTubeSummaryMode): Promise<void> {
  applyModeState(mode);
  if (!modeSwitcher.hidden) {
    updateToolbarForContext(true, mode);
  }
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
  try {
    const res = (await chrome.runtime.sendMessage({
      type: 'GET_ACTIVE_TAB',
    } satisfies RuntimeMessage)) as ActiveTabResult | undefined;

    if (res) {
      updateToolbarForContext(Boolean(res.isYouTube));
    }
  } catch {
    // 忽略瞬时后台唤醒失败，避免误隐藏已展开的 YouTube 模式切换栏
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
  if (job.targetKind === 'youtube' && job.mode === 'lorelab-local') {
    hideStatus();
    lastLocalJob = job;
    const copied = await copyFallback(job.prompt);
    if (copied) {
      showHandoffBar(
        '已复制 LoreLab 本地总结指令（《单篇内容总结》），请粘贴到终端或 Agent 运行',
      );
    } else {
      showHandoffBar(
        '未能自动写入剪贴板，请点击“再次复制”获取 LoreLab 本地总结指令',
      );
    }
    return;
  }

  hideHandoffBar();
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
    ? `自动发送失败${detail}，已将提示词复制到剪贴板，请直接粘贴发送。`
    : `自动发送失败${detail}，请手动输入或重试。`;
  showStatus(hint, 'error');
}

async function drainQueue(): Promise<void> {
  if (drainingQueue) {
    return;
  }
  drainingQueue = true;
  try {
    while (jobQueue.length > 0) {
      const next = jobQueue.shift();
      if (next) {
        await processJob(next);
      }
    }
  } finally {
    drainingQueue = false;
  }
}

function enqueueJob(job: SummarizeJob): void {
  if (!job?.id || handledJobIds.has(job.id)) {
    return;
  }
  if (Date.now() - job.createdAt > PENDING_JOB_MAX_AGE_MS) {
    return;
  }

  if (job.targetKind === 'youtube') {
    updateToolbarForContext(true, job.mode);
  }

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

statusCloseBtn.addEventListener('click', hideStatus);
handoffCloseBtn.addEventListener('click', hideHandoffBar);

modeGeminiBtn.addEventListener('click', () => {
  void setYouTubeMode('gemini');
});

modeLocalBtn.addEventListener('click', () => {
  void setYouTubeMode('lorelab-local');
});

handoffRecopyBtn.addEventListener('click', async () => {
  if (!lastLocalJob) {
    return;
  }
  const ok = await copyFallback(lastLocalJob.prompt);
  if (ok) {
    handoffRecopyBtn.textContent = '已复制';
    setTimeout(() => {
      handoffRecopyBtn.textContent = '再次复制';
    }, 1500);
  }
});

handoffFallbackBtn.addEventListener('click', () => {
  if (!lastLocalJob) {
    return;
  }
  hideHandoffBar();
  enqueueJob({
    id: crypto.randomUUID(),
    url: lastLocalJob.url,
    title: lastLocalJob.title,
    prompt: buildYouTubeSummaryPrompt(lastLocalJob.url, lastLocalJob.title),
    targetKind: 'youtube',
    mode: 'gemini',
    createdAt: Date.now(),
  });
});

summarizeBtn.addEventListener('click', async () => {
  summarizeBtn.disabled = true;
  try {
    const res = (await chrome.runtime.sendMessage({
      type: 'GET_ACTIVE_TAB',
    } satisfies RuntimeMessage)) as ActiveTabResult | undefined;

    if (res?.isYouTube && res.normalizedYouTubeUrl) {
      const cleanTitle =
        res.title?.replace(/\s*-\s*YouTube$/, '').trim() || undefined;
      const prompt =
        currentMode === 'lorelab-local'
          ? buildYouTubeLocalCommand(res.normalizedYouTubeUrl, cleanTitle)
          : buildYouTubeSummaryPrompt(res.normalizedYouTubeUrl, cleanTitle);

      enqueueJob({
        id: crypto.randomUUID(),
        url: res.normalizedYouTubeUrl,
        title: cleanTitle,
        prompt,
        targetKind: 'youtube',
        mode: currentMode,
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

    showStatus('当前页面不支持总结（需为网页或 YouTube 视频）', 'info', 3000);
  } catch {
    showStatus('无法读取当前标签页信息，请重试', 'error');
  } finally {
    summarizeBtn.disabled = false;
  }
});

newChatBtn.addEventListener('click', () => {
  frameReady = false;
  hideStatus();
  hideHandoffBar();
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
      void refreshActiveTabContext();
    }
  }
});

chrome?.tabs?.onActivated?.addListener(() => {
  void refreshActiveTabContext();
});

chrome?.tabs?.onUpdated?.addListener((_tabId, changeInfo) => {
  if (changeInfo.url || changeInfo.status === 'complete') {
    void refreshActiveTabContext();
  }
});

if (chrome?.storage?.local) {
  void chrome.storage.local
    .get(YOUTUBE_MODE_STORAGE_KEY)
    .then((stored) => {
      const saved = stored[YOUTUBE_MODE_STORAGE_KEY];
      applyModeState(saved === 'lorelab-local' ? 'lorelab-local' : 'gemini');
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
    .get(PENDING_JOB_STORAGE_KEY)
    .then((stored) => {
      const pending = stored[PENDING_JOB_STORAGE_KEY] as
        | SummarizeJob
        | undefined;
      if (pending) {
        enqueueJob(pending);
      }
    })
    .catch(() => {});
}
