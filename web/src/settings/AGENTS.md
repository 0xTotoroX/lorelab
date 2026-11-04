# settings/

> L2 | 父级: ../AGENTS.md

- `SettingsApp.tsx`：文件与规则、连接与服务、采集与费用、运行记录的唯一外壳，主题与异步保存保护。
- `WorkspaceSidebar.tsx`：四个固定分类，可折叠；手机使用页面选择器。
- `model.ts`：固定导航类型与文案，不提供合成配置。
- `api.ts`：本机设置读取、带版本与会话凭据的保存、只读检查、打开登记位置。
- `use-settings.ts`：真实快照和草稿、刷新保留修改、冲突和失败反馈。
- `ConfigSections.tsx`：字段表单、个人规则、文件位置、组件分工与可切换的流程说明。
- `runs/`：真实任务只读轮询、流程与记录联动，见子目录地图。
- `settings.css` / `layouts.css` / `responsive.css`：共享控件、分组、弹层和响应式布局。
- `obsidian-tokens.css`：灰紫深浅主题与语义变量。
- `unified.css`：侧栏、品牌、分组与控件规范。
- `real-settings.css`：真实配置、长路径、职责说明与窄屏布局。
- `styles.css`：正式 GUI 和独立预览共用的唯一样式入口。

配置默认值与可写边界来自 Python 字段目录，不在网页另建默认配置。不能将入口可用表述为账号已登录。离开页面处理未保存草稿，主题切换保留草稿；运行记录不执行真实任务。失败不退回示例数据。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
