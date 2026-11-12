# LoreLab 配置与运行管理

唯一 GUI 开发主源，沿用灰紫深浅主题与可折叠导航。配置读取和保存已经连接本机文件，运行记录只读。

- **连接与服务**：导航首项与默认首页，打开可点击的流光连接概览，点选节点启停来源、设置免费积分上限或幕布学习目标；可切换服务设置列表，保留选择与草稿。组件分工与账号入口按需查看；入口可用不等于账号已登录。凭据、账号登录与浏览器会话仍由对应 CLI 管理。
- **文件与规则**：展示实际知识目录、资料目录、配置目录和可编辑的个人要求。知识可保存到现有外部目录，不并列未使用的默认目录；保存位置调整、学习目标、清理前置设置与内部运行位置按需展开，可复制路径、打开文件夹与检查设置。
- **采集与费用**：代理出口、默认语言、来源偏好与费用确认。代理支持节点管理、手动选择、自动切换和按平台选择；已保存认证不回显，少于两个节点时提示缺少备用入口。每次任务的输入、目标、最高费用和付费许可仍在发起任务时指定。
- **运行记录**：实际任务、步骤、错误、警告和已登记产物，每两秒刷新；保留紧凑流程图与日志联动，不提供运行、重试或删除任务的操作。

保存会保留其他配置字段；TOML 使用 TOML Kit 保留注释与格式。保存前校验，外部修改冲突时保留草稿并要求重新读取。更换目录不搬文件、不迁移旧任务；新个人目录不继承旧目录的清理许可。v2 知识设置保存到工作区内的显式覆盖，工作区选择保存在全局；v1 保持旧路径。Soota 采集偏好使用当前生效的偏好文件。具体设置契约见 [GUI 设置](../docs/settings.md)，任务观察边界见 [运行观测](../docs/monitor.md)。

GUI 只展示日常需要的设置。服务地址、超时、缓存、轮询、命令路径、路由 JSON、音频/转写的维护选项与更新间隔通过 CLI 或现有配置文件维护，保存 GUI 设置不会重置它们。

## 启动

使用 `package.json` 所支持的 Node.js 和 npm。本机验证为 Node.js 26，依赖由自己的 npm lockfile 固定。

```sh
cd web
npm ci
npm run build
cd ..
uv sync --frozen
uv run --frozen python -m lorelab.cli monitor --web-root web/dist
```

打开 <http://127.0.0.1:43177/>，默认进入连接与服务。无需网页账户；服务仅监听本机。`?page=storage`、`?page=capture`、`?page=diagnostics&view=runs` 可直达其他页面。

`?page=services&view=overview` 直达连接图，`?page=services&view=settings` 直达服务设置列表。

开发时在 `web/` 另运行 `npm run dev`，使用 <http://127.0.0.1:43175/>；全部 `/api` 请求同源代理到43177。更换后端端口时同步调整 Vite 代理。

`dist/index.html` 与 `dist/assets/` 是常规构建产物；`dist/lorelab-settings.html` 是内嵌资源的同一界面。直接从文件打开时显示未连接，不填充示例数据。GUI 不加入 CLI / Skill 安装包，Node 不成为安装依赖。独立运行预览直接引用同一套正式组件。

## 验证

```sh
cd web
npm test
cd ..
uv run --frozen python -m pytest tests/test_settings.py tests/monitor -q
```

前端检查包含构建、同源接口边界、主题对比度，以及生产 bundle 的加载、真实接口保存契约、冲突、草稿保护、断线和运行联动。JSDOM 使用配置和任务夹具，不接触真实文件，也不验证像素布局。后端测试用临时文件验证配置回读、保全、回滚、环境变量覆盖、路径隔离、HTTP会话及同源限制。

视觉修改需另用实际浏览器检查桌面和窄屏、深浅主题、长路径、键盘和未保存弹层。尺寸模拟不等同于真实 iPhone / Safari 验收。`output/`、依赖和构建产物均忽略。

## 实现

React 18、TypeScript、Vite、Base UI 与 Lucide。`settings/api.ts` 是配置唯一网络入口，`use-settings.ts` 管理服务器快照与草稿；`runs/api.ts` 保持只读。Python `settings.py` 适配现有配置契约，`settings_fields.py` 提供白名单字段和显示信息，`monitor/` 继续只读投影任务记录。设计见 [DESIGN.md](DESIGN.md)，目录职责见 [AGENTS.md](AGENTS.md)。
