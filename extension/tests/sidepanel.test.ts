import { afterEach, expect, it, vi } from 'vitest';
import panel from '../entrypoints/sidepanel/index.html?raw';
import { sourceFor, summaryKey, type SummaryState } from '../shared/summary-state';
import { pageActionKey, type ActiveTabResult, type PagePanelAction, type PendingPageAction } from '../shared/types';
import { identifyVideo } from '../shared/video';
import { validThread } from '../entrypoints/sidepanel/gemini';

const element = (id: string) => document.getElementById(id)!;
const article: ActiveTabResult = {
  tabId: 4, title: '长文', url: 'https://example.org/a', listingPlatform: null, video: null, isSummarizableWebpage: true,
};
const thread = 'https://gemini.google.com/u/1/app/aabbcc';
const saved: SummaryState = { id: 'saved', updated: 1, mode: 'gemini', phase: 'complete', thread };
const ports: MessagePort[] = [];

afterEach(() => {
  ports.splice(0).forEach(p => p.close());
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.resetModules();
  document.body.replaceChildren();
});

async function mount(tab = { ...article }, prior?: SummaryState, card?: {url: string; title: string}) {
  const template = document.createElement('template');
  template.innerHTML = panel;
  template.content.querySelectorAll('script, link').forEach(node => node.remove());
  document.body.replaceChildren(template.content);
  const attrs = new WeakMap<HTMLIFrameElement, string>();
  const src = vi.spyOn(HTMLIFrameElement.prototype, 'src', 'set').mockImplementation(function(this: HTMLIFrameElement, value) {
    attrs.set(this, value);
    this.setAttribute('src', 'about:blank');
  });
  const store: Record<string, unknown> = {};
  if (prior) store[summaryKey(sourceFor(tab, card)!, prior.mode)] = prior;
  if (card) store[`lorelabCard:${tab.tabId}:${tab.url}`] = card;
  const changes = vi.fn();
  const updated = vi.fn();
  const dockState = vi.fn();
  const prefs: Record<string, unknown> = { lorelabWebpageSummaryMode: 'lorelab-local' };
  const mockTabs = vi.fn().mockResolvedValue([{ url: 'https://gemini.google.com/u/1/app/foo' }]);
  let pending: PendingPageAction | undefined;
  let next = 0;
  const dispatch = vi.fn().mockResolvedValue({ ok: true, prompt: '测试总结' });
  const send = vi.fn(async msg => {
    if (msg.type === 'GET_ACTIVE_TAB') return { ...tab };
    if (msg.type === 'CLAIM_PAGE_PANEL_ACTION') return pending;
    return dispatch(msg);
  });
  vi.stubGlobal('chrome', {
    runtime: { sendMessage: send, getURL: (path: string) => 'chrome-extension://test/' + path },
    tabs: { query: mockTabs, onUpdated: { addListener: updated }, onActivated: { addListener: vi.fn() },
      connect: () => ({ onDisconnect: { addListener: vi.fn() }, disconnect: vi.fn(), postMessage: dockState }) },
    storage: { onChanged: { addListener: changes },
      local: { get: async () => prefs, set: async (v: object) => Object.assign(prefs, v) },
      session: { get: async () => ({ ...store }), set: async (v: Record<string, unknown>) => {
        Object.assign(store, v);
        const [key] = Object.keys(v);
        changes.mock.calls[0][0]({ [key]: { newValue: v[key] } }, 'session');
      } } },
  });
  await import('../entrypoints/sidepanel/main');
  await vi.waitFor(() => expect(dockState).toHaveBeenCalled());
  function act(action: PagePanelAction, url = tab.url!, id = tab.tabId, video?: typeof card) {
    pending = { id: String(++next), action, url, createdAt: Date.now(), video };
    changes.mock.calls[0][0]({ [pageActionKey(id)]: { newValue: pending } }, 'session');
  }
  function navigate(url: string) {
    tab.url = url;
    tab.video = identifyVideo(url);
    updated.mock.calls[0][0](tab.tabId, { url });
  }
  return { act, src, store, navigate, dispatch, prefs, dockState, send, mockTabs };
}

