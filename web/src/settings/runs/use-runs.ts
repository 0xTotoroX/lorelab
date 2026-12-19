/**
 * [INPUT]: 同源只读 API 与观测视图的可见状态。
 * [OUTPUT]: 每两秒刷新的真实记录，按任务记录成功读取时间，断线后标出旧结果。
 * [POS]: SettingsApp 持有；切页、后台及任务切换取消旧请求，不改变脚本状态。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useState } from 'react';
import { loadRun, loadRuns } from './api';
import type { RunDetail, RunIndex } from './model';
export function useRuns(visible: boolean) {
  const [index, setIndex] = useState<RunIndex>({ runs: [], unreadable: 0, readOnly: true });
  const [taskId, setTaskId] = useState('');
  const [reading, setReading] = useState<{ task: RunDetail; readAt: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [hidden, setHidden] = useState(document.hidden);
  useEffect(() => {
    const update = () => setHidden(document.hidden);
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);
  useEffect(() => {
    if (!visible || hidden) return;
    let controller: AbortController | undefined;
    let timer: number;
    let stopped = false;
    async function poll() {
      controller = new AbortController();
      const timeout = window.setTimeout(() => controller?.abort(), 8000);
      try {
        const latest = await loadRuns(controller.signal);
        const selected = latest.runs.find(run => run.id === taskId)?.id ?? latest.runs[0]?.id;
        const detail = selected ? await loadRun(selected, controller.signal) : null;
        if (stopped) return;
        setIndex(latest);
        setReading(detail ? { task: detail, readAt: new Date().toISOString() } : null);
        setTaskId(selected ?? ''); setError(null); setLoaded(true);
      } catch (cause) {
        if (stopped) return;
        setError(controller.signal.aborted ? '读取超时，请检查本机观测服务。'
          : cause instanceof Error ? cause.message : '无法连接本机观测服务。');
      } finally {
        window.clearTimeout(timeout);
        if (!stopped) timer = window.setTimeout(poll, 2000);
      }
    }
    void poll();
    return () => { stopped = true; window.clearTimeout(timer); controller?.abort(); };
  }, [visible, hidden, taskId, refresh]);
  const shown = reading?.task.id === taskId ? reading : null;
  return {
    ...index, task: shown?.task ?? null, readAt: shown?.readAt ?? null, taskId, error, loaded,
    select: (id: string) => { setTaskId(id); setError(null); }, reload: () => setRefresh(value => value + 1),
  };
}
export type RunStore = ReturnType<typeof useRuns>;
