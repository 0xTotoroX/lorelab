/**
 * [INPUT]: B 站与 BewlyBewly 列表卡片结构
 * [OUTPUT]: B 站封面总结入口
 * [POS]: B 站内容脚本，复用 shared/cover-summary
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { mountCoverSummaries } from '../shared/cover-summary';

const COVER = ':is([class~="group/cover"], .bili-video-card__image)';

export default defineContentScript({
  matches: [
    'https://bilibili.com/*', 'https://www.bilibili.com/*',
    'https://m.bilibili.com/*', 'https://search.bilibili.com/*',
  ],
  runAt: 'document_idle',
  main(ctx) {
    return mountCoverSummaries(ctx, {
      platform: 'bilibili',
      card: ':is(.video-card, .bili-video-card__wrap)',
      link: 'a[href]:has(' + COVER + ')',
      hoveredCover: '> a > ' + COVER + ':hover',
      getTitle: (link) => link.parentElement?.querySelector('h3')?.textContent?.trim() || undefined,
      getShadowRoot: () => document.getElementById('bewly')?.shadowRoot ?? null,
    });
  },
});
