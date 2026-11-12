/** 节点编辑值；已保存的认证只以布尔状态返回，认证输入只留在未保存草稿中。 */
export interface ProxyNodeDraft {
  name: string; original_name?: string; client_id?: string;
  source?: 'shadowrocket'; source_id?: string; label?: string;
  scheme?: string; host?: string; port?: number; enabled: boolean; authenticated?: boolean;
  auth?: { username: string; password: string }; clear_auth?: boolean;
}
export function proxyLabel(node: ProxyNodeDraft) { return node.label ? `${node.label} · ${node.name.slice(-6)}` : node.name; }
export interface ProxyDraft extends Record<string, unknown> {
  nodes: ProxyNodeDraft[]; selected: Record<string, string>; auto_failover: boolean;
}
export function proxyPayload(value: ProxyDraft): ProxyDraft {
  return { ...value, nodes: value.nodes.map(raw => { const node = { ...raw }; delete node.client_id; return node; }) };
}
export function proxySummary(value: ProxyDraft): string {
  const name = value.selected.default || 'system';
  const chosen = name === 'system' ? '跟随系统网络' : name === 'direct' ? '直接连接' : name;
  const nodes = value.nodes.map(node => `${proxyLabel(node)} · ${node.source ? 'Soota 独立连接' : `${node.scheme?.toUpperCase()} ${node.host}:${node.port}`}`
    + (node.enabled ? '' : ' · 已停用') + (node.clear_auth ? ' · 清除认证' : node.auth ? ' · 更新认证' : ''));
  const platforms = Object.entries(value.selected).filter(([key]) => key !== 'default')
    .map(([key, node]) => `${key === 'youtube' ? 'YouTube' : key === 'bilibili' ? 'B 站' : key}：${node}`);
  return [`${value.auto_failover ? '自动切换' : '手动选择'} · ${chosen} · ${value.nodes.length} 个节点`, ...nodes, ...platforms].join('\n');
}
