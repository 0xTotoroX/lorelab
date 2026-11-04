# web/

> L2 | 父级: ../AGENTS.md

React 18 + TypeScript + Vite + Base UI + Lucide。正式 GUI 包含配置、运行观测与诊断，共用一份设计系统；不恢复旧阅读工作台或风格选择器。

- `src/`：唯一界面实现、共享控件、主题、只读运行记录与配置示例状态。
- `demos/`：独立启动的预览入口，已采纳界面直接引用 `src/`，不维护实现副本。
- `scripts/`：独立 HTML 打包、静态和交互检查，见该目录地图。
- `package.json` / `package-lock.json`：唯一 npm 依赖与版本锁，不引入第二套组件库。
- `tsconfig.json` / `vite.config.ts`：类型检查、以 src 为根目录的相对资源构建。
- `README.md`：本地启动、构建、验证及真实后端边界。
- `DESIGN.md`：已确认的视觉与交互规范。
- `.gitignore`：依赖、产物、浏览器状态与验证报告不入库。

`npm test` 运行构建、静态与交互检查。涉及视觉变更时另做真实浏览器检查。运行观测只经 `runs/api.ts` GET 同源本机接口，由 `src/lorelab/monitor/` 读取已保存记录；不调用任务操作。配置与组件诊断仍为内存示例，禁止把合成端点、凭据或费用当成真实配置，不新增独立采集、写作或交付实现。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
