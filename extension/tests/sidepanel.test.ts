import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { Window as HappyWindow } from 'happy-dom';
import { afterEach, expect, it, vi } from 'vitest';
import panel from '../entrypoints/sidepanel/index.html?raw';
import { LOCAL_SUMMARY_STORAGE_KEY } from '../shared/local-summary';
import { WEBPAGE_MODE_STORAGE_KEY, YOUTUBE_MODE_STORAGE_KEY, type ActiveTabResult } from '../shared/types';

const style = readFileSync(resolve(process.cwd(), 'entrypoints/sidepanel/style.css'), 'utf8');

const element = (id: string) => document.getElementById(id)!;

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.resetModules();
});

async function mount(tab: ActiveTabResult, session = {}, youtubeMode: 'gemini' | 'lorelab-local' = 'gemini') {
  const template = document.createElement('template');
  template.innerHTML = panel;
  template.content.querySelectorAll('script, link').forEach((node) => node.remove());
  document.body.replaceChildren(template.content);
  const sendMessage = vi.fn().mockResolvedValue(tab);
  const updated = vi.fn();
  const queryTabs = vi.fn().mockResolvedValue([]);
  const storageLocalSet = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal('chrome', {
    runtime: {
      sendMessage,
      getURL: (path: string) => `chrome-extension://test/${path}`,
      onMessage: { addListener: vi.fn() },
    },
    tabs: { query: queryTabs, onUpdated: { addListener: updated } },
    storage: {
      local: {
        get: async () => ({ [YOUTUBE_MODE_STORAGE_KEY]: youtubeMode }),
        set: storageLocalSet,
      },
      session: {
        get: async () => session,
        set: async (values: object) => { Object.assign(session, values); },
        remove: vi.fn().mockResolvedValue(undefined),
      },
    },
  });
  await import('../entrypoints/sidepanel/main');
  await vi.waitFor(() => expect(element('summary-pane').hidden).toBe(false));
  return { sendMessage, queryTabs, storageLocalSet, update: updated.mock.calls[0][0] };
}

it('opens on the current page without a fixed top toolbar and keeps Gemini unloaded until requested', async () => {
  const { sendMessage } = await mount({
    tabId: 1, url: 'https://example.org/guide', title: '阅读指南',
    listingPlatform: null, video: null, isSummarizableWebpage: true,
  });
  expect(document.querySelector('header, .toolbar')).toBeNull();
  const chatActions = element('dock-chat-actions');
  expect(chatActions.contains(element('summary-view'))).toBe(true);
  expect(chatActions.contains(element('new-chat-btn'))).toBe(true);
  const actions = element('dock-bar').querySelector('.dock-commands');
  expect(actions?.firstElementChild).toBe(chatActions);
  expect(chatActions.nextElementSibling).toBe(element('chat-view'));
  expect(actions?.lastElementChild).toBe(element('engine-menu'));
  expect(element('engine-menu').previousElementSibling).toBe(element('engine-toggle-btn'));
  for (const button of element('floating-dock').querySelectorAll('#dock-trigger, .dock-action')) {
    expect(button.textContent?.trim()).toBe('');
    expect(button.hasAttribute('title')).toBe(false);
    expect(button.getAttribute('aria-label')).toBeTruthy();
  }
  expect(element('gemini-pane').children).toHaveLength(1);
  expect(element('gemini-pane').firstElementChild).toBe(element('gemini-frame'));
  expect(chatActions.hidden).toBe(true);
  expect(style).toContain('--dock-clearance:');
  expect(style).toContain('padding: 20px var(--gutter) var(--dock-clearance);');
  expect(element('source-title').textContent).toBe('阅读指南');
  expect(element('source-detail').textContent).toContain('Gemini');
  expect(element('gemini-frame').hasAttribute('src')).toBe(false);
  expect(sendMessage.mock.calls[0][0].captureText).toBeUndefined();
  const frame = element('gemini-frame') as HTMLIFrameElement;
  const assign = vi.spyOn(frame, 'src', 'set');
  assign.mockImplementation(() => {});
  element('chat-view').click();
  await vi.waitFor(() => expect(assign).toHaveBeenCalledWith('https://gemini.google.com/app'));
  expect(element('gemini-pane').hidden).toBe(false);
  expect(chatActions.hidden).toBe(false);
  expect(element('chat-view').hidden).toBe(true);
  element('summary-view').click();
  expect(element('summary-pane').hidden).toBe(false);
  expect(element('chat-view').hidden).toBe(false);
  expect(chatActions.hidden).toBe(true);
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
  const { queryTabs } = await mount({
    tabId: 8, url: 'https://example.org/post', title: '长文',
    listingPlatform: null, video: null, isSummarizableWebpage: true,
  });
  const frame = element('gemini-frame');
  queryTabs.mockResolvedValue([
    { url: 'https://gemini.google.com/app', lastAccessed: 5 },
    { url: 'https://gemini.google.com/u/1/app/a-conversation', lastAccessed: 10 },
    { url: 'https://example.org/u/2/app', lastAccessed: 15 },
  ]);
  element('chat-view').click();
  await vi.waitFor(() => expect(frame.getAttribute('src')).toBe('https://gemini.google.com/u/1/app'));
  expect(queryTabs).toHaveBeenCalledWith({ url: 'https://gemini.google.com/*' });

  queryTabs.mockResolvedValue([]);
  element('new-chat-btn').click();
  await vi.waitFor(() => expect(element('gemini-frame')).not.toBe(frame));
  const next = element('gemini-frame');
  expect(next.getAttribute('src')).toBe('https://gemini.google.com/u/1/app');

  queryTabs.mockResolvedValue([{ url: 'https://gemini.google.com/app', lastAccessed: 20 }]);
  element('summary-view').click();
  element('chat-view').click();
  await vi.waitFor(() => expect(element('gemini-frame').getAttribute('src')).toBe('https://gemini.google.com/app'));
});

