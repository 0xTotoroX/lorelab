# LoreLab 浏览器扩展

Ego Lite / Chrome 侧边栏扩展。YouTube 视频提供 **本地** 和 **Gemini** 两种总结模式，B 站普通视频使用本地模式，普通网页使用 Gemini。

## 核心功能

- **侧栏**。无插件固定顶栏，只保留浏览器标题栏，正文与对话区域占满视口，文末留出底部滚动余量以避开右下角悬浮区。鼠标靠近右下角小煤球自动展开「总结 ▾」与「对话 / 返回」（对话视图含「新对话」），移开自动收起；点击「▾」切换当前页面可用的总结引擎。打开后先显示当前网页或视频的标题和来源，普通网页点击「总结」时才读取正文，点击「对话」或发起 Gemini 总结时才加载 Gemini 对话。
- **本地模式**。侧栏通过 Chromium 原生消息调用本机 LoreLab，零付费采集额度下取得字幕，交给本机已登录的 Codex CLI 按《单篇内容总结》生成内容，经 LoreLab 校验后直接显示在侧栏。Codex 会向其模型服务发送本次标题、字幕和总结规则。使用已有字幕轨，无可用字幕时显示采集错误。来源文件沿用 LoreLab 原有存放规则，总结展示在当前浏览器会话内。
- **Gemini 模式**。侧栏中使用浏览器已登录的 Google 账号。自动发送失败时复制提示词，供手动发送。网页内的 Gemini 标签页保持独立。
- **一键入口**。在 YouTube 首页、搜索结果、频道视频列表和订阅列表，以及 B 站首页和搜索结果中，将鼠标移到视频封面，点击左上角的小煤球，侧栏会总结这条视频，列表页保持打开。YouTube 开始自动预览后，煤球也会留在左上角。播放页可用侧栏的「总结视频」或快捷键 `Alt+Shift+Y`。B 站会总结当前分 P。

## 开发与构建命令

```sh
cd extension
npm ci
npm run typecheck
npm test
npm run build
```

开发调试热更新：

```sh
npm run dev
```

构建产物位于 `extension/.output/chrome-mv3/`。

## 加载扩展并启用本地总结

1. 运行 `npm run build` 生成 `extension/.output/chrome-mv3/`。
2. 在 Ego Lite 地址栏打开 `chrome://extensions/`，开启右上角 **开发者模式**。
3. 点击 **加载已解压的扩展程序**，选择 `extension/.output/chrome-mv3/` 目录。
4. 本地模式需要新版 `lorelab`（含 `content prepare-summary`）、已登录的 `codex`、Python 3.9+ 和支持 Native Messaging 的浏览器。复制扩展管理页显示的 ID，从仓库根目录运行一次登记命令。已在 macOS 上验证 Ego Lite 从下列 Chrome 用户目录查找本机消息登记。

   ```sh
   python3 extension/native/install.py \
     --browser-data-dir "$HOME/Library/Application Support/Google/Chrome" \
     --extension-id YOUR_EXTENSION_ID
   ```

5. YouTube 首次使用 Gemini，点击封面煤球沿用侧栏上次选择的模式。B 站使用本地模式。列表卡片按链接指向的分 P 总结，普通封面链接指向第 1 P。播放页切换选集后，侧栏会按当前分 P 采集字幕并显示状态。

升级开发版时重新构建，在 `chrome://extensions/` 重新加载扩展，再刷新已打开的视频站标签页。扩展 ID、源码位置或 CLI 安装路径变化后重新登记。快捷键可在 `chrome://extensions/shortcuts` 修改。

B 站需要登录才能获取的字幕走 Soota 的已有 OpenCLI 浏览器连接。多 P 需要支持 `prepare-summary --source-id` 的 LoreLab CLI 及 `bilibili video/subtitle --page` 的受管 OpenCLI，分 P 字幕分别保存。若浏览器已登录而 Soota 仍提示字幕需要登录，先运行 `lorelab tool soota -- runtime connect --json`，等 `extension_connected` 为 `true` 后重试。

浏览器启动的进程如果读不到 Soota 原来配置的代理节点，可先核验现有本机代理的实际监听地址，存入临时环境变量，再给登记命令加 `--capture-proxy-env VARIABLE`。该地址只用于这个桥接进程，保存在用户可读的启动文件里，Soota 的常规设置仍由其自身管理。

只需要公开视频字幕，且本机 yt-dlp 默认会去读取其他浏览器的 Cookie 时，登记时加 `--public-captions`。它让这个桥接进程的 yt-dlp 使用公开轨道。
