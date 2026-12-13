/**
 * [INPUT]: 当前顶层网页、点击时的网址和字符上限
 * [OUTPUT]: 已加载正文或用户选区。具体字节上限由后台复核
 * [POS]: 内容脚本和 executeScript 共用，每个函数都可独立注入
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
export function readSelection(limit: number, expectedUrl: string): string | undefined {
  if (location.href !== expectedUrl || !Number.isInteger(limit) || limit < 1 || limit > 200_001) return;
  const selection = window.getSelection();
  if (!selection?.rangeCount || selection.isCollapsed) return;
  const anchor = selection.getRangeAt(0).commonAncestorContainer;
  const parent = anchor instanceof Element ? anchor : anchor.parentElement;
  if (parent?.closest('input, textarea, [contenteditable="true"], lorelab-page-dock')) return;
  return selection.toString().trim().slice(0, limit) || undefined;
}

export function readPageText(limit: number, expectedUrl: string): string | undefined {
  if (location.href !== expectedUrl || !Number.isInteger(limit) || limit < 1 || limit > 200_001) return;
  const candidates = [
    '[itemprop="articleBody"]', '#js_content, #paragraph, .article-content, .post-content, .entry-content',
    'article', 'main, [role="main"]', 'body',
  ];
  for (const selector of candidates) {
    const matches = document.querySelectorAll<HTMLElement>(selector);
    if (matches.length !== 1) continue;
    const target = matches[0];
    if (target.checkVisibility?.({ checkVisibilityCSS: true }) === false) continue;
    let text = target.innerText?.trim();
    if (!text) continue;
    // 保留浏览器的可见性与排版判断，仅移除整块出现的导航等非正文。
    const noise = 'nav, [role="navigation"], [role="banner"], [role="contentinfo"], [role="complementary"], ' +
      'aside, footer, [role="toolbar"], [role="dialog"], body > header';
    for (const block of target.querySelectorAll<HTMLElement>(noise)) {
      const part = block.innerText?.trim();
      if (part && part !== text && part.length >= 3) text = ('\n' + text + '\n').replace('\n' + part + '\n', '\n').trim();
    }
    if (text) return text.slice(0, limit);
  }
}
