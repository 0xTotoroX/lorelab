# extension/

> L2 | 父级: ../AGENTS.md

WXT + TypeScript + Vite + Vitest。LoreLab 浏览器侧边栏扩展源码，在原生侧边栏内嵌 `gemini.google.com` 并提供 YouTube 一键总结与快捷键呼出能力；独立维护 npm lockfile，不并入 Python CLI / Skill 安装或组件同步链路。

## 成员清单

- `shared/types.ts`: 跨上下文消息协议、任务数据结构与 Gemini 域名/存储键常量
- `shared/youtube.ts`: YouTube 视频链接识别与标准 watch URL 规范化工具
- `shared/prompt.ts`: 简体中文 YouTube 视频总结提示词构建器
- `shared/geminiDom.ts`: Gemini 网页编辑器定位、安全写入与发送按钮/回车提交封装
- `entrypoints/background.ts`: MV3 Service Worker，配置 sidePanel 行为、调度任务队列与全局快捷键 `Alt+Shift+Y`
- `entrypoints/sidepanel/index.html`: 侧边栏宿主页面，包含顶部操作条、状态提示与 Gemini iframe
- `entrypoints/sidepanel/style.css`: 沿用 LoreLab 灰紫深浅主题的侧边栏样式表
- `entrypoints/sidepanel/main.ts`: 侧边栏控制器，管理 iframe 握手发送、任务去重队列与剪贴板兜底
- `entrypoints/gemini.content.ts`: 仅在侧边栏内嵌 iframe 生效的 Gemini 内容脚本，严格跳过顶层标签页
- `entrypoints/youtube.content.ts`: YouTube 播放页与信息流卡片的 `Gemini 总结` 按钮注入器，纯 DOM API 创建节点（禁用 `innerHTML`）
- `public/rules.json`: MV3 `declarativeNetRequest` 静态规则，仅对 `sub_frame` 移除 `gemini.google.com` 防嵌入响应头
- `public/icon/{16,32,48,128}.png`: LoreLab 错榫标志多尺寸 PNG 图标
- `tests/{youtube,prompt,geminiDom}.test.ts`: URL 解析、提示词与 Gemini DOM 适配的 Vitest 单元测试
- `package.json` / `package-lock.json`: 扩展子包 npm 依赖与版本锁
- `wxt.config.ts` / `tsconfig.json` / `vitest.config.ts`: WXT Manifest V3 配置、严格 TypeScript 配置与 happy-dom 测试配置
- `README.md`: 构建、测试与加载到 Ego Lite 的使用说明
- `.gitignore`: 忽略 `node_modules/`、`.output/`、`.wxt/` 与构建日志

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
