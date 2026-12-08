/**
 * [INPUT]: 当前网页、站点悬浮设置和总结引擎偏好
 * [OUTPUT]: 页内悬浮总结入口，并随侧栏视图切换总结与对话操作
 * [POS]: 顶层网页的隔离悬浮控件，实际总结由扩展侧栏调度
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { initDockPosition } from '../shared/dock-position';
import { readPageText } from '../shared/page-text';
import markup from '../shared/page-dock.html?raw';
import style from '../shared/page-dock.css?inline';
import { isSummarizableWebpageUrl } from '../shared/prompt';
import {
  dockSiteKey,
  DOCK_CHAT_PORT,
  SUMMARY_MODE_KEYS,
  WEBPAGE_MODE_STORAGE_KEY,
  YOUTUBE_MODE_STORAGE_KEY,
  type PagePanelAction,
  type ChatPanelAction,
  type ChatPanelState,
  type RuntimeMessage,
  type SummaryDispatchResult,
} from '../shared/types';
import { getVideoListingPlatform, identifyVideo } from '../shared/video';

export default defineContentScript({
  matches: ['http://*/*', 'https://*/*'],
  excludeMatches: ['https://gemini.google.com/*'],
  runAt: 'document_idle',
  async main(ctx) {
    const siteKey = dockSiteKey(location.origin);
    const keys = [siteKey, ...SUMMARY_MODE_KEYS];
    const settings = await chrome.storage.local.get(keys).catch(() => ({} as Record<string, unknown>));
    if (ctx.isInvalid) return;

    const host = document.createElement('lorelab-page-dock');
    const root = host.attachShadow({ mode: 'open' });
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(style);
    root.adoptedStyleSheets = [sheet];
    const template = document.createElement('template');
    template.innerHTML = markup;
    root.append(template.content);
    for (const img of root.querySelectorAll<HTMLImageElement>('[data-soot-mark]')) {
      img.src = chrome.runtime.getURL('icon/soot-mark.png');
    }

    const dock = root.querySelector<HTMLElement>('#floating-dock')!;
    const trigger = root.querySelector<HTMLButtonElement>('#dock-trigger')!;
    const bar = root.querySelector<HTMLElement>('#dock-bar')!;
    const chat = root.querySelector<HTMLButtonElement>('#chat-view')!;
    const engine = root.querySelector<HTMLButtonElement>('#engine-toggle-btn')!;
    const returnToSummary = root.querySelector<HTMLButtonElement>('#summary-view')!;
    const newChat = root.querySelector<HTMLButtonElement>('#new-chat-btn')!;
    const notice = root.querySelector<HTMLElement>('#dock-notice')!;
    const lifetime = new AbortController();
    let collapseTimer: ReturnType<typeof setTimeout> | undefined;
    let noticeTimer: ReturnType<typeof setTimeout> | undefined;
    let requesting = false;
    let modeWrite = false;
    let register: Promise<unknown> | undefined;
    let chatPort: chrome.runtime.Port | undefined;
    const placeDock = initDockPosition(dock, () => setExpanded(false), lifetime.signal);

    function setExpanded(expanded: boolean) {
      clearTimeout(collapseTimer);
      if (!expanded && bar.contains(root.activeElement)) trigger.focus({ preventScroll: true });
      dock.dataset.expanded = String(expanded);
      trigger.setAttribute('aria-expanded', String(expanded));
      bar.inert = !expanded;
      placeDock();
    }

    function preferenceKey() {
      const platform = identifyVideo(location.href)?.platform ?? getVideoListingPlatform(location.href);
      if (platform === 'bilibili') return undefined;
      return platform === 'youtube' ? YOUTUBE_MODE_STORAGE_KEY : WEBPAGE_MODE_STORAGE_KEY;
    }

    function showChatActions(open: boolean) {
      const focused = root.activeElement;
      chat.hidden = engine.hidden = open;
      returnToSummary.hidden = newChat.hidden = !open;
      if (focused instanceof HTMLButtonElement && focused.hidden) {
        trigger.focus({ preventScroll: true });
      }
      placeDock();
    }

    function onChatConnect(port: chrome.runtime.Port) {
      if (port.name !== DOCK_CHAT_PORT) return;
      chatPort?.disconnect();
      chatPort = port;
      newChat.disabled = true;
      showChatActions(true);
      port.onMessage.addListener((state: ChatPanelState) => {
        if (chatPort === port) newChat.disabled = state.newChatDisabled;
      });
      port.onDisconnect.addListener(() => {
        if (chatPort !== port) return;
        chatPort = undefined;
        showChatActions(false);
      });
    }

    function chatAction(event: MouseEvent, action: ChatPanelAction) {
      if (event.isTrusted) chatPort?.postMessage(action);
    }

    function render() {
      const supported = Boolean(identifyVideo(location.href)) || isSummarizableWebpageUrl(location.href);
      if (!supported || settings[siteKey] === true) {
        host.remove();
        return;
      }
      if (!host.isConnected) document.documentElement.append(host);
      register ??= chrome.runtime.sendMessage({ type: 'REGISTER_VIDEO_PANEL' } satisfies RuntimeMessage)
        .catch(() => {});
      const key = preferenceKey();
      const local = !key || settings[key] === 'lorelab-local';
      engine.dataset.engine = local ? 'lorelab-local' : 'gemini';
      engine.disabled = !key;
      engine.setAttribute('aria-label', !key ? '当前引擎 Soota' : local
        ? '当前引擎 Soota，切换到 Gemini' : '当前引擎 Gemini，切换到 Soota');
      trigger.setAttribute('aria-label', getVideoListingPlatform(location.href)
        ? '打开侧栏选择要总结的视频' : `使用 ${local ? 'Soota' : 'Gemini'} 总结当前页`);
      placeDock();
    }

    function report(message: string) {
      notice.textContent = message;
      notice.hidden = false;
      clearTimeout(noticeTimer);
      noticeTimer = setTimeout(() => { notice.hidden = true; }, 3500);
    }

    async function openPanel(action: PagePanelAction) {
      if (requesting) return;
      requesting = true;
      notice.hidden = true;
      try {
        const result = await chrome.runtime.sendMessage({
          type: 'PAGE_PANEL_ACTION', action,
        } satisfies RuntimeMessage) as SummaryDispatchResult | undefined;
        if (!result?.ok) report(result?.message ?? '无法打开 LoreLab 侧栏。');
      } catch {
        report('请刷新网页后重试。');
      } finally {
        requesting = false;
      }
    }

    function reveal() { if (!dock.dataset.dragging) setExpanded(true); }
    dock.addEventListener('mouseenter', reveal);
    dock.addEventListener('mouseleave', () => {
      clearTimeout(collapseTimer);
      collapseTimer = setTimeout(() => {
        if (!bar.contains(root.activeElement) || !root.activeElement?.matches(':focus-visible')) setExpanded(false);
      }, 140);
    });
    dock.addEventListener('focusin', (event) => {
      if (event.target !== trigger && (event.target as HTMLElement).matches(':focus-visible')) reveal();
    });
    dock.addEventListener('focusout', (event) => {
      if (!dock.contains(event.relatedTarget as Node | null) && !dock.matches(':hover')) setExpanded(false);
    });
    dock.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        setExpanded(false);
        trigger.focus({ preventScroll: true });
      } else if (event.key === 'Tab' && !event.shiftKey && event.target === trigger) {
        reveal();
      }
      event.stopPropagation();
    });
    dock.addEventListener('click', (event) => event.stopPropagation());
    trigger.addEventListener('contextmenu', (event) => { event.preventDefault(); reveal(); });
    trigger.addEventListener('click', (event) => { if (event.isTrusted) void openPanel('summarize'); });
    chat.addEventListener('click', (event) => { if (event.isTrusted) void openPanel('chat'); });
    returnToSummary.addEventListener('click', (event) => chatAction(event, 'return-to-summary'));
    newChat.addEventListener('click', (event) => chatAction(event, 'new-chat'));
    engine.addEventListener('click', async (event) => {
      const key = preferenceKey();
      if (!event.isTrusted || !key || modeWrite) return;
      const previous = settings[key];
      settings[key] = previous === 'lorelab-local' ? 'gemini' : 'lorelab-local';
      modeWrite = true;
      render();
      try {
        await chrome.storage.local.set({ [key]: settings[key] });
      } catch {
        settings[key] = previous;
        render();
        report('未能切换引擎，请重试。');
      } finally {
        modeWrite = false;
      }
    });

    const onSettings: Parameters<typeof chrome.storage.onChanged.addListener>[0] = (changes, area) => {
      if (area !== 'local') return;
      for (const key of keys) {
        if (key in changes) settings[key] = changes[key].newValue;
      }
      render();
    };
    chrome.storage.onChanged.addListener(onSettings);
    const onCapture: Parameters<typeof chrome.runtime.onMessage.addListener>[0] = (message, sender, reply) => {
      if (sender.id !== chrome.runtime.id || sender.tab || message?.type !== 'CAPTURE_PAGE_TEXT') return false;
      reply({ text: readPageText(message.limit, message.url) });
      return false;
    };
    chrome.runtime.onMessage.addListener(onCapture);
    chrome.runtime.onConnect.addListener(onChatConnect);
    ctx.addEventListener(window, 'wxt:locationchange', render);
    ctx.onInvalidated(() => {
      lifetime.abort();
      clearTimeout(collapseTimer);
      clearTimeout(noticeTimer);
      chrome.storage.onChanged.removeListener(onSettings);
      chrome.runtime.onMessage.removeListener(onCapture);
      chrome.runtime.onConnect.removeListener(onChatConnect);
      chatPort?.disconnect();
      host.remove();
    });
    render();
  },
});
