---
name: lorelab
description: 用 LoreLab 处理资料与知识、将直链或 Cubox 设计收藏送入 Eagle，也用于 Soota 采集网页、公众号、视频和字幕，Cubox 收藏搜索、阅读、保存、分类与管理，幕布（Mubu）文档、节点、附件与导入导出。只提子工具名也适用。支持单来源分析、笔记、文章、按需总结、知识分类与合并、学习大纲、任务恢复、授权清理和安装维护。
---

# LoreLab

## 先选入口

统一使用 `lorelab`。直接操作某个工具时，只读下表对应的说明和任务需要的引用。原说明中的独立命令换成表中前缀，保留原参数、权限、预览和回读要求。不需要先初始化知识库。

| 需求 | 按需读取 | 命令前缀 |
| --- | --- | --- |
| Soota 抓网页、公众号、视频、字幕、媒体，管理采集方案、费用和恢复 | [Soota 采集说明](../../modules/soota/skills/soota/SKILL.md) | `lorelab tool soota --` |
| Cubox 搜索、阅读、保存、导入或管理收藏、标签、文件夹 | [Cubox 收藏说明](../../modules/cubox-cli/skills/cubox/SKILL.md) | `lorelab tool cubox --` |
| 幕布文档、节点、图片、附件和导入导出 | [幕布操作说明](../../modules/mubu-cli/SKILL.md) | `lorelab tool mubu -- --agent` |

例如 `cubox-cli folder list` 对应 `lorelab tool cubox -- folder list`。不要重复命令名或幕布的 `--agent`。查询和采集停在用户要求的结果，不自动总结、发布、清理或付费。整理多源知识、写文章或恢复交付时，使用下方 LoreLab 工作流，不绕过冻结状态重发底层写入或删除。

安装排查用 `lorelab doctor` 和 `lorelab skills list`。前者验证绑定的组件和本机入口，后者只列统一 Skill。入口存在不代表账号或云端交付已验证。

## Eagle 设计参考

用户要求收藏到 Eagle 时，使用 `lorelab eagle URL --to 目标目录` 或 `lorelab eagle --cubox-folder 来源目录 --to 目标目录 --limit 3`。先核对活动图库和候选，再按授权加 `--apply`。可限定 `--card-id`、`--library`，已有标签用 `--tag`。Mac 本机副本须显式 `--local-cubox`。小红书完整图集链接可用 `--ego --slide 2` 选图。视频只取静态封面。原址写进个人 Eagle 库，回复中不展示带参数的私密网址。未确认写入先回读，不删除来源。详情查 `lorelab eagle --help`。

## 资料与知识

Soota 获取来源文件与媒体。Agent 实读来源、理解和写作，审阅分类与合并。LoreLab 提取正文、校验提交、渲染产物，管理交付核对和任务恢复。

个人工作使用[用户工作区](../../docs/workspace.md)：`workspace show` 定位实际配置、个人要求、资料、内部状态与目的地，先读返回的 profile 及目标目录适用规则。新目录分为知识、资料、配置及 `.lorelab`；外部知识目的地继续用真实路径，不创建重复阅读入口。新工作区用 `workspace init` 明确创建与选择，不从维护者路径猜配置。通用能力在本产品中；私人 Runbook 只作操作参考，缺少它不阻塞正常安装或提取。源码、工作区与 Runbook 的关系见[文件架构](../../docs/layout.md)。

