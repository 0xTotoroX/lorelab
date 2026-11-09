# monitor tests

> L2 | 父级: ../../AGENTS.md

- `test_records.py`：真实 JobStore 写入后的只读投影、更新、聚合、脱敏、缺失/损坏/符号链接与大批次截断；跨输入连线隔离、分析/导出分支与产物名称限制。
- `test_tracking_records.py`：追踪批次与已登记归档回执、保全字节/mtime、损坏记录及符号链接拒绝；不回读原件。
- `test_server.py`：本机 HTTP 接口、同源与 Host 边界、运行写入拒绝、路径限制和 CLI 注册；设置 HTTP 验证在 ../test_settings.py。

所有写入仅发生于 pytest 临时目录，不调用真实采集、模型或知识库。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
