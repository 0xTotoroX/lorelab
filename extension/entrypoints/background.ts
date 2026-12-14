/**
 * [INPUT]: 网页、封面、快捷键和弹窗发起的用户动作
 * [OUTPUT]: 一次性领取动作，核对来源和分 P 后提供选区、正文或字幕，或启动本地任务
 * [POS]: 保留打开侧栏的用户手势。仅允许侧栏索取正文和调用原生主机
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { buildTranscriptPrompt, buildWebpageSummaryPrompt, buildYouTubeSummaryPrompt,
  isSummarizableWebpageUrl, MAX_CONTENT_BYTES } from '../shared/prompt';
import { collectCaptions, startLocalSummary } from '../shared/local-summary';
import { readPageText, readSelection } from '../shared/page-text';
import { dockState, lookup, selectionKey, sourceFor, updateResult } from '../shared/summary-state';
import {
  CAPTION_CONSENT, PENDING_JOB_MAX_AGE_MS, pageActionKey, type ActiveTabResult, type CardTarget,
  type PagePanelAction, type PendingPageAction, type ReferenceMaterial, type RuntimeMessage,
  type SummaryDispatchResult, type SummarySource,
} from '../shared/types';
import { getVideoListingPlatform, identifyVideo, samePageUrl } from '../shared/video';

const pageActionWrites = new Map<number, Promise<unknown>>();

function updatePageAction<T>(tabId: number, update: () => Promise<T>): Promise<T> {
  const next = (pageActionWrites.get(tabId) ?? Promise.resolve()).catch(() => {}).then(update);
  pageActionWrites.set(tabId, next);
  return next.finally(() => {
    if (pageActionWrites.get(tabId) === next) pageActionWrites.delete(tabId);
  });
}

async function claimPageAction(tabId: number, id: string, panelUrl?: string): Promise<PendingPageAction | undefined> {
  const key = pageActionKey(tabId);
  const pending = (await chrome.storage.session.get(key))[key] as PendingPageAction | undefined;
  if (!pending || pending.id !== id || (pending.panelPath && chrome.runtime.getURL(pending.panelPath) !== panelUrl)) return;
  await chrome.storage.session.remove(key);
  if (Date.now() - pending.createdAt <= PENDING_JOB_MAX_AGE_MS) return pending;
}

async function openPanel(tabId: number, url: string, action: PagePanelAction, video?: CardTarget) {
  const opened = chrome.sidePanel.open({ tabId });
  return updatePageAction(tabId, async () => {
    await opened;
    const { path } = await chrome.sidePanel.getOptions({ tabId });
    const pending: PendingPageAction = { id: crypto.randomUUID(), action, url,
      panelPath: path, createdAt: Date.now(), ...(video && { video }) };
    await chrome.storage.session.set({ [pageActionKey(tabId)]: pending });
    return { ok: true };
  });
}

async function context(tabId?: number): Promise<ActiveTabResult | undefined> {
  const tab = tabId === undefined ? (await chrome.tabs.query({ active: true, lastFocusedWindow: true }))[0]
    : await chrome.tabs.get(tabId);
  if (tab?.id === undefined) return;
  const url = tab.url || '';
  const video = identifyVideo(url);
  const listingPlatform = getVideoListingPlatform(url);
  return { tabId: tab.id, url, video, listingPlatform, title: tab.title?.trim(),
    isSummarizableWebpage: !video && !listingPlatform && isSummarizableWebpageUrl(url) };
}

async function captureTabText(tabId: number, url: string, selectionOnly = false) {
  const limit = MAX_CONTENT_BYTES + 1;
  const response = await chrome.tabs.sendMessage(tabId, { type: 'CAPTURE_PAGE_TEXT', url, limit, selectionOnly } satisfies RuntimeMessage,
    { frameId: 0 }).catch(() => undefined) as { text?: string } | undefined;
  if (response) return response.text;
  const results = await chrome.scripting.executeScript({
    target: { tabId }, func: selectionOnly ? readSelection : readPageText, args: [limit, url],
  });
  return results[0]?.result;
}

async function currentSource(requested: SummarySource) {
  const tab = await context(requested.tabId);
  const source = tab && sourceFor(tab, requested);
  if (source && source.url === requested.url && source.kind === requested.kind &&
      samePageUrl(source.pageUrl, requested.pageUrl)) {
    return source;
  }
}

async function referenceMaterial(msg: Extract<RuntimeMessage, { type: 'REFERENCE_MATERIAL' }>): Promise<ReferenceMaterial> {
  const source = await currentSource(msg.source);
  if (!source) throw Error('当前内容已切换，请重新引用。');
  if (msg.selectionOnly || source.kind === 'webpage') {
    const text = await captureTabText(source.tabId, source.pageUrl, msg.selectionOnly)
      .catch(() => { throw Error('无法读取此页，请刷新网页并检查本站权限。'); });
    if (!text && !msg.selectionOnly) throw Error('未读到正文，请选中文字后重新引用。');
    if (text && new TextEncoder().encode(text).length > MAX_CONTENT_BYTES) {
      throw Error('引用超过 200 KB，请缩小选区后重试。');
    }
    return { ok: true, text };
  }
  if (source.kind === 'youtube') return { ok: true };
  if (!msg.allowOnce && !(await chrome.storage.local.get(CAPTION_CONSENT))[CAPTION_CONSENT]) {
    throw Error('未授权发送 B 站字幕，请重新引用。');
  }
  return { ok: true, ...await collectCaptions(source) };
}

async function currentDockState(tabId: number) {
  const tab = await context(tabId);
  if (!tab) return;
  const key = selectionKey(tab);
  const card = tab.listingPlatform ? (await chrome.storage.session.get(key))[key] as CardTarget | undefined : undefined;
  const source = sourceFor(tab, card);
  return { url: tab.url, state: dockState(source && await lookup(source)) };
}

async function prepare(message: Extract<RuntimeMessage, { type: 'SUMMARIZE_CURRENT' }>): Promise<SummaryDispatchResult> {
  const { source: requested, mode, id } = message;
  const source = await currentSource(requested);
  if (!source) {
    return { ok: false, message: '当前内容已切换，请重新选择。' };
  }
  const state = await lookup(source, mode);
  if (!state || state.id !== id || state.phase !== 'collecting') {
    return { ok: false, message: '任务状态已变化，请重新打开侧栏。' };
  }
  let text: string | undefined;
  if (source.kind === 'webpage') {
    try {
      text = await captureTabText(source.tabId, source.url);
    } catch {
      return { ok: false, needsPageAccess: true, message: '请允许读取本站正文，或按 Alt+Shift+Y 单次总结。' };
    }
    if (!text) return { ok: false, message: '未读到正文，请等页面加载完成后重试。' };
    if (new TextEncoder().encode(text).length > MAX_CONTENT_BYTES) {
      return { ok: false, message: '网页正文超过单次总结上限（200 KB），未发送截断内容。' };
    }
  }
  if (mode === 'lorelab-local') {
    void startLocalSummary(source, state, text).catch(() => {
      // 会话空间不足时仍尝试以短提示结束任务，避免一直显示正在总结。
      return updateResult(source, { ...state, phase: 'error',
        message: '会话空间不足，无法保存总结。请重启浏览器后重试。' }).catch(() => {});
    });
    return { ok: true };
  }
  if (source.kind === 'bilibili') {
    if (!(await chrome.storage.local.get(CAPTION_CONSENT))[CAPTION_CONSENT]) {
      return { ok: false, message: '请先允许将 B 站字幕发送给 Gemini。' };
    }
    const result = await collectCaptions(source);
    return { ok: true, prompt: buildTranscriptPrompt(source.url, result.title, result.text) };
  }
  return { ok: true, prompt: source.kind === 'youtube'
    ? buildYouTubeSummaryPrompt(source.url, source.title) : buildWebpageSummaryPrompt(source.url, source.title, text) };
}

export default defineBackground(() => {
  const configure = () => { void chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: false }).catch(() => {}); };
  configure();
  chrome.runtime.onInstalled.addListener(configure);
  chrome.runtime.onMessage.addListener((msg: RuntimeMessage, sender, reply) => {
    if (!msg || typeof msg !== 'object') return false;
    const tabId = sender.tab?.id;
    if (msg.type === 'GET_DOCK_STATE') {
      if (tabId === undefined || sender.frameId !== 0) return false;
      void currentDockState(tabId).then(reply, () => reply(undefined));
      return true;
    }
    if (msg.type === 'REGISTER_VIDEO_PANEL') {
      if (tabId === undefined || sender.frameId !== 0) return false;
      void chrome.sidePanel.setOptions({ tabId, path: `sidepanel.html?tabId=${tabId}` })
        .then(() => reply({ ok: true }), () => reply({ ok: false }));
      return true;
    }
    const failed = () => reply({ ok: false, message: '无法打开 LoreLab 侧栏。' });
    if (msg.type === 'VIDEO_CARD_SUMMARIZE_REQUEST') {
      const url = sender.tab?.url;
      const target = identifyVideo(msg.url);
      if (sender.frameId !== 0 || tabId === undefined || !url || !target?.url ||
          target.platform !== getVideoListingPlatform(url)) {
        reply({ ok: false, message: '无法识别这张卡片的视频。' });
        return false;
      }
      void openPanel(tabId, url, 'summarize', { url: target.url, title: msg.title?.trim().slice(0, 200) })
        .then(reply, failed);
      return true;
    }
    if (msg.type === 'PAGE_PANEL_ACTION') {
      if (!['chat', 'new-chat', 'local', 'summarize', 'regenerate'].includes(msg.action)) return false;
      if (sender.url === chrome.runtime.getURL('popup.html') && msg.tabId !== undefined) {
        if (!msg.url && msg.action !== 'chat' && msg.action !== 'new-chat') return false;
        void openPanel(msg.tabId, msg.url ?? '', msg.action).then(reply, failed);
        return true;
      }
      if (sender.frameId !== 0 || tabId === undefined || !sender.url ||
          (!identifyVideo(sender.url) && !isSummarizableWebpageUrl(sender.url))) return false;
      void openPanel(tabId, sender.url, msg.action).then(reply, failed);
      return true;
    }
    if (sender.url?.split('?')[0] !== chrome.runtime.getURL('sidepanel.html')) return false;
    if (msg.type === 'REFERENCE_MATERIAL') {
      const bound = new URL(sender.url).searchParams.get('tabId');
      if (bound && bound !== String(msg.source.tabId)) return false;
      void referenceMaterial(msg).then(reply, error => reply({ ok: false,
        message: error instanceof Error ? error.message : '引用失败，请重试。' }));
      return true;
    }
    if (msg.type === 'CLAIM_PAGE_PANEL_ACTION') {
      void updatePageAction(msg.tabId, () => claimPageAction(msg.tabId, msg.id, sender.url))
        .then(reply, () => reply(undefined));
      return true;
    }
    if (msg.type === 'GET_ACTIVE_TAB') {
      void context(msg.tabId).then(reply, () => reply(undefined));
      return true;
    }
    if (msg.type === 'SUMMARIZE_CURRENT') {
      void prepare(msg).then(reply, error => reply({ ok: false,
        message: error instanceof Error ? error.message : '无法开始总结，请重试。' }));
      return true;
    }
    return false;
  });
  chrome.commands.onCommand.addListener((command, tab) => {
    if (command === 'summarize-current-video' && tab?.id !== undefined && tab.url) {
      void openPanel(tab.id, tab.url, 'summarize').catch(() => {});
    }
  });
});
