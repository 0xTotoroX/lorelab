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
    runtime: { onInstalled: { addListener: vi.fn() }, onMessage: { addListener: vi.fn() } },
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
  expect(executeScript).toHaveBeenCalledTimes(1);
});
