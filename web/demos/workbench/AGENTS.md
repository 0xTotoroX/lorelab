# workbench/

> L2 | 父级: ../AGENTS.md

独立的运行观测 Demo，复用现有配置台的布局、灰紫主题与共享控件，不维护第二份设计系统。所有任务、原文、分析和产物均为合成示例；禁止在此入口接入真实账号、模型、CLI 或知识库写入。

- `index.html` / `main.tsx`：独立启动入口，导入现有主题、布局与控件样式。
- `Workbench.tsx`：任务、流程、日志和产物联动；节点与事件详情原地按需展开。
- `model.ts`：内存任务状态机与预先编写的示例内容。
- `workbench.css`：仅补充流程、日志、详情的布局与响应式样式，不重定义主题或共享控件。
- `vite.config.ts` / `tsconfig.json`：独立端口、构建目录与类型检查。
- `PRODUCT.md`：本次实验的用途、范围与设计约束。
- `README.md`：启动、检查与体验路径。
- `.gitignore`：本地运行和验证输出。

`web/src/`、正式路由与正式构建配置不属于 Demo 的修改范围。设计主源保持为 `web/DESIGN.md`。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
