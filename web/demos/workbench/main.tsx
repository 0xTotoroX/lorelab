/**
 * [INPUT]: React、正式 SettingsApp 与唯一样式入口。
 * [OUTPUT]: 默认打开运行观测的独立预览，不保留第二份实现。
 * [POS]: 只提供独立端口；功能和设计主源均在 web/src/。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import React from "react";
import { createRoot } from "react-dom/client";
import "../../src/settings/styles.css";
import { SettingsApp } from "../../src/settings/SettingsApp";
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <SettingsApp initialPage="diagnostics" initialDiagnosticView="runs" />
  </React.StrictMode>,
);
