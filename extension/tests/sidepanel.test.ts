import type { Window as HappyWindow } from 'happy-dom';
import { afterEach, expect, it, vi } from 'vitest';
import panel from '../entrypoints/sidepanel/index.html?raw';
import { LOCAL_SUMMARY_STORAGE_KEY } from '../shared/local-summary';
import { DOCK_CHAT_PORT, pageActionKey, WEBPAGE_MODE_STORAGE_KEY, type ActiveTabResult, type PagePanelAction, type PendingPageAction } from '../shared/types';

const element = (id: string) => document.getElementById(id)!;

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.resetModules();
});

async function mount(tab: ActiveTabResult, session = {}) {
  const template = document.createElement('template');
  template.innerHTML = panel;
  template.content.querySelectorAll('script, link').forEach((node) => node.remove());
  document.body.replaceChildren(template.content);
  const sendMessage = vi.fn().mockResolvedValue(tab);
  const updated = vi.fn();
  const queryTabs = vi.fn().mockResolvedValue([]);
  const changed = vi.fn();
  const runtimeMessage = vi.fn();
  const dockMessage = vi.fn();
  const dockPort = {
    postMessage: vi.fn(), disconnect: vi.fn(),
    onMessage: { addListener: dockMessage }, onDisconnect: { addListener: vi.fn() },
  };
  const connect = vi.fn().mockReturnValue(dockPort);
  vi.stubGlobal('chrome', {
    runtime: {
      sendMessage,
      getURL: (path: string) => `chrome-extension://test/${path}`,
      onMessage: { addListener: runtimeMessage },
    },
    tabs: { query: queryTabs, connect, onUpdated: { addListener: updated } },
    storage: {
      onChanged: { addListener: changed },
      local: { get: async () => ({}) },
      session: {
        get: async () => session,
        set: async (values: object) => { Object.assign(session, values); },
        remove: vi.fn().mockResolvedValue(undefined),
      },
    },
  });
  await import('../entrypoints/sidepanel/main');
  await vi.waitFor(() => expect(element('summary-pane').hidden).toBe(false));
  const storageChanged = changed.mock.calls[0][0];
  function pageAction(action: PagePanelAction, url = tab.url!, targetTabId = tab.tabId!) {
    const pending: PendingPageAction = { id: crypto.randomUUID(), action, url, createdAt: Date.now() };
    storageChanged({ [pageActionKey(targetTabId)]: { newValue: pending } }, 'session');
    return pending;
  }
  return {
    sendMessage, queryTabs, pageAction, storageChanged, dockPort, connect,
    dockAction: (action: string) => dockMessage.mock.calls.at(-1)![0](action),
    popupMessage: runtimeMessage.mock.calls[0][0], update: updated.mock.calls[0][0],
  };
}

it('gives Gemini the full sidebar and puts chat commands on the source tab', async () => {
  const { sendMessage, connect, dockPort, dockAction } = await mount({
    tabId: 1, url: 'https://example.org/guide', title: '阅读指南',
    listingPlatform: null, video: null, isSummarizableWebpage: true,
  });
  expect(document.querySelector('header, .toolbar')).toBeNull();
  expect(element('floating-dock')).toBeNull();
  expect(Array.from(element('gemini-pane').children)).toEqual([element('gemini-frame')]);
  expect(connect).not.toHaveBeenCalled();
  expect(element('source-title').textContent).toBe('阅读指南');
  expect(element('source-detail').textContent).toContain('Gemini');
  expect(element('open-chat-btn').closest('[hidden]')).toBeNull();
  expect(element('gemini-frame').hasAttribute('src')).toBe(false);
  expect(sendMessage.mock.calls[0][0].captureText).toBeUndefined();
  const frame = element('gemini-frame') as HTMLIFrameElement;
  const assign = vi.spyOn(frame, 'src', 'set');
  assign.mockImplementation(() => {});
  element('open-chat-btn').click();
  await vi.waitFor(() => expect(assign).toHaveBeenCalledWith('https://gemini.google.com/app'));
  expect(sendMessage.mock.calls.map(([message]) => message.type)).toEqual(['GET_ACTIVE_TAB']);
  expect(element('gemini-pane').hidden).toBe(false);
  expect(connect).toHaveBeenCalledExactlyOnceWith(1, { name: DOCK_CHAT_PORT, frameId: 0 });
  expect(dockPort.postMessage).toHaveBeenCalledWith({ newChatDisabled: false });
  dockAction('return-to-summary');
  expect(element('summary-pane').hidden).toBe(false);
  expect(element('gemini-pane').hidden).toBe(true);
  expect(dockPort.disconnect).toHaveBeenCalledTimes(1);
  expect(document.activeElement).toBe(element('open-chat-btn'));
});

