# settings/

> L2 | 父级: ../AGENTS.md

- `SettingsApp.tsx`：四分类外壳、主题、视图、草稿保护与会话运行状态。
- `WorkspaceSidebar.tsx`：只放固定功能入口的可折叠侧栏，手机使用页面选择器。
- `runs/`：只读运行观测、同源 GET 轮询与专用布局，正式界面及独立预览共用，见目录地图。
- `model.ts`：合成服务/配置/任务数据、字段校验与配置差异。
- `use-settings.ts`：共享会话状态、模拟测试/任务/诊断与日志。
- `Services.tsx`：服务列表、连接状态与参数编辑器。
- `ConfigSections.tsx`：费用、来源优先级、存储与导出分组。
- `DiagnosticWorkspace.tsx`：复用配置分组的诊断页面与行内详情。
- `Diagnostics.tsx`：任务、重试反馈与日志筛选。
- `FlowMap.tsx`：关系图节点交互、Canvas动画和动效生命周期。
- `flow-geometry.ts`：SVG、Canvas与节点共用的响应式几何。
- `settings.css`：共享语义控件与基础调色板。
- `layouts.css`：配置分组、列表、诊断与保存区的基础布局。
- `responsive.css`：共享控件和页面的响应式基础规则。
- `flow.css`：关系图、节点与轨道基础样式。
- `obsidian-tokens.css`：当前灰紫深浅主题、语义颜色、字体和控件变量。
- `unified.css`：可折叠侧栏、品牌 SVG 蒙版、配置分组和控件样式，无内容横向分隔线。
- `styles.css`：正式 GUI 与独立预览共用的唯一样式加载入口。
- `diagnostic-groups.css`：诊断分组对齐、行内详情与手机重排。

只有一套当前设计系统：配置采用分组布局，运行观测使用完整正文宽度。“任务与诊断”内含真实只读运行观测和示例组件诊断；任务选择不进入全局侧栏。切换分类必须经过未保存保护；切换主题或连接视图不丢草稿。离开运行视图或进入后台只暂停读取，不暂停真实脚本。来源启用、测试成功和配置保存不能合并为一个状态。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
