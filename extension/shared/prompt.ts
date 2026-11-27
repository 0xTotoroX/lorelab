/**
 * [INPUT]: 依赖 shared/youtube 的 isYouTubeVideoUrl
 * [OUTPUT]: 导出 isSummarizableWebpageUrl、buildYouTubeSummaryPrompt、buildYouTubeGeminiPrompt、buildYouTubeLocalCommand、buildWebpageSummaryPrompt
 * [POS]: extension/shared 的提示词与本地交接指令构建器，对齐 LoreLab《总结（Gemini 原版）》与《单篇内容总结》
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { isYouTubeVideoUrl } from './youtube';

const MAX_WEBPAGE_EXCERPT_CHARS = 8_000;

function normalizeInlineText(value?: string): string | undefined {
  const clean = value?.replace(/\s+/g, ' ').trim();
  return clean || undefined;
}

/**
 * 判断 URL 是否为可总结的普通网页（http/https，排除 gemini.google.com 与 YouTube 视频页）。
 */
export function isSummarizableWebpageUrl(rawUrl: string): boolean {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return false;
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return false;
  }

  const host = parsed.hostname.toLowerCase();
  if (host === 'gemini.google.com' || host.endsWith('.gemini.google.com')) {
    return false;
  }

  return !isYouTubeVideoUrl(rawUrl);
}

/**
 * 对齐 LoreLab 内置《总结（Gemini 原版）》模板的 YouTube 视频总结提示词。
 */
export function buildYouTubeSummaryPrompt(url: string, title?: string): string {
  const cleanTitle = normalizeInlineText(title);
  const lines = [
    ...(cleanTitle ? [`视频标题：${cleanTitle}`] : []),
    `视频链接：${url}`,
    '',
    '简体中文回答。分析以上 YouTube 视频内容，并完成以下任务：',
    '',
    '#1. 核心洞察',
    '以极简形式识别视频的核心论点或主要要点。',
    '提取核心知识，输出为：',
    '1. 关键结论：',
    '2. 可复用知识：',
    '3. 金句：',
    '',
    '#2. 结构化提纲',
    '将视频核心内容以多层次、逻辑清晰的方式呈现为提纲，使用清晰的标题和项目符号，类似思维导图，需要简洁，一眼能知道大概内容板块，便于阅读。',
    '',
    '#3. 详细摘要',
    '提供视频内容的深度全流程梳理。为防止跳过中段内容或概括过于笼统，必须严格遵循以下执行标准：',
    '1. 全程时间轴阶段化拆解：',
    '   - 严禁仅概括片头和片尾，必须自 00:00:00 起至视频终点通盘扫描，按叙事演进与主题转折划分为 6～8 个明确的起止阶段（格式：【阶段名称】（大致起止时间））。',
    '2. 高颗粒度论据详述（拒绝假大空）：',
    '   - 每个阶段内列出 3～5 条具体事实展开，必须详细交代视频中提及的“关键人物姓名、引用文献/日记/书信、历史事件原委、具体数字与推论逻辑”。',
    '3. 时间戳引用铁律：',
    '   - 格式必须严格为 `[HH:MM:SS]`，紧随在所引用事实或观点的句末，不得在方括号前添加任何转义反斜杠（\\）。',
    '   - 每一条事实或论据只能标注一个单一的时间戳，严禁输出时间范围（如 [00:01:23]-[00:01:45] 绝对禁止）。',
    '   - 若上下文针对同一论述出现连续多个时间戳（如 [00:02:11], [00:02:15]），必须只保留首个时间戳 [00:02:11]，并立刻丢弃其余所有后续时间戳。',
    '',
    '#4. 术语词典',
    '说明视频中提到的任何技术或专业术语、历史事件及特定文化概念。',
  ];
  return lines.join('\n');
}

export const buildYouTubeGeminiPrompt = buildYouTubeSummaryPrompt;

/**
 * 构建交接给本机 LoreLab / Agent 的《单篇内容总结》标准化采集总结指令。
 */
export function buildYouTubeLocalCommand(url: string, title?: string): string {
  const cleanTitle = normalizeInlineText(title);
  const lines = [
    '请使用 LoreLab 对以下 YouTube 视频执行本地采集，并严格按《单篇内容总结》（default 模板）完成单篇内容总结：',
    ...(cleanTitle ? [`- 视频标题：${cleanTitle}`] : []),
    `- 视频链接：${url}`,
    '- 执行要求：先用 Soota 采集并核对完整字幕或转写正文，再按 LoreLab《单篇内容总结》规则提炼正文结构及按需栏目（金句 / 可复用知识 / 专有名词），默认不在要点中附回查时间戳。',
  ];
  return lines.join('\n');
}

/**
 * 构建对齐 LoreLab《单篇内容总结》阅读清晰度的普通网页总结提示词。
 */
export function buildWebpageSummaryPrompt(
  url: string,
  title?: string,
  pageText?: string,
): string {
  const cleanTitle = normalizeInlineText(title);
  const trimmedBody = pageText?.trim().slice(0, MAX_WEBPAGE_EXCERPT_CHARS);

  const lines = [
    '请用简体中文为以下网页撰写一篇结构清晰的单篇内容总结：',
    ...(cleanTitle ? [`网页标题：${cleanTitle}`] : []),
    `网页链接：${url}`,
    '',
    '整理要求（对齐 LoreLab《单篇内容总结》）：',
    '1. 先用来源原标题和 1~2 句话给出全文概览，讲清核心结论、变化或分歧。',
    '2. 按原文主线划分为若干 `##` 分段小标题，写清具体论据、前提、步骤、数据或对比差异。',
    '3. 文末按需附可选栏目：',
    '   - **金句**（确有代表性的原话才保留）',
    '   - **可复用知识**（表格：`类别 | 适用情境 | 做法或判断依据`）',
    '   - **专有名词**（表格：`类别 | 名词与释义`）',
    ...(trimmedBody
      ? ['', '以下是页面正文摘录：', '```text', trimmedBody, '```']
      : []),
  ];
  return lines.join('\n');
}
