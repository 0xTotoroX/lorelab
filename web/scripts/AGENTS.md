# scripts/

> L2 | 父级: ../AGENTS.md

- `bundle-standalone.mjs`：从 Vite 产物生成 dist/lorelab-settings.html，保留标准 dist/index.html 与 assets。
- `check-static.mjs`：独立入口、配置/运行接口边界、连接图几何边界与深浅主题对比度检查。
- `check-interactions.mjs`：使用 JSDOM 执行生产 bundle，检查日常设置范围、隐藏参数保全、来源开关与停用名单协调、冲突/草稿保护、概览联动、流光生命周期及运行观测；网络由测试夹具提供，不验证像素布局。

报告写入已忽略的 output/。构建和检查不访问真实服务、账号或配置。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
