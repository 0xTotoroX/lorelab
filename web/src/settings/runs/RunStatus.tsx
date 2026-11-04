/**
 * [INPUT]: 已保存记录的状态。
 * [OUTPUT]: 目录、节点和日志共用的状态图标与颜色类。
 * [POS]: 运行观测展示原语，与相邻文字共同表达状态。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { Activity, AlertCircle, CheckCircle2, Circle, Clock3 } from 'lucide-react';
import type { RunStatus } from './model';
export function StatusMark({ status, size = 18 }: { status: RunStatus; size?: number }) {
  const Icon = status === 'complete' ? CheckCircle2 : status === 'failed' || status === 'attention' ? AlertCircle
    : status === 'running' ? Activity : status === 'waiting' ? Clock3 : Circle;
  return <Icon size={size} className={`run-state-icon is-${status}`} aria-hidden="true" />;
}
