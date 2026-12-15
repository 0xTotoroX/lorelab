# LoreLab

Python 3.12+ 产品层 + Go Cubox CLI + Python Soota / 幕布 CLI + React / TypeScript 配置台 + WXT / TypeScript 浏览器扩展。

界面工作从[设计系统](web/DESIGN.md)进入。配置台先查[配置与诊断](web/DESIGN.md#配置与诊断)，网页入口与侧边栏先查[来源与交互](web/DESIGN.md#在网页上选中一份资料)。

## 职责与目录

- `modules/`：自有组件源码，各模块保留独立入口、Skill、测试和许可证。组件原有 AGENTS.md 继续适用。
- `src/lorelab/`：产品 CLI、用户工作区、组件定位、安装检查；`content/` 唯一实现语义目标、原件检查、分析提交校验、渲染与整包导出，复用 Soota 采集；`knowledge/` 管理文章、GitHub 项目提取交付、学习与授权清理，内部语义操作调用 `content/`。
- [src/lorelab/eagle/](src/lorelab/eagle/AGENTS.md)：独立的静态预览交付。读取直链或 Cubox 目录，复用 Soota 有界取图，写入并核对本机 Eagle。
- `src/lorelab/tracking/`：通用关注名单、跨平台账号核验与成本小样、跨账号目录检查、差异和独立阶段回执，复用 Soota；不内置用户的字幕到文章流程。
- `web/`：配置与运行管理 GUI 源码；统一灰紫主题、可折叠导航与运行观测。运行观测经 `src/lorelab/monitor/` 只读展示实际任务记录；`settings.py` / `settings_fields.py` 把现有本机配置、个人规则与文件位置映射到 GUI，保留原配置契约与未知字段。运行与验证见 `web/README.md`。
- `extension/`：LoreLab 浏览器侧边栏扩展源码（WXT + TypeScript），默认由 Gemini 总结网页和 YouTube 视频，B 站经授权由 LoreLab 提取当前分 P 字幕后交给 Gemini。独立登记的原生消息主机仅在用户选择本地总结时调用 Codex CLI。扩展及 npm 依赖独立于 CLI / Skill 安装链路。使用与验证见 `extension/README.md`。
- `skills/lorelab/`：单来源分析、笔记、文章、分类审阅、学习、交付、清理与产品维护。产品只注册 lorelab 命令与同名 Skill，既有子命令兼容。采集规则在 Soota Skill 维护，Cubox/幕布的服务操作约定留在各自 Skill。
- `packaging/`：本地 Agent 源码安装、跨平台工具链、注册事务与纯 Skill 插件打包；只从本仓库构建组件，禁止自动切换到原作者发行包。
- `tests/`：产品安装、版本绑定、旧入口移除及数据兼容测试；知识状态恢复及写入边界测试位于 `tests/knowledge/`，GUI 配置保全与 HTTP 边界在 `tests/test_settings.py`。
- `docs/`：已实现使用说明、架构及组件维护方法。

## 约定

### 来源文件、资料文稿与知识

新流程按 `.lorelab → 资料 → 知识` 分工：Soota 只采集可供提取的来源文件，取得一份实际可用的 JSON/SRT/VTT/HTML/Markdown 等即可，不为每个来源凑齐 SRT、JSON、MD。`source` 是新采集的默认目标，文件与获取证据保存在内部来源包；是否足以成文由 LoreLab 实读、提取和审阅确认，文件获取成功不等于全文完整。

LoreLab `content prepare-context/write-context` 负责来源提取、Agent 成文和核验；`content prepare-summary/write-summary` 负责按需单篇总结、同篇折叠保存与 `配置/总结索引.md` 两张独立分类汇总表。context 是单来源的完整可读文章，交付文件名及正文标题与来源标题一致（仅对文件系统非法字符作最小替换，同名异源仅文件名消歧），按已追踪作者或 `单篇收藏` 存放，不固定命名为 `context.md`；来源 URL、作者、平台、`source_id` 写入标准笔记属性，在 Obsidian 由 Bases 读取展示，正文不另加来源节或处理说明。来源文稿：已有文章保留原文结构；视频/音频在工作区《阅读稿》规则（`transcript-reading-v1`）下允许繁体转简体、补标点、顺句、合段、去纯口头停顿和合并纯同义重复，完整保留全部实质信息、条件、例外、语气强弱、例子、归属、数字与单位并由 Agent 完成双向核对（技术粗筛仅作辅助，旧版 `transcript-format-only-v1` 严格逐字策略保留供旧任务与显式调用兼容）。只剥离字幕结构字段，台词中的同名内容仍保留；正文无结构时间轴或定位编号。受管折叠总结区与阅读正文分别核验哈希（`body_sha256` / `summary_sha256`），证据与回执留在 `.lorelab/content/<平台>/<来源ID>/`。知识层才做主题综合、提炼、去重与合并，且从阅读笔记取材时仅提取纯净阅读正文。CLI 不自行调用模型。

旧 v1/v2/v3 技术 context、显式旧采集目标、语义任务与知识任务继续按原契约恢复，不将其逐句文本当成新版资料文稿；不批量重写、搬动或清理历史内容。下述旧 context/正文包约定适用于这些兼容路径。新可读文稿通过审阅回执接入 knowledge，来源文件、文稿和回执均核验、冻结。调整边界时同步代码、文档、Skill 与地图，个人内容不随原则更新而重写。

本仓库是产品开发主源。`components.lock.json` 记录导入来源提交及当前源码指纹，修改组件或 Skill 时同步刷新并验收。原作者仓库仅为人工选择的补丁来源。独立源码导出与组件命令必须持续可用。

Cubox、Soota、幕布的源码、测试、文档与 Skill 只修改对应 `modules/cubox-cli/`、`modules/soota/`、`modules/mubu-cli/`。三个独立仓库都是单向生成的发行出口；`components sync {cubox,soota,mubu}` 从已提交、指纹一致的主源生成后继提交，保留原历史，拒绝独立修改、倒退与强推。`release prepare/publish` 统一准备两包版本和配对标签，GitHub 工作流分发源码与纯 Skill 插件；具体契约见 `docs/releases.md`。首次历史接入只保留原提交图，不以旧根目录覆盖产品源码。

所有个人账号、路径、原始收藏、执行记录与发布草稿保存到用户配置/状态目录，不进入本仓库或发行包。公开文档不写个人计划。流程默认保留收藏；仅按当前用户明确授权执行已核对项目的清理，GitHub 项目保护与资料不全保留由流程校验。

用户工作区由 `workspace` 命令定位与初始化，v2 根目录分为知识、资料、配置与 `.lorelab` 内部状态，调用方通过 `workspace.layout` 统一解析；旧 v1 配置与冻结任务原位兼容。通用提取提示词、检查与交付代码必须随产品分发，不依赖私人 Runbook。Runbook 只作操作参考，可链接到工作区 profile；工作区和冻结任务使用实际目录。架构与各目录边界见 `docs/layout.md`，工作区契约见 `docs/workspace.md`。

个人流程归用户，保存在工作区解析返回的 workflows（v2 `配置/知识/个人要求/workflows/`，v1 `profile/workflows/`），由 Agent 实读并组合通用 CLI。流程需要的通用功能补进产品源码及对应组件；只有用户明确选择的完整公共流程才进入产品，不默认将个人用例收编为 Skill 或内置工作流。目录比对与字幕、文本、文章等阶段独立，跟踪契约见 `docs/tracking.md`。工作区是普通读写交互目录，不要求 Git、Obsidian 或维护者 Runbook。

内容理解、全文审阅、语义写作与分类查重合并由 Agent 按 LoreLab Skill 完成；CLI 不调用模型、不推断分类。LoreLab `content/` 校验并保存 Agent 提交、渲染与导出；`knowledge/` 管理来源快照、审阅冻结、交付核对、恢复和授权清理。普通 ingest 默认到原文 context 结束，不擅自改写。显式知识任务默认写成完整、连贯的文章并回读，可综合多个来源，不强制长文或双份归档；明确要求学习时才从选定文章发起独立 study，或显式启用同批大纲。学习节点保留完整含义，不固定分支数量，不建幕布返回 Obsidian 的索引。已有文件冲突由 Agent 在当前授权内另行审阅合并并回读，保留人工修改。`knowledge publish` 只写新路径或复用相同 bytes，不能宣称自动覆盖、合并或更新已有笔记。普通聊天总结不要求入库，不强加文章前置或三点格式。Cubox 与幕布只通过各自 CLI 操作，不接入服务私有 API。

内容契约主源是 `docs/content.md`，知识与学习流程主源是 `docs/knowledge.md`；操作与语义指导在 `skills/lorelab/references/{content,process,prompts}.md` 维护。Soota 新任务默认 `source`，可显式获取 `video/audio/transcript/images/data`；`context/markdown` 仅兼容旧请求；`note/article/analysis/outline` 及 `--destination/--vault/--subdir` 的实现全部归 LoreLab content。采集与原文包独立不依赖 LoreLab；`Analysis`、`KeyPoint`、`Chapter` 与所有语义渲染实现归 `src/lorelab/content/`，分析 schema 位于主仓 `schemas/analysis.v1.json`。Soota 的旧 `TaskSpec` 语义词/目标字段和 `AnalysisManifest` 状态只作数据兼容，不据此保留语义执行或导出实现。产品统一使用 `lorelab` 和 `lorelab tool {soota,cubox,mubu} -- …`，组件说明按需读取。`lorehub` 命令、Python 兼容包及 Skill 已移除。既有知识任务通过 `lorelab knowledge/study` 按原路径继续；旧 `soota knowledge/study` 仅兼容转发；旧 `soota ingest` 的语义目标/导出参数、旧语义或交付任务的 `soota jobs resume`、`soota render` 仅作隐藏桥，动态调用同一 Python 环境的 LoreLab content，不从 PATH 另选产品。未安装 LoreLab 时明确报需要安装，在修改任务、预算或产物前停止。原 task/item 身份、source 证据、路径、费用预留与产物保持；交接身份、指纹、目标不变时保留 `analysis-request.json` 原字节和冻结 hash，旧配置不静默复制或放宽删除；历史 prefix、配置、环境变量与共享写锁名称保留用于数据兼容，不要求恢复旧入口。内容包来源只读，不调用 Cubox 或删除来源。

测试与构建命令以 README 和 packaging 说明为准。变更结构时更新对应模块地图。实现完成后本地提交，不自动推送或发布。

GUI 的开发主源为 `web/`，只维护已确认的后台配置与运行管理界面，不恢复旧阅读稿或历史布局选择器。前端使用自己的 npm lockfile；Node 与前端产物不加入现有 CLI / Skill 安装链路。真实后端接入前必须按现有 CLI 和配置契约逐项映射，不把示例端点、预算或任务字段当成真实接口。

安装以用户提供的仓库为入口，macOS / Linux / Windows 在本机从锁定源码构建，不要求维护者提供安装包。插件仅含一个 LoreLab Skill、三份组件说明、引用文档与安装指引；不要重新内置 CLI、依赖或运行包。源码更新使用独立 Git 快照，保留开发 checkout、旧 release、配置和任务。平台验收必须区分实际机器、交叉编译与模拟测试。
