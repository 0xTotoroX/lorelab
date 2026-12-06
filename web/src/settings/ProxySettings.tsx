/**
 * [INPUT]: 私有代理的脱敏快照和统一设置草稿。
 * [OUTPUT]: 手动/自动模式、按名称标识的默认与平台节点、节点及认证编辑。
 * [POS]: 采集与费用中的代理出口；读取本机节点并共用设置保存。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useId } from 'react';
import { ChevronDown, Plus, Trash2 } from 'lucide-react';
import { Button, Input, SelectField, SwitchField } from '../components/ui';
import type { SettingsStore } from './use-settings';
import type { ProxyDraft, ProxyNodeDraft } from './proxy-model';
import { proxyLabel } from './proxy-model';
import { ProxySourcePicker } from './ProxySourcePicker';

const protocols: Record<string, string> = { http: 'HTTP', https: 'HTTPS', socks5: 'SOCKS5', socks5h: 'SOCKS5（远端 DNS）' };
function Labeled({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="proxy-field"><span>{label}</span>{children}</div>;
}
export function ProxySettings({ store }: { store: SettingsStore }) {
  const id = useId();
  const field = store.data?.fields.find(row => row.key === 'proxy');
  const value = store.draft.proxy as ProxyDraft | undefined;
  if (!field || !value) return null;
  const disabled = store.busy || !!field.locked;
  const update = (next: ProxyDraft) => store.update('proxy', next);
  const edit = (index: number, change: Partial<ProxyNodeDraft>) => {
    const before = value.nodes[index];
    const selected = { ...value.selected };
    if (change.name !== undefined) for (const platform of Object.keys(selected)) {
      if (selected[platform] === before.name) selected[platform] = change.name;
    }
    update({ ...value, selected, nodes: value.nodes.map((node, n) => n === index ? { ...node, ...change } : node) });
  };
  const choices = new Map([['system', '跟随系统网络'], ['direct', '直接连接']]);
  for (const node of value.nodes) if (node.enabled && node.name) choices.set(node.name, proxyLabel(node));
  const counts = new Map<string, number>();
  for (const label of choices.values()) counts.set(label, (counts.get(label) || 0) + 1);
  const nodes = Array.from(choices, ([value, label]) => ({
    value, label: counts.get(label) === 1 ? label : `${label}（${value}）`,
  }));
  const primary = value.nodes.find(n => n.name === value.selected.default);
  const backupCount = value.nodes.filter(n => n.enabled && (!primary?.source || n.source)).length;
  const select = (platform: string, inherit = false) => {
    const options = inherit ? [{ value: ':inherit', label: '跟随默认节点' }, ...nodes] : nodes;
    return <SelectField label={platform === 'default' ? '默认节点' : platform === 'youtube' ? 'YouTube 节点' : 'B 站节点'}
      value={value.selected[platform] || (inherit ? ':inherit' : 'system')} options={options} disabled={disabled}
      onChange={key => {
        const selected = { ...value.selected };
        if (key === ':inherit') delete selected[platform]; else selected[platform] = key;
        update({ ...value, selected }); }} />;
  };
  const authChange = (index: number, key: 'username' | 'password', text: string) => {
    const node = value.nodes[index];
    const auth = { username: node.auth?.username || '', password: node.auth?.password || '', [key]: text };
    edit(index, { auth: auth.username || auth.password ? auth : undefined, clear_auth: false });
  };
  return <div className="proxy-settings">
    <p className="control-help">用于 yt-dlp 采集与下载；浏览器和第三方服务沿用各自的网络。</p>
    {field.locked && <p className="field-error" role="status">{field.locked}；下方显示已保存的设置。</p>}
    <div className="form-row"><div className="form-label"><strong>切换方式</strong></div><div className="form-control">
      <SelectField label="代理切换方式" value={value.auto_failover ? '自动切换' : '手动选择'} options={['手动选择', '自动切换']}
        disabled={disabled} onChange={mode => update({ ...value, auto_failover: mode === '自动切换' })} />
    </div></div>
    <div className="form-row"><div className="form-label"><strong>默认节点</strong></div><div className="form-control">{select('default')}</div></div>
    {primary?.source && <p className="control-help">Soota 独立使用此节点，不改变其他应用当前使用的节点。</p>}
    {value.auto_failover && <p className={backupCount < 2 ? 'proxy-notice' : 'control-help'} role="status">
      {backupCount < 2 ? '自动切换已开启，请再添加一个不同出口的备用节点。'
        : primary?.source ? '出口限流或连接失败时，在已启用的独立节点之间切换。'
        : '出口限流或代理连接失败时，按列表顺序尝试其他已启用节点。'}</p>}
    <div className="proxy-nodes">
      {value.nodes.map((node, index) => {
        const selected = Object.values(value.selected).includes(node.name);
        return <details className="proxy-node" key={node.original_name || node.client_id || index} open={node.original_name ? undefined : true}>
          <summary><div><strong>{proxyLabel(node) || '新节点'}</strong><span>{node.source ? '本机节点 · Soota 独立连接' : node.host ? `${protocols[node.scheme || ''] || node.scheme} · ${node.host}:${node.port || ''}` : '填写代理地址'}</span></div><span>编辑<ChevronDown size={16} /></span></summary>
          <div className="proxy-node-editor">
            <div className="proxy-node-actions"><div className="proxy-node-enabled"><span>启用</span><SwitchField label={`启用节点 ${node.name}`} checked={node.enabled} disabled={disabled || selected}
              onChange={enabled => edit(index, { enabled })} /></div>
              <Button variant="ghost" disabled={disabled || selected} title={selected ? '先选择其他节点，再停用或移除' : undefined}
                onClick={() => update({ ...value, nodes: value.nodes.filter((_, n) => n !== index) })}><Trash2 size={16} />移除</Button></div>
            {selected && <p className="control-help">此节点已被选中；切换到其他节点后可停用或移除。</p>}
            {node.source ? <p className="control-help">参数在代理软件中管理，Soota 每次连接时读取最新值。</p> : <><div className="proxy-editor-grid">
              <Labeled label="节点名称"><Input aria-label={`节点 ${index + 1} 名称`} disabled={disabled} value={node.name} onChange={e => edit(index, { name: e.target.value })} /></Labeled>
              <Labeled label="代理类型"><SelectField label={`节点 ${index + 1} 代理类型`} value={protocols[node.scheme || 'http']} options={Object.values(protocols)} disabled={disabled}
                onChange={label => edit(index, { scheme: Object.keys(protocols).find(key => protocols[key] === label)! })} /></Labeled>
              <Labeled label="主机"><Input aria-label={`节点 ${index + 1} 主机`} disabled={disabled} value={node.host} placeholder="IP 地址或域名" onChange={e => edit(index, { host: e.target.value })} /></Labeled>
              <Labeled label="端口"><Input aria-label={`节点 ${index + 1} 端口`} disabled={disabled} type="number" min={1} max={65535} value={node.port || ''}
                onChange={e => edit(index, { port: Number(e.target.value) })} /></Labeled>
            </div>
            <details className="proxy-auth"><summary>账号认证（可选）{node.authenticated ? ' · 已保存' : ''}</summary>
              {node.authenticated && <p className="control-help">留空保留原认证；更改时重新填写账号和密码。</p>}
              <div className="proxy-editor-grid">
                <Labeled label="账号"><Input aria-label={`节点 ${index + 1} 账号`} autoComplete="off" disabled={disabled || node.clear_auth} value={node.auth?.username || ''} onChange={e => authChange(index, 'username', e.target.value)} /></Labeled>
                <Labeled label="密码"><Input aria-label={`节点 ${index + 1} 密码`} type="password" autoComplete="new-password" disabled={disabled || node.clear_auth} value={node.auth?.password || ''} onChange={e => authChange(index, 'password', e.target.value)} /></Labeled>
              </div>
              {node.authenticated && <label className="proxy-clear-auth" htmlFor={`${id}-${index}-clear`}><input id={`${id}-${index}-clear`} type="checkbox" disabled={disabled} checked={!!node.clear_auth}
                onChange={e => edit(index, { clear_auth: e.target.checked, auth: undefined })} />清除已保存认证</label>}
            </details></>}
          </div>
        </details>;
      })}
      {!value.nodes.length && <p className="settings-empty">尚未添加代理节点。</p>}
    </div>
    <Button variant="outline" disabled={disabled} onClick={() => {
      let n = 1; while (value.nodes.some(node => node.name === `node-${n}`)) n++;
      update({ ...value, nodes: [...value.nodes, { name: `node-${n}`, client_id: crypto.randomUUID(), scheme: 'http', host: '', port: 0, enabled: true, authenticated: false }] });
    }}><Plus size={16} />添加节点</Button>
    <ProxySourcePicker disabled={disabled} nodes={value.nodes} onAdd={nodes => update({ ...value, nodes: [...value.nodes, ...nodes] })} />
    <details className="proxy-platforms"><summary>按平台选择节点</summary>
      <div className="proxy-editor-grid"><Labeled label="YouTube">{select('youtube', true)}</Labeled><Labeled label="B 站">{select('bilibili', true)}</Labeled></div>
    </details>
  </div>;
}
