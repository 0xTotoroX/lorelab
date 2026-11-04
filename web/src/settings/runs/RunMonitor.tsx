/**
 * [INPUT]: 本机只读记录、共享主题与基础控件。
 * [OUTPUT]: 任务目录、流程画布与联动日志；详情原地展开。
 * [POS]: 正式运行观测工作台，与配置页共用导航和设计变量。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useRef, useState } from 'react';
import { Activity, Braces, ChevronDown, FileText, FolderOutput, Images, Link2, RefreshCw, ScanText, Terminal, Video, Workflow, X } from 'lucide-react';
import { Button, SwitchField } from '../../components/ui';
import { currentStep, formatTime, runLabel, type RunDetail } from './model';
import { StatusMark } from './RunStatus';
import { TaskDirectory } from './TaskDirectory';
import type { RunStore } from './use-runs';

function StepIcon({ id }: { id: string }) {
  const Icon = id === 'inputs' ? Link2 : id === 'media' ? Video : id === 'images' ? Images
    : ['native', 'data'].includes(id) ? Braces : id.startsWith('analysis') ? ScanText
    : ['export', 'article', 'mubu'].includes(id) ? FolderOutput : FileText;
  return <Icon size={24} strokeWidth={1.5} aria-hidden="true" />;
}
function Records({ task }: { task: RunDetail }) {
  const [selectedId, setSelectedId] = useState(currentStep(task));
  const [follow, setFollow] = useState(true);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [onlyStep, setOnlyStep] = useState(false);
  const [eventId, setEventId] = useState<string | null>(null);
  const flowRef = useRef<HTMLDivElement>(null);
  const active = currentStep(task);
  const selected = task.steps.find(step => step.id === selectedId) ?? task.steps[0];
  useEffect(() => { if (follow) setSelectedId(active); }, [active, follow]);
  const events = onlyStep ? task.events.filter(event => event.step === selected?.id) : task.events;
  return <div className="run-groups">
    <section className="run-canvas" aria-labelledby="run-flow-heading">
      <div className="run-section-heading"><h2 id="run-flow-heading"><Workflow size={18} aria-hidden="true" />运行流程</h2>
        <Button variant="ghost" className="run-follow" aria-pressed={follow}
          onClick={() => { setFollow(!follow); setDetailsOpen(false); setEventId(null); }}><Activity size={16} />跟随状态</Button>
      </div>
      <div ref={flowRef} className="run-pipeline" aria-label="已记录的运行步骤">
        {task.steps.map(step => <Button key={step.id} variant="ghost"
          className={`run-step ${selected?.id === step.id ? 'selected' : ''}`}
          onClick={() => { setDetailsOpen(!(detailsOpen && selected?.id === step.id)); setSelectedId(step.id); setFollow(false); setEventId(null); }}
          aria-pressed={selected?.id === step.id} aria-expanded={detailsOpen && selected?.id === step.id}
          aria-controls={detailsOpen && selected?.id === step.id ? 'run-step-details' : undefined}
          aria-label={`${step.name}，${step.statusLabel}`}>
          <span className="run-step-symbol"><StepIcon id={step.id} /><StatusMark status={step.status} size={16} /></span>
          <span className="run-step-name">{step.name}</span><span className="run-step-state">{step.statusLabel}</span>
        </Button>)}
      </div>
      {detailsOpen && selected && <section id="run-step-details" className="run-details" aria-label={`${selected.name}详情`}>
        <header><h3>{selected.name}</h3><span className="run-status"><StatusMark status={selected.status} />{selected.statusLabel}</span>
          <Button variant="ghost" className="icon-button" aria-label="收起节点详情" onClick={() => { setDetailsOpen(false); flowRef.current?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus(); }}><X size={16} /></Button>
        </header>
        <dl><div><dt>记录</dt><dd>{selected.counts.map(count => `${count.label} ${count.count}`).join(' · ')}</dd></div>
          {selected.providers.length > 0 && <div><dt>执行器</dt><dd>{selected.providers.join('、')}</dd></div>}
        </dl>
      </section>}
    </section>
    <section className="run-log-section" aria-labelledby="run-logs-heading">
      <div className="run-section-heading"><h2 id="run-logs-heading"><Terminal size={18} aria-hidden="true" />执行记录</h2>
        <label className="run-log-controls"><span>仅看所选步骤</span><SwitchField label="仅看所选步骤" checked={onlyStep} onChange={setOnlyStep} /></label>
      </div>
      <div className="run-logs">{events.length ? <ul>{events.map(event => {
        const step = task.steps.find(item => item.id === event.step);
        const message = step && event.message === `${step.name}：${step.statusLabel}` ? step.statusLabel : event.message;
        return <li key={event.id} className={`${event.step === selected?.id ? 'related-event' : ''} ${eventId === event.id ? 'selected-event' : ''}`}>
          <button className="run-event" aria-label={`查看记录：${event.message}`} aria-expanded={eventId === event.id}
            aria-controls={eventId === event.id ? `run-event-${encodeURIComponent(event.id)}` : undefined}
            onClick={() => { setEventId(eventId === event.id ? null : event.id); if (event.step) setSelectedId(event.step); setFollow(false); setDetailsOpen(false); }}>
            <StatusMark status={event.status} size={17} /><span className="run-event-step">{step?.name ?? '任务'}</span>
            <span className="run-event-message">{message}</span><ChevronDown size={16} aria-hidden="true" />
          </button>
          {eventId === event.id && <p id={`run-event-${encodeURIComponent(event.id)}`} className="run-event-detail">{event.detail || '该记录没有附加信息。'}</p>}
        </li>;
      })}</ul> : <p className="run-empty">此步骤没有执行记录</p>}</div>
      {task.eventCount > task.events.length && <p className="run-empty">显示 {task.events.length} / {task.eventCount} 条记录，错误优先。</p>}
    </section>
    <details className="run-provenance"><summary>记录来源</summary><p>{task.recordPath}</p>
      <p>这里显示脚本保存的步骤、错误和警告，不是完整的逐行日志历史。状态时间为记录更新时间，不代表进程仍在运行。</p>
    </details>
  </div>;
}
export function RunMonitor({ store }: { store: RunStore }) {
  const { task, runs, loaded, error, unreadable } = store;
  return <div className="run-workspace">
    <TaskDirectory runs={runs} selected={store.taskId} select={store.select} />
    <div className="run-main">
      <header className="run-summary"><div className="run-task-heading">
        <h2>{task ? runLabel(task) : '运行记录'}</h2>
        {task && <span className={`run-status is-${task.status}`}><StatusMark status={task.status} />{task.statusLabel}</span>}
        {task && <p className="run-task-identity">{task.recordId}</p>}
      </div>
        <div className="run-summary-actions"><Button variant="ghost" onClick={store.reload}><RefreshCw size={16} />刷新</Button>
          {task && <time className="run-updated" dateTime={task.updatedAt} title="记录更新时间">{formatTime(task.updatedAt)}</time>}
        </div>
      </header>
      {error && <p className="run-connection-error" role="alert">{error}{task ? ' 当前保留上次读取的记录。' : ''}</p>}
      {unreadable > 0 && <p className="run-connection-error" role="status">{unreadable} 条记录暂时无法读取。</p>}
      {task ? <Records key={task.id} task={task} />
        : !error && <p className="run-empty run-loading" role="status">{loaded && runs.length === 0 ? '还没有运行记录' : '正在读取运行记录…'}</p>}
    </div>
  </div>;
}
