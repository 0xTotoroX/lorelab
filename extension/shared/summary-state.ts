/**
 * [INPUT]: 所选网页、视频或列表卡片
 * [OUTPUT]: 来源身份、单篇进度及本次会话内可恢复的结果
 * [POS]: 侧栏与后台共用。只保存结果和对话地址，不缓存输入正文或字幕
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import type { ActiveTabResult, CardTarget, DockState, SummaryMode, SummarySource } from './types';
import { identifyVideo } from './video';

export interface SummaryState {
  id: string;
  updated: number;
  mode: SummaryMode;
  phase: 'collecting' | 'summarizing' | 'validating' | 'sending' | 'sent' | 'complete' | 'error';
  title?: string;
  markdown?: string;
  thread?: string;
  message?: string;
  failedAt?: 'collecting' | 'sending';
  needsPageAccess?: boolean;
}

export function sourceFor(tab: ActiveTabResult, card?: CardTarget): SummarySource | undefined {
  if (!tab.url) return;
  const base = { tabId: tab.tabId, pageUrl: tab.url };
  if (tab.listingPlatform) {
    const video = card && identifyVideo(card.url);
    if (!video?.url || video.platform !== tab.listingPlatform) return;
    return { ...base, kind: video.platform, url: video.url, title: card?.title };
  }
  if (tab.video?.url) return { ...base, kind: tab.video.platform, url: tab.video.url, title: tab.title };
  if (tab.isSummarizableWebpage) return { ...base, kind: 'webpage', url: tab.url, title: tab.title };
}

export const selectionKey = (tab: ActiveTabResult) => `lorelabCard:${tab.tabId}:${tab.url}`;
export const summaryKey = (source: SummarySource, mode: SummaryMode) =>
  `lorelabResult:${mode}:${source.kind === 'webpage' ? source.tabId : 'video'}:${source.url}`;

export const isRunning = (state?: SummaryState) => Boolean(state &&
  ['collecting', 'summarizing', 'validating', 'sending'].includes(state.phase));

export function dockState(state?: SummaryState): DockState {
  if (!state) return 'idle';
  if (state.phase === 'error' || state.phase === 'complete' || state.phase === 'sent') return state.phase;
  return 'busy';
}

export async function lookup(source: SummarySource, mode?: SummaryMode): Promise<SummaryState | undefined> {
  const keys = (mode ? [mode] : ['gemini', 'lorelab-local'] as const).map(m => summaryKey(source, m));
  const values = await chrome.storage.session.get(keys);
  return keys.map(k => values[k] as SummaryState | undefined)
    .filter((s): s is SummaryState => !!s).sort((a, b) => b.updated - a.updated)[0];
}

// 同一来源只接受本次任务的进度。保留上次成功的结果，重试失败时仍能查看。
export async function updateResult(source: SummarySource, state: SummaryState) {
  const key = summaryKey(source, state.mode);
  const existing = (await chrome.storage.session.get(key))[key] as SummaryState | undefined;
  if (existing && existing.id !== state.id && existing.updated >= state.updated) return;
  await chrome.storage.session.set({ [key]: state });
}
