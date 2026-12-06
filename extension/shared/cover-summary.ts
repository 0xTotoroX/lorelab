/** Single-click summary controls shared by the two video sites. */

import type { ContentScriptContext } from 'wxt/utils/content-script-context';
import type { LocalSummaryStart } from './local-summary';
import type { RuntimeMessage } from './types';
import { getVideoListingPlatform, identifyVideo, type VideoPlatform } from './video';

interface CoverLayout {
  platform: VideoPlatform;
  card: string;
  link: string;
  hoveredCover: string;
  getTitle: (link: HTMLAnchorElement) => string | undefined;
  getShadowRoot?: () => ShadowRoot | null;
  excludeWithin?: string;
}

const BUTTON_LABEL = 'LoreLab 总结此视频';
const BUTTON = 'button[data-lorelab-card-summary]';

function createStyles(layout: CoverLayout): HTMLStyleElement {
  const style = document.createElement('style');
  style.textContent = `
    ${layout.card}:has(> ${BUTTON}) { position: relative; }
    ${BUTTON} {
      appearance: none; position: absolute; inset-block-start: 8px; inset-inline-start: 8px;
      z-index: 5; width: 30px; height: 30px; padding: 0; margin: 0;
      border: 0; border-radius: 50%;
      background-color: transparent; background-position: center;
      background-repeat: no-repeat; background-size: 24px;
      filter: drop-shadow(0 0 1px rgba(255,255,255,.5));
      cursor: pointer; opacity: 0; pointer-events: none;
    }
    ${layout.card}:has(${layout.hoveredCover}) > ${BUTTON}, ${BUTTON}:is(:hover, :focus-visible) {
      opacity: 1; pointer-events: auto;
    }
    ${BUTTON}:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
    @media (hover: none) { ${BUTTON} { opacity: 1; pointer-events: auto; } }
  `;
  return style;
}

function createButton(link: HTMLAnchorElement, layout: CoverLayout): HTMLButtonElement {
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
    const video = identifyVideo(link.href);
    if (video?.platform !== layout.platform || !video.url) return;
    button.title = BUTTON_LABEL;
    try {
      const result = (await chrome.runtime.sendMessage({
        type: 'VIDEO_CARD_SUMMARIZE_REQUEST', url: video.url, title: layout.getTitle(link),
      } satisfies RuntimeMessage)) as LocalSummaryStart | undefined;
      if (!result?.ok) button.title = result?.message ?? '无法开始总结，请刷新页面后重试。';
    } catch {
      button.title = '扩展已更新，请刷新页面后重试。';
    }
  });
  return button;
}

export async function mountCoverSummaries(ctx: ContentScriptContext, layout: CoverLayout): Promise<void> {
  await chrome.runtime.sendMessage({ type: 'REGISTER_VIDEO_PANEL' } satisfies RuntimeMessage).catch(() => {});

  const links = `${layout.card} > ${layout.link}`;
  const buttons = new Map<Element, { button: HTMLButtonElement; link: HTMLAnchorElement }>();
  const styles = new Map<Document | ShadowRoot, HTMLStyleElement>();
  let nextFrame: number | undefined;
  let observedShadow: ShadowRoot | null | undefined;

  const clearCards = () => {
    for (const { button } of buttons.values()) button.remove();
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
    if (getVideoListingPlatform(location.href) !== layout.platform) {
      observer.disconnect();
      observedShadow = undefined;
      clearCards();
      return;
    }
    const shadow = layout.getShadowRoot?.() ?? null;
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
        const style = createStyles(layout);
        (root === document ? document.head : root).appendChild(style);
        styles.set(root, style);
      }
      for (const link of root.querySelectorAll<HTMLAnchorElement>(links)) {
        const card = link.parentElement;
        if (!card || seen.has(card) || (layout.excludeWithin && link.closest(layout.excludeWithin))) continue;
        const video = identifyVideo(link.href);
        if (video?.platform !== layout.platform || !video.url) continue;
        seen.add(card);
        const previous = buttons.get(card);
        if (previous?.link === link && previous.button.parentElement === card) continue;
        previous?.button.remove();
        const button = createButton(link, layout);
        card.appendChild(button);
        buttons.set(card, { button, link });
      }
    }
    for (const [card, { button }] of buttons) {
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
}
