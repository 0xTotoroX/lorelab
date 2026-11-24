import { describe, expect, it } from 'vitest';
import { buildYouTubeSummaryPrompt } from '../shared/prompt';

describe('buildYouTubeSummaryPrompt', () => {
  it('includes url and structured chinese instructions without title', () => {
    const prompt = buildYouTubeSummaryPrompt(
      'https://www.youtube.com/watch?v=d0QwHs3_mJo',
    );
    expect(prompt).toContain('https://www.youtube.com/watch?v=d0QwHs3_mJo');
    expect(prompt).toContain('简体中文');
    expect(prompt).not.toContain('视频标题：');
  });

  it('normalizes whitespace in video title when provided', () => {
    const prompt = buildYouTubeSummaryPrompt(
      'https://www.youtube.com/watch?v=d0QwHs3_mJo',
      '  深入理解   Gemini\n侧边栏  ',
    );
    expect(prompt).toContain('视频标题：深入理解 Gemini 侧边栏');
    expect(prompt).toContain('核心结论');
    expect(prompt).toContain('关键要点与时间线');
  });
});
