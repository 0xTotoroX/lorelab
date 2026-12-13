import { afterEach, expect, it, vi } from 'vitest';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
});

it('opens the correct panel on a webpage click and lets it claim the action once', async () => {
  const onMessage = vi.fn();
  const session: Record<string, unknown> = {};
  const open = vi.fn().mockResolvedValue(undefined);
  const path = 'sidepanel.html?tabId=14';
  const panelUrl = `chrome-extension://ext/${path}`;
  const url = 'https://example.org/article';
  vi.stubGlobal('defineBackground', (start: () => void) => start());
  vi.stubGlobal('chrome', {
    commands: { onCommand: { addListener: vi.fn() } },
    runtime: {
      onInstalled: { addListener: vi.fn() },
      onMessage: { addListener: onMessage },
      getURL: (value: string) => `chrome-extension://ext/${value}`,
    },
    sidePanel: {
      open,
      getOptions: async () => ({ path }),
      setPanelBehavior: vi.fn().mockResolvedValue(undefined),
    },
    storage: { session: {
      get: async () => ({ ...session }),
      set: async (values: Record<string, unknown>) => { Object.assign(session, values); },
      remove: async (key: string) => { delete session[key]; },
    } },
  });
  await import('../entrypoints/background');
  const listener = onMessage.mock.calls[0][0];
  expect(listener({ type: 'PAGE_PANEL_ACTION', action: 'summarize' }, { frameId: 1, tab: { id: 14 }, url }, vi.fn()))
    .toBe(false);
  const click = new Promise((resolve) => {
    listener({ type: 'PAGE_PANEL_ACTION', action: 'summarize' }, { frameId: 0, tab: { id: 14 }, url }, resolve);
  });
  expect(open).toHaveBeenCalledExactlyOnceWith({ tabId: 14 });
  expect(await click).toEqual({ ok: true });

  const pending = session['lorelabPageAction:14'] as { id: string };
  const claim = (senderUrl: string) => new Promise((resolve) => listener(
    { type: 'CLAIM_PAGE_PANEL_ACTION', tabId: 14, id: pending.id }, { url: senderUrl }, resolve,
  ));
  expect(await claim('chrome-extension://ext/sidepanel.html?tabId=15')).toBeUndefined();
  const [first, duplicate] = await Promise.all([claim(panelUrl), claim(panelUrl)]);
  expect(first).toMatchObject({ action: 'summarize', url, panelPath: path });
  expect(duplicate).toBeUndefined();
  expect(session).toEqual({});
});

async function mount(url: string) {
  const { sourceFor, summaryKey } = await import('../shared/summary-state');
  const { identifyVideo } = await import('../shared/video');
  const tab = { id: 9, url, title: '测试' };
  const source = sourceFor({ tabId: 9, url, video: identifyVideo(url),
    listingPlatform: null, isSummarizableWebpage: true })!;
  const stored: Record<string, unknown> = {};
  const command = vi.fn();
  const listener = vi.fn();
  const postMessage = vi.fn();
  const open = vi.fn().mockResolvedValue(undefined);
  const read = vi.fn().mockResolvedValue({ text: 'A'.repeat(9000) + '最后一行' });
  const prefs: Record<string, unknown> = { lorelabWebpageSummaryMode: 'lorelab-local' };
  let emit!: (value: object) => void;
  const set = vi.fn(async (data: object) => { Object.assign(stored, data); });
  vi.stubGlobal('defineBackground', (start: () => void) => start());
  vi.stubGlobal('chrome', {
    commands: { onCommand: { addListener: command } },
    runtime: { onInstalled: { addListener: vi.fn() }, onMessage: { addListener: listener },
      getURL: (path: string) => 'chrome-extension://test/' + path,
      connectNative: () => ({ onMessage: { addListener: (fn: typeof emit) => { emit = fn; } },
        onDisconnect: { addListener: vi.fn() }, disconnect: vi.fn(), postMessage }) },
    storage: { local: { get: async () => prefs }, session: { get: async () => stored, set } },
    tabs: { get: async () => tab, sendMessage: read },
    sidePanel: { open, getOptions: async () => ({ path: 'sidepanel.html' }),
      setPanelBehavior: vi.fn().mockResolvedValue(undefined) },
  });
  await import('../entrypoints/background');
  const handle = listener.mock.calls[0][0];
  const request = (mode: 'gemini' | 'lorelab-local' = 'gemini') => {
    stored[summaryKey(source, mode)] = { id: 'id', phase: 'collecting', mode, updated: 1 };
    return new Promise<any>(resolve => handle({ type: 'SUMMARIZE_CURRENT', id: 'id', source, mode },
      { url: 'chrome-extension://test/sidepanel.html?tabId=9' }, resolve));
  };
  return { tab, open, read, stored, request, postMessage, prefs, handle, set,
    shortcut: command.mock.calls[0][0], emit: (event: object) => emit(event) };
}

