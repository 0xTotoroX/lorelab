# LoreLab 运行观测 Demo

运行观测已合入正式 GUI。本入口只默认打开该视图，直接使用 `src/settings/SettingsApp.tsx` 和同一份样式；设计规范见 [DESIGN.md](../../DESIGN.md)。

## 启动

在本 checkout 的 `web/` 目录执行：

```sh
npm ci
./node_modules/.bin/vite --config demos/workbench/vite.config.ts
```

打开 <http://127.0.0.1:43174/>。已有依赖时可以跳过 `npm ci`。端口占用时 Vite 会明确报错，不会自动打开另一个端口。停止前台服务使用 Ctrl+C。

Demo 使用独立端口，避免常见 Vite 端口残留的其他项目离线缓存接管页面。若标签标题出现其他产品名称，应先核对服务与该地址的 Service Worker，不要清空整个浏览器的数据。

## 体验

先按 [正式界面说明](../../README.md) 启动只读服务。此入口同样读取真实任务，选择任务后可查看步骤、错误与警告，点击节点或记录原地展开详情。只有查看与刷新操作；进入后台停止轮询，不停止脚本。

## 最初设计对照

最初的任务目录、画布与常驻详情版本保留在提交 `a48bb6c`（首版设计加独立端口修复），可在独立 worktree 运行；从仓库根执行：

```sh
git worktree add -b codex/workbench-original ../lorelab-workbench-original a48bb6c
cd ../lorelab-workbench-original/web
npm ci
./node_modules/.bin/vite --config demos/workbench/vite.config.ts --port 43176 --strictPort
```

已有该 worktree 时直接使用它，不重复创建。原版地址为 <http://127.0.0.1:43176/>，仍使用合成任务作设计对照，不接真实接口。

## 检查与构建

```sh
./node_modules/.bin/tsc -p demos/workbench/tsconfig.json
./node_modules/.bin/vite build --config demos/workbench/vite.config.ts
```

构建输出位于本目录 `dist/`。仍复用 `web/package-lock.json`；没有新增依赖。浏览器检查与截图等临时输出放在已忽略的 `output/`，早期实验输出位于 `.impeccable/review/`。

联动方式参考：[Protocol Explorer](https://protocol-explorer-alpha.vercel.app/) 与 [Systems Explorer](https://kejun.github.io/cs-systems-design/#cache)。本 Demo 使用自身代码及 LoreLab 现有设计系统，不复制参考网站的内容或资源。
