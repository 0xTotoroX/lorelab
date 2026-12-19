/**
 * [INPUT]: 本机设置白名单与文件位置。
 * [OUTPUT]: 真实设置读取、带版本检查的保存、只读检查、打开已登记位置和按保存结果区分的断线提示。
 * [POS]: 配置唯一网络入口；不调用外部服务、不执行任务。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import type { Category } from './model';
export type Value = string | number | boolean | null | string[] | Record<string, unknown>;
export interface SettingField {
  key: string; label: string; group: string; page: Category;
  kind: 'text' | 'path' | 'multiline' | 'select' | 'number' | 'boolean' | 'list' | 'json' | 'proxy';
  options: string[]; note: string; source: string; locked: string; value: Value;
}
export interface Location { key: string; label: string; path: string; purpose: string; exists: boolean; directory: boolean }
export interface Snapshot {
  version: number; revision: string; token: string; workspaceReady: boolean;
  fields: SettingField[]; locations: Location[];
  tools: { name: string; purpose: string; available: boolean; path: string }[];
}
export class SaveNeedsRead extends Error {}
class SaveRejected extends Error {}

async function request(path: string, method: string, body?: unknown, token?: string, signal?: AbortSignal) {
  const response = await fetch(path, { method, signal, cache: 'no-store', credentials: 'same-origin',
    headers: body ? { 'Content-Type': 'application/json', 'X-LoreLab-Token': token || '' } : undefined,
    body: body ? JSON.stringify(body) : undefined }).catch((cause: unknown) => {
      if (signal?.aborted || !(cause instanceof TypeError)) throw cause;
      throw new Error('无法连接本机配置服务，请检查服务是否已启动。', { cause });
    });
  if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('尚未连接本机配置服务，请从 LoreLab 本机地址打开界面。');
  const data = await response.json();
  if (!response.ok) {
    const message = data?.error || '操作没有完成，请重新读取本机配置。';
    if (method === 'PATCH') {
      if (response.status === 409) throw new SaveNeedsRead(message);
      if (response.status >= 400 && response.status < 500 && response.status !== 408) throw new SaveRejected(message);
    }
    throw new Error(message);
  }
  return data;
}
function snapshot(value: Snapshot): Snapshot {
  if (!value || value.version !== 1 || typeof value.revision !== 'string' || !value.revision || typeof value.token !== 'string' || !value.token
    || !Array.isArray(value.fields) || !value.fields.length
    || value.fields.some(field => typeof field?.key !== 'string' || !('value' in field))
    || !Array.isArray(value.locations) || !Array.isArray(value.tools)) throw new Error('本机配置格式不正确，请更新界面与配置服务。');
  return value;
}
export async function readSettings(signal?: AbortSignal) { return snapshot(await request('/api/settings', 'GET', undefined, undefined, signal)); }
export interface ProxySourceNode { id: string; label: string; protocol: string; supported: boolean; reason: string }
export interface ProxySourceCatalog { source: 'shadowrocket'; runtime_available: boolean; nodes: ProxySourceNode[] }
export async function readProxyNodes(): Promise<ProxySourceCatalog> { return request('/api/settings/proxy-nodes', 'GET'); }
export async function saveSettings(current: Snapshot, changes: Record<string, Value>) {
  try {
    const result = snapshot(await request('/api/settings', 'PATCH', { revision: current.revision, changes }, current.token));
    if (Object.keys(changes).some(key => !result.fields.some(field => field.key === key))) {
      throw new SaveNeedsRead('保存回执缺少修改项，请重新读取并核对。');
    }
    return result;
  } catch (error) {
    // 断线、服务端异常或回执不完整时，写入有可能已经落盘。成功读回前不能重发。
    if (error instanceof SaveRejected || error instanceof SaveNeedsRead) throw error;
    throw new SaveNeedsRead('暂时无法确认配置是否已保存。', { cause: error });
  }
}
export async function checkSettings(current: Snapshot, changes: Record<string, Value>) {
  return request('/api/settings/check', 'POST', { revision: current.revision, changes }, current.token);
}
export async function openLocation(current: Snapshot, key: string) {
  return request('/api/settings/open', 'POST', { key }, current.token);
}
