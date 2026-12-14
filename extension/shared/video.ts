import { normalizeYouTubeUrl } from './youtube';

export type VideoPlatform = 'youtube' | 'bilibili';

export type VideoTarget =
  | { platform: 'youtube'; url: string }
  | { platform: 'bilibili'; url: string; part: number }
  | { platform: 'bilibili'; url: null; reason: string };

const BILIBILI_HOSTS = new Set(['www.bilibili.com', 'bilibili.com', 'm.bilibili.com']);
const YOUTUBE_CHANNEL_LISTING = /^\/(?:@[^/]+|(?:channel|c|user)\/[^/]+)(?:\/(?:featured|videos|streams))?\/?$/;

export function getVideoListingPlatform(rawUrl: string): VideoPlatform | null {
  try {
    const page = new URL(rawUrl);
    if (page.protocol !== 'https:') return null;
    if ((BILIBILI_HOSTS.has(page.hostname) && page.pathname === '/') ||
        (page.hostname === 'search.bilibili.com' && ['/all', '/video'].includes(page.pathname))) {
      return 'bilibili';
    }
    if (page.hostname === 'www.youtube.com' && (
      ['/', '/results', '/feed/subscriptions', '/feed/trending', '/feed/explore'].includes(page.pathname) ||
      YOUTUBE_CHANNEL_LISTING.test(page.pathname)
    )) {
      return 'youtube';
    }
    return null;
  } catch {
    return null;
  }
}

export function identifyVideo(rawUrl: string): VideoTarget | null {
  const youtubeUrl = normalizeYouTubeUrl(rawUrl);
  if (youtubeUrl) return { platform: 'youtube', url: youtubeUrl };

  let page: URL;
  try {
    page = new URL(rawUrl);
  } catch {
    return null;
  }
  if (page.protocol !== 'https:' || !BILIBILI_HOSTS.has(page.hostname)) return null;
  const videoId = page.pathname.match(/^\/video\/(BV[A-Za-z0-9]{10}|av\d{1,12})\/?$/)?.[1];
  if (!videoId) return null;
  const parts = page.searchParams.getAll('p');
  const selected = parts[0] ?? '1';
  if (parts.length > 1 || !/^[1-9][0-9]{0,8}$/.test(selected)) {
    return { platform: 'bilibili', url: null, reason: '当前链接的分 P 序号无效。请从播放页选集列表重新选择。' };
  }
  const part = Number(selected);
  const suffix = part > 1 ? `?p=${part}` : '';
  return { platform: 'bilibili', part, url: `https://www.bilibili.com/video/${videoId}${suffix}` };
}

// B 站可能只在标签页地址里保留 vd_source 等分享参数。分 P 必须有效且相同。
export function samePageUrl(left: string | null, right: string | null): boolean {
  if (left === right) return true;
  if (!left || !right) return false;
  const video = identifyVideo(left);
  return video?.platform === 'bilibili' && !!video.url && video.url === identifyVideo(right)?.url;
}
