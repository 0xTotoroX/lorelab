/**
 * [INPUT]: 播放页 URL 和站点操作栏
 * [OUTPUT]: 当前视频唯一的小煤球总结按钮
 * [POS]: YouTube 与 B 站共享的内容脚本
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import type { LocalSummaryStart } from '../shared/local-summary';
import type { RuntimeMessage } from '../shared/types';
import { identifyVideo } from '../shared/video';

const BUTTON_LABEL = 'LoreLab 总结当前视频';

function createSummaryButton(): HTMLButtonElement {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.lorelabVideoSummary = 'true';
  button.title = BUTTON_LABEL;
  button.setAttribute('aria-label', BUTTON_LABEL);
  const icon = document.createElement('img');
  icon.src = chrome.runtime.getURL('/icon/soot-mark.png');
  icon.alt = '';
  icon.width = 18;
  icon.height = 18;
  button.append(icon);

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

function currentActionBar(): Element | null {
  const video = identifyVideo(location.href);
  if (!video) return null;
  if (video.platform === 'bilibili') {
    return document.querySelector('.video-toolbar-left-main') ?? document.querySelector('.video-toolbar-left');
  }
  if (location.pathname !== '/watch') return null;
  return document.querySelector('ytd-watch-metadata #top-level-buttons-computed') ??
    document.querySelector('ytd-watch-metadata #actions ytd-menu-renderer');
}

export default defineContentScript({
  matches: ['https://www.youtube.com/*', 'https://www.bilibili.com/*', 'https://m.bilibili.com/*'],
  runAt: 'document_idle',
  async main(ctx) {
    // 必须在点击之前登记侧栏，后台才能沿用按钮的用户手势打开它。
    await chrome.runtime.sendMessage({ type: 'REGISTER_VIDEO_PANEL' } satisfies RuntimeMessage)
      .catch(() => {});

    const styles = document.createElement('style');
    styles.textContent = `
      button[data-lorelab-video-summary] {
        appearance: none; display: inline-grid; place-items: center;
        color: inherit; background: color-mix(in srgb, currentColor 7%, transparent);
        width: 32px; height: 32px; flex: 0 0 32px; margin-inline-end: 6px;
        border: 0; border-radius: 50%; padding: 0; cursor: pointer;
      }
      button[data-lorelab-video-summary]:hover {
        background: color-mix(in srgb, currentColor 15%, transparent);
      }
      button[data-lorelab-video-summary]:focus-visible { outline: 2px solid currentColor; }
      button[data-lorelab-video-summary] img { display: block; object-fit: contain; }
      html[dark] button[data-lorelab-video-summary] img,
      [data-theme="dark"] button[data-lorelab-video-summary] img {
        filter: drop-shadow(0 0 1px rgba(255,255,255,.65));
      }
    `;
    document.head.append(styles);

    let button: HTMLButtonElement | undefined;
    const syncButton = () => {
      const actions = currentActionBar();
      if (!actions) {
        button?.remove();
        return;
      }
      button ??= createSummaryButton();
      if (button.parentElement !== actions) actions.prepend(button);
    };
    const observer = new MutationObserver(() => {
      if (!button?.isConnected || !identifyVideo(location.href)) syncButton();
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
