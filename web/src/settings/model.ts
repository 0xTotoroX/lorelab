/** 固定导航与 GUI 的日常设置范围；真实值和可写边界仍由本机服务提供。 */
export type Category = 'storage' | 'services' | 'capture' | 'diagnostics';
export const categories: { id: Category; label: string; description: string }[] = [
  { id: 'storage', label: '文件与规则', description: '设置知识、资料和配置的位置与个人要求。' },
  { id: 'services', label: '连接与服务', description: '了解组件分工，配置真实采集服务。' },
  { id: 'capture', label: '采集与费用', description: '选择采集来源与费用确认方式。' },
  { id: 'diagnostics', label: '运行记录', description: '查看真实任务的流程、结果与错误。' },
];

// Deliberately opt in: adding a backend option must not automatically add a GUI control.
const visibleSettings = new Set([
  'workspace', 'vault', 'subdir', 'profile', 'soota.output_dir',
  'mubu_doc', 'mubu_parent', 'cleanup_after', 'delete_verified',
  'soota.default_language', 'soota.content_selection.prefer_youtube',
  'soota.routing.default_provider', 'soota.payment.mode',
  'soota.monid.enabled', 'soota.treg.enabled', 'soota.weir.enabled', 'soota.opencli_mcp.enabled',
  'soota.weir.monthly_credits', 'soota.weir.task_credits',
]);
export const isVisibleSetting = (field: { key: string }) => visibleSettings.has(field.key);
