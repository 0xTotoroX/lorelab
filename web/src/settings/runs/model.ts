/**
 * [INPUT]: 本机只读 API 的运行记录投影。
 * [OUTPUT]: 任务、步骤与执行记录类型及显示辅助函数。
 * [POS]: 运行观测契约；没有示例任务或模拟状态机。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
export type RunStatus = 'complete' | 'failed' | 'attention' | 'running' | 'waiting' | 'unknown';
export interface RunSummary {
  id: string; name: string; recordId: string; kind: string;
  status: RunStatus; statusLabel: string; rawStatus: string; updatedAt: string; itemCount: number;
}
export interface RunStep {
  id: string; name: string; status: RunStatus; statusLabel: string;
  counts: { label: string; count: number }[]; providers: string[];
}
export interface RunEvent { id: string; step: string | null; message: string; detail: string; status: RunStatus }
export interface RunDetail extends RunSummary {
  steps: RunStep[]; events: RunEvent[]; eventCount: number; recordPath: string; historyAvailable: false;
}
export interface RunIndex { runs: RunSummary[]; unreadable: number; readOnly: true }
export function runLabel(run: RunSummary) {
  const suffix = ` · ${run.recordId}`;
  return run.name.endsWith(suffix) ? run.name.slice(0, -suffix.length) : run.name;
}
export function currentStep(task: RunDetail) {
  return task.steps.find(step => ['running', 'failed', 'attention', 'waiting'].includes(step.status))?.id
    ?? task.steps.at(-1)?.id ?? '';
}
export function formatTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? '时间未记录' : date.toLocaleString('zh-CN', { hour12: false });
}