it('uses the same one-shot panel action for shortcuts and never captures a feed as a webpage', async () => {
  const { open, read, shortcut, stored, tab } = await mount('https://example.org');
  for (const url of ['https://www.bilibili.com/', 'https://www.youtube.com/results?search_query=test', tab.url]) {
    shortcut('summarize-current-video', { ...tab, url });
    await vi.waitFor(() => expect(stored['lorelabPageAction:9']).toMatchObject({ url, action: 'summarize' }));
  }
  expect(open).toHaveBeenCalledTimes(3);
  expect(read).not.toHaveBeenCalled();
});

it('sends the full article to the requested engine, refuses oversize, blank and stale sources', async () => {
  const { request, postMessage, read, tab, set } = await mount('https://example.org/a');
  expect((await request()).prompt).toContain('最后一行');
  expect(postMessage).not.toHaveBeenCalled();
  read.mockResolvedValueOnce({ text: '字'.repeat(70_000) });
  expect((await request()).message).toContain('200 KB');
  read.mockResolvedValueOnce({});
  expect((await request()).ok).toBe(false);
  expect(await request('lorelab-local')).toEqual({ ok: true });
  expect(postMessage).toHaveBeenCalledWith({ url: tab.url, title: tab.title, text: expect.stringContaining('最后一行') });
  expect(JSON.stringify(set.mock.calls)).not.toContain('最后一行');
  tab.url += 'b';
  expect((await request()).message).toContain('切换');
});

it('gates Bilibili captions and uses the current part without invoking Codex', async () => {
  const url = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
  const { request, emit, postMessage, prefs, stored } = await mount(url);
  expect((await request()).ok).toBe(false);
  expect(postMessage).not.toHaveBeenCalled();
  prefs.lorelabShareBiliCaptions = true;
  const answer = request();
  await vi.waitFor(() => expect(postMessage).toHaveBeenCalledWith({ url, action: 'captions' }));
  emit({ phase: 'captions', title: '课程', url, text: '测试字幕片段' });
  const { prompt } = await answer;
  expect(prompt).toContain('测试字幕片段');
  expect(prompt).toContain('?p=2');
  expect(JSON.stringify(stored)).not.toContain('测试字幕片段');
});

it('uses the YouTube link and never asks the local host for a default summary', async () => {
  const { request, postMessage, read, tab } = await mount('https://www.youtube.com/watch?v=abcDEF12345');
  expect((await request()).prompt).toContain(tab.url);
  expect(read).not.toHaveBeenCalled();
  expect(postMessage).not.toHaveBeenCalled();
});

it('returns only the current progress label to the page after a local task finishes', async () => {
  const { handle, stored, tab } = await mount('https://example.org/a');
  stored['lorelabResult:lorelab-local:9:' + tab.url] = {
    id: 'private', updated: 20, mode: 'lorelab-local', phase: 'complete', markdown: '本地总结内容',
  };
  const status = () => new Promise(resolve => handle({ type: 'GET_DOCK_STATE' }, { tab, frameId: 0 }, resolve));
  expect(await status()).toEqual({ url: tab.url, state: 'complete' });
  tab.url = 'https://example.org/b';
  expect(await status()).toEqual({ url: tab.url, state: 'idle' });
});

it('keeps the popup action bound to the page the user clicked on', async () => {
  const { handle, stored, tab } = await mount('https://example.org/page');
  const sender = { url: 'chrome-extension://test/popup.html' };
  const req = { type: 'PAGE_PANEL_ACTION', action: 'summarize', tabId: 9 };
  expect(handle(req, sender, vi.fn())).toBe(false);
  await new Promise(resolve => handle({ ...req, url: tab.url }, sender, resolve));
  expect(stored['lorelabPageAction:9']).toMatchObject({ url: tab.url, action: 'summarize' });
});
