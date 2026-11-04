# workbench/

> L2 | 父级: ../AGENTS.md

运行观测已合入正式 GUI。这里仅保留默认打开运行视图的独立入口，不维护主题、控件、任务模型或页面副本。

- `index.html` / `main.tsx`：挂载正式 SettingsApp，默认进入“任务与诊断 → 运行观测”；导入唯一 styles.css。
- `vite.config.ts` / `tsconfig.json`：独立端口、构建目录与类型检查。
- `PRODUCT.md`：预览用途与只读边界。
- `README.md`：启动、检查与体验路径。
- `.gitignore`：本地运行和验证输出。

唯一设计规范为 `../../DESIGN.md`。运行实现位于 `../../src/settings/runs/`，同源代理只读取本机运行记录。最初设计 Demo 在独立历史 worktree 中保留，不添加正式界面布局选择器。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
