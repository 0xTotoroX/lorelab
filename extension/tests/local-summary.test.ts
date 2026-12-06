import { expect, it } from 'vitest';
import { getLocalSummaryForTab, type LocalSummaryState } from '../shared/local-summary';
import type { ActiveTabResult } from '../shared/types';

it('shows a card summary on its own list tab or on its video, without replacing the result for another video', () => {
  const listing: ActiveTabResult = {
    tabId: 12, url: 'https://www.bilibili.com/', video: null,
    listingPlatform: 'bilibili', isSummarizableWebpage: false,
  };
  const url = 'https://www.bilibili.com/video/BV1SqsqezEA2?p=2';
  const state: LocalSummaryState = {
    url, phase: 'collecting', listing: { tabId: 12, pageUrl: listing.url! },
  };
  expect(getLocalSummaryForTab(state, listing)).toBe(state);
  expect(getLocalSummaryForTab(state, { ...listing, tabId: 13 })).toBeUndefined();
  expect(getLocalSummaryForTab(state, { ...listing, url: 'https://search.bilibili.com/all' })).toBeUndefined();

  const partTwo = {
    ...listing, url, listingPlatform: null,
    video: { platform: 'bilibili', url, part: 2 } as const,
  };
  expect(getLocalSummaryForTab(state, partTwo)).toBe(state);
  const partThree = { ...partTwo, video: { ...partTwo.video, part: 3, url: url.replace('p=2', 'p=3') } };
  expect(getLocalSummaryForTab(state, partThree)).toBeUndefined();

  const youtubeListing = { ...listing, url: 'https://www.youtube.com/', listingPlatform: 'youtube' } as const;
  const youtubeState: LocalSummaryState = {
    ...state, url: 'https://www.youtube.com/watch?v=fNk_zzaMoSs',
    listing: { tabId: 12, pageUrl: youtubeListing.url },
  };
  expect(getLocalSummaryForTab(youtubeState, youtubeListing)).toBe(youtubeState);
  expect(getLocalSummaryForTab(youtubeState, listing)).toBeUndefined();
});
