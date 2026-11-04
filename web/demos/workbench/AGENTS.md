# workbench/

> L2 | 父级: ../AGENTS.md

运行观测已合入正式 GUI。这里仅保留默认打开运行视图的独立入口，不维护主题、控件、任务模型或页面副本。

- `index.html` / `main.tsx`：挂载正式 SettingsApp，默认进入“任务与诊断 → 运行观测”；导入唯一 styles.css。
- `vite.config.ts` / `tsconfig.json`：独立端口、构建目录与类型检查。
- `PRODUCT.md`：预览用途与模拟边界。
- `README.md`：启动、检查与体验路径。
- `.gitignore`：本地运行和验证输出。

唯一设计规范为 `../../DESIGN.md`。运行实现位于 `../../src/settings/runs/`；所有内容仍为内存示例，不连接真实服务。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
