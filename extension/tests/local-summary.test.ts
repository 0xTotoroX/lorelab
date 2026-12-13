import { afterEach, expect, it, vi } from 'vitest';
import { collectCaptions, startLocalSummary } from '../shared/local-summary';
import { lookup, sourceFor, summaryKey, updateResult, type SummaryState } from '../shared/summary-state';
import type { ActiveTabResult, SummarySource } from '../shared/types';

afterEach(() => vi.unstubAllGlobals());

const url = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
const source: SummarySource = { kind: 'bilibili', url, pageUrl: url, tabId: 7 };
const state: SummaryState = { id: 'a', updated: 1, mode: 'lorelab-local', phase: 'collecting' };
function mockHost() {
  let emit!: (value: object) => void;
  const postMessage = vi.fn();
  const store: Record<string, unknown> = {};
  const session = { get: async () => store, set: async (data: object) => { Object.assign(store, data); } };
  vi.stubGlobal('chrome', { storage: { session }, runtime: { connectNative: () => ({
    postMessage, disconnect: vi.fn(), onMessage: { addListener: (fn: typeof emit) => { emit = fn; } },
    onDisconnect: { addListener: vi.fn() },
  }) } });
  return { postMessage, store, emit: (value: object) => emit(value) };
}

it('maps a card and its matching part to the same result, without treating a feed as a video', () => {
  const tab: ActiveTabResult = { tabId: 1, url: 'https://www.bilibili.com/', video: null,
    listingPlatform: 'bilibili', isSummarizableWebpage: false };
  expect(sourceFor(tab)).toBeUndefined();
  expect(sourceFor(tab, { url: 'https://www.youtube.com/watch?v=abcDEF12345' })).toBeUndefined();
  const key = summaryKey(source, 'gemini');
  expect(summaryKey(sourceFor(tab, { url })!, 'gemini')).toBe(key);
  expect(summaryKey({ ...source, url: url.replace('p=2', 'p=3') }, 'gemini')).not.toBe(key);
  expect(summaryKey({ ...source, kind: 'webpage' }, 'gemini')).not.toBe(
    summaryKey({ ...source, tabId: 3, kind: 'webpage' }, 'gemini'));
});

it('requests only captions for the selected part and does not publish the transcript', async () => {
  const { emit, store, postMessage } = mockHost();
  const result = collectCaptions(source);
  expect(postMessage).toHaveBeenCalledWith({ url, action: 'captions' });
  emit({ phase: 'captions', title: '课程', url, text: '字幕' });
  await expect(result).resolves.toEqual({ title: '课程', text: '字幕' });
  expect(store).toEqual({});
  const mismatch = collectCaptions(source);
  emit({ phase: 'captions', title: '课程', url: url.replace('p=2','p=3'), text: '错误字幕' });
  await expect(mismatch).rejects.toThrow('匹配');
});

it('preserves A when B fails, protects the last successful result and excludes raw input', async () => {
  const { emit, store, postMessage } = mockHost();
  const first = startLocalSummary(source, state);
  emit({ phase: 'complete', title: 'A', markdown: '总结 A' });
  await first;
  const b: SummarySource = { ...source, kind: 'webpage', url: 'https://example.org/b', title: 'B' };
  const second = startLocalSummary(b, { ...state, id: 'b', updated: 2 }, '输入原文');
  expect(postMessage).toHaveBeenLastCalledWith({ url: b.url, title: 'B', text: '输入原文' });
  emit({ phase: 'error', message: '失败' });
  await second;
  expect(JSON.stringify(store)).not.toContain('输入原文');
  expect((await lookup(b))?.phase).toBe('error');
  expect((await lookup(source))?.markdown).toBe('总结 A');
  await updateResult(source, { ...state, updated: 0, id: 'older' });
  expect((await lookup(source))?.markdown).toBe('总结 A');
});
