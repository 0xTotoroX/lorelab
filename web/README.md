# LoreLab 配置台

后台配置与运行管理 GUI。这里是唯一界面实现；配置分组、运行观测与组件诊断共用灰紫深浅主题、控件和顶部导航。

**运行观测读取真实记录，操作范围只读。** 任务、步骤、错误和警告来自本机脚本保存的状态文件，每两秒刷新。页面不能运行、重试或提交任务。配置保存、连接测试、目录检查和组件诊断仍明确使用内存示例，尚未接入真实配置。

## 运行

使用符合 `package.json` engines 的 Node.js 和 npm；本机验证使用 Node.js 26。依赖由 `package-lock.json` 固定。

```sh
cd web
npm ci
npm run dev
```

开发服务监听 `127.0.0.1:43175`，把 `/api/runs` 同源代理到 `127.0.0.1:43177`。另一个终端从仓库根启动只读服务：

```sh
uv run --frozen python -m lorelab.cli monitor
```

打开 <http://127.0.0.1:43175/?page=diagnostics&view=runs>。无需 API key 或账号。只读数据范围、旧任务与显式状态目录见 [观测契约](../docs/monitor.md)。

默认进入服务配置。`?view=overview` 打开连接概览；`?page=capture`、`?page=storage`、`?page=diagnostics` 分别直达其他分类。`?page=diagnostics&view=runs` 打开运行观测，也可在“任务与诊断”中切换到该视图。

全局导航位于顶部，手机使用页面选择器。运行观测采用左侧任务目录、中央流程画布与下方日志区；目录支持搜索和“需关注”筛选，手机按需展开。步骤与执行记录联动，详情点击后原地展开，没有常驻详情栏。离开观测视图或进入后台仅停止读取，真实任务继续由原脚本管理。独立 [运行预览](demos/workbench/README.md) 直接引用同一份正式组件。

## 构建与验证

```sh
npm test
```

该命令依次运行 TypeScript / Vite 构建、静态边界和对比度检查、生产 bundle 的交互检查。检查覆盖配置保护、诊断、导航，以及观测的更新、断线、空态和离页取消。观测请求使用测试夹具；JSDOM 不验证像素布局。后端从仓库根执行 `uv run --frozen python -m pytest tests/monitor -q`。

```sh
npm run build
cd ..
uv run --frozen python -m lorelab.cli monitor --web-root web/dist
```

以上从 `web/` 开始执行，返回仓库根后提供构建后的界面与只读 API。

- `dist/index.html` 与 `dist/assets/`：可由静态服务器提供的构建产物。
- `dist/lorelab-settings.html`：内嵌 CSS / JS 的单文件版本；直接从文件打开只能体验配置示例，运行观测需要同源本机服务。
- `output/`：本地验证报告；与依赖、构建产物一起忽略，不提交。

修改布局或控件后，使用真实浏览器检查桌面、手机尺寸、深浅主题、键盘顺序和未保存弹层。视口模拟不能替代真实 iPhone / Safari 验收。

## 实现

React 18、TypeScript、Vite、Base UI 和 Lucide。配置示例由 `src/settings/use-settings.ts` 管理，运行观测由 `runs/use-runs.ts` 轮询，`runs/api.ts` 是唯一网络入口。Python `src/lorelab/monitor/` 只投影既有记录，不重跑工作流。所有入口加载同一份 `src/settings/styles.css`。

设计约束与变量来源见 [DESIGN.md](DESIGN.md)，模块职责见 [AGENTS.md](AGENTS.md)。GUI 不加入当前 Python / CLI / Skill 安装包；前端开发不要求更改既有安装或组件锁。
