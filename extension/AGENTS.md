# extension/

> L2 | 父级: ../AGENTS.md

WXT + TypeScript + Vite + Vitest。LoreLab 浏览器侧边栏扩展支持 YouTube 和普通网页的 LoreLab / Gemini 双引擎总结、B 站本地字幕总结。独立维护 npm lockfile，不并入 Python CLI / Skill 安装或组件同步链路。

## 成员清单

- `shared/types.ts`: 跨上下文消息协议、双模式枚举、任务数据结构与域名/存储键常量
- `shared/youtube.ts`: YouTube 视频链接识别与标准 watch URL 规范化工具
- `shared/video.ts`: 视频站与列表识别、B 站分 P 规范化
- `shared/cover-summary.ts`: 两站封面煤球的样式、悬停与点击行为，以及异步列表更新
- `shared/prompt.ts`: Gemini 视频及普通网页总结构建器
- `shared/local-summary.ts`: 受管原生消息连接、任务防重、网页标签页匹配和侧栏会话状态
- `shared/geminiDom.ts`: Gemini 网页编辑器定位、安全写入与发送按钮/回车提交封装
- `entrypoints/background.ts`: MV3 Service Worker，配置 sidePanel 行为、读取持久模式、提取网页正文与统一调度侧栏/封面/快捷键任务及全局快捷键 `Alt+Shift+Y`
- `entrypoints/sidepanel/index.html`: 当前来源/本地阅读区、按需加载的 Gemini 对话、按需授权入口和可拖动小煤球
- `entrypoints/sidepanel/style.css`: 深浅色侧栏、分组的竖排悬浮操作与内联引擎列表、降低透明度与动态效果适配、文末滚动留白和长文阅读排版
- `entrypoints/sidepanel/main.ts`: 侧边栏控制器，管理来源、视图切换、悬浮展开收起、可用引擎切换、本地结果和 Gemini 握手发送
- `entrypoints/sidepanel/dock-position.ts`: 小煤球拖动、四边吸附、分视图记忆和菜单避让
- `entrypoints/sidepanel/summary-markdown.ts`: 禁用原始 HTML、图片和链接的本地总结 Markdown 渲染
- `entrypoints/gemini.content.ts`: 校验直接父窗口为扩展后向侧栏移交当前 Gemini 文档的 MessagePort，同步主题并处理总结请求
- `entrypoints/gemini-panel.css`: 透出浏览器侧栏底色，只应用于完成侧栏握手的 Gemini 页面
- `entrypoints/video.content.ts`: YouTube 列表封面和标题定位
- `entrypoints/bilibili.content.ts`: B 站与 BewlyBewly 列表封面和标题定位
- `public/rules.json`: MV3 `declarativeNetRequest` 静态规则，仅对 `sub_frame` 移除 `gemini.google.com` 防嵌入响应头
- `public/icon/{16,32,48,128}.png`: 满占画布纯黑透明底 1.75× 放大眼 G3 小煤球多尺寸 PNG 图标（无白底框）
- `public/icon/soot-mark.png`: 满占画布纯黑透明底 1.75× 放大眼 G3 小煤球 `128×128` 标识（用于侧栏悬浮入口、空状态和两站煤球按钮）
- `native/install.py`: 在用户选定浏览器登记固定扩展 ID 的原生消息主机
- `native/host.py`: 验证 YouTube 或 B 站视频身份与网页正文快照，编排 LoreLab 提取、Codex 总结和 LoreLab 校验，逐阶段回传侧栏
- `native/public_captions.py`: 可选的 yt-dlp 公开字幕入口，使用原参数和出口，关闭浏览器 Cookie 库读取
- `tests/`: URL、Gemini 提示词和 DOM 适配，以及本地总结安全渲染的 Vitest 检查
- `package.json` / `package-lock.json`: 扩展子包 npm 依赖与版本锁
- `wxt.config.ts` / `tsconfig.json` / `vitest.config.ts`: WXT Manifest V3 配置、严格 TypeScript 配置与 happy-dom 测试配置
- `README.md`: 构建、测试与加载到 Ego Lite 的使用说明
- `.gitignore`: 忽略 `node_modules/`、`.output/`、`.wxt/` 与构建日志

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
