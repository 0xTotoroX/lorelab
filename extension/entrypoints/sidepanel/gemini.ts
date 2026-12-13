/**
 * [INPUT]: 独立 Gemini iframe、账号偏好、专用消息端口
 * [OUTPUT]: 空白对话、一次性发送、按对话地址恢复和引用消息转交
 * [POS]: 只有当前侧栏持有的窗口能接收正文
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import {
  GEMINI_APP_URL, GEMINI_ORIGIN, FRAME_MESSAGE_SOURCE, HOST_MESSAGE_SOURCE,
  type FrameToHostMessage, type HostToFrameMessage,
} from '../../shared/types';
import type { createReferences } from './references';

const accountKey = 'gemini-browser-app-url';

function appUrl(raw?: string) {
  const page = raw && URL.parse(raw);
  if (!page || page.origin !== GEMINI_ORIGIN) return;
  const match = /^(?:\/u\/(\d+))?\/app(?:\/|$)/.exec(page.pathname);
  if (!match) return;
  const account = match[1] ?? page.searchParams.get('authuser');
  return account && /^\d+$/.test(account) ? `${GEMINI_ORIGIN}/u/${account}/app` : GEMINI_APP_URL;
}

async function preferredApp(): Promise<string> {
  const tabs = await chrome.tabs.query({ url: GEMINI_ORIGIN + '/*' }).catch(() => []);
  tabs.sort((a, b) => (b.lastAccessed ?? 0) - (a.lastAccessed ?? 0) || Number(b.active) - Number(a.active));
  for (const tab of tabs) {
    const url = appUrl(tab.url);
    if (!url) continue;
    await chrome.storage.session.set({ [accountKey]: url }).catch(() => {});
    return url;
  }
  const previous = (await chrome.storage.session.get(accountKey))[accountKey];
  return (typeof previous === 'string' && appUrl(previous)) || GEMINI_APP_URL;
}

export function validThread(raw: string) {
  const url = URL.parse(raw);
  return url?.origin === GEMINI_ORIGIN && /^\/(?:u\/\d+\/)?app\/[a-zA-Z0-9_-]+\/?$/.test(url.pathname)
    && !url.username && !url.password && !url.search && !url.hash;
}

export function connectGemini(onThread: (id: string, url: string, answered: boolean) => void,
  references: ReturnType<typeof createReferences>) {
  let frame = document.getElementById('gemini-frame') as HTMLIFrameElement;
  let port: MessagePort | undefined;
  let job: string | undefined;
  let loadedThread: string | undefined;
  let dirty = false;
  let generation = 0;
  let ready: (() => void) | undefined;
  let result: ((error?: string) => void) | undefined;
  let route: string | undefined;
  const color = matchMedia('(prefers-color-scheme: dark)');
  const syncTheme = () => port?.postMessage({ source: HOST_MESSAGE_SOURCE, type: 'HOST_SET_THEME',
    dark: color.matches } satisfies HostToFrameMessage);
  color.addEventListener('change', syncTheme);

  window.addEventListener('message', event => {
    const candidate = event.ports[0];
    if (event.origin !== GEMINI_ORIGIN || !event.source || event.source !== frame.contentWindow ||
        event.data?.source !== FRAME_MESSAGE_SOURCE || event.data.type !== 'FRAME_READY' || !candidate) return;
    references.reset();
    port?.close();
    port = candidate;
    candidate.addEventListener('close', () => { if (port === candidate) port = undefined; });
    candidate.onmessage = ({ data }: MessageEvent<FrameToHostMessage>) => {
      if (candidate !== port || data?.source !== FRAME_MESSAGE_SOURCE) return;
      if (data.type === 'FRAME_DRAFT') dirty = data.dirty;
      if (data.type === 'FRAME_ROUTE') {
        route = data.url;
        references.onRoute(route);
      }
      if (data.type === 'FRAME_REFERENCE') {
        void references.handle(data, update => {
          if (candidate === port) candidate.postMessage(update);
        });
      }
      if (data.type === 'FRAME_SEND_RESULT' && data.jobId === job) {
        result?.(data.ok ? undefined : data.reason || '未确认发送，请检查 Gemini 对话。');
      }
      if (data.type === 'FRAME_THREAD' && data.jobId === job && validThread(data.url)) {
        loadedThread = data.url;
        route = data.url;
        onThread(data.jobId, data.url, data.answered);
      }
    };
    syncTheme();
    ready?.();
  });

  async function open(action: 'chat' | 'new' | 'summary', id?: string, thread?: string) {
    if (action === 'chat' && frame.hasAttribute('src')) return;
    if (action === 'summary' && id && id === job && (!thread || (loadedThread === thread && route === thread))) return;
    if (thread && !validThread(thread)) throw Error('未能识别原对话地址。');
    const current = ++generation;
    const url = thread ?? await preferredApp();
    if (generation !== current) throw Error('侧栏已切换。');
    if (dirty) throw Error('Gemini 中有尚未发送的草稿，请先处理草稿。');
    if (frame.hasAttribute('src')) {
      port?.close();
      port = undefined;
      const next = frame.cloneNode(false) as HTMLIFrameElement;
      next.removeAttribute('src');
      frame.replaceWith(next);
      frame = next;
    }
    job = id;
    route = thread;
    loadedThread = thread;
    frame.src = url;
  }

  // Gemini 的新对话可能恢复上次的输入。在原窗口逐段比对，不把用户草稿传回侧栏。
  function canCheckDraft() {
    return !!port && !!route && appUrl(route) === route.replace(/\/$/, '');
  }

  async function send(id: string, prompt: string, check: () => Promise<boolean>) {
    clearReference();
    const resumeOnly = dirty;
    if (resumeOnly) {
      if (!canCheckDraft()) throw Error('Gemini 中有未发送的草稿，请先处理草稿。');
      job = id;
      loadedThread = undefined;
    } else {
      await open('summary', id);
    }
    if (!port) await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(() => {
        ready = undefined;
        reject(Error('Gemini 尚未就绪，请检查登录状态后重试。'));
      }, 15_000);
      ready = () => { clearTimeout(timer); ready = undefined; resolve(); };
    });
    if (!(await check()) || !port || id !== job) throw Error('来源已切换，未发送内容。');
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(() => result?.('等待 Gemini 超时，请先检查对话再重试。'), 18_000);
      result = error => {
        clearTimeout(timer);
        result = undefined;
        if (error) reject(Error(error));
        else resolve();
      };
      port!.postMessage({ source: HOST_MESSAGE_SOURCE, type: 'HOST_INJECT_AND_SEND',
        jobId: id, prompt, resumeOnly } satisfies HostToFrameMessage);
    });
  }

  function clearReference() {
    references.reset();
    port?.postMessage({ source: HOST_MESSAGE_SOURCE, type: 'HOST_REFERENCE',
      id: '', state: 'reset' } satisfies HostToFrameMessage);
  }

  function interrupt() {
    clearReference();
    generation++;
    if (job && result) port?.postMessage({
      source: HOST_MESSAGE_SOURCE, type: 'HOST_CANCEL_SEND', jobId: job,
    } satisfies HostToFrameMessage);
    job = undefined;
    ready?.();
    result?.('页面已切换，请检查原对话。');
  }

  return { open, send, interrupt, clearReference, canCheckDraft, has: (id: string) => job === id, hasDraft: () => dirty };
}
