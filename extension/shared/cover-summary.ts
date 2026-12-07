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
  preview?: { element: string; activeClass: string; link: string };
}

const BUTTON_LABEL = 'LoreLab 总结此视频';
const BUTTON = 'button[data-lorelab-card-summary]';

function createStyles(layout: CoverLayout): HTMLStyleElement {
  const style = document.createElement('style');
  const previewHover = layout.preview ? `, ${layout.preview.element}.${layout.preview.activeClass}:hover > ${BUTTON}` : '';
  // B 站搜索卡片依靠网页的 absolute 定位，煤球只为没有定位规则的卡片提供默认值。
  style.textContent = `
    :where(${layout.card}:has(> ${BUTTON})) { position: relative; }
    ${BUTTON} {
      appearance: none; position: absolute; inset-block-start: 8px; inset-inline-start: 8px;
      z-index: 5; width: 30px; height: 30px; padding: 0; margin: 0;
      border: 0; border-radius: 50%;
      background-color: transparent; background-position: center;
      background-repeat: no-repeat; background-size: 24px;
      filter: drop-shadow(0 0 1px rgba(255,255,255,.5));
      cursor: pointer; opacity: 0; pointer-events: none;
    }
    ${layout.card}:has(${layout.hoveredCover}) > ${BUTTON}, ${BUTTON}:is(:hover, :focus-visible)${previewHover} {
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
    const preview = layout.preview;
    const target = preview && button.parentElement?.matches(preview.element)
      ? button.parentElement.querySelector<HTMLAnchorElement>(preview.link) : link;
    const video = target && identifyVideo(target.href);
    if (video?.platform !== layout.platform || !video.url) return;
    const title = (target === link || identifyVideo(link.href)?.url === video.url) ? layout.getTitle(link) : undefined;
    button.title = BUTTON_LABEL;
    try {
      const result = (await chrome.runtime.sendMessage({
        type: 'VIDEO_CARD_SUMMARIZE_REQUEST', url: video.url, title,
      } satisfies RuntimeMessage)) as LocalSummaryStart | undefined;
      if (!result?.ok) button.title = result?.message ?? '无法开始总结，请刷新页面后重试。';
    } catch {
      button.title = '扩展已更新，请刷新页面后重试。';
    }
  });
  return button;
}

export async function mountCoverSummaries(ctx: ContentScriptContext, layout: CoverLayout): Promise<void> {
  if (ctx.isInvalid) return;
  await chrome.runtime.sendMessage({ type: 'REGISTER_VIDEO_PANEL' } satisfies RuntimeMessage).catch(() => {});
  if (ctx.isInvalid) return;

  const links = `${layout.card} > ${layout.link}`;
  const buttons = new Map<Element, { button: HTMLButtonElement; link: HTMLAnchorElement }>();
  const styles = new Map<Document | ShadowRoot, HTMLStyleElement>();
  let nextFrame: number | undefined;
  let observedShadow: ShadowRoot | null | undefined;
  let observedPreview: Element | null = null;

  const clearCards = () => {
    for (const { button } of buttons.values()) button.remove();
    for (const style of styles.values()) style.remove();
    buttons.clear();
    styles.clear();
  };

  const scheduleSync = () => {
    nextFrame ??= requestAnimationFrame(() => {
      nextFrame = undefined;
      syncCards();
    });
  };
  const observer = new MutationObserver(scheduleSync);
  // 预览会在同一轮绘制中盖住封面，状态变化时直接搬动按钮。
  const previewObserver = layout.preview ? new MutationObserver(syncCards) : undefined;

  function syncCards() {
    // 扩展重载后，旧页面仍会触发 DOM 观察器。读取 isInvalid 也会触发 WXT 清理。
    if (ctx.isInvalid) return;
    if (getVideoListingPlatform(location.href) !== layout.platform) {
      observer.disconnect();
      previewObserver?.disconnect();
      observedShadow = undefined;
      observedPreview = null;
      clearCards();
      return;
    }
    const shadow = layout.getShadowRoot?.() ?? null;
    const roots = shadow ? [document, shadow] : [document];
    const previewConfig = layout.preview;
    const preview = previewConfig ? document.querySelector(previewConfig.element) : null;
    if (shadow !== observedShadow) {
      observer.disconnect();
      const options = { childList: true, subtree: true, attributeFilter: ['href'] };
      for (const root of roots) observer.observe(root, options);
      observedShadow = shadow;
    }
    if (preview !== observedPreview) {
      previewObserver?.disconnect();
      if (preview) previewObserver?.observe(preview, { attributes: true, attributeFilter: ['class'] });
      observedPreview = preview;
    }

    const previewLink = previewConfig && preview?.classList.contains(previewConfig.activeClass)
      ? preview.querySelector<HTMLAnchorElement>(previewConfig.link) : null;
    const previewUrl = previewLink && identifyVideo(previewLink.href)?.url;
    let previewPlaced = false;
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
        const usePreview = preview && previewUrl === video.url && !previewPlaced;
        const container = usePreview ? preview : card;
        if (usePreview) previewPlaced = true;
        let entry = buttons.get(card);
        if (entry?.link !== link) {
          entry?.button.remove();
          entry = { button: createButton(link, layout), link };
          buttons.set(card, entry);
        }
        if (entry.button.parentElement !== container) container.appendChild(entry.button);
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
    previewObserver?.disconnect();
    if (nextFrame !== undefined) cancelAnimationFrame(nextFrame);
    clearCards();
  });
  syncCards();
}