function handshake(origin = 'https://gemini.google.com', foreign = false, failure?: { reason: string; retryFresh?: boolean }, pause = false) {
  const { port1, port2 } = new MessageChannel();
  ports.push(port1, port2);
  const posted = vi.spyOn(port1, 'postMessage');
  const frame = element('gemini-frame') as HTMLIFrameElement;
  const child = { postMessage: vi.fn() } as unknown as Window;
  Object.defineProperty(frame, 'contentWindow', { configurable: true, value: child });
  const reply = (message: object) => port2.postMessage({ source: 'gemini-sidepanel-frame', ...message });
  port2.onmessage = ({ data }) => {
    if (data.type === 'HOST_INJECT_AND_SEND') {
      if (failure) return reply({ type: 'FRAME_SEND_RESULT', jobId: data.jobId, ok: false, ...failure });
      if (!pause) reply({ type: 'FRAME_PREPARED', jobId: data.jobId });
      return;
    }
    if (data.type !== 'HOST_CONFIRM_SEND') return;
    reply({ type: 'FRAME_SEND_RESULT', jobId: data.jobId, ok: true });
    reply({ type: 'FRAME_THREAD', jobId: data.jobId, url: thread, answered: true });
  };
  window.dispatchEvent(new MessageEvent('message', {
    origin, source: foreign ? window : child, ports: [port1],
    data: { source: 'gemini-sidepanel-frame', type: 'FRAME_READY' },
  }));
  return { reply, posted };
}

it('opens a full-height free chat, retains the account and does not auto-send', async () => {
  const { src, act, mockTabs, dispatch } = await mount();
  expect(element('summary-pane').hidden).toBe(true);
  expect(Array.from(element('gemini-pane').children)).toEqual([element('gemini-frame')]);
  expect(src).toHaveBeenCalledWith('https://gemini.google.com/u/1/app');
  const original = element('gemini-frame');
  act('chat');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(1));
  mockTabs.mockResolvedValue([]);
  act('new-chat');
  await vi.waitFor(() => expect(element('gemini-frame')).not.toBe(original));
  expect(src).toHaveBeenLastCalledWith('https://gemini.google.com/u/1/app');
  expect(dispatch).not.toHaveBeenCalled();
});

it('sends once, restores results and creates a fresh conversation on explicit regeneration', async () => {
  const { act, src, dispatch, dockState, store } = await mount();
  act('summarize');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  expect(handshake('https://example.org').posted).not.toHaveBeenCalled();
  expect(handshake(undefined, true).posted).not.toHaveBeenCalled();
  const { reply, posted } = handshake();
  await vi.waitFor(() => expect(dockState).toHaveBeenCalledWith({ state: 'complete' }));
  expect(posted).toHaveBeenCalledTimes(3);
  expect(posted).toHaveBeenCalledWith(expect.objectContaining({ type: 'HOST_CONFIRM_SEND' }));
  expect(posted).toHaveBeenCalledWith(expect.objectContaining({ type: 'HOST_INJECT_AND_SEND', prompt: '测试总结' }));
  expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({ mode: 'gemini', source: sourceFor(article) }));
  expect(store[summaryKey(sourceFor(article)!, 'gemini')]).toMatchObject({ phase: 'complete', thread });
  act('summarize');
  await new Promise(r => setTimeout(r, 20));
  expect(dispatch).toHaveBeenCalledTimes(1);
  reply({ type: 'FRAME_DRAFT', dirty: true });
  await new Promise(r => setTimeout(r, 20));
  act('regenerate');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(3));
  expect(dispatch).toHaveBeenCalledTimes(2);
  const next = handshake();
  await vi.waitFor(() => expect(next.posted).toHaveBeenCalledWith(expect.objectContaining({ type: 'HOST_INJECT_AND_SEND' })));
  expect(posted.mock.calls.filter(([msg]) => msg.type === 'HOST_INJECT_AND_SEND')).toHaveLength(1);
});

