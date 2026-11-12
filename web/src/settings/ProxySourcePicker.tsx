/** 本机节点只读目录；只把用户勾选的来源引用加入统一设置草稿。 */
import { useState } from 'react';
import { Button, Input } from '../components/ui';
import { readProxyNodes, type ProxySourceCatalog } from './api';
import type { ProxyNodeDraft } from './proxy-model';

export function ProxySourcePicker({ disabled, nodes, onAdd }: {
  disabled: boolean; nodes: ProxyNodeDraft[]; onAdd: (nodes: ProxyNodeDraft[]) => void;
}) {
  const [catalog, setCatalog] = useState<ProxySourceCatalog>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [checked, setChecked] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const existing = new Set(nodes.map(n => n.source_id));
  const rows = catalog?.nodes.filter(n => `${n.label} ${n.protocol}`.toLowerCase().includes(query.toLowerCase())) || [];
  async function load() {
    setBusy(true); setError(''); setOpen(true);
    try { setCatalog(await readProxyNodes()); setChecked([]); }
    catch (e) { setError(e instanceof Error ? e.message : '读取节点失败。'); }
    finally { setBusy(false); }
  }
  return <div className="proxy-source">
    <Button variant="outline" disabled={disabled || busy} onClick={load}>{busy ? '正在读取节点…' : '读取本机代理软件节点'}</Button>
    {open && <div className="proxy-source-panel">
      <p className="control-help">从 Shadowrocket 读取，Soota 独立连接。勾选备用节点后可自动切换。</p>
      {error && <p role="alert" className="field-error">{error}</p>}
      {catalog && <>
        {!catalog.runtime_available && <p role="status" className="proxy-notice">尚未找到 sing-box，安装后才能独立连接这些节点。</p>}
        <Input aria-label="搜索本机节点" placeholder="搜索节点名称或协议" value={query} onChange={e => setQuery(e.target.value)} />
        <div className="proxy-source-list" aria-label="本机代理节点">
          {rows.map(node => <label className="proxy-source-row" key={node.id}>
            <input type="checkbox" disabled={disabled || !node.supported || existing.has(node.id) || !catalog.runtime_available}
              checked={existing.has(node.id) || checked.includes(node.id)} onChange={e => setChecked(previous => e.target.checked ? [...previous, node.id] : previous.filter(id => id !== node.id))} />
            <span><strong>{node.label}</strong><small>{node.protocol}{existing.has(node.id) ? ' · 已添加' : node.reason ? ` · ${node.reason}` : ''}</small></span>
          </label>)}
          {!rows.length && <p className="settings-empty">没有匹配的节点。</p>}
        </div>
        <p className="control-help">共 {catalog.nodes.length} 个节点；协议支持不代表节点已通过连通测试。</p>
        <div className="proxy-source-actions"><Button variant="outline" disabled={disabled || !checked.length || !catalog.runtime_available} onClick={() => {
          onAdd(catalog.nodes.filter(n => checked.includes(n.id) && !existing.has(n.id)).map(n => ({
            name: `sr-${n.id}`, source: 'shadowrocket', source_id: n.id, label: n.label, enabled: true,
          })));
          setChecked([]); setOpen(false);
        }}>加入所选节点{checked.length ? `（${checked.length}）` : ''}</Button>
          <Button variant="ghost" onClick={() => setOpen(false)}>收起</Button></div>
      </>}
    </div>}
  </div>;
}
