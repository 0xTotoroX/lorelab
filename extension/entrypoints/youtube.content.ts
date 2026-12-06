/**
 * [INPUT]: 依赖 shared/youtube 的 URL 校验与规范化，以及 shared/types 的 RuntimeMessage 契约
 * [OUTPUT]: 在 YouTube 播放页操作栏与视频卡片注入 LoreLab 纯黑白小煤球图标的一键总结按钮（纯 DOM 创建，禁用 innerHTML）
 * [POS]: extension/entrypoints 的 YouTube 页面入口，将总结请求发往 background 后台
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { type RuntimeMessage } from '../shared/types';
import { isYouTubeVideoUrl, normalizeYouTubeUrl } from '../shared/youtube';

const STYLE_ATTR = 'data-lorelab-extension-style';
const WATCH_BTN_ATTR = 'data-lorelab-watch-btn';
const CARD_BTN_ATTR = 'data-lorelab-card-btn';
const CARD_HOST_CLASS = 'lorelab-yt-card-host';
const SOOT_WRAP_CLASS = 'lorelab-soot-wrap';

const CARD_CONTAINER_SELECTOR = [
  'ytd-rich-item-renderer',
  'ytd-video-renderer',
  'ytd-compact-video-renderer',
  'ytd-playlist-video-renderer',
  'ytd-grid-video-renderer',
  'yt-lockup-view-model',
].join(', ');

const ANCESTOR_CARD_SELECTOR = [
  'ytd-rich-item-renderer',
  'ytd-video-renderer',
  'ytd-compact-video-renderer',
  'ytd-playlist-video-renderer',
  'ytd-grid-video-renderer',
].join(', ');

function ensureInjectedStyles(): void {
  if (document.head?.querySelector(`[${STYLE_ATTR}="1"]`)) {
    return;
  }

  const style = document.createElement('style');
  style.setAttribute(STYLE_ATTR, '1');
  style.textContent = `
    .${CARD_HOST_CLASS} {
      position: relative !important;
    }

    .${SOOT_WRAP_CLASS} {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      border-radius: 9999px;
      flex-shrink: 0;
    }

    [${CARD_BTN_ATTR}="1"] .${SOOT_WRAP_CLASS} img,
    html[dark] [${WATCH_BTN_ATTR}="1"] .${SOOT_WRAP_CLASS} img {
      filter: drop-shadow(0 0 0.8px rgba(255, 255, 255, 0.38));
    }

    .${SOOT_WRAP_CLASS} img {
      display: block;
    }

    [${CARD_BTN_ATTR}="1"] {
      position: absolute;
      top: 8px;
      left: 8px;
      z-index: 25;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      height: 26px;
      padding: 0 9px;
      border-radius: 9999px;
      border: 1px solid rgba(255, 255, 255, 0.22);
      background: rgba(20, 20, 22, 0.88);
      color: #f4f4f5;
      font-size: 12px;
      font-weight: 500;
      line-height: 1;
      cursor: pointer;
      backdrop-filter: blur(4px);
      transition: background 0.15s ease, transform 0.1s ease;
    }

    [${CARD_BTN_ATTR}="1"]:hover {
      background: #09090b;
    }

    [${CARD_BTN_ATTR}="1"]:active {
      transform: scale(0.97);
    }

    [${WATCH_BTN_ATTR}="1"] {
      appearance: none;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      gap: 6px;
      height: 36px;
      margin-right: 8px;
      padding: 0 14px;
      border: none;
      border-radius: 9999px;
      background: rgba(0, 0, 0, 0.05);
      color: #0f0f0f;
      font-family: Roboto, Arial, sans-serif;
      font-size: 14px;
      font-weight: 500;
      line-height: 1;
      white-space: nowrap;
      cursor: pointer;
      transition: background 0.15s ease;
    }

    [${WATCH_BTN_ATTR}="1"][data-size="l"] {
      height: 40px;
      padding: 0 16px;
    }

    [${WATCH_BTN_ATTR}="1"]:hover {
      background: rgba(0, 0, 0, 0.1);
    }

    html[dark] [${WATCH_BTN_ATTR}="1"] {
      background: rgba(255, 255, 255, 0.1);
      color: #f1f1f1;
    }

    html[dark] [${WATCH_BTN_ATTR}="1"]:hover {
      background: rgba(255, 255, 255, 0.18);
    }
  `;
  (document.head ?? document.documentElement).appendChild(style);
}

function createSootMarkIcon(size: number): HTMLSpanElement {
  const wrap = document.createElement('span');
  wrap.className = SOOT_WRAP_CLASS;

  const img = document.createElement('img');
  img.src = chrome.runtime.getURL('icon/soot-mark.png');
  img.width = size;
  img.height = size;
  img.alt = '';
  img.setAttribute('aria-hidden', 'true');
  wrap.appendChild(img);
  return wrap;
}

function sendSummarizeRequest(url: string, title?: string): void {
  void chrome.runtime
    .sendMessage({
      type: 'YOUTUBE_SUMMARIZE_REQUEST',
      url,
      title,
    } satisfies RuntimeMessage)
    .catch(() => {});
}

function createWatchButton(): HTMLButtonElement {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.setAttribute(WATCH_BTN_ATTR, '1');
  btn.title = '使用 LoreLab 总结此视频';

  btn.appendChild(createSootMarkIcon(17));
  const label = document.createElement('span');
  label.textContent = 'LoreLab 总结';
  btn.appendChild(label);

  btn.addEventListener('click', (event) => {
    if (!event.isTrusted) return;
    event.preventDefault();
    event.stopPropagation();
    const titleEl = document.querySelector(
      'ytd-watch-metadata h1 yt-formatted-string, ytd-watch-metadata h1',
    );
    const title = titleEl?.textContent?.trim();
    sendSummarizeRequest(window.location.href, title);
  });

  return btn;
}

function injectWatchPageButton(): void {
  const onWatchPage =
    window.location.pathname === '/watch' &&
    isYouTubeVideoUrl(window.location.href);

  const existingButtons = document.querySelectorAll(`[${WATCH_BTN_ATTR}="1"]`);

  if (!onWatchPage) {
    for (const btn of existingButtons) {
      btn.remove();
    }
    return;
  }

  const container =
    document.querySelector('ytd-watch-metadata #top-level-buttons-computed') ??
    document.querySelector('ytd-watch-metadata #actions ytd-menu-renderer');
  if (!container) {
    return;
  }

  if (container.querySelector(`[${WATCH_BTN_ATTR}="1"]`)) {
    return;
  }

  for (const stale of existingButtons) {
    stale.remove();
  }

  const sampleBtn = container.querySelector('button');
  const isLarge = (sampleBtn?.getBoundingClientRect().height ?? 0) >= 38;
  const watchBtn = createWatchButton();
  if (isLarge) {
    watchBtn.setAttribute('data-size', 'l');
  }

  container.prepend(watchBtn);
}

function extractCardVideoInfo(
  card: Element,
): { url: string; title?: string } | null {
  const links = card.querySelectorAll<HTMLAnchorElement>(
    'a[href*="/watch"], a[href*="/shorts/"], a[href*="/live/"]',
  );

  let normalizedUrl: string | null = null;
  for (const link of links) {
    const href = link.getAttribute('href');
    if (!href) {
      continue;
    }
    try {
      const absUrl = new URL(href, window.location.origin).href;
      const candidate = normalizeYouTubeUrl(absUrl);
      if (candidate) {
        normalizedUrl = candidate;
        break;
      }
    } catch {
      continue;
    }
  }

  if (!normalizedUrl) {
    return null;
  }

  const titleEl = card.querySelector(
    'a.ytLockupMetadataViewModelTitle, a#video-title, #video-title, h3 a',
  );
  const title =
    titleEl?.textContent?.trim() ||
    titleEl?.getAttribute('title')?.trim() ||
    undefined;

  return { url: normalizedUrl, title };
}

function isAdCard(card: Element): boolean {
  return Boolean(
    card.matches('ytd-ad-slot-renderer, ad-slot-renderer') ||
      card.closest('ytd-ad-slot-renderer, ad-slot-renderer') ||
      card.querySelector('ytd-ad-slot-renderer, ad-slot-renderer'),
  );
}

function findCardButtonHost(card: Element): HTMLElement | null {
  return (
    card.querySelector<HTMLElement>('.ytLockupViewModelHost') ??
    card.querySelector<HTMLElement>('#dismissible') ??
    (card instanceof HTMLElement ? card : null)
  );
}

function createCardButton(card: Element): HTMLButtonElement {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.setAttribute(CARD_BTN_ATTR, '1');
  btn.title = '使用 LoreLab 总结此视频';

  btn.appendChild(createSootMarkIcon(14));
  const label = document.createElement('span');
  label.textContent = 'LoreLab 总结';
  btn.appendChild(label);

  btn.addEventListener('click', (event) => {
    if (!event.isTrusted) return;
    event.preventDefault();
    event.stopPropagation();
    const info = extractCardVideoInfo(card);
    if (info) {
      sendSummarizeRequest(info.url, info.title);
    }
  });

  return btn;
}

function injectCardButtons(): void {
  const cards = document.querySelectorAll(CARD_CONTAINER_SELECTOR);
  for (const card of cards) {
    if (
      card.tagName.toLowerCase() === 'yt-lockup-view-model' &&
      card.closest(ANCESTOR_CARD_SELECTOR)
    ) {
      continue;
    }

    if (isAdCard(card) || card.querySelector(`[${CARD_BTN_ATTR}="1"]`)) {
      continue;
    }

    if (!extractCardVideoInfo(card)) {
      continue;
    }

    const host = findCardButtonHost(card);
    if (!host) {
      continue;
    }

    host.classList.add(CARD_HOST_CLASS);
    host.appendChild(createCardButton(card));
  }
}

export default defineContentScript({
  matches: ['https://www.youtube.com/*'],
  runAt: 'document_idle',
  async main() {
    ensureInjectedStyles();
    // 先登记此标签页，点击时才能同步打开绑定到它的侧栏。
    await chrome.runtime.sendMessage({ type: 'REGISTER_YOUTUBE_PANEL' } satisfies RuntimeMessage)
      .catch(() => {});

    const syncButtons = () => {
      ensureInjectedStyles();
      injectWatchPageButton();
      injectCardButtons();
    };

    let scheduledTimer: ReturnType<typeof setTimeout> | null = null;
    const scheduleSync = () => {
      if (scheduledTimer !== null) {
        return;
      }
      scheduledTimer = setTimeout(() => {
        scheduledTimer = null;
        syncButtons();
      }, 250);
    };

    syncButtons();

    window.addEventListener('yt-navigate-finish', scheduleSync);
    window.addEventListener('yt-page-data-updated', scheduleSync);

    if (document.body) {
      const observer = new MutationObserver(scheduleSync);
      observer.observe(document.body, { childList: true, subtree: true });
    }
  },
});
