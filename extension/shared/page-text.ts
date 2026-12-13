/** 供内容脚本和 executeScript 使用，保持函数可独立注入。 */
export function readPageText(limit: number, expectedUrl: string): string | undefined {
  if (location.href !== expectedUrl || !Number.isInteger(limit) || limit < 1 || limit > 200_001) return;
  const article = document.querySelectorAll<HTMLElement>('article');
  const main = document.querySelector<HTMLElement>('main, [role="main"]');
  const target = article.length === 1 && article[0].innerText?.trim() ? article[0] : main;
  return (target?.innerText?.trim() || document.body?.innerText?.trim())?.slice(0, limit) || undefined;
}
