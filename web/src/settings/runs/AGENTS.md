# runs/

> L2 | 父级: ../AGENTS.md

已采纳的运行观测界面，共用 `web/DESIGN.md` 和共享控件。只读展示脚本保存的实际状态，不执行任务或访问模型、知识库。

- `RunMonitor.tsx`：流程画布、状态与日志联动、按需详情和记录来源。
- `TaskDirectory.tsx`：任务搜索、异常筛选与选择；手机按需展开，选中后回焦。
- `RunStatus.tsx`：目录、节点和日志共享的状态图标。
- `model.ts`：真实任务、步骤与记录的类型，未记录的步骤和时间不补造。
- `api.ts`：唯一网络入口，仅校验并读取同源 `/api/runs` GET 接口。
- `use-runs.ts`：每两秒刷新；切页、后台和切换任务取消旧请求，断线标明缓存结果。
- `run-monitor.css`：流程与日志的专用布局，使用正式语义变量，不重定义主题或全局控件。

配置与组件诊断示例状态继续由 `../use-settings.ts` 管理。本模块不提供运行、重试、提交、产物读取或任意 URL 接口；适配契约见 `docs/monitor.md`。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
