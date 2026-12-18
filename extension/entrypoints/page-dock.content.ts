/**
 * [INPUT]: 网页、站点显示偏好和按视频分 P 匹配的侧栏状态
 * [OUTPUT]: 固定三球、吸附时的鼠标跟随与短时任务反馈，按需读取当前页面或选区
 * [POS]: 顶层网页的封闭 Shadow DOM，内部浮层与网页及其他扩展的堆叠顺序隔离
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { initDockGaze, initDockPosition } from '../shared/dock-position';
import { readPageText, readSelection } from '../shared/page-text';
import markup from '../shared/page-dock.html?raw';
import style from '../shared/page-dock.css?inline';
import { isSummarizableWebpageUrl } from '../shared/prompt';
import {
  dockSiteKey, DOCK_CHAT_PORT, type DockState, type PagePanelAction, type RuntimeMessage,
} from '../shared/types';
import { getVideoListingPlatform, identifyVideo, samePageUrl } from '../shared/video';

export default defineContentScript({
  matches: ['http://*/*', 'https://*/*'],
  excludeMatches: ['https://gemini.google.com/*'],
  runAt: 'document_idle',
  async main(ctx) {
    if (ctx.isInvalid || !(document.documentElement instanceof HTMLElement)) return;
    const siteKey = dockSiteKey(location.origin);
    const settings = await chrome.storage.local.get(siteKey).catch(() => ({} as Record<string, unknown>));
    if (ctx.isInvalid) return;

    const host = document.createElement('lorelab-page-dock');
    host.translate = false;
    host.className = 'notranslate';
    const root = host.attachShadow({ mode: 'closed' });
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(style);
    root.adoptedStyleSheets = [sheet];
    const template = document.createElement('template');
    template.innerHTML = markup;
    root.append(template.content);
    root.querySelector<HTMLImageElement>('[data-soot-mark]')!.src = chrome.runtime.getURL('icon/soot-mark.png');

    const layer = root.getElementById('dock-layer')!;
    const dock = root.getElementById('floating-dock')!;
    const trigger = root.getElementById('dock-trigger')!;
    const bar = root.getElementById('dock-bar')!;
    const chat = root.getElementById('chat-view')!;
    const more = root.getElementById('more-btn')!;
    const menu = root.getElementById('dock-more')!;
    const tip = root.getElementById('dock-tip')!;
    const notice = root.getElementById('dock-notice')!;
    const lifetime = new AbortController();
    let collapseTimer: ReturnType<typeof setTimeout> | undefined;
    let noticeTimer: ReturnType<typeof setTimeout> | undefined;
    let requesting = false;
    let register: Promise<unknown> | undefined;
    let panelPort: chrome.runtime.Port | undefined;
    const resetGaze = initDockGaze(dock, lifetime.signal);
    const placeDock = initDockPosition(dock, () => setExpanded(false), lifetime.signal);

    function setMore(open: boolean) {
      tip.hidden = true;
      menu.hidden = !open;
      more.setAttribute('aria-expanded', String(open));
      more.setAttribute('aria-label', open ? '收起操作' : '更多操作');
      if (open) {
        placeDock();
        if (more.matches(':focus-visible')) menu.querySelector('button')?.focus({ preventScroll: true });
      }
    }

    function setExpanded(expanded: boolean) {
      clearTimeout(collapseTimer);
      if (!expanded) {
        if (!dock.dataset.edge || dock.dataset.dragging) resetGaze();
        if (bar.contains(root.activeElement) || menu.contains(root.activeElement)) trigger.focus({ preventScroll: true });
        setMore(false);
      }
      dock.dataset.expanded = String(expanded);
      trigger.setAttribute('aria-expanded', String(expanded));
      bar.inert = !expanded;
    }

    function clearFeedback() {
      clearTimeout(noticeTimer);
      notice.hidden = true;
      delete dock.dataset.reaction;
    }

    function feedback(state: 'complete' | 'error', message?: string) {
      clearFeedback();
      dock.dataset.reaction = state;
      if (message) {
        tip.hidden = true;
        notice.textContent = message;
        notice.hidden = false;
      }
      noticeTimer = setTimeout(clearFeedback, message ? 2700 : 900);
    }

    function setState(state: DockState) {
      const previous = dock.dataset.state;
      dock.dataset.state = state;
      if (state !== previous) {
        clearFeedback();
        if (previous === 'busy' || previous === 'sent') {
          if (state === 'complete') feedback('complete');
          if (state === 'error') feedback('error', '总结失败，点击查看原因');
        }
      }
      const idle = getVideoListingPlatform(location.href) ? '选择视频' : identifyVideo(location.href) ? '总结视频' : '总结当前页';
      const label = { busy: '查看进度', idle, complete: '查看总结', sent: '查看对话', error: '查看失败原因' };
      trigger.setAttribute('aria-label', label[state]);
      if (!tip.hidden && trigger.matches(':hover, :focus-visible')) tip.textContent = label[state];
    }

    // 侧栏关闭后本地任务仍会继续。只取状态，不把结果或字幕带回网页。
    async function refreshState() {
      if (ctx.isInvalid) return;
      try {
        const status = await chrome.runtime.sendMessage({ type: 'GET_DOCK_STATE' } satisfies RuntimeMessage);
        if (ctx.isValid && !panelPort && status?.url && samePageUrl(status.url, location.href)) setState(status.state);
      } catch {
        // 更新扩展时旧文档的消息 API 可能同步失效。
        if (ctx.isInvalid) host.remove();
      }
    }

    function onConnect(port: chrome.runtime.Port) {
      if (port.name !== DOCK_CHAT_PORT) return;
      panelPort?.disconnect();
      panelPort = port;
      port.onMessage.addListener(({ state }: { state: DockState }) => {
        if (panelPort === port) setState(state);
      });
      port.onDisconnect.addListener(() => {
        if (port === panelPort) panelPort = undefined;
      });
    }

    function render() {
      if (ctx.isInvalid) return;
      const supported = Boolean(identifyVideo(location.href)) || isSummarizableWebpageUrl(location.href);
      if (!supported || settings[siteKey] === true) {
        resetGaze();
        host.remove();
        return;
      }
      if (!host.isConnected) {
        document.documentElement.append(host);
        // 手动浮层不抢焦点、不随外部点击关闭。旧浏览器保留固定定位。
        if (layer.showPopover) {
          layer.popover = 'manual';
          try {
            layer.showPopover();
          } catch {
            // 文档暂时不活跃时浏览器会拒绝弹出，不能把入口留在隐藏状态。
            layer.removeAttribute('popover');
          }
        }
      }
      register ??= chrome.runtime.sendMessage({ type: 'REGISTER_VIDEO_PANEL' } satisfies RuntimeMessage)
        .catch(() => {});
      setState('idle');
      if (!panelPort) void refreshState();
      placeDock();
    }

    async function openPanel(action: PagePanelAction) {
      if (ctx.isInvalid || requesting) return;
      requesting = true;
      clearFeedback();
      setMore(false);
      try {
        const result = await chrome.runtime.sendMessage({ type: 'PAGE_PANEL_ACTION', action } satisfies RuntimeMessage);
        if (!result?.ok) throw Error(result?.message ?? '无法打开 LoreLab 侧栏。');
      } catch {
        feedback('error', '侧栏未打开，请刷新网页后重试');
      } finally {
        requesting = false;
      }
    }

    function reveal() {
      if (ctx.isInvalid || dock.dataset.dragging) return;
      if (!panelPort && dock.dataset.state === 'busy') void refreshState();
      setExpanded(true);
    }
    function showTip(target: HTMLElement) {
      if (!menu.hidden || !notice.hidden || dock.dataset.dragging) return;
      tip.textContent = target.getAttribute('aria-label');
      const box = target.getBoundingClientRect();
      tip.style.top = `${box.top + box.height / 2 - dock.getBoundingClientRect().top}px`;
      tip.hidden = false;
    }
    for (const target of [trigger, more, chat]) {
      target.addEventListener('mouseenter', () => showTip(target));
      target.addEventListener('mouseleave', () => { tip.hidden = true; });
      target.addEventListener('focus', () => { if (target.matches(':focus-visible')) showTip(target); });
      target.addEventListener('blur', () => { tip.hidden = true; });
    }
    dock.addEventListener('mouseenter', reveal);
    dock.addEventListener('mouseleave', () => {
      clearTimeout(collapseTimer);
      collapseTimer = setTimeout(() => {
        if (!root.activeElement?.matches(':focus-visible')) setExpanded(false);
      }, 160);
    });
    dock.addEventListener('focusout', event => {
      if (!dock.contains(event.relatedTarget as Node | null) && !dock.matches(':hover')) setExpanded(false);
    });
    dock.addEventListener('keydown', event => {
      if (event.key === 'Escape') {
        if (menu.hidden) {
          setExpanded(false);
          trigger.focus({ preventScroll: true });
        } else {
          setMore(false);
          more.focus({ preventScroll: true });
        }
      } else if (event.key === 'Tab' && !event.shiftKey && event.target === trigger) reveal();
      event.stopPropagation();
    });
    // 点对话按钮时保留网页上刚选中的文字。仅在用户点「引用当前页」后读取。
    chat.addEventListener('mousedown', event => event.preventDefault());
    dock.addEventListener('click', event => {
      event.stopPropagation();
      if (!event.isTrusted) return;
      const target = (event.target as Element).closest('button');
      if (target === more) setMore(menu.hidden);
      else if (target === trigger) void openPanel('summarize');
      else if (target === chat) void openPanel('chat');
      else if (target?.dataset.action && menu.contains(target)) void openPanel(target.dataset.action as PagePanelAction);
    });
    trigger.addEventListener('contextmenu', event => { event.preventDefault(); reveal(); setMore(true); });
    const onSettings: Parameters<typeof chrome.storage.onChanged.addListener>[0] = (changes, area) => {
      if (area === 'local' && siteKey in changes) {
        settings[siteKey] = changes[siteKey].newValue;
        render();
      }
    };
    const onCapture: Parameters<typeof chrome.runtime.onMessage.addListener>[0] = (message, sender, reply) => {
      if (sender.id !== chrome.runtime.id || sender.tab || message?.type !== 'CAPTURE_PAGE_TEXT') return false;
      const read = message.selectionOnly ? readSelection : readPageText;
      reply({ text: read(message.limit, message.url) });
      return false;
    };
    chrome.storage.onChanged.addListener(onSettings);
    chrome.runtime.onMessage.addListener(onCapture);
    chrome.runtime.onConnect.addListener(onConnect);
    ctx.addEventListener(window, 'wxt:locationchange', render);
    ctx.onInvalidated(() => {
      host.remove();
      lifetime.abort();
      clearTimeout(collapseTimer);
      clearTimeout(noticeTimer);
      if (!chrome.runtime?.id) return;
      chrome.storage.onChanged.removeListener(onSettings);
      chrome.runtime.onMessage.removeListener(onCapture);
      chrome.runtime.onConnect.removeListener(onConnect);
      panelPort?.disconnect();
    });
    render();
  },
});