微信公众号来源网页和目录由 Soota 获取，正文提取与资料成文由 LoreLab 负责；tracking 可登记 gh_username/公开合集、导入 Soota catalog 或本机 wx biz-articles JSON，并核对 pos_num/idx。`pending/record` 区分有效文件、明确 remote_deleted 证据和失败待补；完整合集、本机覆盖与全号历史分别报告，不把验证页或目录缺失算成删除。具体命令和对账条件见[公众号核对](../../docs/tracking.md#微信公众号导入与完整核对)。

用户自己的流程保存在 `workspace show` 返回的 workflows（v2 为 `配置/个人要求/workflows/`，旧 v1 为 `profile/workflows/`），按本次任务实读后组合功能。阶段、对象、产物与写作要求属于个人流程；需要的新通用能力补进 CLI/代码，只有用户明确选入的完整公共流程才随产品分发。先实读 `workspace show` 返回的 `agent_rules`；旧版工作区仍按解析出的原路径使用。工作区是普通读写目录，不要求 Git 或独立 Obsidian。CLI 不解析执行 Markdown。

## 选择流程

按实际请求只读相关引用，不默认走完整条链：

| 请求 | 入口与规则 |
| --- | --- |
| 关注多个博主、比较账号更新、继续未完成的自定义阶段 | [追踪能力](../../docs/tracking.md)，`tracking add/list/check/resume/import/pending/record`；先读用户流程，目录检查不自动添加文章或定时执行 |
| 核对同一博主的跨平台账号、用少量视频比较字幕采集费用 | [账号核验与成本小样](../../docs/tracking.md#跨平台账号核验)，`tracking verify-accounts/identity-status/compare/comparison-status/comparison-resume`；先找候选主页、明确可信起点，再保存证据；同名不算核实，计费预留不算账单，失败不算免费可用 |
| 比较采集方案、保存或复用来源/预算预设 | Soota `plan create/select/run`；按采集说明展示方案并询问是否沿用，实际内容包再接续 LoreLab |
| 单来源分析、笔记、阅读文章或整包导出 | [内容处理](references/content.md)，正式命令 `lorelab content prepare-context/write-context/ingest/resume/render/export` |
| `/总结`（单篇或批量逐篇总结、同篇折叠保存与总表同步） | [单篇内容总结](references/prompts.md#单篇内容总结提示词)，正式命令 `lorelab content prepare-summary/write-summary/rebuild-summary-index`；默认 `--chat` 聊天交付不写盘，显式 `--save` 折叠写入阅读稿并同步 `配置/总结索引.md` |
| 提取有用内容、整理收藏或精炼已有文章（包括“瘦身”） | [内容提取主提示词](references/prompts.md#内容提取主提示词)；以知识和可复用原件的实际交付验收，不以缩短篇幅或删除数量验收 |
| 提取或改写前后核对 Prompt、代码、参数与链接 | `lorelab content check`；见[原件检查](../../docs/content.md)。只作机械核对，不能代替全文审阅 |
| 知识分类、查重与既有笔记合并 | [分类与交付](references/content.md#分类查重与交付)，由 Agent 审阅并按授权实施，CLI 不自动合并 |
| 按内容和反馈自适应分类、归类排序、查看与检索 | [图书馆契约](../../docs/library.md)，`lorelab knowledge library init/tree/catalog/evolve`；短名、一层优先，Agent 主动观察与复查，CLI 保留稳定身份、版本和回退 |
| 整理多源文章、知识归档或恢复交付 | [文章与交付流程](references/process.md)、相关[写作提示](references/prompts.md)；正式命令 `lorelab knowledge` |
| 已有文章的学习或复习大纲 | [按需学习任务](references/process.md#按需学习任务)，正式命令 `lorelab study` |
| 已采集大批 X 导出、逐帖决策与外部交付核对 | [集合账本](../../docs/collection.md)，`lorelab knowledge collection prepare/review/verify/status/feedback`；同帖可对应多收藏，清理按真实 Cubox ID |
| 从帖子提取 GitHub 项目、查重保存并在核验后按授权清理原收藏 | [GitHub 提取流程](../../docs/github-extraction.md)，`knowledge collection github scan/plan/save/verify`；原帖审阅及清理继续走同一 collection |
| 粘贴文本作为来源、接入已有内容包 | [来源准备](references/knowledge.md)，保留来源身份，不能把粘贴正文当成 URL 清单 |

明确授权的小样成本对比使用 `tracking compare` 保存固定来源和字幕要求；默认只规划，加 `--execute` 才执行。不因这一入口另存个人预设或要求重复确认已授权的免费测试。全部样本共享零付费默认上限，原支付策略继续生效；不自动 ASR、全量拉取或创建定时任务。Agent 实读账号证据、同一期版本和字幕覆盖后再采用结果；`--pair-reason` 只记录实读依据，不能编造。原内容包可复用。

## 内容与交付

普通采集默认停在来源文件（v2 工作区存放在 `.lorelab/content/<平台>/<来源ID>/`）。需要保存来源文稿时，使用 `content prepare-context` 取得内部提取结果和审阅请求，Agent 实读全文后提交 `content write-context`，将自然成段的来源文稿写到资料（已追踪博主归入 `资料/<博主名>/<原标题>.md`，非追踪归入 `资料/单篇收藏/<原标题>.md`），文件名及正文标题与来源原标题一致（同名异源或超长标题仅对文件名消歧），不固定叫 context.md；来源 URL、作者、平台、`source_id` 写入笔记属性，在 Obsidian 由 Bases 展示，正文不追加来源或处理说明；已有文章保留原结构；视频/音频在工作区《阅读稿》规则（`transcript-reading-v1`）下允许繁体转简体、补标点、顺句、合段、去纯口头停顿与合并纯同义重复，完整保留全部实质信息、条件、例外、语气强弱、例子、归属、数字与单位并完成双向核对（技术粗筛仅作辅助，旧版 `transcript-format-only-v1` 逐字策略保留兼容）。字幕结构中的编号、时间轴与证据映射留在内部文件，台词中的同名内容不删。用户输入 `/总结` 或明确要求单篇总结时，走 `content prepare-summary` 与 `content write-summary`（工作区 `配置/提示词/` 覆盖优先，无工作区时使用随包内置的完整《单篇内容总结》或点名 `--template gemini` 的《Gemini 侧栏原版》）；默认 `--chat` 在聊天交付不写盘、不建永久索引，显式 `--save` 时将总结作为受管折叠块写入对应阅读稿标题下方（若阅读稿尚未建立则返回 `waiting_context` 接续先完成阅读稿），与阅读正文分别核验 `body_sha256` / `summary_sha256` 并同步更新 `配置/总结索引.md` 的「可复用知识汇总」与「专有名词汇总」两张分类表。需要保存旧式单来源语义产物时使用 `lorelab content ingest/resume/render`；Soota 默认使用 `source`，保留一种实际可用格式即可，不要求固定 SRT/JSON/MD；显式旧目标和冻结任务继续兼容。明确要求知识整理时才选定目的地、阅读目标目录的 `AGENTS.md` 与相关既有笔记。个人分类、prompt 和路径由目标目录或用户配置提供，不放进共享 Skill。

用 `lorelab knowledge prepare --ids-file FILE` 接入明确选定的 Cubox ID，或用互斥的 `--bundles-file FILE` 接入 Soota v2 内容包。以返回的真实 JOB、来源、指纹和审阅模板为准。Agent 必须实读并判断来源完整性；程序校验不能证明语义覆盖。

分类、查重和合并既有笔记由 Agent 对照相关内容审阅；按当前授权单独实施合并并回读，保留人工内容。`knowledge publish` 仅写新路径或复用字节相同的文件，不自动覆盖或合并，也不为绕过冲突另存重复主题。

文章写成连贯、足够理解和使用的内容，可综合多个来源，不强制长度、要点数量或双份笔记。默认到文章写入并回读结束。只有明确学习请求才从选定文章启动 `lorelab study`；同批文章和大纲须显式 `--with-outline`。学习节点保留完整意思，层级反映真实关系，不拆碎句，不建立幕布回写 Obsidian 的索引。

先交付已有可靠知识，再补实际核心缺口。collection 可用 delivery_scope 和逐项带理由的 non_blocking_gaps 保存范围与非核心缺失；gaps 仍只列阻塞核心。部分内容有价值但核心仍缺时，retain 也登记真实 outputs，不能把全部保留项当作没有整理。核心、非核心的判定与清理条件见[集合契约](../../docs/collection.md#先交付可靠内容再补核心缺口)，不得通过缩小范围跳过原帖有价值部分。

默认保留收藏；仅适用的明确授权、完整来源覆盖和所选交付回读均满足后，才经 `knowledge cleanup` 预览和执行。资料不全与 GitHub 项目保留，内容包来源和 study 不清理原始资料。写入结果不确定时默认只读对账。collection 支持用户明确要求后的同 JOB 分批恢复：`cleanup --execute --resume --batch-size N`，只处理实时仍存在的原授权 ID；可用 `--max-batches 1` 小批验证。每批失败立即停，不自动重试、改原意图或另建任务绕过状态；普通文章批次及幕布仍不重发。具体字段和门槛见[集合契约](../../docs/collection.md)与[工作流契约](../../docs/knowledge.md)。

collection 的 `reviewed-no-yield` 仅用于来源与关键媒体已实读、文字充分却无新知识的项目：指纹一致、complete=true、gaps=[]、outputs=[]，填 no_yield_reason 并在 coverage 说明文字/媒体核对，不编空文章。未读媒体或来源不可得不能这样标。清理须另列精确 no_yield_ids，旧授权缺省为空，不静默扩大；feedback 继续只基于有真实输出的 processed。完整字段见[集合契约](../../docs/collection.md)。

首次清理在派发前因非目标变化而阻塞时，用 `collection preservation JOB` 只读定位；经人类明确确认保留变化并恢复后，才按[保全确认](../../docs/collection.md#首批派发前的非目标变化)追加精确记录，原基线/意图不改，再明确 resume。目标变化、无真实他批清理证据的缺失和未知派发不走此通道，不为通过校验忽略字段或新建任务。

未登记交付不等于没有价值：遇到 retain/outputs=[]，按[无交付项复核](references/process.md#无交付项复核)重读原帖目的、可独立贡献和相关旧文。完整教程或效果验证未齐，不自动阻塞已见作品、方法或准确入口；候选须实际交付回读后才登记。`status` 的 `retained_without_outputs`、逐项 `output_count/rationale/delivery_scope` 只展示冻结记录，不替 Agent 判断。

## 旧命令与任务

`lorelab content` 是语义内容与导出的正式入口，旧 `soota ingest` 的语义目标/导出参数、旧语义或交付任务的 `soota jobs resume` 和 `soota render` 仅作隐藏兼容转发，动态调用同一 Python 环境的 LoreLab，不从 PATH 另选产品。未安装 LoreLab 时明确报需要安装，在修改任务、预算或产物前停止；采集与原文包不依赖 LoreLab。详情见[内容兼容契约](../../docs/content.md#旧入口与恢复)。

`lorelab knowledge/study` 是知识与学习的正式入口，`lorelab init/batch` 保留为产品别名。旧 `soota knowledge/study` 仅转发原参数，需要已安装 LoreLab；独立 Soota 不再包含工作流实现。旧 `lorehub` 命令、Python 入口和 Skill 继续保持移除。

旧 JOB 按原 ID/绝对路径继续，task/item 身份、source 证据、预算、产物及冻结 schema、来源指纹和原清理条件不变。配置路径、旧环境变量和共享写锁见[兼容说明](../../docs/knowledge.md#配置独立组件与兼容入口)。不复制私人配置、不搬动任务目录或更改历史授权。

## 安装与组件维护

首次安装和源码更新先读[Agent 安装指引](../../docs/agent-install.md)，详细参数见[安装与恢复](../../docs/installation.md)。使用用户提供的实际仓库地址；本地 Agent 按 macOS 或 Linux `install.sh` / Windows `install.ps1` 选择入口，自动准备缺失工具链并从绑定源码安装 LoreLab、三个组件和统一 Skill，不要求下载 LoreLab 安装包。

`setup --non-interactive` 保留已有配置，只合并显式目的地；不猜知识库路径，检查账号须显式 `--check-accounts`。同名外部内容不覆盖，沿用已有 prefix 和任务。普通更新用 `lorelab update --check`、`lorelab update`；从指定源码更新用 `--from CHECKOUT`，或 `--repo REPOSITORY --ref REF`。来源由安装记录保存，更新使用独立快照，不修改用户工作区；相同内容校验后复用，不重复构建。

作为[LoreLab 插件](../../docs/plugins.md)加载时，先按 RUNTIME 检查 `doctor --plugin-root`。插件只分发统一 Skill、组件文档和安装指引，没有 CLI 或运行安装包。缺少 CLI 时由本地 Agent 从用户选择的仓库安装，安装和 setup 带 `--no-skills`，避免重复全局注册。CLI 与插件源码版本需匹配；不修改宿主缓存，不把静态检查或其他平台验证写成 Windows 实机验收。

安装或维护授权不额外授权语义改写、知识库写入、云端发布或删除来源。

组件源码和对应 Skill 在 `modules/` 内维护；语义校验、渲染与导出源码在 `src/lorelab/content/`，知识与学习工作流在 `src/lorelab/knowledge/`；通用功能使用规则和选入的公共流程在本 Skill 中维护，个人流程保存在用户工作区。三个组件的唯一修改入口是对应 `modules/cubox-cli/`、`modules/soota/`、`modules/mubu-cli/`，独立仓库由单向同步生成；开发、同步或发布时读[同步与发布](../../docs/releases.md)。审阅验证后刷新组件锁并提交，`components sync NAME --source CHECKOUT`（NAME 为 cubox、soota 或 mubu） 默认预览，`--execute` 才推送；`release prepare/publish` 仍只联动 LoreLab 与 Soota 两包版本和标签。独立修改、过期源或标签冲突先停止核对，不强推、不改回执跳过校验。`components export` 仍只导出完整源码及 Skill，不自行推送。同步/发布授权与用户内容交付授权分别核对；版本就绪不代表云端工作流已启用。

维护开发仓库时，`components verify/refresh/export` 显式带 `--source CHECKOUT`；省略时使用当前绑定源码，不能把已安装的快照当作开发主源。

个人账号、凭据、资料和执行记录留在用户配置、状态目录或指定知识库中，核对其 Git 与同步边界。历史安装 prefix 包含绝对路径，升级原位切换，不为改名搬动安装目录。

`github scan` 的文字候选与 Agent 媒体补充不证明整帖完整；`github verify` 只产生真实项目卡引用，仍须把原帖其他价值及缺口纳入 review。保存先预览，当前授权内再 `save --execute`；超时或异步未读回时仅核对，不删除意图或另建集合重发。原件检查工具与 GitHub 流程不得引用用户 Runbook 中的私有脚本作为必需实现。
