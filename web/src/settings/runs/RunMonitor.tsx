/**
 * [INPUT]: 真实只读任务、步骤与原始执行记录。
 * [OUTPUT]: 任务选择、连线流程与记录联动；按需详情，不提供脚本操作。
 * [POS]: 正式运行观测页面；原版设计 Demo 保留在独立历史分支。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useRef, useState } from 'react';
import { Activity, ChevronDown, RefreshCw, X } from 'lucide-react';
import { Button, SelectField, SwitchField } from '../../components/ui';
import { currentStep, formatTime, type RunDetail } from './model';
import { RunPipeline, StatusMark } from './RunPipeline';
import type { RunStore } from './use-runs';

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
    <section className="run-section" aria-labelledby="run-flow-heading">
      <div className="run-section-heading"><h2 id="run-flow-heading">运行流程</h2>
        {!follow && <Button variant="ghost" onClick={() => { setFollow(true); setDetailsOpen(false); setEventId(null); }}><Activity size={16} />跟随状态</Button>}
      </div>
      <div ref={flowRef}>
        <RunPipeline task={task} selectedId={selected?.id ?? ''} detailsOpen={detailsOpen} onChoose={id => {
          setDetailsOpen(!(detailsOpen && selected?.id === id)); setSelectedId(id); setFollow(false); setEventId(null);
        }} />
      </div>
      {detailsOpen && selected && <section id="run-step-details" className="inline-editor run-details" aria-label={`${selected.name}详情`}>
        <header><h3>{selected.name}</h3><span className="run-status"><StatusMark status={selected.status} />{selected.statusLabel}</span>
          <Button variant="ghost" className="icon-button" aria-label="收起节点详情" onClick={() => { setDetailsOpen(false); flowRef.current?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus(); }}><X size={16} /></Button>
        </header>
        <dl><div><dt>记录</dt><dd>{selected.counts.map(count => `${count.label} ${count.count}`).join(' · ')}</dd></div>
          {selected.providers.length > 0 && <div><dt>执行器</dt><dd>{selected.providers.join('、')}</dd></div>}
          {selected.artifacts.length > 0 && <div><dt>记录产物</dt><dd>{selected.artifacts.join('、')}
            {selected.artifactCount > selected.artifacts.length && ` 等 ${selected.artifactCount} 个名称`}</dd></div>}
        </dl>
      </section>}
    </section>
    <section className="run-section" aria-labelledby="run-logs-heading">
      <div className="run-section-heading"><h2 id="run-logs-heading">执行记录</h2>
        <label className="run-log-controls"><span>仅看所选步骤</span><SwitchField label="仅看所选步骤" checked={onlyStep} onChange={setOnlyStep} /></label>
      </div>
      <div className="run-logs">{events.length ? <ul>{events.map(event => <li key={event.id}
        className={`${event.step === selected?.id ? 'related-event' : ''} ${eventId === event.id ? 'selected-event' : ''}`}>
        <button className="run-event" aria-label={`查看记录：${event.message}`} aria-expanded={eventId === event.id}
          aria-controls={eventId === event.id ? `run-event-${encodeURIComponent(event.id)}` : undefined}
          onClick={() => { setEventId(eventId === event.id ? null : event.id); if (event.step) setSelectedId(event.step); setFollow(false); setDetailsOpen(false); }}>
          <StatusMark status={event.status} size={18} /><span>{event.message}</span><ChevronDown size={16} />
        </button>
        {eventId === event.id && <p id={`run-event-${encodeURIComponent(event.id)}`} className="run-event-detail">{event.detail || '该记录没有附加信息。'}</p>}
      </li>)}</ul> : <p className="run-empty">此步骤没有执行记录</p>}</div>
      {task.eventCount > task.events.length && <p className="run-empty">显示 {task.events.length} / {task.eventCount} 条记录，错误优先。</p>}
    </section>
    <details className="run-provenance"><summary>记录来源</summary><p>{task.recordPath}</p>
      <p>这里显示脚本保存的步骤、错误和警告，不是完整的逐行日志历史。状态时间为记录更新时间，不代表进程仍在运行。</p>
      <p>连线表示同一输入在脚本中的流程衔接，不是执行时间线。产物名称来自步骤记录，未验证文件是否仍存在。</p>
    </details>
  </div>;
}
export function RunMonitor({ store }: { store: RunStore }) {
  const { task, runs, loaded, error, unreadable } = store;
  return <div className="run-workspace">
    <div className="run-summary">
      <div className="run-task-heading">{runs.length > 0 && <SelectField label="选择任务"
        className="run-task-picker" value={runs.find(run => run.id === store.taskId)?.name ?? task?.name ?? ''} options={runs.map(run => run.name)}
        onChange={name => { const found = runs.find(run => run.name === name); if (found) store.select(found.id); }} />}
        {task && <span className={`run-status is-${task.status}`}><StatusMark status={task.status} />{task.statusLabel}</span>}
      </div>
      <Button variant="ghost" onClick={store.reload}><RefreshCw size={16} />刷新</Button>
    </div>
    {error && <p className="run-connection-error" role="alert">{error}{task ? ' 当前保留上次读取的记录。' : ''}</p>}
    {unreadable > 0 && <p className="run-connection-error" role="status">{unreadable} 条记录暂时无法读取。</p>}
    {task ? <><p className="run-updated">{task.itemCount > 0 ? `${task.itemCount} 项 · ` : ''}更新于 {formatTime(task.updatedAt)}</p><Records key={task.id} task={task} /></>
      : !error && <p className="run-empty" role="status">{loaded && runs.length === 0 ? '还没有运行记录' : '正在读取运行记录…'}</p>}
  </div>;
}
