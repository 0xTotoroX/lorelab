/**
 * [INPUT]: 真实设置、来源文件、个人目录与运行组件。
 * [OUTPUT]: 文件用途、个人规则、来源开关及概览/服务页共用的日常设置。
 * [POS]: 沿用统一分组和控件；不增加第二套默认值或工作流。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useId, useState, type ReactNode } from 'react';
import { ArrowRight, Check, ChevronDown, Copy, FolderOpen } from 'lucide-react';
import { Button, Input, SelectField, SwitchField } from '../components/ui';
import type { Location, SettingField } from './api';
import { isVisibleSetting, type Category } from './model';
import { connectionStates, isProviderSwitch, providers, type Provider } from './connections';
import type { SettingsStore } from './use-settings';
export function FormGroup({ title, note, children, className = '' }: { title: string; note?: string; children: ReactNode; className?: string }) {
  const id = useId();
  return <section className={`form-group ${className}`} aria-labelledby={id}><div className="section-heading"><h2 id={id}>{title}</h2>{note && <span>{note}</span>}</div><div className="group-content">{children}</div></section>;
}
const optionLabels: Record<string, string> = {
  ask: '每次确认', auto: '自动选择', desktop: '幕布桌面登录', password: '幕布账号登录',
  article: '文章交付并核验', outline: '文章与学习大纲均交付并核验',
};
function labelFor(field: SettingField, option: string) {
  if (field.key === 'soota.payment.mode' && option === 'auto') return '在任务预算内自动确认';
  return optionLabels[option] || option;
}
function Setting({ field, store }: { field: SettingField; store: SettingsStore }) {
  const value = store.draft[field.key];
  const id = useId();
  const disabled = !!field.locked || store.busy;
  const update = (next: string | boolean | string[]) => store.update(field.key, next);
  return <div className={'real-setting form-row' + (field.kind === 'multiline' || field.kind === 'json' ? ' full-setting' : '')}>
    <div className="form-label"><label htmlFor={id}><strong>{field.label}</strong></label>{field.note && <p>{field.note}</p>}</div>
    <div className="form-control">
      {field.kind === 'boolean' ? <SwitchField label={field.label} checked={Boolean(value)} disabled={disabled} onChange={update} />
        : field.kind === 'select' ? <SelectField label={field.label} value={labelFor(field, String(value))} disabled={disabled}
          options={field.options.map(option => labelFor(field, option))} onChange={v => update(field.options.find(option => labelFor(field, option) === v)!)} />
        : field.kind === 'list' ? <div className="provider-options">{field.options.map(option => <label key={option}><input type="checkbox" disabled={disabled}
          checked={(value as string[]).includes(option)} onChange={e => update(e.target.checked ? [...value as string[], option] : (value as string[]).filter(v => v !== option))} />{option}</label>)}</div>
        : ['multiline', 'json'].includes(field.kind) ? <textarea id={id} aria-label={field.label} className="settings-textarea" spellCheck={false} rows={field.kind === 'json' ? 6 : 12}
          disabled={disabled} value={String(value)} onChange={e => update(e.target.value)} />
        : <Input id={id} aria-label={field.label} className={field.kind === 'path' ? 'path-input' : ''} disabled={disabled} value={String(value ?? '')}
          type={field.kind === 'number' ? 'number' : 'text'} step={field.kind === 'number' ? 'any' : undefined} onChange={e => update(e.target.value)} />}
      {field.locked && <p className="control-help">{field.locked}</p>}
    </div>
  </div>;
}
export function SettingsGroup({ title, fields, store, collapsible = false }: { title: string; fields: SettingField[]; store: SettingsStore; collapsible?: boolean }) {
  fields = fields.filter(isVisibleSetting);
  if (!fields.length) return null;
  const body = <>{fields.map(field => <Setting key={field.key} field={field} store={store} />)}
    <details className="config-source"><summary>配置保存到哪里</summary>{[...new Set(fields.map(f => f.source).filter(Boolean))].map(path => <code key={path}>{path}</code>)}</details></>;
  return <FormGroup title={title}>{collapsible ? <details className="settings-disclosure"><summary>查看与调整<ChevronDown size={16} /></summary>{body}</details> : body}</FormGroup>;
}
export function SourceSwitch({ provider, store }: { provider: Provider; store: SettingsStore }) {
  const listKey = 'soota.routing.disabled_providers';
  const listField = store.data?.fields.find(field => field.key === listKey);
  const switchKey = 'enabledKey' in provider ? provider.enabledKey : undefined;
  const switchField = switchKey ? store.data?.fields.find(field => field.key === switchKey) : undefined;
  const stopped = store.draft[listKey];
  const unavailable = !listField?.options.includes(provider.key) || !Array.isArray(stopped) || (switchKey && !switchField);
  const locked = listField?.locked || switchField?.locked;
  const checked = connectionStates(store)[provider.id].enabled;
  return <div className="real-setting form-row"><div className="form-label"><strong>{provider.id}</strong></div><div className="form-control">
    <SwitchField label={`使用 ${provider.id}`} checked={checked} disabled={store.busy || !!unavailable || !!locked} onChange={value => {
      if (!Array.isArray(stopped)) return;
      if (switchKey) store.update(switchKey, value);
      if (value && stopped.includes(provider.key)) store.update(listKey, stopped.filter(key => key !== provider.key));
      if (!switchKey && !value) store.update(listKey, [...stopped.filter(key => key !== provider.key), provider.key]);
    }} />
    {(locked || unavailable) && <p className="control-help">{locked || '来源设置尚未读取'}</p>}
  </div></div>;
}
function PathRow({ location, store }: { location: Location; store: SettingsStore }) {
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState('');
  return <div className="location-row"><div><h3>{location.label}</h3><p>{location.purpose}</p><code>{location.path}</code>
    {!location.exists && <p className="control-help">尚未创建；这里只显示配置的位置。</p>}{error && <p role="alert">{error}</p>}</div>
    <div className="location-actions"><Button variant="ghost" className="icon-button" aria-label={`复制${location.label}路径`} title="复制路径"
      onClick={async () => { try { await navigator.clipboard.writeText(location.path); setCopied(true); } catch { setError('复制失败，可选中上面的路径复制。'); } }}>
      {copied ? <Check size={16} /> : <Copy size={16} />}</Button>
      <Button variant="outline" disabled={!location.exists} onClick={() => void store.open(location.key)} aria-label={`打开${location.label}`}><FolderOpen size={16} />打开</Button></div>
  </div>;
}
const steps = [
  { title: '你定任务', detail: '流程属于你，保存在个人目录里。你决定处理谁、执行哪些步骤和产出什么；只有明确选入的公共流程才随 LoreLab 分发。' },
  { title: 'Agent 提取与分类', detail: 'Agent 读取你的流程、个人规则和目标知识库，组合 LoreLab 的通用功能，理解原文并整理知识。分类不是 CLI 自行推断的。' },
  { title: 'LoreLab 核验与交付', detail: 'LoreLab 保存步骤、校验结果、核对交付并记录完成情况。中断后从任务记录继续；需要删除原帖时，还要针对具体任务明确授权。' },
];
function Explanation() {
  const [step, setStep] = useState(0);
  return <div className="workflow-explanation"><div className="explanation-steps" role="group" aria-label="流程分工">{steps.map((item, i) => <div key={item.title}>
    {i > 0 && <ArrowRight size={16} aria-hidden="true" />}<Button variant="ghost" aria-pressed={step === i} onClick={() => setStep(i)}>{item.title}</Button>
  </div>)}</div><p className="explanation-detail" aria-live="polite">{steps[step].detail}</p>
    <details><summary>以提取 GitHub 项目为例</summary><p>选定 Cubox 收藏 → Agent 全文审阅并提取项目 → LoreLab 检查仓库身份与已有收藏 → 保存项目并回读核验 → 你明确授权后，才清理已完成的原帖。资料不全的原帖保留。</p></details>
  </div>;
}
export function ConfigPage({ page, store }: { page: Category; store: SettingsStore }) {
  if (!store.data) return null;
  const fields = store.data.fields.filter(field => field.page === page && isVisibleSetting(field) && !isProviderSwitch(field));
  const groups = [...new Set(fields.map(field => field.group))];
  const primary = store.data.locations.filter(row => ['source', 'workspace', 'workflows', 'destination', 'runbook'].includes(row.key));
  return <div className="configuration-groups real-config" data-od-id={`${page}-config`}>
    {page === 'storage' && <>
      <FormGroup title="流程由谁决定"><Explanation /></FormGroup>
      <FormGroup title="文件放在哪里" note="这是当前生效的位置">
        {primary.map(location => <PathRow key={location.key} location={location} store={store} />)}
        {!store.data.workspaceReady && <p className="settings-empty">尚未选择个人工作目录。先用 <code>lorelab workspace init PATH --activate</code> 初始化普通文件夹，再重新读取。</p>}
        <details className="location-details"><summary>查看材料、规则与任务目录</summary>{store.data.locations.filter(row => ['profile', 'tracking_registry', 'tracking_state', 'materials', 'state', 'reports', 'soota-output'].includes(row.key)).map(location => <PathRow key={location.key} location={location} store={store} />)}</details>
      </FormGroup>
    </>}
    {page === 'services' && <FormGroup title="采集来源">{providers.map(provider => <SourceSwitch key={provider.id} provider={provider} store={store} />)}</FormGroup>}
    {page === 'capture' && <p className="settings-intro">这些是后续采集任务的默认设置。每次任务的来源、目标、最高费用与是否付费，在发起任务时指定。</p>}
    {groups.map(group => <SettingsGroup key={group} title={group === 'Weir' ? 'Weir 免费积分上限' : group} fields={fields.filter(field => field.group === group)} store={store}
      collapsible={page === 'storage' && group !== '原帖保护'} />)}
    {page === 'services' && <details className="account-help"><summary>查看组件分工与账号入口</summary>
      <div className="component-list">{store.data.tools.map(tool => <div key={tool.name}><strong>{tool.name}</strong><span>{tool.purpose}</span><span className={tool.available ? 'component-available' : 'text-error'}>{tool.available ? '入口可用' : '未找到入口'}</span></div>)}</div>
      <p>入口可用不代表账号已登录；登录与密钥由各自 CLI 管理。幕布目标在“文件与规则”设置。</p>
      <code>lorelab tool cubox -- auth status</code><code>lorelab tool mubu -- --agent auth-status</code>
    </details>}
  </div>;
}
