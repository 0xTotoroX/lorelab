/**
 * [INPUT]: 无外部模块依赖
 * [OUTPUT]: 导出 buildYouTubeSummaryPrompt
 * [POS]: extension/shared 的提示词构建器，被 background 与 sidepanel 调用
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

/**
 * 构建发送给 Gemini 网页版的简体中文 YouTube 视频总结提示词。
 */
export function buildYouTubeSummaryPrompt(url: string, title?: string): string {
  const cleanTitle = title?.replace(/\s+/g, ' ').trim();
  const lines = [
    '请总结以下 YouTube 视频的核心内容，并使用简体中文输出：',
    ...(cleanTitle ? [`视频标题：${cleanTitle}`] : []),
    `视频链接：${url}`,
    '',
    '请按以下结构整理：',
    '1. 核心结论（1~2 句话概括主旨）',
    '2. 关键要点与时间线（按主题或章节分段梳理，尽量附上时间戳）',
    '3. 值得记住的细节或实践建议',
  ];
  return lines.join('\n');
}
