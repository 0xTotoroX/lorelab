/**
 * [INPUT]: 真实任务索引与当前选择。
 * [OUTPUT]: 可搜索、按异常筛选的任务目录；手机按需展开。
 * [POS]: 运行观测的上下文导航，不改变任务或全局分类。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useRef, useState } from 'react';
import { ChevronDown, Search, X } from 'lucide-react';
import { Button } from '../../components/ui';
import { runLabel, type RunSummary } from './model';
import { StatusMark } from './RunStatus';

export function TaskDirectory({ runs, selected, select }: {
  runs: RunSummary[]; selected: string; select: (id: string) => void;
}) {
  const [query, setQuery] = useState('');
  const [attention, setAttention] = useState(false);
  const [open, setOpen] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const needle = query.trim().toLocaleLowerCase();
  const visible = runs.filter(run => (!attention || ['failed', 'attention'].includes(run.status))
    && `${run.name} ${run.recordId} ${run.statusLabel}`.toLocaleLowerCase().includes(needle));
  const reset = () => { setQuery(''); setAttention(false); searchRef.current?.focus(); };
  return <aside className="run-directory" aria-label="任务目录">
    <button ref={toggleRef} className="run-directory-toggle" aria-expanded={open} aria-controls="run-directory-content"
      onClick={() => setOpen(!open)}><span>选择任务</span><ChevronDown size={18} aria-hidden="true" /></button>
    <div id="run-directory-content" className="run-directory-content" data-open={open}>
      <header className="run-directory-heading"><h2>任务</h2><span>{runs.length}</span></header>
      <div className="run-search"><Search size={16} aria-hidden="true" />
        <input ref={searchRef} className="input" aria-label="搜索任务" placeholder="搜索任务" value={query} onChange={e => setQuery(e.target.value)} />
        {query && <Button variant="ghost" className="icon-button" aria-label="清空搜索" onClick={() => { setQuery(''); searchRef.current?.focus(); }}><X size={16} /></Button>}
      </div>
      <div className="run-directory-filters" aria-label="任务筛选">
        <Button variant="ghost" aria-pressed={!attention} onClick={() => setAttention(false)}>全部</Button>
        <Button variant="ghost" aria-pressed={attention} onClick={() => setAttention(true)}>需关注</Button>
      </div>
      <ul className="run-task-list" aria-label="运行任务">
        {visible.map(run => <li key={run.id}><Button variant="ghost" className="run-task-entry"
          aria-label={`选择任务：${run.name}`} aria-pressed={run.id === selected} title={run.name}
          onClick={() => { select(run.id); if (open) { setOpen(false); toggleRef.current?.focus(); } }}>
          <span className="run-task-name">{runLabel(run)}</span><StatusMark status={run.status} size={16} />
          <span className="run-task-id">{run.recordId}</span><span className="run-task-state">{run.statusLabel}</span>
        </Button></li>)}
      </ul>
      {!visible.length && runs.length > 0 && <div className="run-directory-empty"><p>没有匹配的任务</p><Button variant="ghost" onClick={reset}>清除筛选</Button></div>}
    </div>
  </aside>;
}
