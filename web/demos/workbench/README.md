# LoreLab 工作台 Demo

独立交互实验，沿用 [现有设计规范](../../DESIGN.md)。正式配置台的入口、路由和构建保持不变。

## 启动

在本 checkout 的 `web/` 目录执行：

```sh
npm ci
./node_modules/.bin/vite --config demos/workbench/vite.config.ts
```

打开 <http://127.0.0.1:43174/>。已有依赖时可以跳过 `npm ci`。端口占用时 Vite 会明确报错，不会自动打开另一个端口。停止前台服务使用 Ctrl+C。

Demo 使用独立端口，避免常见 Vite 端口残留的其他项目离线缓存接管页面。若标签标题出现其他产品名称，应先核对服务与该地址的 Service Worker，不要清空整个浏览器的数据。

## 体验

1. 运行“从收藏到知识笔记”：来源与原文完成后，会停在分析审阅步骤。查看示例分析，再提交并继续。
2. 运行中暂停、继续；点击节点或日志观察详情联动。开启“跟随运行”重新跟踪当前步骤。
3. 切换“一份待恢复的采集”，从超时步骤重试；切回任务仍保留各自进度。
4. 选择“让知识保留来处”，点击文件或产物列表预览内容。
5. 切换深浅主题、筛选需处理任务；窄屏使用左上角目录，画布可横向滚动。

所有内容均为合成示例，刷新恢复初始状态。页面转入后台时自动暂停，返回后点击继续。不会调用真实 CLI、模型或服务，也不会写入知识库；文件名称和内容仅用于展示，不应作为真实接口契约。

## 检查与构建

```sh
./node_modules/.bin/tsc -p demos/workbench/tsconfig.json
./node_modules/.bin/vite build --config demos/workbench/vite.config.ts
```

构建输出位于本目录 `dist/`。仍复用 `web/package-lock.json`；没有新增依赖。本次浏览器截图位于已忽略的 `.impeccable/review/`；其他临时验证输出可放在 `output/`。

布局参考：[Protocol Explorer](https://protocol-explorer-alpha.vercel.app/) 与 [Systems Explorer](https://kejun.github.io/cs-systems-design/#cache)。本 Demo 使用自身代码及 LoreLab 现有主题，不复制参考网站的内容或资源。
