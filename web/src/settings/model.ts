/** 固定功能导航；配置默认值与可写边界由本机服务提供。 */
export type Category = 'storage' | 'services' | 'capture' | 'diagnostics';
export const categories: { id: Category; label: string; description: string }[] = [
  { id: 'storage', label: '文件与规则', description: '查看文件位置、个人要求与文章去向。' },
  { id: 'services', label: '连接与服务', description: '了解组件分工，配置真实采集服务。' },
  { id: 'capture', label: '采集与费用', description: '选择采集来源、转写与费用确认方式。' },
  { id: 'diagnostics', label: '运行记录', description: '查看真实任务的流程、结果与错误。' },
];
