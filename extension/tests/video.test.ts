import { describe, expect, it } from 'vitest';
import { isSummarizableWebpageUrl } from '../shared/prompt';
import { getVideoListingPlatform, identifyVideo, samePageUrl } from '../shared/video';

describe('playback page identity', () => {
  it('keeps the YouTube watch identity', () => {
    expect(identifyVideo('https://www.youtube.com/watch?v=abcDEF12345&t=20s')).toEqual({
      platform: 'youtube', url: 'https://www.youtube.com/watch?v=abcDEF12345',
    });
  });

  it('canonicalizes Bilibili video links and the explicit first part', () => {
    const url = 'https://m.bilibili.com/video/BV1xy4y1y7FJ/?spm_id_from=test&p=1';
    expect(identifyVideo(url)).toEqual({
      platform: 'bilibili', part: 1, url: 'https://www.bilibili.com/video/BV1xy4y1y7FJ',
    });
    expect(isSummarizableWebpageUrl(url)).toBe(false);
  });

  it('keeps the current Bilibili part in the canonical video identity', () => {
    const url = 'https://www.bilibili.com/video/BV1xy4y1y7FJ/?p=2';
    expect(identifyVideo(url)).toEqual({
      platform: 'bilibili', part: 2, url: 'https://www.bilibili.com/video/BV1xy4y1y7FJ?p=2',
    });
    expect(isSummarizableWebpageUrl(url)).toBe(false);
  });

  it('ignores Bilibili tracking parameters only for the same valid video and part', () => {
    const url = 'https://www.bilibili.com/video/BV1xy4y1y7FJ';
    expect(samePageUrl(url + '/?vd_source=test&p=2', url + '?p=2')).toBe(true);
    expect(samePageUrl(url + '?p=2', url)).toBe(false);
    expect(samePageUrl(url, url + '?p=1&p=2')).toBe(false);
    expect(samePageUrl(url + '?p=0', url + '?p=0&vd_source=test')).toBe(false);
    expect(samePageUrl(url, url.replace('7FJ', '7FK'))).toBe(false);
    expect(samePageUrl(url, url.replace('.com', '.com.example'))).toBe(false);
    expect(samePageUrl('https://example.org/', 'https://example.org/?vd_source=test')).toBe(false);
    expect(samePageUrl('https://www.bilibili.com/', 'https://www.bilibili.com/?feed=1')).toBe(false);
  });

  it('blocks an ambiguous part from becoming the default part or a Gemini request', () => {
    const url = 'https://www.bilibili.com/video/BV1xy4y1y7FJ/?p=1&p=2';
    expect(identifyVideo(url)).toMatchObject({ platform: 'bilibili', url: null });
    expect(isSummarizableWebpageUrl(url)).toBe(false);
  });

  it('identifies only playback URLs on the expected origins', () => {
    expect(identifyVideo('https://www.youtube.com/')).toBeNull();
    expect(identifyVideo('https://www.bilibili.com/')).toBeNull();
    expect(identifyVideo('https://www.bilibili.com.example/video/BV1xy4y1y7FJ')).toBeNull();
    expect(identifyVideo('https://www.bilibili.com/video/BV1xy4y1y7FJ/extra')).toBeNull();
  });

  it('allows the homepage affordance on bare and www Bilibili hosts', () => {
    expect(getVideoListingPlatform('https://www.bilibili.com/?feed=1')).toBe('bilibili');
    expect(getVideoListingPlatform('https://bilibili.com/')).toBe('bilibili');
    expect(getVideoListingPlatform('https://search.bilibili.com/all?keyword=课程')).toBe('bilibili');
    expect(getVideoListingPlatform('https://www.bilibili.com/video/BV1xy4y1y7FJ')).toBeNull();
    expect(getVideoListingPlatform('https://www.youtube.com/')).toBe('youtube');
    expect(getVideoListingPlatform('https://www.youtube.com/results?search_query=math')).toBe('youtube');
    expect(getVideoListingPlatform('https://www.youtube.com/feed/subscriptions')).toBe('youtube');
    expect(getVideoListingPlatform('https://www.youtube.com/@wangzhian')).toBe('youtube');
    expect(getVideoListingPlatform('https://www.youtube.com/@wangzhian/videos')).toBe('youtube');
    expect(getVideoListingPlatform('https://www.youtube.com/channel/UC123/streams')).toBe('youtube');
    expect(getVideoListingPlatform('https://www.youtube.com/@wangzhian/about')).toBeNull();
    expect(getVideoListingPlatform('https://www.youtube.com/watch?v=fNk_zzaMoSs')).toBeNull();
  });
});
