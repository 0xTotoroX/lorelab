# lorelab/

> L2 | 父级: ../../AGENTS.md

- `__init__.py`：统一产品版本。
- `cli.py`：安装检查、统一 Skill 目录、组件命令转发；content/knowledge/study 以及 init/batch 别名进入产品工作流。
- `runtime.py`：受管组件版本绑定和命令转交；知识配置委派产品 knowledge 模块，区分全局选择器和当前库显式覆盖。
- `components.py`：组件及 Skill 指纹、来源记录与独立源码导出。
- `component_sync.py`：已提交 Cubox、Soota、幕布的单向导出、历史衔接、分歧检查与普通快进推送。
- `release_versions.py`：两包版本、Python/uv 元数据和组件锁的一次性准备及回滚。
- `releases.py`：两仓库标签预检、配对发布与中断后核对恢复；不覆盖既有版本。
- `maintenance.py`：源码/旧包 setup/update 参数及受管 prefix 定位，复用 packaging 安装器。
- `setup.py`：合并用户配置、注册路径和 shell PATH；可选只读账号检查。
- `workspace.py`：新建 v2 使用平铺配置与内部 Agent 规则，旧 v1 和分组 v2 保持原路径；v1/v2 工作区初始化与统一路径解析；新目录区分知识、资料、配置与 .lorelab 内部状态；不依赖 Runbook，不迁移旧任务。
- `settings.py`：真实 GUI 配置、个人规则与文件位置适配；版本校验、局部保存及目录检查。
- `settings_fields.py`：配置字段白名单、显示分组与环境覆盖说明。
- `settings_proxy.py`：代理节点的脱敏 GUI 快照、只写认证编辑与本机节点来源引用，复用 Soota 模型、编码和配置锁。
- `updates.py`：本地包和 HTTPS 清单、哈希下载缓存、安全展开及整套更新。
- `plugins.py`：聚合插件及旧四入口插件与 CLI 源码身份、文件哈希匹配检查。

- [eagle/](eagle/AGENTS.md)：从链接或 Cubox 目录交付可预览的图片或书签，回读目标图库。
- `content/`：单来源分析、笔记、文章、大纲与内容包导出；复用 Soota 采集和原任务存储。
- `tracking/`：通用关注名单、跨平台账号证据、字幕成本小样、多账号目录差异、共享费用检查与恢复、用户定义阶段的队列和文件回执。
- `knowledge/`：跨来源审阅、文章、学习、交付核对与授权清理的唯一实现。
- `monitor/`：只读任务记录投影和本机 HTTP 服务；设置路由调用 settings，不执行或恢复工作流。

语义提交、渲染、受保护导出及旧语义任务恢复归 `lorelab.content`；跨来源知识流程与交付归 `lorelab.knowledge`。采集、解析、context 与采集任务恢复归 Soota。旧语义或知识命令仅转交本产品，已有任务按原路径读取，不保留第二份工作流代码。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md

- `source_updates.py`：明确源码或记录仓库的候选获取、核对与候选安装器调用。
- `windows_path.py`：setup 的 Windows 用户 PATH 保存、失败恢复和成功后的桌面通知，不改系统级 PATH。