it('expands the floating soot dock on hover, switches available engines from the provider button, and collapses on leave', async () => {
  vi.useFakeTimers();
  const url = 'https://www.youtube.com/watch?v=fNk_zzaMoSs';
  const { sendMessage, storageLocalSet } = await mount({
    tabId: 5, url, title: '线性代数 - YouTube',
    listingPlatform: null, video: { platform: 'youtube', url }, isSummarizableWebpage: false,
  });

  const dock = element('floating-dock');
  const menu = element('engine-menu');
  const toggle = element('engine-toggle-btn') as HTMLButtonElement;
  const geminiOption = element('engine-gemini') as HTMLButtonElement;
  const localOption = element('engine-local') as HTMLButtonElement;

  expect(dock.dataset.expanded).toBe('false');
  dock.dispatchEvent(new MouseEvent('mouseenter'));
  expect(dock.dataset.expanded).toBe('true');

  toggle.click();
  expect(menu.hidden).toBe(false);
  expect(geminiOption.disabled).toBe(false);
  expect(localOption.disabled).toBe(false);
  expect(geminiOption.getAttribute('aria-checked')).toBe('true');

  localOption.click();
  expect(menu.hidden).toBe(true);
  expect(localOption.getAttribute('aria-checked')).toBe('true');
  expect(element('source-detail').textContent).toBe('YouTube · LoreLab');
  expect(storageLocalSet).toHaveBeenCalledWith({ [YOUTUBE_MODE_STORAGE_KEY]: 'lorelab-local' });
  expect(toggle.getAttribute('aria-label')).toContain('LoreLab');
  expect(sendMessage).not.toHaveBeenCalledWith(expect.objectContaining({ type: 'SUMMARIZE_CURRENT' }));

  toggle.focus();
  toggle.click();
  expect(menu.hidden).toBe(false);
  dock.dispatchEvent(new MouseEvent('mouseleave'));
  vi.advanceTimersByTime(200);
  expect(dock.dataset.expanded).toBe('false');
  expect(menu.hidden).toBe(true);
  expect(document.activeElement).toBe(element('dock-trigger'));
  expect(element('dock-bar').inert).toBe(true);
  expect(element('dock-bar').hasAttribute('aria-hidden')).toBe(false);
});

