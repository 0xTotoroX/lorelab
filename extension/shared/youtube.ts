/**
 * [INPUT]: 无外部模块依赖
 * [OUTPUT]: 导出 extractYouTubeVideoId、normalizeYouTubeUrl、isYouTubeVideoUrl
 * [POS]: extension/shared 的 YouTube URL 解析工具，被 background、sidepanel 与 youtube.content 调用
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

const YOUTUBE_VIDEO_ID_RE = /^[A-Za-z0-9_-]{6,20}$/;

const SUPPORTED_HOSTS = new Set([
  'youtube.com',
  'm.youtube.com',
  'youtu.be',
]);

/**
 * 从 YouTube URL 中提取视频 ID；非视频页面或非 YouTube 域名返回 null。
 */
export function extractYouTubeVideoId(rawUrl: string): string | null {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return null;
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return null;
  }

  const host = parsed.hostname.toLowerCase().replace(/^www\./, '');
  if (!SUPPORTED_HOSTS.has(host)) {
    return null;
  }

  if (host === 'youtu.be') {
    const candidate = parsed.pathname.split('/').filter(Boolean)[0] ?? '';
    return YOUTUBE_VIDEO_ID_RE.test(candidate) ? candidate : null;
  }

  if (parsed.pathname === '/watch') {
    const candidate = parsed.searchParams.get('v') ?? '';
    return YOUTUBE_VIDEO_ID_RE.test(candidate) ? candidate : null;
  }

  for (const prefix of ['/shorts/', '/live/']) {
    if (parsed.pathname.startsWith(prefix)) {
      const candidate = parsed.pathname.slice(prefix.length).split('/')[0] ?? '';
      return YOUTUBE_VIDEO_ID_RE.test(candidate) ? candidate : null;
    }
  }

  return null;
}

/**
 * 将任意支持的 YouTube 视频链接转换为标准的 watch 链接。
 */
export function normalizeYouTubeUrl(rawUrl: string): string | null {
  const videoId = extractYouTubeVideoId(rawUrl);
  return videoId ? `https://www.youtube.com/watch?v=${videoId}` : null;
}

/**
 * 判断 URL 是否为可总结的 YouTube 视频页。
 */
export function isYouTubeVideoUrl(rawUrl: string): boolean {
  return extractYouTubeVideoId(rawUrl) !== null;
}
