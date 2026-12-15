# media

> 父级 [Soota](../../../AGENTS.md)

- `preview.py` 只读取来源元数据和有大小上限的静态图，或使用调用方提供的单张图。无整片回退。
- `download.py` 管理有界网络读取、媒体下载和重定向。
- `models.py` 定义媒体结构与限制。
- `probe.py` 校验文件、流及媒体类型。
- `service.py` 组织下载、验证与转换。
- `__init__.py` 暴露共享媒体接口。
- `preview_ego.py` 显式读取小红书图集的可见画面，核对页面和图序。