it('keeps keyboard focus on visible controls when the dock and engine menu change', async () => {
  await mount({
    tabId: 5, url: 'https://www.youtube.com/', title: 'YouTube',
    listingPlatform: 'youtube', video: null, isSummarizableWebpage: false,
  });
  const trigger = element('dock-trigger');
  const toggle = element('engine-toggle-btn');
  const press = (key: string) =>
    document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));

  trigger.focus();
  press('Tab');
  expect(trigger.getAttribute('aria-expanded')).toBe('true');
  toggle.focus();
  toggle.click();
  expect(document.activeElement).toBe(element('engine-gemini'));
  press('ArrowDown');
  expect(document.activeElement).toBe(element('engine-local'));
  press('Escape');
  expect(document.activeElement).toBe(toggle);
  press('Escape');
  expect(document.activeElement).toBe(trigger);
  expect(trigger.getAttribute('aria-expanded')).toBe('false');

  // Keyboard navigation stays within the dock when switching views.
  const frame = element('gemini-frame') as HTMLIFrameElement;
  vi.spyOn(frame, 'src', 'set').mockImplementation(() => {});
  press('Tab');
  element('chat-view').focus();
  element('chat-view').click();
  expect(document.activeElement).toBe(element('summary-view'));
  element('summary-view').click();
  expect(document.activeElement).toBe(element('chat-view'));
});

it('shows only available engines per site and dispatches summarize requests through background', async () => {
  const tab: ActiveTabResult = {
    tabId: 8, url: 'https://example.org/post', title: '长文',
    listingPlatform: null, video: null, isSummarizableWebpage: true,
  };
  const { sendMessage, queryTabs } = await mount(tab);
  queryTabs.mockResolvedValue([{ url: 'https://gemini.google.com/app?authuser=1&pageId=none' }]);

  const geminiOption = element('engine-gemini') as HTMLButtonElement;
  const localOption = element('engine-local') as HTMLButtonElement;
  expect(geminiOption.disabled).toBe(false);
  expect(geminiOption.getAttribute('aria-checked')).toBe('true');
  expect(localOption.disabled).toBe(false);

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

  sendMessage.mockResolvedValueOnce({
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

  element('dock-trigger').click();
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
  expect((element('engine-local') as HTMLButtonElement).disabled).toBe(false);
  expect((element('engine-gemini') as HTMLButtonElement).disabled).toBe(true);
  const next = url.replace('p=2', 'p=3');
  sendMessage.mockResolvedValue({ ...tab, url: next, video: { platform: 'bilibili', url: next, part: 3 } });
  update(2, { url: next });
  await vi.waitFor(() => expect(element('local-result').hidden).toBe(true));
  expect(element('dock-trigger').getAttribute('aria-label')).toBe('使用 LoreLab 总结第 3 P');
  expect(element('local-source').hidden).toBe(true);
});

it('remembers the LoreLab webpage choice separately and only shows results for this tab and URL', async () => {
  const url = 'https://example.org/article';
  const tab = {
    tabId: 4, url, title: '文章', isSummarizableWebpage: true, listingPlatform: null, video: null,
  };
  const { sendMessage, storageLocalSet, update } = await mount(tab, {
    [LOCAL_SUMMARY_STORAGE_KEY]: { url, pageTabId: 4, phase: 'complete', title: '文章', markdown: '网页总结' },
  });
  expect(element('local-result').hidden).toBe(true);
  element('engine-local').click();
  expect(storageLocalSet).toHaveBeenCalledWith({ [WEBPAGE_MODE_STORAGE_KEY]: 'lorelab-local' });
  expect(element('source-detail').textContent).toBe('example.org · LoreLab');
  expect(element('local-result').textContent?.trim()).toBe('网页总结');
  expect(element('local-source').textContent).toContain('查看原网页');
  expect(element('gemini-frame').hasAttribute('src')).toBe(false);
  await vi.waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(2));
  sendMessage.mockResolvedValueOnce({ ok: true });
  element('dock-trigger').click();
  expect(sendMessage).toHaveBeenLastCalledWith(expect.objectContaining({
    type: 'SUMMARIZE_CURRENT', mode: 'lorelab-local', pageUrl: url, tabId: 4,
  }));
  sendMessage.mockResolvedValue({ ...tab, url: url + '/other' });
  update(4, { url: url + '/other' });
  await vi.waitFor(() => expect(element('local-result').hidden).toBe(true));
});
