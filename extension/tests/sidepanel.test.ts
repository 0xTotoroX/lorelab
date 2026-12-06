import { afterEach, expect, it, vi } from 'vitest';
import panel from '../entrypoints/sidepanel/index.html?raw';
import { LOCAL_SUMMARY_STORAGE_KEY } from '../shared/local-summary';
import { YOUTUBE_MODE_STORAGE_KEY, type ActiveTabResult } from '../shared/types';

const element = (id: string) => document.getElementById(id)!;

afterEach(() => {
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
  vi.stubGlobal('chrome', {
    runtime: { sendMessage, onMessage: { addListener: vi.fn() } },
    tabs: { onUpdated: { addListener: updated } },
    storage: {
      local: { get: async () => ({ [YOUTUBE_MODE_STORAGE_KEY]: 'gemini' }) },
      session: { get: async () => session },
    },
  });
  await import('../entrypoints/sidepanel/main');
  await vi.waitFor(() => expect(element('summary-pane').hidden).toBe(false));
  return { sendMessage, update: updated.mock.calls[0][0] };
}

it('opens on the current page and keeps Gemini unloaded until requested', async () => {
  const { sendMessage } = await mount({
    tabId: 1, url: 'https://example.org/guide', title: '阅读指南',
    listingPlatform: null, video: null, isSummarizableWebpage: true,
  });
  expect(element('source-title').textContent).toBe('阅读指南');
  expect(element('gemini-frame').hasAttribute('src')).toBe(false);
  expect(sendMessage.mock.calls[0][0].captureText).toBeUndefined();
  const frame = element('gemini-frame') as HTMLIFrameElement;
  const assign = vi.spyOn(frame, 'src', 'set');
  assign.mockImplementation(() => {});
  element('chat-view').click();
  expect(assign).toHaveBeenCalledWith('https://gemini.google.com/app');
  expect(element('gemini-pane').hidden).toBe(false);
  element('summary-view').click();
  expect(element('summary-pane').hidden).toBe(false);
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
  expect(element('action-label').textContent).toBe('总结第 3 P');
  expect(element('local-source').hidden).toBe(true);
});
