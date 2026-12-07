import { afterEach, expect, it, vi } from 'vitest';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
});

it('opens the panel on a video listing without capturing the feed as a webpage', async () => {
  const addListener = vi.fn();
  const open = vi.fn().mockResolvedValue(undefined);
  const executeScript = vi.fn().mockResolvedValue([]);
  vi.stubGlobal('defineBackground', (start: () => void) => start());
  vi.stubGlobal('chrome', {
    commands: { onCommand: { addListener } },
    runtime: {
      onInstalled: { addListener: vi.fn() },
      onMessage: { addListener: vi.fn() },
      sendMessage: vi.fn().mockResolvedValue(undefined),
    },
    sidePanel: { open, setPanelBehavior: vi.fn().mockResolvedValue(undefined) },
    scripting: { executeScript },
  });
  await import('../entrypoints/background');
  const shortcut = addListener.mock.calls[0][0];
  for (const url of ['https://www.youtube.com/results?search_query=math', 'https://www.bilibili.com/']) {
    shortcut('summarize-current-video', { id: 9, url });
  }
  expect(open).toHaveBeenCalledTimes(2);
  expect(executeScript).not.toHaveBeenCalled();
  shortcut('summarize-current-video', { id: 10, url: 'https://example.org/article' });
  await vi.waitFor(() => expect(executeScript).toHaveBeenCalledTimes(1));
});

it('routes SUMMARIZE_CURRENT from sidepanel through background and returns Gemini job directly', async () => {
  const onMessage = vi.fn();
  const executeScript = vi.fn().mockResolvedValue([{ result: '文章正文内容' }]);
  const getTab = vi.fn().mockResolvedValue({
    id: 14,
    url: 'https://example.org/post',
    title: '测试文章',
  });
  vi.stubGlobal('defineBackground', (start: () => void) => start());
  vi.stubGlobal('chrome', {
    commands: { onCommand: { addListener: vi.fn() } },
    runtime: {
      onInstalled: { addListener: vi.fn() },
      onMessage: { addListener: onMessage },
      getURL: (path: string) => `chrome-extension://ext/${path}`,
    },
    tabs: { get: getTab },
    sidePanel: { open: vi.fn(), setPanelBehavior: vi.fn().mockResolvedValue(undefined) },
    scripting: { executeScript },
  });

  await import('../entrypoints/background');
  const handler = onMessage.mock.calls[0][0];
  const response = await new Promise<any>((resolve) => {
    const keepAlive = handler(
      { type: 'SUMMARIZE_CURRENT', tabId: 14 },
      { url: 'chrome-extension://ext/sidepanel.html?tabId=14' },
      resolve,
    );
    expect(keepAlive).toBe(true);
  });

  expect(executeScript).toHaveBeenCalledTimes(1);
  expect(response.ok).toBe(true);
  expect(response.job?.targetKind).toBe('webpage');
  expect(response.job?.mode).toBe('gemini');
  expect(response.job?.prompt).toContain('文章正文内容');
});

it('sends the full webpage to LoreLab on shortcut without caching its text or falling back to Gemini', async () => {
  const url = 'https://example.org/article';
  const tab = { id: 7, url, title: '文章' };
  const fullText = '正文'.repeat(5000) + '最后一行';
  const addListener = vi.fn();
  const set = vi.fn().mockResolvedValue(undefined);
  const postMessage = vi.fn();
  const sendMessage = vi.fn().mockResolvedValue(undefined);
  const executeScript = vi.fn()
    .mockResolvedValueOnce([{ result: '字'.repeat(70000) }])
    .mockResolvedValueOnce([{ result: fullText }]);
  vi.stubGlobal('defineBackground', (start: () => void) => start());
  vi.stubGlobal('chrome', {
    commands: { onCommand: { addListener } },
    runtime: {
      onInstalled: { addListener: vi.fn() },
      onMessage: { addListener: vi.fn() },
      sendMessage,
      connectNative: () => ({
        onMessage: { addListener: vi.fn() }, onDisconnect: { addListener: vi.fn() }, postMessage,
      }),
    },
    storage: {
      local: { get: async () => ({ lorelabWebpageSummaryMode: 'lorelab-local' }) },
      session: { set },
    },
    sidePanel: { open: vi.fn().mockResolvedValue(undefined), setPanelBehavior: vi.fn().mockResolvedValue(undefined) },
    scripting: { executeScript },
  });
  await import('../entrypoints/background');
  const shortcut = addListener.mock.calls[0][0];
  shortcut('summarize-current-video', tab);
  await vi.waitFor(() => expect(sendMessage).toHaveBeenCalledWith(expect.objectContaining({
    type: 'SUMMARY_ERROR_NOTICE', message: expect.stringContaining('200 KB'),
  })));
  expect(postMessage).not.toHaveBeenCalled();
  shortcut('summarize-current-video', tab);
  await vi.waitFor(() => expect(postMessage).toHaveBeenCalledWith({ url, title: '文章', text: fullText }));
  expect(set).toHaveBeenCalledWith({
    lorelabLocalSummary: { url, title: '文章', pageTabId: 7, phase: 'collecting' },
  });
  expect(sendMessage).toHaveBeenCalledTimes(1);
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
