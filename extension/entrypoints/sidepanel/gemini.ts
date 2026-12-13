/**
 * [INPUT]: 独立 Gemini iframe、账号偏好、专用消息端口
 * [OUTPUT]: 隔离旧会话、复查来源后确认单次发送、按地址恢复和引用消息转交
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
  let edits = 0;
  let generation = 0;
  let ready: (() => void) | undefined;
  let result: ((error?: string, retryFresh?: boolean) => void) | undefined;
  let confirm: ((sender: MessagePort) => void) | undefined;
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
      if (data.type === 'FRAME_USER_EDIT') edits++;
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
        result?.(data.ok ? undefined : data.reason || '未确认发送，请检查 Gemini 对话。', data.retryFresh);
      }
      if (data.type === 'FRAME_PREPARED' && data.jobId === job) confirm?.(candidate);
      if (data.type === 'FRAME_THREAD' && data.jobId === job && validThread(data.url)) {
        loadedThread = data.url;
        route = data.url;
        onThread(data.jobId, data.url, data.answered);
      }
    };
    syncTheme();
    ready?.();
  });

  const checkEdits = (before: number) => {
    if (edits !== before) throw Error('准备总结时输入框有新编辑，已保留，未发送。');
  };

  async function open(action: 'chat' | 'new' | 'summary' | 'compose', id?: string, thread?: string, before = edits) {
    if (action === 'chat' && frame.hasAttribute('src')) return;
    if (action === 'summary' && id && id === job && (!thread || (loadedThread === thread && route === thread))) return;
    if (thread && !validThread(thread)) throw Error('未能识别原对话地址。');
    const current = ++generation;
    const url = thread ?? await preferredApp();
    if (generation !== current) throw Error('侧栏已切换。');
    if (action === 'compose') checkEdits(before);
    else if (dirty) throw Error('Gemini 中有尚未发送的草稿，请先处理草稿。');
    if (frame.hasAttribute('src')) {
      port?.close();
      port = undefined;
      const next = frame.cloneNode(false) as HTMLIFrameElement;
      next.removeAttribute('src');
      frame.replaceWith(next);
      frame = next;
    }
    dirty = false;
    job = id;
    route = thread;
    loadedThread = thread;
    frame.src = url;
  }

  async function waitForFrame() {
    if (!port) await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(() => {
        ready = undefined;
        reject(Error('Gemini 尚未就绪，请检查登录状态后重试。'));
      }, 25_000);
      ready = () => { clearTimeout(timer); ready = undefined; resolve(); };
    });
  }

  async function send(id: string, prompt: string, before: number, check: () => Promise<boolean>) {
    if (!prompt.trim()) throw Error('没有可发送的总结内容。');
    clearReference();
    // 只有内嵌页明确确认尚未提交且无法在原页面准备输入时，才换新窗口重试一次。
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!await check()) throw Error('来源已切换或授权已关闭，未发送内容。');
      checkEdits(before);
      if (!attempt && port && route && appUrl(route) === route.replace(/\/$/, '')) {
        job = id;
        loadedThread = undefined;
      } else {
        await open('compose', id, undefined, before);
      }
      await waitForFrame();
      if (!(await check()) || !port || id !== job) throw Error('来源已切换或授权已关闭，未发送内容。');
      checkEdits(before);
      const channel = port;
      const retry = await new Promise<boolean>((resolve, reject) => {
        let approved = false;
        function cancel(message: string) {
          channel.postMessage({ source: HOST_MESSAGE_SOURCE, type: 'HOST_CANCEL_SEND', jobId: id } satisfies HostToFrameMessage);
          finish(message);
        }
        let timer = setTimeout(() => cancel('Gemini 准备输入超时，尚未提交。请重试。'), 45_000);
        const finish = (error?: string, retryFresh?: boolean) => {
          clearTimeout(timer);
          confirm = undefined;
          result = undefined;
          if (error && retryFresh && !attempt && !approved) resolve(true);
          else if (error) reject(Error(error));
          else resolve(false);
        };
        result = finish;
        confirm = async sender => {
          if (sender !== channel) return;
          confirm = undefined;
          const valid = await check().catch(() => false);
          if (result !== finish) return;
          if (!valid || port !== channel || id !== job) return cancel('来源已切换或授权已关闭，未发送内容。');
          if (edits !== before) return cancel('准备总结时输入框有新编辑，已保留，未发送。');
          approved = true;
          clearTimeout(timer);
          timer = setTimeout(() => cancel('提交后未收到确认，请先检查 Gemini 对话，避免重复发送。'), 20_000);
          channel.postMessage({ source: HOST_MESSAGE_SOURCE, type: 'HOST_CONFIRM_SEND', jobId: id } satisfies HostToFrameMessage);
        };
        channel.postMessage({ source: HOST_MESSAGE_SOURCE, type: 'HOST_INJECT_AND_SEND',
          jobId: id, prompt } satisfies HostToFrameMessage);
      });
      if (!retry) return;
    }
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

  return { open, send, interrupt, clearReference, editVersion: () => edits, has: (id: string) => job === id,
    hasDraft: () => dirty };
}
