/**
 * [INPUT]: 真实配置草稿、选中的连接、主题与页面导航。
 * [OUTPUT]: 流光关系图和复用同一字段表单的选中服务编辑区。
 * [POS]: 连接概览入口；不另建配置、凭据或模拟测试状态。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { ChevronDown, ChevronUp } from 'lucide-react';
import { Button } from '../components/ui';
import { FormGroup, SettingsGroup, SourceSwitch } from './ConfigSections';
import { connectionStates, isProviderSwitch, providers, type ServiceId } from './connections';
import { FlowMap } from './FlowMap';
import { isVisibleSetting, type Category } from './model';
import type { SettingsStore } from './use-settings';

export interface OverviewState { selected: ServiceId; expanded: boolean; paused: boolean }
export function ServiceOverview({ store, theme, navigate, state, update }: {
  store: SettingsStore; theme: 'dark' | 'light'; navigate: (category: Category) => void;
  state: OverviewState; update: (value: OverviewState) => void;
}) {
  const { selected, expanded, paused } = state;
  if (!store.data) return null;
  const provider = providers.find(item => item.id === selected);
  const connection = connectionStates(store)[selected];
  const fields = store.data.fields.filter(field => isVisibleSetting(field) && !isProviderSwitch(field) &&
    (selected === '幕布' ? field.group === '幕布学习目标' : !!provider && selected !== 'yt-dlp' && field.group === provider.group));
  const purpose = provider?.purpose || (selected === 'Cubox' ? '读取收藏，并按明确授权交付或清理。' : '把学习大纲交付到指定文档。');
  return <div className="connection-overview">
    <FlowMap theme={theme} store={store} selected={selected} select={id => update({ ...state, selected: id, expanded: true })} navigate={navigate} paused={paused} setPaused={value => update({ ...state, paused: value })} />
    <section className="selected-connection" aria-label="选中连接">
      <div className="connection-identity"><h2>{selected}</h2><p>{purpose}</p></div>
      <div className="connection-summary"><span>{connection.caption}</span>{selected !== 'Cubox' && selected !== '幕布' && <p>账号与网络状态未检测</p>}</div>
      <div className="connection-actions"><Button variant="outline" aria-expanded={expanded} aria-controls="connection-settings" onClick={() => update({ ...state, expanded: !expanded })}>{expanded ? '收起配置' : '配置参数'}{expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</Button></div>
    </section>
    {expanded && <div id="connection-settings" className="configuration-groups real-config connection-settings">
      {provider && <FormGroup title="使用来源"><SourceSwitch provider={provider} store={store} /></FormGroup>}
      {fields.length > 0 && <SettingsGroup title={selected === '幕布' ? '学习目标' : '免费积分上限'} fields={fields} store={store} />}
      {(selected === 'Cubox' || selected === '幕布') && <div className="connection-account"><p>登录由对应 CLI 管理，可用以下命令查看账号状态。</p><code>{selected === 'Cubox' ? 'lorelab tool cubox -- auth status' : 'lorelab tool mubu -- --agent auth-status'}</code></div>}
    </div>}
  </div>;
}