it('restores the saved Gemini thread without regeneration or sending a prompt', async () => {
  const { src, dispatch, act } = await mount({ ...article }, saved);
  expect(src).toHaveBeenCalledWith(thread);
  act('new-chat');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  act('summarize');
  await vi.waitFor(() => expect(src).toHaveBeenLastCalledWith(thread));
  expect(dispatch).not.toHaveBeenCalled();
  expect(validThread('https://evil.example/app/123')).toBe(false);
  expect(validThread('https://gemini.google.com/app')).toBe(false);
});

it('checks an already restored draft in its original new-chat frame only on a summary action', async () => {
  const { src, act, dispatch, dockState } = await mount();
  const original = element('gemini-frame');
  const { reply, posted } = handshake();
  reply({ type: 'FRAME_ROUTE', url: 'https://gemini.google.com/u/1/app' });
  reply({ type: 'FRAME_DRAFT', dirty: true });
  await new Promise(r => setTimeout(r, 20));
  act('new-chat');
  await vi.waitFor(() => expect(element('status-text').textContent).toContain('草稿'));
  expect(dispatch).not.toHaveBeenCalled();
  act('summarize');
  await vi.waitFor(() => expect(dockState).toHaveBeenCalledWith({ state: 'complete' }));
  expect(src).toHaveBeenCalledTimes(1);
  expect(element('gemini-frame')).toBe(original);
  expect(dispatch).toHaveBeenCalledOnce();
  expect(posted).toHaveBeenCalledWith(expect.objectContaining({
    type: 'HOST_INJECT_AND_SEND', prompt: '测试总结',
  }));
});

it('recovers once on a confirmed pre-submit failure without repeating extraction', async () => {
  const { src, act, dispatch, dockState } = await mount();
  act('summarize');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  handshake(undefined, false, { reason: '旧页面', retryFresh: true });
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(3));
  handshake();
  await vi.waitFor(() => expect(dockState).toHaveBeenCalledWith({ state: 'complete' }));
  expect(dispatch).toHaveBeenCalledOnce();
});

it.each(['revoked', 'edited', 'duplicate'])('rechecks before authorizing a prepared prompt: %s', async change => {
  const url = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
  const tab = { ...article, url, video: identifyVideo(url), isSummarizableWebpage: false };
  const { act, src, prefs, dockState } = await mount(tab);
  prefs.lorelabShareBiliCaptions = true;
  act('summarize');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  const { reply, posted } = handshake(undefined, false, undefined, true);
  await vi.waitFor(() => expect(posted).toHaveBeenCalledWith(expect.objectContaining({ type: 'HOST_INJECT_AND_SEND' })));
  const jobId = posted.mock.calls.find(([msg]) => msg.type === 'HOST_INJECT_AND_SEND')![0].jobId;
  if (change === 'revoked') prefs.lorelabShareBiliCaptions = false;
  if (change === 'edited') reply({ type: 'FRAME_USER_EDIT' });
  reply({ type: 'FRAME_PREPARED', jobId });
  reply({ type: 'FRAME_PREPARED', jobId });
  const allowed = change === 'duplicate';
  await vi.waitFor(() => expect(dockState).toHaveBeenCalledWith({ state: allowed ? 'complete' : 'error' }));
  expect(posted.mock.calls.filter(([msg]) => msg.type === 'HOST_CONFIRM_SEND')).toHaveLength(allowed ? 1 : 0);
});

it.each([false, true])('does not repeat an uncertain send or loop on preparation failure (%s)', async retryFresh => {
  const { src, act, dispatch, dockState } = await mount();
  act('summarize');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  handshake(undefined, false, { reason: '发送失败', retryFresh });
  if (retryFresh) {
    await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(3));
    handshake(undefined, false, { reason: '发送失败', retryFresh });
  }
  await vi.waitFor(() => expect(dockState).toHaveBeenCalledWith({ state: 'error' }));
  expect(src).toHaveBeenCalledTimes(retryFresh ? 3 : 2);
  expect(dispatch).toHaveBeenCalledOnce();
});

