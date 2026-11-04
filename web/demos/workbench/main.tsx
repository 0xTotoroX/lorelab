/**
 * [INPUT]: React、正式配置台的主题与布局样式、独立 Workbench。
 * [OUTPUT]: 工作台 Demo 的专用入口；不导入正式 SettingsApp。
 * [POS]: 独立预览根节点。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import React from "react";
import { createRoot } from "react-dom/client";
import "../../src/theme.css";
import "../../src/settings/settings.css";
import "../../src/settings/layouts.css";
import "../../src/settings/responsive.css";
import "../../src/settings/obsidian-tokens.css";
import "../../src/settings/unified.css";
import "./workbench.css";
import { Workbench } from "./Workbench";
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Workbench />
  </React.StrictMode>,
);
