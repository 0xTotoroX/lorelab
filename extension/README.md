# LoreLab 浏览器扩展

在 Ego Lite 或 Chrome 的侧栏使用 Gemini。直接点击网页边缘的煤球即可总结当前内容，无需复制网址或选择引擎。

## 三个固定入口

- **煤球**启动智能总结。再次点击时，正在处理的任务显示进度，完成后回到对应的 Gemini 对话或本地结果，失败时显示原因和重试入口。快捷键 `Alt+Shift+Y` 使用同一套逻辑。
- **对话气泡**打开或继续 Gemini 对话。打开对话不会自动发送页面内容。新建对话和自动总结都会检查未发送的文字草稿。
- **更多**提供「重新总结」「本地总结」「新建对话」。重新总结按默认方式发起新任务。本地总结只对这次选择生效，有本地结果时先打开结果，可在阅读页重新生成。新建对话打开空白 Gemini 会话。
- 鼠标靠近煤球会展开两个按钮。也可用 Tab 聚焦、回车执行、Esc 收起。煤球可拖动并吸附到四边，记住上次位置。系统开启「减少动态效果」后直接展开。工具栏的 LoreLab 图标可以设置本站显示、管理 B 站字幕授权和使用快捷操作。

## 总结时发送什么

| 当前内容 | 智能总结 |
| --- | --- |
| 普通 HTTP(S) 网页 | 提取当前已加载的可见正文，连同标题和链接发送给 Gemini。优先读取文章或主体区域。 |
| YouTube 视频 | 把标准视频链接、可用标题和总结要求发给 Gemini。视频能否读取取决于 Gemini 和视频访问权限。 |
| B 站普通视频 | 首次询问是否允许分享字幕。同意后，由本机 LoreLab 获取并核对所选分 P 的字幕，再将字幕、标题和网址发给 Gemini。此步骤不运行 Codex。授权持续有效，随时可以在扩展弹窗中关闭。 |

其他平台的视频页按普通网页处理，网页文字可能只有简介，无法保证读取音轨、画面或字幕。取不到 B 站字幕、分 P 不一致、正文为空或文字超过 200,000 字节（UTF-8）时会提示原因，不会自动改用其他服务或发送截断内容。若缺少页面权限，可按 `Alt+Shift+Y` 临时授权当前页，也可以点「允许本站」。

**本地总结**通过本机 LoreLab 采集视频字幕或接收网页快照，调用已登录的 Codex CLI 将标题、来源文字和规则发给其模型服务。LoreLab 校验后在侧栏展示，可手动复制。本地总结需要网络，不会自动把结果转发给 Gemini。视频采集的付费额度为零。来源文件沿用 LoreLab 的存放规则。

**继续阅读和追问**。在同一次浏览器会话中，网页按标签页和地址区分，视频按规范化地址区分，B 站各分 P 分开保存。扩展的会话存储保留任务状态、本地结果或 Gemini 对话地址，不保留原始字幕和网页正文。Gemini 未返回对话地址时会提示查看最近对话，不会自动重发。新对话沿用这个浏览器配置中最近使用的 Gemini 标签页账号，普通 Gemini 标签页保持独立。

**草稿保护**。Gemini 有时会在新对话中恢复未发送的文字。主动发起总结或重试时，如果输入框里的纯文字与本次生成的完整提示词逐行一致，扩展会直接使用这份文字，无需清空或再次填入。不同的草稿会原样保留。发送前若切换了对话或改动了文字，本次发送会停止。

**列表页**。在 YouTube 首页、搜索、频道和订阅列表，或 B 站首页和搜索结果中，悬停视频封面，点击左上角的小煤球，列表保持打开。卡片按链接所指分 P 总结，未指定时取第 1 P。播放页按当前分 P 总结。

## 开发与构建命令

```sh
cd extension
npm ci
npm run typecheck
npm test
python3 -B -m unittest discover -s tests -p 'test_*.py'
npm run build
```

开发调试热更新：

```sh
npm run dev
```

构建产物位于 `extension/.output/chrome-mv3/`。

## 加载扩展并启用字幕采集与本地总结

1. 运行 `npm run build` 生成 `extension/.output/chrome-mv3/`。
2. 在 Ego Lite 地址栏打开 `chrome://extensions/`，开启右上角 **开发者模式**。
3. 点击 **加载已解压的扩展程序**，选择 `extension/.output/chrome-mv3/` 目录。
4. B 站字幕采集和本地总结需要登记本机连接。安装新版 `lorelab`（含 `content prepare-summary`）、Python 3.9+ 和支持 Native Messaging 的浏览器。仅提取字幕无需安装 Codex。若要生成本地总结，请安装并登录 `codex`，再执行登记。复制扩展管理页显示的 ID，从仓库根目录运行下列命令。已在 macOS 上验证 Ego Lite 从下列 Chrome 用户目录查找本机消息登记。

   ```sh
   python3 extension/native/install.py \
     --browser-data-dir "$HOME/Library/Application Support/Google/Chrome" \
     --extension-id YOUR_EXTENSION_ID
   ```

5. 登录 Gemini 后，打开普通网页试用煤球或「询问 Gemini」。只有需要 B 站字幕或本地总结时才会调用原生消息主机。

升级开发版时重新构建，在 `chrome://extensions/` 重新加载扩展，再刷新要显示煤球的已打开网页。扩展 ID、源码位置或 CLI 安装路径变化后重新登记。快捷键可在 `chrome://extensions/shortcuts` 修改。

B 站需要登录才能获取的字幕使用 Soota 的 OpenCLI 浏览器连接。多 P 需要支持 `prepare-summary --source-id` 的 LoreLab CLI 及 `bilibili video/subtitle --page` 的受管 OpenCLI，分 P 字幕分别保存。

BV 视频遇到 yt-dlp 要求登录或 OpenCLI 断连时，扩展会尝试连接浏览器。连接成功后，只重取一次原分 P 的字幕，仍使用零付费额度。没有字幕、需要登录 B 站或浏览器连接被其他任务占用时，按照侧栏提示处理。若一直无法连接，确认登录 B 站的浏览器已启用 OpenCLI 扩展，运行 `lorelab tool soota -- runtime connect --json` 核对 `extension_connected` 是否为 `true`。连接成功只表示可以访问浏览器，仍需核对原视频的字幕能否返回。

浏览器启动的进程如果读不到 Soota 原来配置的代理节点，可先核验现有本机代理的实际监听地址，存入临时环境变量，再给登记命令加 `--capture-proxy-env VARIABLE`。该地址只用于这个桥接进程，保存在用户可读的启动文件里，Soota 的常规设置仍由其自身管理。

只需要公开视频字幕，且本机 yt-dlp 默认会去读取其他浏览器的 Cookie 时，登记时加 `--public-captions`。它让这个桥接进程的 yt-dlp 使用公开轨道。