it('preserves new typing during an asynchronous capture', async () => {
  const { src, act, dispatch, dockState } = await mount();
  const { reply, posted } = handshake();
  let done!: (v: object) => void;
  dispatch.mockReturnValueOnce(new Promise(resolve => { done = resolve; }));
  act('summarize');
  await vi.waitFor(() => expect(dispatch).toHaveBeenCalledOnce());
  reply({ type: 'FRAME_USER_EDIT' });
  reply({ type: 'FRAME_DRAFT', dirty: true });
  await new Promise(r => setTimeout(r, 20));
  done({ ok: true, prompt: '已就绪' });
  await vi.waitFor(() => expect(dockState).toHaveBeenCalledWith({ state: 'error' }));
  expect(posted).not.toHaveBeenCalledWith(expect.objectContaining({ type: 'HOST_INJECT_AND_SEND' }));
  expect(src).toHaveBeenCalledOnce();
  expect(element('status-text').textContent).toContain('新编辑');
});

it('claims a Bilibili click without the tracking query and survives its removal during extraction', async () => {
  const clicked = 'https://www.bilibili.com/video/BV1C3tAegE3u/';
  const url = clicked + '?vd_source=test';
  const tab = { ...article, url, video: identifyVideo(url), isSummarizableWebpage: false };
  const { act, navigate, prefs, dispatch, src, dockState } = await mount(tab);
  prefs.lorelabShareBiliCaptions = true;
  let resolve!: (value: object) => void;
  dispatch.mockReturnValueOnce(new Promise(done => { resolve = done; }));
  act('summarize', clicked);
  await vi.waitFor(() => expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({
    type: 'SUMMARIZE_CURRENT', source: sourceFor(tab),
  })));
  navigate(clicked);
  resolve({ ok: true, prompt: '第一节的字幕' });
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  handshake();
  await vi.waitFor(() => expect(dockState).toHaveBeenCalledWith({ state: 'complete' }));
  expect(dispatch).toHaveBeenCalledOnce();
});

it('refuses a stale page action and another tab', async () => {
  const { act, send } = await mount();
  act('summarize', article.url!, 88);
  act('summarize', 'https://example.org/old');
  await new Promise(r => setTimeout(r, 25));
  expect(send.mock.calls.every(([m]) => m.type === 'GET_ACTIVE_TAB')).toBe(true);
});

it('does not reprocess a previous listing selection with the edge button', async () => {
  const video = { url: 'https://www.youtube.com/watch?v=abcDEF12345', title: '视频 A' };
  const tab = { ...article, url: 'https://www.youtube.com/', isSummarizableWebpage: false, listingPlatform: 'youtube' as const };
  const { act, dispatch } = await mount(tab, saved, video);
  act('summarize');
  await new Promise(r => setTimeout(r, 25));
  expect(dispatch).not.toHaveBeenCalled();
  dispatch.mockResolvedValue({ ok: false, message: '测试错误' });
  act('summarize', tab.url, 4, { ...video, url: video.url.replace('abc','xyz') });
  await vi.waitFor(() => expect(dispatch).toHaveBeenCalledTimes(1));
  expect(dispatch.mock.calls[0][0].source.url).toContain('xyz');
});

it('keeps the local result for the selected part and asks before sharing a new part', async () => {
  const url = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
  const tab = { ...article, title: '课程_哔哩哔哩_bilibili', url, video: identifyVideo(url), isSummarizableWebpage: false };
  const { navigate, act, dispatch, prefs } = await mount(tab, { ...saved, mode: 'lorelab-local',
    thread: undefined, title: '第二节', markdown: '# 第二节\n\n正文' });
  expect(element('source-detail').textContent).toContain('第 2 P');
  expect(element('local-result').textContent?.trim()).toBe('正文');
  const next = url.replace('p=2', 'p=3');
  navigate(next);
  await vi.waitFor(() => expect(element('summary-pane').hidden).toBe(true));
  act('summarize');
  await vi.waitFor(() => expect(element('start-summary-btn').textContent).toBe('允许并总结'));
  expect(dispatch).not.toHaveBeenCalled();
  dispatch.mockResolvedValue({ ok: false, message: '未找到字幕' });
  element('start-summary-btn').click();
  await vi.waitFor(() => expect(dispatch).toHaveBeenCalledTimes(1));
  expect(prefs.lorelabShareBiliCaptions).toBe(true);
  expect(dispatch.mock.calls[0][0].source.url).toBe(next);
  expect(element('local-status').textContent).toBe('未找到字幕');
  expect(element('source-detail').textContent).toBe('B 站 · 第 3 P · LoreLab 字幕');
  expect(element('source-title').textContent).toBe('课程');
  navigate(url);
  await vi.waitFor(() => expect(element('local-result').hidden).toBe(false));
  expect(element('source-title').textContent).toBe('第二节');
});

