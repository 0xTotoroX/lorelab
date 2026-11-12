/**
 * [INPUT]: 本机真实设置与只读运行记录。
 * [OUTPUT]: 默认交互连接图、服务设置、文件与规则和运行观测；共享主题与草稿保护。
 * [POS]: 唯一 GUI 入口，不再使用配置示例或模拟诊断。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useLayoutEffect, useRef, useState } from 'react';
import { ArrowRight, Check, FileDiff, FolderCheck, RefreshCw, RotateCcw, Save } from 'lucide-react';
import { Button, Modal, Segments } from '../components/ui';
import { ConfigPage } from './ConfigSections';
import { ServiceOverview, type OverviewState } from './ServiceOverview';
import { WorkspaceSidebar } from './WorkspaceSidebar';
import { RunMonitor } from './runs/RunMonitor';
import { useRuns } from './runs/use-runs';
import { categories, type Category } from './model';
import { useSettings } from './use-settings';
import { proxySummary, type ProxyDraft } from './proxy-model';
const show = (value: unknown) => value && typeof value === 'object' && 'nodes' in value && 'selected' in value
  ? proxySummary(value as ProxyDraft)
  : typeof value === 'boolean' ? value ? '开启' : '关闭' : Array.isArray(value) ? value.join('、') || '无' : String(value ?? '') || '未设置';
export function SettingsApp({ initialPage = categories[0].id }: { initialPage?: Category } = {}) {
  const store = useSettings();
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  const [category, setCategory] = useState<Category>(() => {
    const page = new URLSearchParams(window.location.search).get('page');
    return categories.some(c => c.id === page) ? page as Category : initialPage;
  });
  const runs = useRuns(category === 'diagnostics');
  const [serviceView, setServiceView] = useState(() => new URLSearchParams(window.location.search).get('view') === 'settings' ? 'settings' : 'overview');
  const [overview, setOverview] = useState<OverviewState>({ selected: 'yt-dlp', expanded: false, paused: false });
  const [modal, setModal] = useState<'changes' | 'unsaved' | null>(null);
  const [pending, setPending] = useState<Category | null>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const content = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    document.documentElement.dataset.design = 'flow';
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#1c1c1c' : '#ffffff');
  }, [theme]);
  const open = (name: typeof modal) => { returnFocus.current = document.activeElement as HTMLElement; returnFocus.current?.blur(); setModal(name); };
  const arrive = (next: Category) => { setCategory(next); content.current?.scrollTo({ top: 0 }); };
  const navigate = (next: Category) => {
    if (next === category) return;
    if (store.changes.length) { setPending(next); open('unsaved'); } else arrive(next);
  };
  const finishNavigation = () => { if (pending) arrive(pending); setPending(null); setModal(null); };
  const current = categories.find(c => c.id === category)!;
  return <div className={'settings-preview style-unified layout-original page-' + category} data-od-id="settings-preview">
    <div className="configuration-app">
      <WorkspaceSidebar category={category} navigate={navigate} theme={theme} toggleTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')} />
      <div className="app-content"><main className="settings-scroll" ref={content} data-od-id="configuration-content"><div className="content-width">
        <header className="page-heading"><h1>{current.label}</h1><div className="settings-heading-actions"><span className="simulation-label">{category === 'diagnostics' ? '只读记录' : store.data ? '本机真实配置' : '等待连接'}</span>
          {category !== 'diagnostics' && <Button variant="ghost" disabled={store.busy} onClick={() => void store.reload()}><RefreshCw size={16} />重新读取</Button>}</div></header>
        {category !== 'diagnostics' && <>
          {store.error && <div className="settings-feedback error-feedback" role="alert"><strong>{store.error}</strong>{store.changes.length > 0 && <p>“重新读取”会保留你的修改；重新核对后再保存。</p>}</div>}
          {!store.data && !store.error && <p role="status">正在读取本机配置与文件位置…</p>}
          {category === 'services' && store.data && <div className="service-view-switch"><Segments label="连接视图" value={serviceView} onChange={setServiceView}
            items={[{ value: 'overview', label: '连接概览' }, { value: 'settings', label: '服务配置' }]} /></div>}
          {category === 'services' && serviceView === 'overview' ? <ServiceOverview theme={theme} store={store} navigate={navigate} state={overview} update={setOverview} /> : <ConfigPage page={category} store={store} />}
        </>}
        {category === 'diagnostics' && <RunMonitor store={runs} />}
      </div></main>
      {(category !== 'diagnostics' || store.changes.length > 0) && store.data && <footer className={'save-bar' + (store.changes.length ? ' has-changes' : '')}>
        <div className="save-status" role="status"><Check size={16} /><strong>{store.busy ? '正在处理…' : store.message || (store.changes.length ? `${store.changes.length} 项未保存修改` : '已读取本机配置')}</strong></div>
        <div className="save-actions"><Button variant="ghost" disabled={store.busy || !store.changes.length} onClick={store.undo}><RotateCcw size={15} />撤销</Button>
          {category === 'storage' && <Button variant="ghost" disabled={store.busy} onClick={() => void store.check()}><FolderCheck size={15} />检查设置</Button>}
          <Button variant="outline" disabled={store.busy || !store.changes.length} onClick={() => open('changes')}><FileDiff size={15} />查看修改</Button>
          <Button variant="primary" disabled={store.busy || !store.changes.length} onClick={() => void store.save()}><Save size={15} />保存配置</Button></div>
      </footer>}
      </div>
    </div>
    <Modal open={modal === 'changes'} close={() => setModal(null)} title="查看修改" description="比较当前本机配置和你的草稿。保存后用于后续任务，不搬动已有文件。" returnFocus={returnFocus.current}>
      <div className="changes-list">{store.changes.map(({ field, before, after }) => <div className="change-row" key={field.key}><strong>{field.label}</strong><div><span className="change-before">{show(before)}</span><ArrowRight size={14} aria-label="改为" /><span className="change-after">{show(after)}</span></div></div>)}</div>
      {store.error && <p role="alert" className="field-error">{store.error}</p>}
      <div className="dialog-actions"><Button variant="ghost" onClick={() => setModal(null)}>继续编辑</Button><Button variant="primary" disabled={store.busy || !store.changes.length} onClick={async () => { if (await store.save()) setModal(null); }}>保存配置</Button></div>
    </Modal>
    <Modal open={modal === 'unsaved'} close={() => { setPending(null); setModal(null); }} title="还有未保存的修改" description="切换页面前，处理当前草稿。" returnFocus={returnFocus.current}>
      {store.error && <p role="alert" className="field-error">{store.error}</p>}
      <div className="dialog-actions"><Button variant="ghost" disabled={store.busy} onClick={() => setModal(null)}>继续编辑</Button><Button variant="outline" disabled={store.busy} onClick={() => { store.undo(); finishNavigation(); }}>放弃修改</Button>
        <Button variant="primary" disabled={store.busy} onClick={async () => { if (await store.save()) finishNavigation(); }}>保存后切换</Button></div>
    </Modal>
  </div>;
}
