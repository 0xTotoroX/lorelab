/**
 * [INPUT]: 依赖 shared/prompt 的 buildYouTubeSummaryPrompt、shared/types 的任务与跨框架消息契约
 * [OUTPUT]: 驱动侧边栏顶部工具条、状态提示与 Gemini iframe 握手发送及剪贴板兜底
 * [POS]: extension/entrypoints/sidepanel 的主控制器，与 background 和 gemini.content 协同工作
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { buildYouTubeSummaryPrompt } from '../../shared/prompt';
import {
  FRAME_MESSAGE_SOURCE,
  GEMINI_APP_URL,
  GEMINI_ORIGIN,
  HOST_MESSAGE_SOURCE,
  PENDING_JOB_MAX_AGE_MS,
  PENDING_JOB_STORAGE_KEY,
  type ActiveTabResult,
  type FrameToHostMessage,
  type HostToFrameMessage,
  type RuntimeMessage,
  type SummarizeJob,
} from '../../shared/types';

type StatusKind = 'info' | 'success' | 'error';

const READY_TIMEOUT_MS = 15_000;
const SEND_TIMEOUT_MS = 14_000;

const summarizeBtn = document.getElementById(
  'summarize-btn',
) as HTMLButtonElement;
const newChatBtn = document.getElementById('new-chat-btn') as HTMLButtonElement;
const statusBar = document.getElementById('status-bar') as HTMLDivElement;
const statusText = document.getElementById('status-text') as HTMLSpanElement;
const statusCloseBtn = document.getElementById(
  'status-close-btn',
) as HTMLButtonElement;
const geminiFrame = document.getElementById(
  'gemini-frame',
) as HTMLIFrameElement;

let frameReady = false;
let statusHideTimer: ReturnType<typeof setTimeout> | null = null;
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

  handledJobIds.add(job.id);
  jobQueue.push(job);
  void chrome.storage.session.remove(PENDING_JOB_STORAGE_KEY).catch(() => {});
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

summarizeBtn.addEventListener('click', async () => {
  summarizeBtn.disabled = true;
  try {
    const res = (await chrome.runtime.sendMessage({
      type: 'GET_ACTIVE_YOUTUBE_TAB',
    } satisfies RuntimeMessage)) as ActiveTabResult | undefined;

    if (!res?.normalizedUrl) {
      showStatus('当前标签页不是 YouTube 视频页', 'info', 3000);
      return;
    }

    const cleanTitle = res.title?.replace(/\s*-\s*YouTube$/, '').trim();
    const job: SummarizeJob = {
      id: crypto.randomUUID(),
      url: res.normalizedUrl,
      title: cleanTitle || undefined,
      prompt: buildYouTubeSummaryPrompt(res.normalizedUrl, cleanTitle),
      createdAt: Date.now(),
    };
    enqueueJob(job);
  } catch {
    showStatus('无法读取当前标签页信息，请重试', 'error');
  } finally {
    summarizeBtn.disabled = false;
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

chrome.runtime.onMessage.addListener((message: RuntimeMessage) => {
  if (message?.type === 'PENDING_JOB_AVAILABLE' && message.job) {
    enqueueJob(message.job);
  }
});

chrome.storage.onChanged.addListener((changes, areaName) => {
  if (areaName !== 'session') {
    return;
  }
  const entry = changes[PENDING_JOB_STORAGE_KEY];
  if (entry?.newValue) {
    enqueueJob(entry.newValue as SummarizeJob);
  }
});

void chrome.storage.session
  .get(PENDING_JOB_STORAGE_KEY)
  .then((stored) => {
    const pending = stored[PENDING_JOB_STORAGE_KEY] as SummarizeJob | undefined;
    if (pending) {
      enqueueJob(pending);
    }
  })
  .catch(() => {});
