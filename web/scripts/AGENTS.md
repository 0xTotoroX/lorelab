# scripts/

> L2 | 父级: ../AGENTS.md

- `bundle-standalone.mjs`：从 Vite 产物生成 dist/lorelab-settings.html，保留标准 dist/index.html 与 assets。
- `check-static.mjs`：独立入口、配置/运行接口边界、连接图直线主干/缓弯/几何边界与深浅主题对比度检查。
- `check-interactions.mjs`：使用 JSDOM 执行生产 bundle，检查实际目录、日常设置范围、隐藏参数保全、来源开关与停用名单协调、冲突、回执丢失后三处入口只读核对与草稿保护、概览联动、流光生命周期及含 tracking 回执的运行观测；网络由测试夹具提供，不验证像素布局。
- 代理交互覆盖单节点提示、节点与认证编辑、手动/自动及默认节点选择、差异脱敏、共享保存与草稿保护；代理接口真实文件事务另由 Python 设置测试验证。

报告写入已忽略的 output/。构建和检查不访问真实服务、账号或配置。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
