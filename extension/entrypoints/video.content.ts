/**
 * [INPUT]: 播放页或 B 站首页 URL 和站点操作栏
 * [OUTPUT]: 当前视频唯一的小煤球总结按钮
 * [POS]: YouTube 与 B 站共享的内容脚本
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import type { LocalSummaryStart } from '../shared/local-summary';
import type { RuntimeMessage } from '../shared/types';
import { identifyVideo, isBilibiliHome } from '../shared/video';

const BUTTON_LABEL = 'LoreLab 总结当前视频';

function createSummaryButton(): HTMLButtonElement {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.lorelabVideoSummary = 'true';
  button.title = BUTTON_LABEL;
  button.setAttribute('aria-label', BUTTON_LABEL);
  // B 站操作栏会重新定位其内部的 img，把图案留在按钮背景上。
  button.style.backgroundImage = `url("${chrome.runtime.getURL('/icon/soot-mark.png')}")`;

  button.addEventListener('click', async (event) => {
    if (!event.isTrusted) return;
    event.preventDefault();
    event.stopPropagation();
    button.title = button.getAttribute('aria-label') ?? BUTTON_LABEL;
    try {
      const result = (await chrome.runtime.sendMessage({
        type: 'VIDEO_SUMMARIZE_REQUEST',
      } satisfies RuntimeMessage)) as LocalSummaryStart | undefined;
      if (!result?.ok) button.title = result?.message ?? '无法开始总结，请刷新页面后重试。';
    } catch {
      button.title = '扩展已更新，请刷新页面后重试。';
    }
  });
  return button;
}

function currentButtonContainer(): Element | null {
  const video = identifyVideo(location.href);
  if (!video) return isBilibiliHome(location.href) ? document.body : null;
  if (video.platform === 'bilibili') {
    // B 站会按原有节点顺序初始化播放器和选集。把入口挂在播放器外。
    return document.body;
  }
  if (location.pathname !== '/watch') return null;
  return document.querySelector('ytd-watch-metadata #top-level-buttons-computed') ??
    document.querySelector('ytd-watch-metadata #actions ytd-menu-renderer');
}

export default defineContentScript({
  matches: [
    'https://www.youtube.com/*', 'https://bilibili.com/*',
    'https://www.bilibili.com/*', 'https://m.bilibili.com/*',
  ],
  runAt: 'document_idle',
  async main(ctx) {
    // 必须在点击之前登记侧栏，后台才能沿用按钮的用户手势打开它。
    await chrome.runtime.sendMessage({ type: 'REGISTER_VIDEO_PANEL' } satisfies RuntimeMessage)
      .catch(() => {});

    const styles = document.createElement('style');
    styles.textContent = `
      button[data-lorelab-video-summary] {
        appearance: none; display: inline-grid; place-items: center;
        color: inherit; background-color: color-mix(in srgb, currentColor 7%, transparent);
        background-position: center; background-repeat: no-repeat; background-size: 18px;
        width: 32px; height: 32px; flex: 0 0 32px; margin-inline-end: 6px;
        border: 0; border-radius: 50%; padding: 0; cursor: pointer;
      }
      button[data-lorelab-video-summary]:hover {
        background-color: color-mix(in srgb, currentColor 15%, transparent);
      }
      button[data-lorelab-video-summary]:focus-visible { outline: 2px solid currentColor; }
      button[data-lorelab-video-summary][data-position="floating"] {
        position: fixed; inset-inline-start: 18px; inset-block-end: 24px;
        z-index: 2147483000; width: 36px; height: 36px;
        color: #202024; background-color: #fafafa; border: 1px solid #aaa;
      }
      button[data-lorelab-video-summary][data-position="floating"]:hover { background-color: #e9e9ed; }
      @supports (top: anchor(top)) {
        #playerWrap { anchor-name: --lorelab-bilibili-player; }
        @position-try --lorelab-viewport-corner {
          top: auto;
          bottom: 24px;
          left: 18px;
        }
        button[data-lorelab-video-summary][data-lorelab-player-entry] {
          inset-block-start: calc(anchor(--lorelab-bilibili-player top, calc(100% - 16px)) - 44px);
          inset-block-end: auto;
          inset-inline-start: clamp(18px, calc(anchor(--lorelab-bilibili-player right, 54px) - 36px), calc(100% - 54px));
          position-try-fallbacks: --lorelab-viewport-corner;
        }
      }
      html.dark button[data-lorelab-video-summary]:not([data-position="floating"]),
      html[dark] button[data-lorelab-video-summary]:not([data-position="floating"]),
      [data-theme="dark"] button[data-lorelab-video-summary]:not([data-position="floating"]) {
        background-color: #d6d6da;
      }
      html.dark button[data-lorelab-video-summary]:not([data-position="floating"]):hover,
      html[dark] button[data-lorelab-video-summary]:not([data-position="floating"]):hover,
      [data-theme="dark"] button[data-lorelab-video-summary]:not([data-position="floating"]):hover {
        background-color: #eeeef0;
      }
    `;
    document.head.append(styles);

    let button: HTMLButtonElement | undefined;
    let lastUrl = '';
    const syncButton = () => {
      lastUrl = location.href;
      const container = currentButtonContainer();
      if (!container) {
        button?.remove();
        return;
      }
      button ??= createSummaryButton();
      const isHome = isBilibiliHome(lastUrl);
      const label = isHome ? '打开 LoreLab 侧栏' : BUTTON_LABEL;
      if (button.getAttribute('aria-label') !== label) {
        button.title = label;
        button.setAttribute('aria-label', label);
      }
      const floating = container === document.body;
      if (floating) button.dataset.position = 'floating';
      else delete button.dataset.position;
      button.toggleAttribute('data-lorelab-player-entry', floating && !isHome);
      if (button.parentElement === container) return;
      if (floating) container.append(button);
      else container.prepend(button);
    };
    const observer = new MutationObserver(() => {
      if (lastUrl !== location.href || !button?.isConnected) {
        syncButton();
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    ctx.addEventListener(window, 'yt-navigate-finish', syncButton);
    ctx.addEventListener(window, 'popstate', syncButton);
    ctx.onInvalidated(() => {
      observer.disconnect();
      button?.remove();
      styles.remove();
    });
    syncButton();
  },
});
