import { normalizeYouTubeUrl } from './youtube';

export type VideoTarget =
  | { platform: 'youtube' | 'bilibili'; url: string }
  | { platform: 'bilibili'; url: null; reason: string };

const BILIBILI_HOSTS = new Set(['www.bilibili.com', 'bilibili.com', 'm.bilibili.com']);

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
  // Soota 的 B 站标准字幕入口绑定默认分 P。
  if (page.searchParams.getAll('p').some((part) => part !== '1')) {
    return { platform: 'bilibili', url: null, reason: '目前支持默认分 P。请切到第 1 P 后总结。' };
  }
  return { platform: 'bilibili', url: `https://www.bilibili.com/video/${videoId}` };
}
