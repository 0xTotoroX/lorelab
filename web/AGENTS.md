# web/

> L2 | 父级: ../AGENTS.md

React 18 + TypeScript + Vite + Base UI + Lucide。正式 GUI 包含配置、运行观测与诊断，共用一份设计系统；不恢复旧阅读工作台或风格选择器。

- `src/`：唯一界面实现、共享控件、主题、只读运行记录与真实配置草稿。
- `demos/`：独立启动的预览入口，已采纳界面直接引用 `src/`，不维护实现副本。
- `scripts/`：独立 HTML 打包、静态和交互检查，见该目录地图。
- `package.json` / `package-lock.json`：唯一 npm 依赖与版本锁，不引入第二套组件库。
- `tsconfig.json` / `vite.config.ts`：类型检查、以 src 为根目录的相对资源构建。
- `README.md`：本地启动、构建、验证及真实后端边界。
- [DESIGN.md](DESIGN.md)：界面规范入口，覆盖主题、控件、配置与运行流程、扩展边界和验收样板。
- `.gitignore`：依赖、产物、浏览器状态与验证报告不入库。

`npm test` 运行构建、静态与交互检查。涉及视觉变更时另做真实浏览器检查。运行观测只经 `runs/api.ts` GET 本机接口；设置经 `settings/api.ts` 调用同源的读取、版本校验保存、检查与打开位置。设置与组件状态由真实文件及入口投影，账号登录仍由各 CLI 管理。不新增采集、写作、交付或清理的 GUI 执行实现。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
