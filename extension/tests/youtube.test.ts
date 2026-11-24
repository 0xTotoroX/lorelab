import { describe, expect, it } from 'vitest';
import {
  extractYouTubeVideoId,
  isYouTubeVideoUrl,
  normalizeYouTubeUrl,
} from '../shared/youtube';

describe('youtube url utilities', () => {
  it('extracts video id from standard watch, mobile, shorts, live and youtu.be urls', () => {
    expect(
      extractYouTubeVideoId('https://www.youtube.com/watch?v=d0QwHs3_mJo'),
    ).toBe('d0QwHs3_mJo');
    expect(
      extractYouTubeVideoId(
        'https://www.youtube.com/watch?v=d0QwHs3_mJo&list=PL123&t=45s',
      ),
    ).toBe('d0QwHs3_mJo');
    expect(
      extractYouTubeVideoId('https://m.youtube.com/watch?v=abcDEF12345'),
    ).toBe('abcDEF12345');
    expect(
      extractYouTubeVideoId('https://www.youtube.com/shorts/sPFII3ozSHI'),
    ).toBe('sPFII3ozSHI');
    expect(
      extractYouTubeVideoId('https://www.youtube.com/live/sPFII3ozSHI?si=1'),
    ).toBe('sPFII3ozSHI');
    expect(
      extractYouTubeVideoId('https://youtu.be/d0QwHs3_mJo?t=12'),
    ).toBe('d0QwHs3_mJo');
  });

  it('normalizes supported urls to canonical watch link', () => {
    expect(normalizeYouTubeUrl('https://youtu.be/d0QwHs3_mJo?t=30')).toBe(
      'https://www.youtube.com/watch?v=d0QwHs3_mJo',
    );
    expect(
      normalizeYouTubeUrl('https://www.youtube.com/shorts/sPFII3ozSHI'),
    ).toBe('https://www.youtube.com/watch?v=sPFII3ozSHI');
  });

  it('rejects non-video youtube pages and non-youtube urls', () => {
    expect(extractYouTubeVideoId('https://www.youtube.com/')).toBeNull();
    expect(
      extractYouTubeVideoId('https://www.youtube.com/feed/subscriptions'),
    ).toBeNull();
    expect(
      extractYouTubeVideoId('https://www.youtube.com/results?search_query=ai'),
    ).toBeNull();
    expect(
      extractYouTubeVideoId('https://www.youtube.com/playlist?list=PL123'),
    ).toBeNull();
    expect(isYouTubeVideoUrl('https://www.google.com/watch?v=d0QwHs3_mJo')).toBe(
      false,
    );
    expect(isYouTubeVideoUrl('not-a-url')).toBe(false);
  });
});
