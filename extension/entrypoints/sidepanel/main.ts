/**
 * [INPUT]: 当前来源、一次性用户动作和按来源保存的任务状态
 * [OUTPUT]: 全高 Gemini 对话、按页引用、本地阅读页、授权与失败恢复
 * [POS]: 所有总结入口在此决定查看或生成。发送前再次核对标签和来源
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import {
  CAPTION_CONSENT, DOCK_CHAT_PORT, pageActionKey, type ActiveTabResult, type CardTarget,
  type DockState, type PagePanelAction, type PendingPageAction, type RuntimeMessage, type SummaryDispatchResult,
  type SummaryMode, type SummarySource,
} from '../../shared/types';
import { dockState, isRunning, lookup, selectionKey, sourceFor, summaryKey, updateResult, type SummaryState } from '../../shared/summary-state';
import { identifyVideo } from '../../shared/video';
import { renderSummaryMarkdown } from './summary-markdown';
import { connectGemini } from './gemini';
import { createReferences, rememberReference } from './references';

const element = (id: string) => document.getElementById(id)!;
const button = (id: string) => element(id) as HTMLButtonElement;
const panel = element('summary-pane');
const framePane = element('gemini-pane');
const statusBar = element('status-bar');
const statusText = element('status-text');
const localResult = element('local-result');
const localSource = element('local-source') as HTMLAnchorElement;
const start = button('start-summary-btn');
const chat = button('open-chat-btn');
const permission = button('grant-site');
const alternative = button('other-action');
const copy = button('copy-summary');
const tabParam = new URLSearchParams(location.search).get('tabId');
const panelTabId = tabParam && /^\d+$/.test(tabParam) ? Number(tabParam) : undefined;
let active: ActiveTabResult | undefined;
let selected: SummarySource | undefined;
let visibleKey: string | undefined;
let dock: chrome.runtime.Port | undefined;
let task: string | undefined;
let revision = 0;
let actionRevision = 0;
let noticeTimer: ReturnType<typeof setTimeout> | undefined;
let lastRendered = '';
let latestGemini: { source: SummarySource; state: SummaryState } | undefined;

const send = (message: RuntimeMessage) => chrome.runtime.sendMessage(message);
const currentTab = (): Promise<ActiveTabResult | undefined> => send({ type: 'GET_ACTIVE_TAB', tabId: panelTabId });
const reason = (error: unknown) => error instanceof Error ? error.message : '操作未完成，请重试。';

function hideNotice() {
  clearTimeout(noticeTimer);
  statusBar.hidden = true;
}

function notice(message: string, error = false) {
  hideNotice();
  statusText.textContent = message;
  statusBar.dataset.kind = error ? 'error' : 'info';
  statusBar.hidden = false;
  if (!error) noticeTimer = setTimeout(hideNotice, 2600);
}
button('status-close-btn').onclick = hideNotice;

function setDock(state: DockState) {
  dock?.postMessage({ state });
}

function attachDock(tabId: number) {
  dock?.disconnect();
  const channel = chrome.tabs.connect(tabId, { name: DOCK_CHAT_PORT, frameId: 0 });
  dock = channel;
  channel.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    if (dock === channel) dock = undefined;
  });
}

function showGemini() {
  visibleKey = undefined;
  panel.hidden = true;
  framePane.hidden = false;
  hideNotice();
}

// 发送确认和收到实际回答分开记录。迟到的回执只能更新其原来的来源。
const gemini = connectGemini((id, thread, answered) => {
  if (latestGemini?.state.id !== id) return;
  const { source, state } = latestGemini;
  if (state.thread !== thread) void rememberReference(thread, source).catch(() => {});
  state.thread = thread;
  state.phase = answered ? 'complete' : 'sent';
  void updateResult(source, { ...state }).catch(() => notice('无法保存本次对话地址。', true));
}, createReferences(() => !task && !framePane.hidden ? selected : undefined, samePage));

async function openChat(fresh: boolean) {
  if (task) return notice('正在准备总结，请稍后再打开对话。');
  showGemini();
  await gemini.open(fresh ? 'new' : 'chat');
}

function showSource(source?: SummarySource, state?: SummaryState) {
  if (!framePane.hidden) gemini.clearReference();
  hideNotice();
  panel.hidden = false;
  framePane.hidden = true;
  visibleKey = source && state ? summaryKey(source, state.mode) : undefined;
  panel.dataset.phase = state?.phase ?? 'idle';
  const video = source && identifyVideo(source.url);
  const part = video?.platform === 'bilibili' && video.url ? `第 ${video.part} P` : '';
  const captions = source?.kind === 'bilibili' && state?.mode !== 'lorelab-local'
    && (!state || state.phase === 'collecting' || state.failedAt === 'collecting');
  const title = state?.title || source?.title;
  const displayTitle = source?.kind === 'bilibili' ? title?.replace(/\s*[_-]哔哩哔哩_bilibili\s*$/i, '') : title;
  element('source-title').textContent = source
    ? displayTitle || source.url : active?.listingPlatform ? '选择要总结的视频' : '当前页面无法总结';
  element('source-detail').textContent = source ? [
    source.kind === 'bilibili' ? 'B 站' : new URL(source.url).hostname, part,
    captions ? 'LoreLab 字幕' : state?.mode === 'lorelab-local' ? '本地总结 · Codex' : 'Gemini',
  ].filter(Boolean).join(' · ') : active?.listingPlatform ? '鼠标移到视频封面，点击左上角的小煤球' :
    (active?.video?.url === null ? active.video.reason : '请打开网页或视频');
  const messages = {
    collecting: source?.kind === 'webpage' ? '正在提取网页正文…' : '正在提取视频字幕…',
    sending: '正在连接 Gemini…', summarizing: '正在生成本地总结…', validating: '正在核对总结…',
    sent: '已发送到 Gemini。', complete: '', error: state?.message ?? '',
  };
  const status = element('local-status');
  status.textContent = state ? messages[state.phase] : '';
  status.hidden = !status.textContent;
  const markdown = state?.markdown;
  localSource.hidden = localResult.hidden = copy.hidden = !markdown;
  if (markdown && source) {
    const heading = `# ${state?.title}\n`;
    const body = markdown.startsWith(heading) ? markdown.slice(heading.length) : markdown;
    if (body !== lastRendered) {
      localResult.replaceChildren(renderSummaryMarkdown(body));
      lastRendered = body;
      panel.scrollTop = 0;
    }
    localSource.href = source.url;
    element('local-source-label').textContent = video ? '查看原视频' : '查看原网页';
    copy.onclick = () => void navigator.clipboard.writeText(markdown)
      .then(() => notice('已复制总结'), () => notice('复制失败，请手动选择文字。', true));
  }
  start.hidden = !source || isRunning(state);
  start.textContent = state?.phase === 'error' ? '重试' : state?.mode === 'lorelab-local' ? '重新本地总结' : '重新总结';
  start.onclick = () => { if (source && state) void run(source, state.mode); };
  permission.hidden = !state?.needsPageAccess;
  permission.onclick = async () => {
    if (!source || !state) return;
    const { protocol, hostname } = new URL(source.url);
    if (await chrome.permissions.request({ origins: [protocol + '//' + hostname + '/*'] }).catch(() => false)
        && selected === source) void run(source, state.mode);
  };
  alternative.hidden = true;
  if (state?.phase === 'error' && state.thread && source) {
    alternative.hidden = false;
    alternative.textContent = '查看上次对话';
    alternative.onclick = () => void restore(source, { ...state, phase: 'complete' }).catch(report);
  }
  chat.hidden = state?.phase === 'sending';
}

function report(error: unknown) {
  notice(reason(error), true);
}

function askForCaptions(source: SummarySource) {
  showSource(source);
  element('local-status').hidden = false;
  element('local-status').textContent = '允许后，每次总结 B 站视频时，LoreLab 会把当前分 P 的字幕、标题和网址发给 Gemini。可在工具栏设置中关闭。选择本地总结会通过本机 Codex 发送给模型服务。';
  start.textContent = '允许并总结';
  start.onclick = async () => {
    try {
      await chrome.storage.local.set({ [CAPTION_CONSENT]: true });
      if (selected === source) void run(source, 'gemini');
    } catch { notice('无法保存字幕授权，请重试。', true); }
  };
  alternative.hidden = false;
  alternative.textContent = '本地总结';
  alternative.onclick = () => void run(source, 'lorelab-local');
  chat.hidden = true;
}

async function restore(source: SummarySource, state: SummaryState) {
  if (state.mode === 'lorelab-local' || state.phase === 'error' || isRunning(state)) {
    if (isRunning(state) && !task && (state.mode === 'gemini' || Date.now() - state.updated > 540_000)) {
      showSource(source, { ...state, phase: 'error', message: '上次任务中断，请检查后重试。' });
    } else showSource(source, state);
    return;
  }
  if (!state.thread && !gemini.has(state.id)) {
    showSource(source, { ...state, phase: 'error', message: '上次已发送，但未取得对话地址。请先查看 Gemini 最近对话。' });
    return;
  }
  showGemini();
  await gemini.open('summary', state.id, state.thread);
}

async function samePage(source: SummarySource) {
  const tab = await currentTab();
  return !!tab && tab.tabId === source.tabId && tab.url === source.pageUrl &&
    selected?.url === source.url && active?.tabId === source.tabId;
}

async function run(source: SummarySource, mode: SummaryMode) {
  if (task) return notice('已有总结正在准备。');
  const id = crypto.randomUUID();
  task = id;
  let state: SummaryState | undefined;
  try {
    if (!await samePage(source)) return;
    const previous = await lookup(source, mode);
    if (task !== id) return;
    if (mode === 'gemini' && gemini.hasDraft() && !gemini.canCheckDraft()) {
      showGemini();
      return notice('请先处理 Gemini 中未发送的草稿，再点总结。', true);
    }
    if (mode === 'gemini' && source.kind === 'bilibili' &&
        !(await chrome.storage.local.get(CAPTION_CONSENT))[CAPTION_CONSENT]) {
      if (task === id) askForCaptions(source);
      return;
    }
    if (task !== id) return;
    state = { id, mode, title: source.title, updated: Date.now(), phase: 'collecting',
      markdown: previous?.markdown, thread: previous?.thread };
    await updateResult(source, state);
    if (task !== id) throw Error('页面已切换，未发送内容。');
    if (mode === 'lorelab-local' || source.kind === 'bilibili') showSource(source, state);
    else { showGemini(); notice('正在准备总结…'); }
    const res: SummaryDispatchResult = await send({ type: 'SUMMARIZE_CURRENT', source, mode, id });
    if (!res?.ok) {
      state.needsPageAccess = res?.needsPageAccess;
      throw Error(res?.message ?? '无法开始总结。');
    }
    if (mode === 'lorelab-local') return;
    if (!res.prompt || !await samePage(source) || task !== id) throw Error('页面已切换，未发送内容。');
    state.phase = 'sending';
    await updateResult(source, state);
    if (task !== id) throw Error('页面已切换，未发送内容。');
    showGemini();
    notice('正在发送给 Gemini…');
    const next = { ...state, thread: undefined };
    latestGemini = { source, state: next };
    await gemini.send(id, res.prompt, async () =>
      await samePage(source) && task === id && (source.kind !== 'bilibili' ||
        (await chrome.storage.local.get(CAPTION_CONSENT))[CAPTION_CONSENT] === true));
    if (next.phase === 'sending') next.phase = 'sent';
    await updateResult(source, { ...next });
    if (task === id) hideNotice();
  } catch (error) {
    if (!state) return report(error);
    if (state.phase === 'collecting' || state.phase === 'sending') state.failedAt = state.phase;
    state.phase = 'error';
    state.message = reason(error);
    await updateResult(source, state).catch(() => {});
    if (task === id) {
      if (gemini.hasDraft()) { showGemini(); report(error); }
      else showSource(source, state);
    }
  } finally {
    if (task === id) task = undefined;
  }
}

async function choose(tab: ActiveTabResult, action: PagePanelAction, card?: CardTarget) {
  const ticket = ++actionRevision;
  if (action === 'chat' || action === 'new-chat') return openChat(action === 'new-chat');
  if (task) return notice('已有总结正在准备，请稍后再试。');
  const source = card ? sourceFor(tab, card) : selected;
  if (!source) return showSource();
  if (card) {
    gemini.clearReference();
    selected = source;
    await chrome.storage.session.set({ [selectionKey(tab)]: card });
  }
  const existing = await lookup(source, action === 'local' ? 'lorelab-local' : undefined);
  if (ticket !== actionRevision || tab.tabId !== active?.tabId || tab.url !== active.url) return;
  setDock(dockState(existing));
  if (existing && (action !== 'regenerate' || isRunning(existing))) return restore(source, existing);
  if (tab.listingPlatform && !card && action === 'summarize') return showSource();
  return run(source, action === 'local' ? 'lorelab-local' : 'gemini');
}

async function claim(tab: ActiveTabResult, pending?: PendingPageAction) {
  if (!pending?.id || (pending.url && pending.url !== tab.url)) return false;
  if (pending.panelPath && chrome.runtime.getURL(pending.panelPath) !== location.href) return false;
  const action: PendingPageAction | undefined = await send({
    type: 'CLAIM_PAGE_PANEL_ACTION', tabId: tab.tabId, id: pending.id,
  });
  if (!action || tab.tabId !== active?.tabId || (action.url && action.url !== active.url)) return false;
  await choose(tab, action.action, action.video);
  return true;
}

async function refreshTab(reconnect = false) {
  const serial = ++revision;
  const tab = await currentTab();
  if (serial !== revision) return;
  if (!tab) {
    if (!active) notice('无法读取当前标签页，请重新打开侧栏。', true);
    return;
  }
  const changed = tab.tabId !== active?.tabId || tab.url !== active.url;
  const key = pageActionKey(tab.tabId);
  const saved = await chrome.storage.session.get([key, selectionKey(tab)]);
  if (serial !== revision) return;
  const reattach = changed || reconnect || !dock;
  if (reattach) attachDock(tab.tabId);
  const hadPage = Boolean(active);
  active = tab;
  if (changed) {
    if (hadPage) {
      task = undefined;
      gemini.interrupt();
    }
    actionRevision++;
    selected = sourceFor(tab, saved[selectionKey(tab)] as CardTarget | undefined);
    visibleKey = undefined;
    panel.scrollTop = 0;
    const ticket = actionRevision;
    const state = selected && await lookup(selected);
    if (ticket !== actionRevision || serial !== revision) return;
    setDock(dockState(state));
    if (await claim(tab, saved[key] as PendingPageAction | undefined)) return;
    if (ticket !== actionRevision || serial !== revision) return;
    if (gemini.hasDraft()) {
      showGemini();
      notice('保留了上一页未发送的 Gemini 草稿。', true);
    } else if (selected && state) await restore(selected, state);
    else if (!task) await openChat(hadPage);
  } else if (saved[key]) await claim(tab, saved[key] as PendingPageAction);
  else if (reattach && selected) {
    const state = await lookup(selected);
    if (serial === revision) setDock(dockState(state));
  }
}

chat.onclick = () => void openChat(false).catch(report);
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== 'session' || !active) return;
  const pending = changes[pageActionKey(active.tabId)]?.newValue as PendingPageAction | undefined;
  if (pending) {
    if (pending.url && active.url !== pending.url) void refreshTab().catch(report);
    else void claim(active, pending).catch(report);
  }
  if (!selected) return;
  for (const mode of ['gemini', 'lorelab-local'] as const) {
    const key = summaryKey(selected, mode);
    const state = changes[key]?.newValue as SummaryState | undefined;
    if (!state) continue;
    setDock(dockState(state));
    if (key === visibleKey && mode === 'lorelab-local') showSource(selected, state);
  }
});
chrome.tabs.onActivated.addListener(() => { void refreshTab().catch(report); });
chrome.tabs.onUpdated.addListener((id, change) => {
  if ((panelTabId ?? active?.tabId) !== id) return;
  if (change.url || change.title || change.status === 'complete') void refreshTab(change.status === 'complete').catch(report);
});
void refreshTab().catch(report);