it('starts a YouTube summary once from the sidebar without a webpage click', async () => {
  const url = 'https://www.youtube.com/watch?v=c1IyktsGSNU';
  const { sendMessage } = await mount({
    tabId: 9, url, title: '测试视频', listingPlatform: null,
    video: { platform: 'youtube', url }, isSummarizableWebpage: false,
  });
  const button = element('start-summary-btn') as HTMLButtonElement;
  expect(button.closest('[hidden]')).toBeNull();
  expect(button.textContent).toBe('总结视频');
  sendMessage.mockResolvedValueOnce({ ok: false, message: '测试提示' });
  button.click();
  button.click();
  expect(button.disabled).toBe(true);
  await vi.waitFor(() => expect(button.disabled).toBe(false));
  expect(sendMessage.mock.calls.map(([message]) => message.type)).toEqual(['GET_ACTIVE_TAB', 'SUMMARIZE_CURRENT']);
  expect(sendMessage).toHaveBeenLastCalledWith(expect.objectContaining({
    type: 'SUMMARIZE_CURRENT', mode: 'gemini', tabId: 9,
  }));
  expect(element('status-text').textContent).toBe('测试提示');
});

it('uses the account from the most recently used Gemini tab and keeps it for new chats', async ({ onTestFinished }) => {
  const settings = (window as unknown as HappyWindow).happyDOM.settings;
  const original = settings.fetch.interceptor;
  settings.fetch.interceptor = {
    beforeAsyncRequest: async ({ window }) => new window.Response('<title>Gemini fixture</title>', {
      headers: { 'Content-Type': 'text/html' },
    }),
  };
  onTestFinished(() => { settings.fetch.interceptor = original; });
  const { queryTabs, sendMessage, pageAction, dockAction, popupMessage } = await mount({
    tabId: 8, url: 'https://example.org/post', title: '长文',
    listingPlatform: null, video: null, isSummarizableWebpage: true,
  });
  const frame = element('gemini-frame');
  queryTabs.mockResolvedValue([
    { url: 'https://gemini.google.com/app', lastAccessed: 5 },
    { url: 'https://gemini.google.com/u/1/app/a-conversation', lastAccessed: 10 },
    { url: 'https://example.org/u/2/app', lastAccessed: 15 },
  ]);
  sendMessage.mockResolvedValueOnce({ action: 'chat', url: 'https://example.org/post' });
  pageAction('chat');
  await vi.waitFor(() => expect(frame.getAttribute('src')).toBe('https://gemini.google.com/u/1/app'));
  expect(queryTabs).toHaveBeenCalledWith({ url: 'https://gemini.google.com/*' });

  queryTabs.mockResolvedValue([]);
  dockAction('new-chat');
  await vi.waitFor(() => expect(element('gemini-frame')).not.toBe(frame));
  const next = element('gemini-frame');
  expect(next.getAttribute('src')).toBe('https://gemini.google.com/u/1/app');

  queryTabs.mockResolvedValue([{ url: 'https://gemini.google.com/app', lastAccessed: 20 }]);
  const popupSender = { url: 'chrome-extension://test/popup.html' };
  const respond = vi.fn();
  popupMessage({ type: 'PANEL_CHAT_CONTROL', tabId: 9, action: 'return-to-summary' }, popupSender, respond);
  expect(respond).not.toHaveBeenCalled();
  popupMessage({ type: 'PANEL_CHAT_CONTROL', tabId: 8 }, popupSender, respond);
  expect(respond).toHaveBeenCalledWith({ newChatDisabled: false });
  popupMessage({ type: 'PANEL_CHAT_CONTROL', tabId: 8, action: 'return-to-summary' }, popupSender, respond);
  expect(respond).toHaveBeenLastCalledWith(true);
  sendMessage.mockResolvedValueOnce({ action: 'chat', url: 'https://example.org/post' });
  pageAction('chat');
  await vi.waitFor(() => expect(element('gemini-frame').getAttribute('src')).toBe('https://gemini.google.com/app'));
});

it('ignores page actions for another tab or a page that has since navigated', async () => {
  const url = 'https://example.org/after';
  const { sendMessage, pageAction } = await mount({
    tabId: 5, url, title: '文章', listingPlatform: null, video: null, isSummarizableWebpage: true,
  });
  pageAction('summarize', url, 6);
  pageAction('chat', 'https://example.org/before');
  expect(sendMessage.mock.calls.map(([message]) => message.type)).toEqual(['GET_ACTIVE_TAB']);
  expect(element('gemini-frame').hasAttribute('src')).toBe(false);
});

