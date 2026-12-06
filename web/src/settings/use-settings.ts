/**
 * [INPUT]: 本机配置快照和用户草稿。
 * [OUTPUT]: 真实加载、校验、保存、外部修改冲突和未保存保护。
 * [POS]: 设置唯一状态源；失败保留草稿，不用示例兜底。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { checkSettings, openLocation, readSettings, saveSettings, type SettingField, type Snapshot, type Value } from './api';
import { proxyPayload, type ProxyDraft } from './proxy-model';
export type DraftValue = string | boolean | string[] | ProxyDraft;
const inputValue = (field: SettingField): DraftValue => field.kind === 'proxy' ? field.value as ProxyDraft
  : field.kind === 'json' ? JSON.stringify(field.value, null, 2)
  : field.kind === 'boolean' ? Boolean(field.value) : field.kind === 'list' ? field.value as string[] : String(field.value ?? '');
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
export function useSettings() {
  const [data, setData] = useState<Snapshot | null>(null);
  const [draft, setDraft] = useState<Record<string, DraftValue>>({});
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const dirtyRef = useRef<Record<string, DraftValue>>({});
  const changes = data?.fields.filter(field => !same(inputValue(field), draft[field.key])).map(field => ({
    field, before: inputValue(field), after: draft[field.key],
  })) || [];
  useLayoutEffect(() => {
    dirtyRef.current = Object.fromEntries(changes.map(c => [c.field.key, c.after]));
  }, [changes]);
  const adopt = (value: Snapshot, keepDraft = false) => {
    const next = Object.fromEntries(value.fields.map(field => [field.key, inputValue(field)]));
    if (keepDraft) Object.assign(next, dirtyRef.current);
    setData(value); setDraft(next);
  };
  const reload = async (signal?: AbortSignal) => {
    setBusy(true); setError(''); setMessage('');
    try { const value = await readSettings(signal); if (!signal?.aborted) adopt(value, true); }
    catch (e) { if (!signal?.aborted) setError(e instanceof Error ? e.message : '无法读取本机配置。'); }
    finally { if (!signal?.aborted) setBusy(false); }
  };
  useEffect(() => { const controller = new AbortController(); void reload(controller.signal); return () => controller.abort(); }, []);
  useEffect(() => {
    const protect = (event: BeforeUnloadEvent) => { if (changes.length) { event.preventDefault(); event.returnValue = ''; } };
    window.addEventListener('beforeunload', protect);
    return () => window.removeEventListener('beforeunload', protect);
  }, [changes.length]);
  const payload = () => Object.fromEntries(changes.map(({ field, after }) => {
    let value: Value = after;
    if (field.kind === 'number') {
      const raw = String(after).trim(); value = raw === '' ? null : Number(raw);
      if (value !== null && !Number.isFinite(value)) throw new Error(`${field.label}需要有效数字。`);
    }
    if (field.kind === 'json') {
      try { value = JSON.parse(String(after)); } catch { throw new Error(`${field.label}不是有效的 JSON 对象；输入已保留。`); }
    }
    if (field.kind === 'proxy') value = proxyPayload(after as ProxyDraft);
    return [field.key, value];
  }));
  const save = async () => {
    if (!data || busy || !changes.length) return false;
    setBusy(true); setError(''); setMessage('');
    try { adopt(await saveSettings(data, payload())); setMessage('已保存到本机，后续任务使用新设置。'); return true; }
    catch (e) { setError(e instanceof Error ? e.message : '保存失败，草稿已保留。'); return false; }
    finally { setBusy(false); }
  };
  const check = async () => {
    if (!data || busy) return;
    setBusy(true); setError(''); setMessage('');
    try {
      const result = await checkSettings(data, changes.length ? payload() : Object.fromEntries(data.fields
        .filter(f => ['workspace', 'vault', 'subdir'].includes(f.key) && !f.locked).map(f => [f.key, f.value])));
      setMessage(result.message);
    } catch (e) { setError(e instanceof Error ? e.message : '检查未通过。'); }
    finally { setBusy(false); }
  };
  const open = async (key: string) => {
    if (!data) return;
    try { const result = await openLocation(data, key); setMessage(result.message); }
    catch (e) { setError(e instanceof Error ? e.message : '无法打开文件夹。'); }
  };
  return { data, draft, busy, error, message, changes, reload, save, check, open,
    update: (key: string, value: DraftValue) => { setDraft(previous => ({ ...previous, [key]: value })); setError(''); setMessage(''); },
    undo: () => { if (data) adopt(data); setError(''); setMessage(''); },
  };
}
export type SettingsStore = ReturnType<typeof useSettings>;
