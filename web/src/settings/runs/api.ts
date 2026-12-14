/**
 * [INPUT]: 本机同源 /api/runs GET 接口。
 * [OUTPUT]: 校验后的只读任务索引、详情和读取中断提示。
 * [POS]: 运行观测唯一网络入口；没有写入或任意 URL 请求。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import type { RunDetail, RunIndex, RunSummary } from './model';
const statuses = new Set(['complete', 'failed', 'attention', 'running', 'waiting', 'unknown']);
function isSummary(value: unknown): value is RunSummary {
  if (!value || typeof value !== 'object') return false;
  const row = value as RunSummary;
  return [row.id, row.name, row.recordId, row.kind, row.statusLabel, row.rawStatus, row.updatedAt].every(v => typeof v === 'string')
    && /^[a-f0-9]{24}$/.test(row.id) && statuses.has(row.status) && typeof row.itemCount === 'number';
}
async function read(path: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(path, { method: 'GET', signal, cache: 'no-store', credentials: 'same-origin' })
    .catch((cause: unknown) => {
      if (signal.aborted || !(cause instanceof TypeError)) throw cause;
      throw new Error('未能读取最新记录，请检查本机观测服务。', { cause });
    });
  if (!response.ok) throw new Error(response.status === 404 ? '运行记录已不存在，请刷新。' : '无法读取运行记录，请检查本机观测服务。');
  if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('尚未连接本机观测服务。');
  return response.json();
}
export async function loadRuns(signal: AbortSignal): Promise<RunIndex> {
  const data = await read('/api/runs', signal) as RunIndex;
  if (!data || data.readOnly !== true || !Array.isArray(data.runs) || !data.runs.every(isSummary) || typeof data.unreadable !== 'number') throw new Error('运行记录格式不正确。');
  return data;
}
export async function loadRun(id: string, signal: AbortSignal): Promise<RunDetail> {
  if (!/^[a-f0-9]{24}$/.test(id)) throw new Error('任务标识无效。');
  const data = await read(`/api/runs/${id}`, signal) as RunDetail;
  if (!isSummary(data) || data.id !== id || !Array.isArray(data.steps) || !Array.isArray(data.events)
    || data.historyAvailable !== false || typeof data.recordPath !== 'string' || typeof data.eventCount !== 'number'
    || !data.steps.every(s => s && typeof s.id === 'string' && typeof s.name === 'string' && typeof s.statusLabel === 'string'
      && statuses.has(s.status) && Array.isArray(s.counts) && s.counts.every(c => typeof c.label === 'string' && typeof c.count === 'number')
      && Array.isArray(s.providers) && s.providers.every(p => typeof p === 'string')
      && Array.isArray(s.artifacts) && s.artifacts.every(p => typeof p === 'string')
      && Number.isInteger(s.artifactCount) && s.artifactCount >= s.artifacts.length)
    || !Array.isArray(data.connections) || !data.connections.every(edge => edge && edge.from !== edge.to
      && data.steps.some(step => step.id === edge.from) && data.steps.some(step => step.id === edge.to))
    || !data.events.every(e => e && typeof e.id === 'string' && typeof e.message === 'string' && typeof e.detail === 'string'
      && (e.step === null || typeof e.step === 'string') && statuses.has(e.status))) throw new Error('运行详情格式不正确。');
  return data;
}
