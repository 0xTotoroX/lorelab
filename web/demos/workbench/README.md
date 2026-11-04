# LoreLab 运行观测 Demo

独立交互实验，直接复用 [现有设计规范](../../DESIGN.md) 的主题、配置台布局与共享控件，只补充流程和日志布局。正式配置台的入口、路由和构建保持不变。

## 启动

在本 checkout 的 `web/` 目录执行：

```sh
npm ci
./node_modules/.bin/vite --config demos/workbench/vite.config.ts
```

打开 <http://127.0.0.1:43174/>。已有依赖时可以跳过 `npm ci`。端口占用时 Vite 会明确报错，不会自动打开另一个端口。停止前台服务使用 Ctrl+C。

Demo 使用独立端口，避免常见 Vite 端口残留的其他项目离线缓存接管页面。若标签标题出现其他产品名称，应先核对服务与该地址的 Service Worker，不要清空整个浏览器的数据。

## 体验

1. 运行“从收藏到知识笔记”：来源与原文完成后，会停在分析审阅步骤。点击“审阅分析”打开示例，再点击“提交并继续”。
2. 运行中暂停、继续；点击节点在流程下展开输入输出，点击日志在对应行下展开事件说明并选中流程节点。点击“跟随运行”重新跟踪当前步骤。
3. 切换“一份待恢复的采集”，从超时步骤重试；切回任务仍保留各自进度。
4. 选择“让知识保留来处”，点击产物预览文件内容；开启“仅看所选步骤”筛选对应日志。
5. 切换深浅主题；窄屏任务目录横向滚动，流程纵向排列。详情默认收起。

所有内容均为合成示例，刷新恢复初始状态。页面转入后台时自动暂停，返回后点击继续。不会调用真实 CLI、模型或服务，也不会写入知识库；文件名称和内容仅用于展示，不应作为真实接口契约。

## 检查与构建

```sh
./node_modules/.bin/tsc -p demos/workbench/tsconfig.json
./node_modules/.bin/vite build --config demos/workbench/vite.config.ts
```

构建输出位于本目录 `dist/`。仍复用 `web/package-lock.json`；没有新增依赖。浏览器检查与截图等临时输出放在已忽略的 `output/`，早期实验输出位于 `.impeccable/review/`。

联动方式参考：[Protocol Explorer](https://protocol-explorer-alpha.vercel.app/) 与 [Systems Explorer](https://kejun.github.io/cs-systems-design/#cache)。本 Demo 使用自身代码及 LoreLab 现有设计系统，不复制参考网站的内容或资源。
