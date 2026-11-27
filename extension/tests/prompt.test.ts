import { describe, expect, it } from 'vitest';
import {
  buildWebpageSummaryPrompt,
  buildYouTubeGeminiPrompt,
  buildYouTubeLocalCommand,
  buildYouTubeSummaryPrompt,
  isSummarizableWebpageUrl,
} from '../shared/prompt';

describe('prompt builders and webpage eligibility', () => {
  it('builds Gemini original template prompt for YouTube video without title', () => {
    const prompt = buildYouTubeSummaryPrompt(
      'https://www.youtube.com/watch?v=d0QwHs3_mJo',
    );
    expect(prompt).toBe(
      buildYouTubeGeminiPrompt('https://www.youtube.com/watch?v=d0QwHs3_mJo'),
    );
    expect(prompt).toContain('https://www.youtube.com/watch?v=d0QwHs3_mJo');
    expect(prompt).toContain('简体中文');
    expect(prompt).toContain('#1. 核心洞察');
    expect(prompt).toContain('#2. 结构化提纲');
    expect(prompt).toContain('#3. 详细摘要');
    expect(prompt).toContain('#4. 术语词典');
    expect(prompt).toContain('[HH:MM:SS]');
    expect(prompt).not.toContain('视频标题：');
  });

  it('normalizes whitespace in video title for Gemini prompt', () => {
    const prompt = buildYouTubeSummaryPrompt(
      'https://www.youtube.com/watch?v=d0QwHs3_mJo',
      '  深入理解   Gemini\n侧边栏  ',
    );
    expect(prompt).toContain('视频标题：深入理解 Gemini 侧边栏');
  });

  it('builds LoreLab local handoff instruction matching 单篇内容总结', () => {
    const cmd = buildYouTubeLocalCommand(
      'https://www.youtube.com/watch?v=d0QwHs3_mJo',
      '  测试视频  标题 ',
    );
    expect(cmd).toContain('《单篇内容总结》');
    expect(cmd).toContain('https://www.youtube.com/watch?v=d0QwHs3_mJo');
    expect(cmd).toContain('视频标题：测试视频 标题');
    expect(cmd).toContain('Soota');
  });

  it('builds ordinary webpage summary prompt and truncates long excerpts at 8000 chars', () => {
    const longBody = 'A'.repeat(8_500);
    const prompt = buildWebpageSummaryPrompt(
      'https://example.com/article',
      '  深度长文\n标题 ',
      longBody,
    );
    expect(prompt).toContain('网页标题：深度长文 标题');
    expect(prompt).toContain('网页链接：https://example.com/article');
    expect(prompt).toContain('《单篇内容总结》');
    expect(prompt).toContain('A'.repeat(8_000));
    expect(prompt).not.toContain('A'.repeat(8_001));
  });

  it('accepts normal http/https pages and rejects chrome, gemini, and youtube video urls', () => {
    expect(isSummarizableWebpageUrl('https://example.com/post/1')).toBe(true);
    expect(isSummarizableWebpageUrl('http://127.0.0.1:43177/')).toBe(true);
    expect(isSummarizableWebpageUrl('https://www.youtube.com/')).toBe(true);
    expect(isSummarizableWebpageUrl('https://gemini.google.com/app')).toBe(
      false,
    );
    expect(
      isSummarizableWebpageUrl('https://www.youtube.com/watch?v=d0QwHs3_mJo'),
    ).toBe(false);
    expect(isSummarizableWebpageUrl('chrome://extensions')).toBe(false);
    expect(isSummarizableWebpageUrl('not-a-url')).toBe(false);
  });
});
