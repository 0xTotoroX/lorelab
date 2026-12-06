import { normalizeYouTubeUrl } from './youtube';

export type VideoTarget =
  | { platform: 'youtube'; url: string }
  | { platform: 'bilibili'; url: string; part: number }
  | { platform: 'bilibili'; url: null; reason: string };

const BILIBILI_HOSTS = new Set(['www.bilibili.com', 'bilibili.com', 'm.bilibili.com']);

export function isBilibiliListing(rawUrl: string): boolean {
  try {
    const page = new URL(rawUrl);
    if (page.protocol !== 'https:') return false;
    return (BILIBILI_HOSTS.has(page.hostname) && page.pathname === '/') ||
      (page.hostname === 'search.bilibili.com' && ['/all', '/video'].includes(page.pathname));
  } catch {
    return false;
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
