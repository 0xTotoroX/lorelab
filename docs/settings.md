# 本机 GUI 设置

配置台直接读取现有 LoreLab / Soota 配置，不维护另一份网页默认值。个人目录由 `lorelab workspace init PATH --activate` 初始化，普通文件夹即可，不要求 Git、Obsidian 项目或操作手册仓库。界面可选择已经初始化的目录；不在保存时自动初始化、搬动旧文件或迁移任务。

## 对应关系

| 界面内容 | 真实来源与保存位置 |
| --- | --- |
| 个人目录、知识库与子目录、幕布目标、清理前置条件 | `knowledge.runtime.config_path()` 选择的现有 JSON；保留未知字段和旧路径兼容 |
| 操作手册（可选） | 同一 JSON 的 `runbook` 路径，仅供 GUI 打开所在文件夹；不作为执行依赖 |
| 个人提炼要求 | 当前工作目录的 `profile/extraction.md`；普通文本编辑，无模型调用 |
| 采集输出、默认语言、音频、转写、更新与服务参数 | Soota `config.toml`；复用原 TOML 布局，保留非目标字段与注释 |
| 来源开关、禁用列表、按平台/能力的优先级、Monid/Treg/Weir 参数 | Soota `providers.json`，沿用 CLI 优先级 |
| 费用确认方式与最低余额 | Soota `payment-policy.json`，沿用配置模型 |
| 缓存、任务实际位置与受环境变量控制的设置 | 显示最终生效路径或值；环境变量覆盖项不可在网页保存 |
| Cubox / 幕布登录、服务密钥、浏览器会话 | 仍由各组件 CLI 管理；GUI 不显示凭据、不请求远端、不把命令存在说成登录成功 |

字段白名单主源为 `src/lorelab/settings_fields.py`，数据校验复用 `SootaSettings` 和工作目录的目的地隔离规则。`routing.priorities` 使用原有平台/能力 JSON；来源停用列表优先于单个组件开关。内部受管运行时字段、账号密钥和任意未知配置不进入界面。

文章、GitHub 项目、学习大纲是按任务选择的目标；分类判断由 Agent 读取 Skill、个人要求和目标知识库完成。GUI 不生成分类，也不新增任务执行入口。`delete_verified` 仅显示已有值，不能在页面授予清理权限；更换工作目录将它设为 false，旧任务的冻结授权不动。

## 保存与边界

- `GET /api/settings`：真实值、字段元数据、路径、组件入口、配置版本与本机会话凭据。
- `PATCH /api/settings`：只接受白名单修改和读取时的版本；在现有配置上局部合并，不覆盖未知字段。先校验全部改动，再以临时文件替换；普通写入失败时回滚本轮已写文件。多文件保存不是抵抗进程崩溃的数据库事务。
- `POST /api/settings/check`：同一校验流程，只检查不写入。
- `POST /api/settings/open`：只接受服务已登记的位置标识，打开文件夹；不接收任意命令或执行文件。

写入仅允许本机同源 JSON 和当前会话凭据，限制请求大小，不开启 CORS。版本基于配置、个人规则、工作区清单和有效值；重新读取会保留草稿，用户核对后可再次保存。后台按进程内锁串行处理，写前再次检查文件，不能据此声称阻止了所有外部程序并发。

保存不会启动任务、调用模型、购买服务、写入 Cubox / 幕布、删除原帖或提交 Git。目录变化只影响后续任务。现有任务与原材料保留原路径，`knowledge publish` 的保护不变。

## 维护

从源码启动时先 `uv sync --frozen`；组件源码更新后开发环境可用 `uv sync --frozen --reinstall-package soota` 重新构建本仓组件。不要把旧 Python 环境里的 Soota 当成当前配置契约。界面、服务与 CLI 应使用同一源码版本。

TOML 保全使用 [TOML Kit 的格式保留编辑](https://tomlkit.readthedocs.io/en/latest/quickstart/)，不自建字符串替换写入器。测试与浏览器验收见 [GUI 说明](../web/README.md)。
