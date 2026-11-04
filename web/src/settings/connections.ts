/**
 * [INPUT]: 本机配置快照与未保存草稿。
 * [OUTPUT]: 连接图的服务目录、实际启用状态及对应字段。
 * [POS]: 只投影已有配置，不推断登录、余额或网络连通性。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import type { Snapshot } from './api';
import type { SettingsStore } from './use-settings';

export const providers = [
  { id: 'yt-dlp', key: 'yt-dlp', group: '来源选择', purpose: '获取视频、音频与字幕。' },
  { id: 'OpenCLI', key: 'opencli', group: 'OpenCLI', purpose: '通过本机浏览器会话采集内容。' },
  { id: 'OpenCLI MCP', key: 'opencli-mcp', group: 'OpenCLI MCP', enabledKey: 'soota.opencli_mcp.enabled', purpose: '通过 MCP 入口使用 OpenCLI。' },
  { id: 'TikHub', key: 'tikhub', group: 'TikHub', purpose: '通过 TikHub 获取平台内容。' },
  { id: 'Monid', key: 'monid', group: 'Monid', enabledKey: 'soota.monid.enabled', purpose: '通过 Monid 获取平台内容。' },
  { id: 'Treg', key: 'treg', group: 'Treg', enabledKey: 'soota.treg.enabled', purpose: '通过 Treg 获取内容与字幕。' },
  { id: 'Weir', key: 'weir', group: 'Weir', enabledKey: 'soota.weir.enabled', purpose: '按积分与费用设置采集内容。' },
] as const;
export type Provider = typeof providers[number];
export type ServiceId = typeof providers[number]['id'] | 'Cubox' | '幕布';
export const isProviderSwitch = (field: { key: string }) => providers.some(provider => 'enabledKey' in provider && provider.enabledKey === field.key);
export interface ConnectionState { enabled: boolean; caption: string }
export function localTool(data: Snapshot, name: string) {
  return data.tools.find(tool => tool.name === name)?.available === true;
}
export function connectionStates(store: SettingsStore): Record<ServiceId, ConnectionState> {
  const disabled = store.draft['soota.routing.disabled_providers'];
  const states = Object.fromEntries(providers.map(provider => {
    const switchValue = 'enabledKey' in provider ? store.draft[provider.enabledKey] : true;
    const known = Array.isArray(disabled) && typeof switchValue === 'boolean';
    const stopped = Array.isArray(disabled) && disabled.includes(provider.key);
    const enabled = known && !stopped && switchValue === true;
    return [provider.id, { enabled, caption: !known ? '配置未读取' : stopped ? '已停用' : !switchValue ? '未启用' : 'enabledKey' in provider ? '已启用' : '未停用' }];
  }));
  for (const name of ['Cubox', '幕布']) {
    const enabled = !!store.data && localTool(store.data, `${name} CLI`);
    states[name] = { enabled, caption: enabled ? '入口可用' : '未找到入口' };
  }
  return states as Record<ServiceId, ConnectionState>;
}
