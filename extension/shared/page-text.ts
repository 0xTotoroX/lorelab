/** 供内容脚本和 executeScript 使用，保持函数可独立注入。 */
export function readPageText(limit: number, expectedUrl: string): string | undefined {
  if (location.href !== expectedUrl || !Number.isInteger(limit) || limit < 1 || limit > 200_001) return;
  return document.body?.innerText?.trim().slice(0, limit) || undefined;
}
