import { describe, expect, it } from 'vitest';
import { isSummarizableWebpageUrl } from '../shared/prompt';
import { identifyVideo } from '../shared/video';

describe('playback page identity', () => {
  it('keeps the YouTube watch identity', () => {
    expect(identifyVideo('https://www.youtube.com/watch?v=abcDEF12345&t=20s')).toEqual({
      platform: 'youtube', url: 'https://www.youtube.com/watch?v=abcDEF12345',
    });
  });

  it('canonicalizes Bilibili video links and the explicit first part', () => {
    const url = 'https://m.bilibili.com/video/BV1xy4y1y7FJ/?spm_id_from=test&p=1';
    expect(identifyVideo(url)).toEqual({
      platform: 'bilibili', url: 'https://www.bilibili.com/video/BV1xy4y1y7FJ',
    });
    expect(isSummarizableWebpageUrl(url)).toBe(false);
  });

  it('reports unsupported parts instead of sending part 1 or falling back to Gemini', () => {
    const url = 'https://www.bilibili.com/video/BV1xy4y1y7FJ/?p=2';
    expect(identifyVideo(url)).toMatchObject({ platform: 'bilibili', url: null });
    expect(isSummarizableWebpageUrl(url)).toBe(false);
  });

  it('identifies only playback URLs on the expected origins', () => {
    expect(identifyVideo('https://www.youtube.com/')).toBeNull();
    expect(identifyVideo('https://www.bilibili.com/')).toBeNull();
    expect(identifyVideo('https://www.bilibili.com.example/video/BV1xy4y1y7FJ')).toBeNull();
    expect(identifyVideo('https://www.bilibili.com/video/BV1xy4y1y7FJ/extra')).toBeNull();
  });
});
