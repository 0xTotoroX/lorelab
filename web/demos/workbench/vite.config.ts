// [INPUT]: web/ 的锁定 Vite / React 工具链。
// [OUTPUT]: 独立 Demo 开发服务与构建产物，不改变正式入口。
// [POS]: 工作台预览的专用构建配置。
// [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  base: "./",
  plugins: [react()],
  cacheDir: ".cache",
  server: { host: "127.0.0.1", port: 43174, strictPort: true,
    proxy: { "/api/runs": { target: "http://127.0.0.1:43177", changeOrigin: false } },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    modulePreload: false,
    cssCodeSplit: false,
  },
});
