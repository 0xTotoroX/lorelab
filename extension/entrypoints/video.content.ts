/**
 * [INPUT]: YouTube 列表卡片结构
 * [OUTPUT]: YouTube 封面总结入口
 * [POS]: YouTube 内容脚本，复用 shared/cover-summary
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { mountCoverSummaries } from '../shared/cover-summary';

const COVER_LINK = ':is(a.ytLockupViewModelContentImage[href], a#thumbnail[href])';

export default defineContentScript({
  matches: ['https://www.youtube.com/*'],
  runAt: 'document_idle',
  main(ctx) {
    return mountCoverSummaries(ctx, {
      platform: 'youtube',
      card: ':is(.ytLockupViewModelHost, ytd-thumbnail)',
      link: COVER_LINK,
      hoveredCover: '> ' + COVER_LINK + ':hover',
      excludeWithin: 'ytd-ad-slot-renderer, ad-slot-renderer, ytd-promoted-sparkles-web-renderer',
      preview: {
        element: 'ytd-video-preview',
        activeClass: 'ytdVideoPreviewActive',
        link: 'a.ytdVideoPreviewMediaContainerLink[href]',
      },
      getTitle: (link) => {
        const card = link.closest('.ytLockupViewModelHost, ytd-video-renderer, ytd-grid-video-renderer, ytd-rich-grid-media');
        const title = card?.querySelector('a.ytLockupMetadataViewModelTitle, #video-title, h3 a');
        return title?.textContent?.trim() || title?.getAttribute('title') || undefined;
      },
    });
  },
});
