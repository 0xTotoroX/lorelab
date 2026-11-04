/**
 * [INPUT]: 共享配置、连接关系、运行观测与诊断。
 * [OUTPUT]: 统一顶部导航；配置分组与运行工作区共用外壳、主题和草稿保护。
 * [POS]: 唯一 GUI 入口；配置为内存示例，运行记录来自本机只读 API。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowRight, Check, Circle, FileDiff, RotateCcw, Save } from 'lucide-react';
import { Button, Modal, Segments, SwitchField } from '../components/ui';
import { Capture, Storage } from './ConfigSections';
import { FlowMap } from './FlowMap';
import { DiagnosticWorkspace } from './DiagnosticWorkspace';
import { WorkspaceNavigation } from './WorkspaceNavigation';
import { RunMonitor } from './runs/RunMonitor';
import { useRuns } from './runs/use-runs';
import { ConnectionBadge, Services } from './Services';
import { categories, serviceDefinitions, type Category, type Change, type ServiceId } from './model';
import { useSettings, type SettingsStore } from './use-settings';

type Destination = { category: Category; service?: ServiceId };
function Changes({ changes }: { changes: Change[] }) {
  return <div className="changes-list" data-od-id="configuration-diff">{changes.map(c =>
    <div className="change-row" key={c.key}><strong>{c.label}</strong><div>
      <span className="change-before">{c.before}</span><ArrowRight size={14} aria-label="改为" />
      <span className="change-after">{c.after}</span>
    </div></div>)}</div>;
}
function SaveBar({ store, review }: { store: SettingsStore; review: () => void }) {
  return <footer className={'save-bar' + (store.changes.length ? ' has-changes' : '')} data-od-id="save-bar">
    <div className={'save-status ' + (Object.keys(store.errors).length ? 'text-error' : '')} role="status">
      {store.changes.length ? <Circle size={8} fill="currentColor" /> : <Check size={15} />}
      <div><strong>{store.saveMessage || (store.changes.length ? store.changes.length + ' 项未保存修改' : '配置已保存')}</strong></div>
    </div>
    <div className="save-actions">
      <Button variant="ghost" disabled={!store.changes.length} onClick={store.undo}><RotateCcw size={15} />撤销</Button>
      <Button variant="outline" disabled={!store.changes.length} onClick={review}><FileDiff size={15} />查看修改</Button>
      <Button variant="primary" disabled={!store.changes.length} onClick={store.save}><Save size={15} />保存配置</Button>
    </div>
  </footer>;
}

export function SettingsApp({ initialPage = 'services', initialDiagnosticView = 'diagnostics' }: { initialPage?: Category; initialDiagnosticView?: 'runs' | 'diagnostics' } = {}) {
  const store = useSettings();
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  const [category, setCategory] = useState<Category>(() => {
    const page = new URLSearchParams(window.location.search).get('page');
    return categories.some(c => c.id === page) ? page as Category : initialPage;
  });
  const [serviceView, setServiceView] = useState(() => new URLSearchParams(window.location.search).get('view') === 'overview' ? 'overview' : 'settings');
  const [diagnosticView, setDiagnosticView] = useState(() => {
    const view = new URLSearchParams(window.location.search).get('view');
    return view === 'runs' || view === 'diagnostics' ? view : initialDiagnosticView;
  });
  const isRunView = category === 'diagnostics' && diagnosticView === 'runs';
  const runs = useRuns(isRunView);
  const [selected, setSelected] = useState<ServiceId>('yt-dlp');
  const [expanded, setExpanded] = useState(() => new URLSearchParams(window.location.search).get('view') !== 'overview');
  const [flowPaused, setFlowPaused] = useState(false);
  const [selectedJob, setSelectedJob] = useState('TASK-102');
  const [modal, setModal] = useState<'changes' | 'unsaved' | null>(null);
  const [pending, setPending] = useState<Destination | null>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const focusEditor = useRef(false);
  const content = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    document.documentElement.dataset.design = 'flow';
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#19181e' : '#fdfcfe');
  }, [theme]);
  useEffect(() => {
    if (focusEditor.current && serviceView === 'settings' && category === 'services') {
      focusEditor.current = false;
      content.current?.querySelector<HTMLInputElement>('.inline-editor input:not([readonly]), .service-workspace-editor input:not([readonly])')?.focus();
    }
  }, [serviceView, category, selected, expanded]);
  const current = categories.find(c => c.id === category)!;
  const selectedDefinition = serviceDefinitions.find(d => d.id === selected)!;
  const open = (name: typeof modal) => {
    returnFocus.current = document.activeElement as HTMLElement;
    // 先移出即将被弹层隐藏的背景；关闭后仍归还到已记录的触发器。
    returnFocus.current?.blur();
    setModal(name);
  };
  const close = () => setModal(null);
  const editService = (id: ServiceId) => {
    focusEditor.current = true; setSelected(id); setExpanded(true); setServiceView('settings');
  };
  const arrive = (next: Destination) => {
    setCategory(next.category);
    if (next.service) editService(next.service);
    content.current?.scrollTo({ top: 0 });
  };
  const navigate = (next: Category, service?: ServiceId) => {
    if (next === category) { if (service) editService(service); return; }
    const destination = { category: next, service };
    if (store.changes.length) { setPending(destination); open('unsaved'); } else arrive(destination);
  };
  const finishNavigation = () => { if (pending) arrive(pending); setPending(null); close(); };
  const configure = (id: ServiceId) => {
    setExpanded(selected === id ? !expanded : true); setSelected(id);
  };
  return <div className={'settings-preview style-unified layout-original page-' + category + (isRunView ? ' is-run-view' : '')} data-od-id="settings-preview">
    <div className="configuration-app">
      <WorkspaceNavigation category={category} navigate={navigate} theme={theme} toggleTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')} />
      <div className="app-content">
        <main className="settings-scroll" ref={content} data-od-id="configuration-content">
          <div className="content-width">
            <header className="page-heading"><h1>{current.label}</h1>
              {category === 'services' && <Segments className="page-view-switch" label="连接视图" value={serviceView} onChange={setServiceView}
                items={[{ value: 'overview', label: '连接概览' }, { value: 'settings', label: '服务配置' }]} />}
              {category === 'diagnostics' && <Segments className="page-view-switch" label="诊断视图" value={diagnosticView} onChange={value => setDiagnosticView(value === 'runs' ? 'runs' : 'diagnostics')}
                items={[{value:'runs',label:'运行观测'},{value:'diagnostics',label:'组件诊断'}]} />}
              <span className="simulation-label">{category === 'diagnostics' && diagnosticView === 'runs' ? '只读' : '示例数据'}</span>
            </header>
            {category === 'services' && <>
              {serviceView === 'overview' ? <div className="connection-overview">
                <FlowMap theme={theme} store={store} selected={selected} select={setSelected} navigate={navigate} paused={flowPaused} setPaused={setFlowPaused} />
                <section className="selected-connection" aria-label="所选连接">
                  <div className="connection-identity"><h2>{selected}</h2><p>{selectedDefinition.detail}</p></div>
                  <div className="connection-summary"><ConnectionBadge connection={store.connections[selected]} />
                    {store.connections[selected].state !== '就绪' && <p role="status">{store.connections[selected].message}</p>}</div>
                  <div className="connection-actions"><label className="enable-label"><SwitchField label={'启用 ' + selected} checked={store.draft.services[selected].enabled}
                    onChange={enabled => store.updateService(selected, { enabled })} /><span>{store.draft.services[selected].enabled ? '已启用' : '未启用'}</span></label>
                    <Button variant="outline" onClick={() => editService(selected)}>配置参数<ArrowRight size={16} /></Button></div>
                </section>
              </div> : <Services store={store} selected={selected} expanded={expanded} configure={configure} />}
            </>}
            {category === 'capture' && <Capture store={store} />}
            {category === 'storage' && <Storage store={store} />}
            {category === 'diagnostics' && (diagnosticView === 'runs' ? <RunMonitor store={runs} /> : <DiagnosticWorkspace store={store} selectedService={selected} selectService={setSelected}
              selectedJob={selectedJob} selectJob={setSelectedJob} configure={id => navigate('services', id)} />)}
          </div>
        </main>
        {(category !== 'diagnostics' || store.changes.length > 0) && <SaveBar store={store} review={() => open('changes')} />}
      </div>
    </div>
    <Modal open={modal === 'changes'} close={close} title="查看修改" description="对比上次保存与当前草稿。" returnFocus={returnFocus.current}>
      <Changes changes={store.changes} />
      {Object.keys(store.errors).length > 0 && <p className="field-error" role="alert">{Object.values(store.errors)[0]}</p>}
      <div className="dialog-actions"><Button variant="ghost" onClick={close}>继续编辑</Button>
        <Button variant="primary" disabled={!store.changes.length} onClick={() => { if (store.save()) close(); }}>保存配置</Button></div>
    </Modal>
    <Modal open={modal === 'unsaved'} close={() => { setPending(null); close(); }} title="还有未保存的修改"
      description={'切换到「' + (categories.find(c => c.id === pending?.category)?.label || '') + '」前，请处理当前 ' + store.changes.length + ' 项修改。'} returnFocus={returnFocus.current}>
      <p className="unsaved-copy">可以继续编辑、放弃修改，或保存后切换。</p>
      {Object.keys(store.errors).length > 0 && <p className="field-error" role="alert">{Object.values(store.errors)[0]}</p>}
      <div className="dialog-actions"><Button variant="ghost" onClick={() => { setPending(null); close(); }}>继续编辑</Button>
        <Button variant="outline" onClick={() => { store.undo(); finishNavigation(); }}>放弃修改</Button>
        <Button variant="primary" onClick={() => { if (store.save()) finishNavigation(); }}>保存后切换</Button></div>
    </Modal>
  </div>;
}