it('claims a webpage click and dispatches one summary through the Gemini port', async () => {
  const tab: ActiveTabResult = {
    tabId: 8, url: 'https://example.org/post', title: '长文',
    listingPlatform: null, video: null, isSummarizableWebpage: true,
  };
  const { sendMessage, pageAction, queryTabs } = await mount(tab);
  queryTabs.mockResolvedValue([{ url: 'https://gemini.google.com/app?authuser=1&pageId=none' }]);

  const frame = element('gemini-frame') as HTMLIFrameElement;
  const assign = vi.spyOn(frame, 'src', 'set');
  assign.mockImplementation(() => {});
  const { port1, port2 } = new MessageChannel();
  const postMessage = vi.spyOn(port1, 'postMessage');
  port2.onmessage = ({ data }) => {
    if (data.type === 'HOST_INJECT_AND_SEND') {
      port2.postMessage({
        source: 'gemini-sidepanel-frame', type: 'FRAME_SEND_RESULT', jobId: data.jobId, ok: true,
      });
    }
  };
  const child = { postMessage: vi.fn() } as unknown as Window;
  Object.defineProperty(frame, 'contentWindow', { configurable: true, value: child });
  const ready = (origin: string, source: Window, ports: MessagePort[]) =>
    window.dispatchEvent(new MessageEvent('message', {
      origin, source, ports, data: { source: 'gemini-sidepanel-frame', type: 'FRAME_READY' },
    }));

  sendMessage.mockResolvedValueOnce({ action: 'summarize', url: tab.url }).mockResolvedValueOnce({
    ok: true,
    job: {
      id: 'job-1',
      tabId: 8,
      url: tab.url,
      title: tab.title,
      prompt: '总结提示词',
      targetKind: 'webpage',
      mode: 'gemini',
      createdAt: Date.now(),
    },
  });

  pageAction('summarize');
  await vi.waitFor(() => expect(assign).toHaveBeenCalledWith('https://gemini.google.com/u/1/app'));
  expect(child.postMessage).not.toHaveBeenCalled();
  ready('https://example.org', child, [port1]);
  ready('https://gemini.google.com', window, [port1]);
  ready('https://gemini.google.com', child, []);
  expect(postMessage).not.toHaveBeenCalled();
  ready('https://gemini.google.com', child, [port1]);
  await vi.waitFor(() => expect(element('status-text').textContent).toBe('已发送至 Gemini'));
  port1.close();
  port2.close();
  expect(element('gemini-pane').hidden).toBe(false);
  expect(sendMessage).toHaveBeenLastCalledWith({
    type: 'SUMMARIZE_CURRENT',
    tabId: 8,
    mode: 'gemini',
    pageUrl: tab.url,
    video: undefined,
  });
  expect(postMessage).toHaveBeenCalledTimes(2);
  expect(postMessage).toHaveBeenCalledWith(
    expect.objectContaining({ type: 'HOST_SET_THEME', dark: expect.any(Boolean) }),
  );
  expect(postMessage).toHaveBeenCalledWith(
    expect.objectContaining({ type: 'HOST_INJECT_AND_SEND', jobId: 'job-1', prompt: '总结提示词' }),
  );
});

it('shows just one title for a completed local summary and clears it on part change', async () => {
  const url = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
  const tab: ActiveTabResult = {
    tabId: 2, url, title: '课程', isSummarizableWebpage: false,
    video: { platform: 'bilibili', url, part: 2 }, listingPlatform: null,
  };
  const { sendMessage, update } = await mount(tab, {
    [LOCAL_SUMMARY_STORAGE_KEY]: { url, phase: 'complete', title: '第二节', markdown: '# 第二节\n\n正文' },
  });
  expect(element('source-title').textContent).toBe('第二节');
  expect(element('source-detail').textContent).toContain('第 2 P');
  expect(element('local-result').textContent?.trim()).toBe('正文');
  expect(element('local-source').getAttribute('href')).toBe(url);
  const next = url.replace('p=2', 'p=3');
  sendMessage.mockResolvedValue({ ...tab, url: next, video: { platform: 'bilibili', url: next, part: 3 } });
  update(2, { url: next });
  await vi.waitFor(() => expect(element('local-result').hidden).toBe(true));
  expect(element('source-detail').textContent).toContain('第 3 P');
  expect(element('local-source').hidden).toBe(true);
});

it('remembers the LoreLab webpage choice separately and only shows results for this tab and URL', async () => {
  const url = 'https://example.org/article';
  const tab = {
    tabId: 4, url, title: '文章', isSummarizableWebpage: true, listingPlatform: null, video: null,
  };
  const { sendMessage, pageAction, storageChanged, update } = await mount(tab, {
    [LOCAL_SUMMARY_STORAGE_KEY]: { url, pageTabId: 4, phase: 'complete', title: '文章', markdown: '网页总结' },
  });
  expect(element('local-result').hidden).toBe(true);
  storageChanged({ [WEBPAGE_MODE_STORAGE_KEY]: { newValue: 'lorelab-local' } }, 'local');
  expect(element('source-detail').textContent).toBe('example.org · LoreLab');
  expect(element('local-result').textContent?.trim()).toBe('网页总结');
  expect(element('local-source').textContent).toContain('查看原网页');
  expect(element('gemini-frame').hasAttribute('src')).toBe(false);
  sendMessage.mockResolvedValueOnce({ action: 'summarize', url }).mockResolvedValueOnce({ ok: true });
  pageAction('summarize');
  await vi.waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(3));
  expect(sendMessage).toHaveBeenLastCalledWith(expect.objectContaining({
    type: 'SUMMARIZE_CURRENT', mode: 'lorelab-local', pageUrl: url, tabId: 4,
  }));
  sendMessage.mockResolvedValue({ ...tab, url: url + '/other' });
  update(4, { url: url + '/other' });
  await vi.waitFor(() => expect(element('local-result').hidden).toBe(true));
});
