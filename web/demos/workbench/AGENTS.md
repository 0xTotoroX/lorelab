# workbench/

> L2 | 父级: ../AGENTS.md

独立的工作台 Demo，复用现有灰紫主题与共享控件。所有任务、原文、分析和产物均为合成示例；禁止在此入口接入真实账号、模型、CLI 或知识库写入。

- `index.html` / `main.tsx`：独立启动入口和现有主题导入。
- `Workbench.tsx`：任务、节点、日志、详情与产物预览联动。
- `model.ts`：内存任务状态机与预先编写的示例内容。
- `workbench.css`：仅由此入口加载的布局与响应式样式。
- `vite.config.ts` / `tsconfig.json`：独立端口、构建目录与类型检查。
- `PRODUCT.md`：本次实验的用途、范围与设计约束。
- `README.md`：启动、检查与体验路径。
- `.gitignore`：本地运行和验证输出。

`web/src/`、正式路由与正式构建配置不属于 Demo 的修改范围。设计主源保持为 `web/DESIGN.md`。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
