/**
 * [INPUT]: YouTube 播放页 URL 和操作栏
 * [OUTPUT]: 当前视频唯一的小煤球总结按钮
 * [POS]: YouTube 播放页内容脚本
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import type { LocalSummaryStart } from '../shared/local-summary';
import type { RuntimeMessage } from '../shared/types';
import { normalizeYouTubeUrl } from '../shared/youtube';

const BUTTON_LABEL = 'LoreLab 总结当前视频';

function createSummaryButton(): HTMLButtonElement {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.lorelabVideoSummary = 'true';
  button.title = BUTTON_LABEL;
  button.setAttribute('aria-label', BUTTON_LABEL);
  button.style.backgroundImage = `url("${chrome.runtime.getURL('/icon/soot-mark.png')}")`;

  button.addEventListener('click', async (event) => {
    if (!event.isTrusted) return;
    event.preventDefault();
    event.stopPropagation();
    button.title = BUTTON_LABEL;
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
  if (location.pathname !== '/watch' || !normalizeYouTubeUrl(location.href)) return null;
  return document.querySelector('ytd-watch-metadata #top-level-buttons-computed') ??
    document.querySelector('ytd-watch-metadata #actions ytd-menu-renderer');
}

export default defineContentScript({
  matches: ['https://www.youtube.com/*'],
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
      html.dark button[data-lorelab-video-summary],
      html[dark] button[data-lorelab-video-summary],
      [data-theme="dark"] button[data-lorelab-video-summary] {
        background-color: #d6d6da;
      }
      html.dark button[data-lorelab-video-summary]:hover,
      html[dark] button[data-lorelab-video-summary]:hover,
      [data-theme="dark"] button[data-lorelab-video-summary]:hover {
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
      if (button.parentElement !== container) container.prepend(button);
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
