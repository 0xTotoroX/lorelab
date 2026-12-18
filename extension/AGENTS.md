# extension/

> L2 | 父级: ../AGENTS.md

WXT + TypeScript + Vite + Vitest。LoreLab 浏览器侧边栏扩展以 Gemini 为默认对话和总结入口，LoreLab 补充 B 站字幕和按需本地总结。独立维护 npm lockfile，不并入 Python CLI / Skill 安装或组件同步链路。

网页煤球、侧边栏与引用操作遵循[界面规范](../web/DESIGN.md#在网页上选中一份资料)。消息、权限与存储协议仍由本模块维护。

## 成员清单

- `shared/types.ts`: 跨上下文消息、总结与引用动作协议、任务数据结构与域名/存储键常量
- `shared/youtube.ts`: YouTube 视频链接识别与标准 watch URL 规范化工具
- `shared/video.ts`: 视频站与列表识别、B 站分 P 规范化与同一播放页判断
- `shared/cover-summary.ts`: 两站封面煤球的样式、悬停与点击行为，以及异步列表更新
- `shared/prompt.ts`: Gemini 视频链接、字幕及普通网页的提示词构建器
- `shared/local-summary.ts`: 受管原生消息连接、字幕交接和本地总结进度
- `shared/summary-state.ts`: 当前来源、列表选择、单篇任务状态和会话内结果恢复
- `shared/page-text.ts`: 绑定当前来源 URL 的按需选区读取和网页正文提取，可由内容脚本及 executeScript 复用
- `shared/reference-composer.ts`: 跟随已握手的 Gemini 表单或旧版输入区挂载引用标签，处理用户发送手势与问题保护
- `shared/dock-position.ts`: 网页煤球拖动、四边吸附、位置记忆、收起时的视线跟随、按钮列避让和液滴方向
- `shared/page-dock.{html,css}`: 封闭 Shadow DOM 内的独立浮层、煤球表情、液滴分合动效、对话按钮和更多操作菜单
- `shared/geminiDom.ts`: Gemini 的 Quill 与 Lexical 编辑器定位、旧输入清理、纯文字写入、提交前的文字和自动链接复核
- `entrypoints/background.ts`: MV3 Service Worker，绑定侧栏、转交网页操作、提取正文并调度总结及全局快捷键 `Alt+Shift+Y`
- `entrypoints/page-dock.content.ts`: 顶层网页的固定总结、对话和更多入口、站点可见性、眼神跟随与状态提示
- `entrypoints/popup/{index.html,style.css,main.ts}`: 工具栏弹窗、本站悬浮开关、字幕授权与快捷操作
- `entrypoints/sidepanel/index.html`: 来源、总结和对话入口、本地结果及 Gemini 对话
- `entrypoints/sidepanel/style.css`: 深浅主题、状态提示和长文阅读排版
- `entrypoints/sidepanel/main.ts`: 领取当前标签页操作，管理来源、授权、总结与结果恢复，连接网页煤球
- `entrypoints/sidepanel/gemini.ts`: Gemini 账号选择、专用端口握手、引用消息转交、会话隔离、提交前的来源复核与有限重试
- `entrypoints/sidepanel/references.ts`: 绑定引用到当前页与对话，处理单次授权、材料准备与按对话去重
- `entrypoints/sidepanel/summary-markdown.ts`: 禁用原始 HTML、图片和链接的本地总结 Markdown 渲染
- `entrypoints/gemini.content.ts`: 校验直接父窗口为扩展后向侧栏移交当前 Gemini 文档的 MessagePort，同步主题并处理总结请求
- `entrypoints/gemini-panel.css`: 内嵌对话底色、推广位隐藏、输入区和引用标签，只应用于完成侧栏握手的 Gemini 页面
- `entrypoints/video.content.ts`: YouTube 列表封面和标题定位
- `entrypoints/bilibili.content.ts`: B 站与 BewlyBewly 列表封面和标题定位
- `public/rules.json`: MV3 `declarativeNetRequest` 静态规则，仅对 `sub_frame` 移除 `gemini.google.com` 防嵌入响应头
- `public/icon/{16,32,48,128}.png`: 满占画布纯黑透明底 1.75× 放大眼 G3 小煤球多尺寸 PNG 图标（无白底框）
- `public/icon/soot-mark.png`: 满占画布纯黑透明底 1.75× 放大眼 G3 小煤球 `128×128` 标识（用于页内悬浮入口、空状态和两站煤球按钮）
- `native/install.py`: 在用户选定浏览器登记固定扩展 ID 的原生消息主机，无 Codex 时仅启用字幕提取
- `native/host.py`: 验证视频身份与网页正文快照，处理 B 站浏览器重连与同分 P 字幕重取，单独返回字幕或编排 LoreLab 提取、Codex 总结和校验
- `native/public_captions.py`: 可选的 yt-dlp 公开字幕入口，使用原参数和出口，关闭浏览器 Cookie 库读取
- `tests/`: Vitest 检查网页、封面、总结状态和 Gemini 消息，Python unittest 检查原生消息、分 P 与字幕边界
- `package.json` / `package-lock.json`: 扩展子包 npm 依赖与版本锁
- `wxt.config.ts` / `tsconfig.json` / `vitest.config.ts`: WXT Manifest V3 配置、严格 TypeScript 配置与 happy-dom 测试配置
- `README.md`: 构建、测试与加载到 Ego Lite 的使用说明
- `.gitignore`: 忽略 `node_modules/`、`.output/`、`.wxt/` 与构建日志

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
