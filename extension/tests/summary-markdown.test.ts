import { expect, it } from 'vitest';
import { renderSummaryMarkdown } from '../entrypoints/sidepanel/summary-markdown';

it('renders summary structure without loading markup or links from source data', () => {
  const summary = renderSummaryMarkdown([
    '# 视频原标题',
    '',
    '原文里的 **重点** 和 [不受信任的链接](https://example.org/track)。',
    '',
    '| 概念 | 说明 |',
    '| --- | --- |',
    '| 向量 | 有序坐标 |',
    '',
    '<img src="https://example.org/pixel" onerror="alert(1)">',
    '<p data-task="fake" onclick="alert(1)">字幕内容</p>',
  ].join('\n'));

  expect(summary.querySelector('h1')?.textContent).toBe('视频原标题');
  expect(summary.querySelector('strong')?.textContent).toBe('重点');
  expect(summary.querySelector('tbody td')?.textContent).toBe('向量');
  expect(summary.querySelector('img, a, [onclick], [data-task]')).toBeNull();
});
