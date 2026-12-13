# LoreLab 浏览器扩展

Ego Lite / Chrome 侧边栏扩展。普通网页和 YouTube 视频可选 **LoreLab** 或 **Gemini**，分别记住上次选择。B 站普通视频使用 LoreLab。

## 核心功能

- **网页煤球**。点击网页边缘的小煤球，打开侧栏并用当前引擎总结。可在网页内拖动，靠近任一边缘松手会吸附，闲置时露半颗并淡化。鼠标靠近时，两颗液滴从煤球背后依次弹出，变成「对话」和引擎按钮，移开时融回煤球。开启系统「减少动态效果」后，按钮直接展开。点引擎图标可切换 Gemini 与 Soota（LoreLab 本地总结）。侧栏显示 Gemini 时，煤球展开「返回总结」和「新对话」。键盘可聚焦煤球，按回车总结，按 Tab 进入操作区，按 Esc 收起。
- **工具栏设置**。点击浏览器工具栏的 LoreLab 图标，可单独控制本站煤球、设置普通网页和 YouTube 的默认引擎，也可以打开侧栏看结果。侧栏显示 Gemini 时，弹窗也提供「返回总结」和「新对话」。
- **侧栏**。显示当前来源、本地总结或 Gemini 对话。可在侧栏直接总结当前视频或网页，也可打开 Gemini 对话。Gemini 对话占满侧栏内容区。普通网页只在触发总结时读取正文，Gemini 只在打开对话或发起 Gemini 总结时加载。
- **LoreLab**。侧栏通过 Chromium 原生消息调用本机 LoreLab。视频在零付费采集额度下获取已有字幕。普通 HTTP(S) 网页使用当前已加载的可见文字，单次上限为 200 KB（UTF-8），超限时提示用户。若切换标签后缺少读取权限，可按 `Alt+Shift+Y` 临时读取当前页，也可点「允许本站」授权当前站点。
- **生成和校验**。LoreLab 提取正文后，本机已登录的 Codex CLI 会向其模型服务发送标题、正文或字幕和总结规则，按《单篇内容总结》生成内容。LoreLab 校验后在侧栏展示。来源文件沿用 LoreLab 原有存放规则，总结展示在当前浏览器会话内。
- **Gemini 模式**。打开对话、新建对话或发起总结时，侧栏沿用同一浏览器配置中最近使用的 Gemini 标签页账号。关闭该标签后，本次浏览器会话仍记住选择。自动发送失败时复制提示词，供手动发送。普通 Gemini 标签页里的对话保持独立。
- **一键入口**。在 YouTube 首页、搜索结果、频道视频列表和订阅列表，以及 B 站首页和搜索结果中，将鼠标移到视频封面，点击左上角的小煤球，侧栏会总结这条视频，列表页保持打开。YouTube 开始自动预览后，煤球也会留在左上角。播放页可用网页边缘的小煤球或快捷键 `Alt+Shift+Y`。B 站会总结当前分 P。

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

5. 普通网页和 YouTube 首次使用 Gemini，点击封面煤球沿用 YouTube 上次选择的模式。B 站使用本地模式。列表卡片按链接指向的分 P 总结，普通封面链接指向第 1 P。播放页切换选集后，侧栏会按当前分 P 采集字幕并显示状态。

升级开发版时重新构建，在 `chrome://extensions/` 重新加载扩展，再刷新要显示煤球的已打开网页。扩展 ID、源码位置或 CLI 安装路径变化后重新登记。快捷键可在 `chrome://extensions/shortcuts` 修改。

B 站需要登录才能获取的字幕走 Soota 的已有 OpenCLI 浏览器连接。多 P 需要支持 `prepare-summary --source-id` 的 LoreLab CLI 及 `bilibili video/subtitle --page` 的受管 OpenCLI，分 P 字幕分别保存。若浏览器已登录而 Soota 仍提示字幕需要登录，先运行 `lorelab tool soota -- runtime connect --json`，等 `extension_connected` 为 `true` 后重试。

浏览器启动的进程如果读不到 Soota 原来配置的代理节点，可先核验现有本机代理的实际监听地址，存入临时环境变量，再给登记命令加 `--capture-proxy-env VARIABLE`。该地址只用于这个桥接进程，保存在用户可读的启动文件里，Soota 的常规设置仍由其自身管理。

只需要公开视频字幕，且本机 yt-dlp 默认会去读取其他浏览器的 Cookie 时，登记时加 `--public-captions`。它让这个桥接进程的 yt-dlp 使用公开轨道。
