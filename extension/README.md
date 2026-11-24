# LoreLab 浏览器扩展

基于 **WXT + TypeScript + Vite** 构建的 Manifest V3 浏览器扩展，在 Ego Lite / Chrome 原生侧边栏中嵌入 `gemini.google.com`，提供 YouTube 视频一键总结与快捷键呼出能力。

## 核心功能

- **原生侧边栏内嵌 Gemini**：通过 Manifest V3 的 `declarativeNetRequest` 规则，仅针对侧边栏子框架移除防嵌入响应头，直接复用浏览器内已登录的 Google 账号。
- **YouTube 一键总结按钮**：
  - 视频播放页操作栏注入 `Gemini 总结` 按钮；
  - 首页、搜索页、列表卡片左上角注入 `Gemini 总结` 按钮，点击后无需跳转即可唤起侧边栏并自动填入、发送总结提示词。
- **侧边栏工具条与快捷键**：
  - 顶部工具条提供 **总结当前视频** 与 **新对话** 按钮；
  - 支持全局快捷键 `Alt+Shift+Y`（可在扩展快捷键页修改）一键呼出并总结当前视频。
- **安全写入与兜底**：自动发送失败时会将提示词复制到剪贴板并给出提示，不触碰普通独立标签页中的 Gemini。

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

## 加载到 Ego Lite

1. 运行 `npm run build` 生成 `extension/.output/chrome-mv3/`。
2. 在 Ego Lite 地址栏打开 `chrome://extensions/`，开启右上角 **开发者模式**。
3. 点击 **加载已解压的扩展程序**，选择 `extension/.output/chrome-mv3/` 目录。
4. 如需自定义快捷键，打开 `chrome://extensions/shortcuts` 修改 **在 LoreLab 侧边栏总结当前 YouTube 视频** 的绑定按键。
