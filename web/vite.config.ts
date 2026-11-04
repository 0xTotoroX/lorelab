import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
export default defineConfig({
  root: "src",
  base: "./",
  plugins: [react()],
  server: {
    host: "127.0.0.1", port: 43175, strictPort: true,
    proxy: { "/api/runs": { target: "http://127.0.0.1:43177", changeOrigin: false } },
  },
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: "../dist",
    emptyOutDir: true,
    modulePreload: false,
    cssCodeSplit: false,
    rollupOptions: {
      output: { format: "iife", entryFileNames: "assets/settings.js" },
    },
  },
});