it('executes the local action only on request and keeps defaults unchanged', async () => {
  const { act, dispatch, prefs } = await mount();
  dispatch.mockResolvedValueOnce({ ok: false, message: '请检查本机连接。' });
  act('local');
  await vi.waitFor(() => expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({ mode: 'lorelab-local' })));
  expect(element('local-status').textContent).toBe('请检查本机连接。');
  expect(prefs).toEqual({ lorelabWebpageSummaryMode: 'lorelab-local' });
});

it('keeps drafts across navigation and returns to the saved thread after a manual switch', async () => {
  const { src, act, navigate, dispatch } = await mount({ ...article }, saved);
  const first = handshake();
  first.reply({ type: 'FRAME_ROUTE', url: 'https://gemini.google.com/u/1/app/different' });
  await new Promise(r => setTimeout(r, 20));
  act('summarize');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  expect(src).toHaveBeenLastCalledWith(thread);
  const second = handshake();
  second.reply({ type: 'FRAME_DRAFT', dirty: true });
  await new Promise(r => setTimeout(r, 20));
  navigate('https://example.org/b');
  await vi.waitFor(() => expect(element('status-text').textContent).toContain('草稿'));
  expect(src).toHaveBeenCalledTimes(2);
  expect(dispatch).not.toHaveBeenCalled();
});

it('drops delayed captions after a part change, leaving the next part available', async () => {
  const url = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
  const tab = { ...article, url, video: identifyVideo(url), isSummarizableWebpage: false };
  const { navigate, act, dispatch, prefs, store, src } = await mount(tab);
  const previousKey = summaryKey(sourceFor(tab)!, 'gemini');
  prefs.lorelabShareBiliCaptions = true;
  let resolve!: (value: object) => void;
  dispatch.mockReturnValueOnce(new Promise(done => { resolve = done; }));
  act('summarize');
  await vi.waitFor(() => expect(dispatch).toHaveBeenCalledOnce());
  navigate(url.replace('p=2', 'p=3'));
  await vi.waitFor(() => expect(element('summary-pane').hidden).toBe(true));
  resolve({ ok: true, prompt: '第二节的字幕' });
  await vi.waitFor(() => expect(store[previousKey]).toMatchObject({ phase: 'error' }));
  expect(src).toHaveBeenCalledTimes(2);
  dispatch.mockResolvedValueOnce({ ok: false, message: '第三节未找到字幕' });
  act('summarize');
  await vi.waitFor(() => expect(element('local-status').textContent).toBe('第三节未找到字幕'));
  expect(dispatch.mock.calls[1][0].source.url).toContain('?p=3');
});

it('stops a pending send if subtitle consent is revoked before Gemini loads', async () => {
  const url = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
  const tab = { ...article, url, video: identifyVideo(url), isSummarizableWebpage: false };
  const { act, prefs, src } = await mount(tab);
  prefs.lorelabShareBiliCaptions = true;
  act('summarize');
  await vi.waitFor(() => expect(src).toHaveBeenCalledTimes(2));
  prefs.lorelabShareBiliCaptions = false;
  const { posted } = handshake();
  await vi.waitFor(() => expect(element('summary-pane').dataset.phase).toBe('error'));
  expect(element('source-detail').textContent).toContain('Gemini');
  expect(posted).not.toHaveBeenCalledWith(expect.objectContaining({ type: 'HOST_INJECT_AND_SEND' }));
});
