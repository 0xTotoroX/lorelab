/**
 * [INPUT]: B 站列表中的视频卡片和链接
 * [OUTPUT]: 封面左上角的一键总结入口，兼容 B 站和 BewlyBewly 的卡片
 * [POS]: B 站内容脚本，向后台发送所选卡片的来源
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import type { LocalSummaryStart } from '../shared/local-summary';
import type { RuntimeMessage } from '../shared/types';
import { identifyVideo, isBilibiliListing } from '../shared/video';

const CARD_LINK = '.video-card > a[href], .bili-video-card__wrap > a[href]';
const COVER = '[class~="group/cover"], .bili-video-card__image';
const BUTTON_LABEL = 'LoreLab 总结此视频';
const STYLES = `
  :is(.video-card, .bili-video-card__wrap):has(> button[data-lorelab-card-summary]) { position: relative; }
  button[data-lorelab-card-summary] {
    appearance: none; position: absolute; inset-block-start: 8px; inset-inline-start: 8px;
    z-index: 5; width: 30px; height: 30px; padding: 0; margin: 0;
    border: 0; border-radius: 50%;
    background-color: transparent; background-position: center;
    background-repeat: no-repeat; background-size: 24px;
    filter: drop-shadow(0 0 1px rgba(255,255,255,.5));
    cursor: pointer; opacity: 0; pointer-events: none;
  }
  :hover > button[data-lorelab-card-summary], :focus-within > button[data-lorelab-card-summary] {
    opacity: 1; pointer-events: auto;
  }
  button[data-lorelab-card-summary]:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
  @media (hover: none) {
    button[data-lorelab-card-summary] { opacity: 1; pointer-events: auto; }
  }
`;

function createCardButton(card: Element): HTMLButtonElement {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.lorelabCardSummary = '';
  button.title = BUTTON_LABEL;
  button.setAttribute('aria-label', BUTTON_LABEL);
  button.style.backgroundImage = `url("${chrome.runtime.getURL('/icon/soot-mark.png')}")`;
  button.addEventListener('click', async (event) => {
    if (!event.isTrusted) return;
    event.preventDefault();
    event.stopPropagation();
    const link = card.querySelector<HTMLAnchorElement>(`:scope > a[href]:has(${COVER})`);
    const video = link && identifyVideo(link.href);
    if (video?.platform !== 'bilibili' || !video.url) return;
    const title = card.querySelector('h3')?.textContent?.trim() || undefined;
    button.title = BUTTON_LABEL;
    try {
      const result = (await chrome.runtime.sendMessage({
        type: 'BILIBILI_CARD_SUMMARIZE_REQUEST', url: video.url, title,
      } satisfies RuntimeMessage)) as LocalSummaryStart | undefined;
      if (!result?.ok) button.title = result?.message ?? '无法开始总结，请刷新页面后重试。';
    } catch {
      button.title = '扩展已更新，请刷新页面后重试。';
    }
  });
  return button;
}

export default defineContentScript({
  matches: [
    'https://bilibili.com/*', 'https://www.bilibili.com/*',
    'https://m.bilibili.com/*', 'https://search.bilibili.com/*',
  ],
  runAt: 'document_idle',
  async main(ctx) {
    await chrome.runtime.sendMessage({ type: 'REGISTER_VIDEO_PANEL' } satisfies RuntimeMessage).catch(() => {});

    const buttons = new Map<Element, HTMLButtonElement>();
    const styles = new Map<Document | ShadowRoot, HTMLStyleElement>();
    let nextFrame: number | undefined;
    let observedShadow: ShadowRoot | null | undefined;

    const clearCards = () => {
      for (const button of buttons.values()) button.remove();
      for (const style of styles.values()) style.remove();
      buttons.clear();
      styles.clear();
    };

    const observer = new MutationObserver(() => {
      nextFrame ??= requestAnimationFrame(() => {
        nextFrame = undefined;
        syncCards();
      });
    });

    function syncCards() {
      if (!isBilibiliListing(location.href)) {
        observer.disconnect();
        observedShadow = undefined;
        clearCards();
        return;
      }
      const shadow = document.getElementById('bewly')?.shadowRoot ?? null;
      const roots = shadow ? [document, shadow] : [document];
      if (shadow !== observedShadow) {
        observer.disconnect();
        const options = { childList: true, subtree: true, attributeFilter: ['href'] };
        for (const root of roots) observer.observe(root, options);
        observedShadow = shadow;
      }

      const seen = new Set<Element>();
      for (const root of roots) {
        if (!styles.has(root)) {
          const style = document.createElement('style');
          style.textContent = STYLES;
          (root === document ? document.head : root).appendChild(style);
          styles.set(root, style);
        }
        for (const link of root.querySelectorAll<HTMLAnchorElement>(CARD_LINK)) {
          const card = link.parentElement;
          if (!card || !link.querySelector(COVER)) continue;
          const video = identifyVideo(link.href);
          if (video?.platform !== 'bilibili' || !video.url) continue;
          seen.add(card);
          if (buttons.get(card)?.parentElement === card) continue;
          const button = createCardButton(card);
          card.appendChild(button);
          buttons.set(card, button);
        }
      }
      for (const [card, button] of buttons) {
        if (seen.has(card)) continue;
        button.remove();
        buttons.delete(card);
      }
      for (const [root, style] of styles) {
        if (roots.some((active) => active === root)) continue;
        style.remove();
        styles.delete(root);
      }
    }

    ctx.addEventListener(window, 'wxt:locationchange', syncCards);
    ctx.addEventListener(window, 'load', syncCards);
    ctx.onInvalidated(() => {
      observer.disconnect();
      if (nextFrame !== undefined) cancelAnimationFrame(nextFrame);
      clearCards();
    });
    syncCards();
  },
});
