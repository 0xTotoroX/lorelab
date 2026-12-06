# 单来源内容处理与导出

## 来源文件到资料文稿

新流程分为 Soota 文件采集、LoreLab 单来源成文和 knowledge 主题综合三个阶段。Soota 默认 `--want source`，只保留实际获得的一种来源文件，不要求同时生成 SRT、JSON、MD。JSON3、SRT、VTT、HTML、Markdown 等按实际格式交接；来源文件和获取记录在 `.lorelab`，获取成功不代表全文完整。独立 Soota 不需要 LoreLab 即可采集文件。

```sh
soota ingest "https://example.org/source" --want source --max-cost 0 --json
lorelab content prepare-context /path/to/source-bundle/manifest.json --output /path/to/materials/source --json
lorelab content write-context /path/to/context-request.json --submission /path/to/context-submission.json --json
lorelab content prepare-summary youtube/Example001 --template default --json
lorelab content write-summary /path/to/summary-request.json --submission /path/to/summary-submission.json --chat --json
```

B 站普通 BV 播放链接的 `?p=N` 指定分 P。LoreLab 复用 Soota 与 OpenCLI 采集该 P 的已有字幕。第 1 P 延续原来源键，其他分 P 使用 `bilibili:video:<BV号>-p<N>`，独立保存来源与总结。调用方可用 `prepare-summary --source-id 身份` 在采集前核对链接，在创建总结请求前核对实际来源包。

`prepare-context` 也可直接接受链接、本地文件或工作区来源键（`<平台>/<来源ID>`）：先定位或调用 Soota 获取来源（在 v2 工作区写入 `.lorelab/content/<平台>/<来源ID>/`），再由 LoreLab 发起格式提取，返回 `waiting_context`（退出码 2）、内部 extraction 和审阅请求；仅拿到分享卡片或简介（`scope=preview`）时拒绝进入全文资料目录。工作区未指定 `--output` 时，已追踪博主默认输出到 `资料/<博主名>/<原标题>.md`，非追踪来源输出到 `资料/单篇收藏/<原标题>.md`。 公众号正文统一在 `资料/微信公众号/` 下，已追踪账号按公众号名归档，其余进入该目录的 `单篇收藏/`；已导入的年月路径按迁移记录复用。Agent 必须实读完整提取结果及必要原件：已有文章保持原文结构；口语视频/音频在工作区《阅读稿》规则（`transcript-reading-v1`）下允许繁体转简体、补标点、顺句、合段、去纯口头停顿和合并同义重复，完整保留全部实质信息、条件、例外、语气强弱、例子、归属、数字与单位并完成双向核对（技术粗筛仅作辅助，旧版 `transcript-format-only-v1` 严格逐字策略保留供兼容与显式调用）。只剥离字幕格式中的时间轴与编号，台词中原有的同名内容仍保留。来源缺失情况写入任务记录，不在文稿中补写编者说明或猜测。当前该入口支持已接入的文本、HTML 和字幕格式；二进制文档及无字幕音视频明确要求专用提取器，不自动调用语音识别或下载模型。

单篇总结通过 `prepare-summary` 与 `write-summary` 按需触发：默认聊天交付不写盘、不建永久索引；显式 `--save` 时折叠写入同一来源阅读稿标题下方（`<!-- lorelab:summary:start ... -->` … `<!-- lorelab:summary:end -->`），与阅读正文分开计算 `body_sha256` 与 `summary_sha256`，保护人工修改并同步更新 `配置/总结索引.md` 中的「可复用知识汇总」与「专有名词汇总」两张分类表。若保存总结时阅读稿尚未建立，返回 `waiting_context` 待写请求供 Agent 接续完成完整阅读稿后自动折叠写入。点名 `--template gemini` 时保留 Gemini 原版四节结构并按《选用》通用定位规则控制时间戳。

提交包含 `source_fingerprint`、`reviewed_complete: true`、`context_markdown`。新请求使用 schema v2，交付文件为 `<来源原标题>.md`，正文 H1 与原标题一致，仅对文件系统非法字符作最小替换；旧 schema v1 请求保留原路径和校验，不自动迁移。`write-context` 核对来源未变、正文标题及格式后，将 `title/url/author/platform` 写入 YAML 笔记属性，保留提交中的 tags、aliases 等未知属性。来源信息可由 Obsidian Bases 展示，正文不另加来源节、处理过程或重复说明。资料文稿与内部证据、`context-receipt.json` 分开保存。

字幕请求另提供内部 `formatting-source.txt`：逐个原片段通过固定版本 OpenCC `tw2s` 作繁简转换，不替换地区词汇。`write-context` 从经来源指纹核验的源文件重新提取，要求候选正文逐字、按序保留简体基准与原有符号，仅允许新增标点及调整空白，并核对数字和英文词串边界；不能靠删除请求中的提示词绕过检查。回执的 `transcript_fidelity` 保存规则版本、片段数、字符数、基准 hash、数字/英文核验结果及转换版本。字符检查不能证明新增标点没有改变含义，Agent 仍须逐句审阅。来源不变时可刷新旧字幕请求的整理提示，不自动改写已交付正文。

不同的已有文稿默认不覆盖，相同字节可复用。当前授权包含明确修订时，可在审阅新稿后使用 `write-context --replace-reviewed`；仅当旧文稿与已登记回执、同一来源及交付路径全部一致才替换，未登记的人工改动仍停止。修订提交须携带应保留的原笔记属性；此选项不是通用强制覆盖。

资料文稿是单个来源的文章；知识文章再按主题综合、提炼、去重和合并。知识任务的 `--bundles-file` 可列入 `context-receipt.json`，同时冻结来源文件、文稿和回执。既有正文不随本次边界调整而重写。

## 兼容内容任务

下述 v1/v2/v3 原文包、技术 context、语义 ingest/resume 和导出契约保留供显式旧入口与冻结任务恢复；其中逐句 context 不表示新版可读资料文稿。新采集和来源文稿使用上面的入口，不能把兼容路径当作新的默认成文流程。

`lorelab content` 接收链接、本地文件或已有内容包，复用 Soota 获取原文，再校验、保存 Agent 提交的分析、笔记、文章或大纲。内容理解与写作由 Agent 完成，CLI 不调用语言模型。普通聊天总结可以直接使用已有正文，不要求创建任务或写入知识库。

## 可选的原件与控制包分离

未设置 `storage.control_dir` 时保留原有 v1/v2 路径和格式。显式设置后，新采集请求把 `output_dir`（或 `--output`）作为原件根，把 `storage.control_dir` 作为控制包根，按同一来源身份在两个根下建立条目目录。`storage.jobs_dir` 独立指定新任务记录目录；缺省仍是原 `data_dir/jobs`，不改变 `data_dir`、全局费用账本、缓存或凭据位置。

例如以下均为占位路径，可写在 Soota 全局配置或其显式引用的偏好 TOML 中：

```toml
[soota]
output_dir = "/path/to/workspace/raw"

[storage]
control_dir = "/path/to/workspace/.lorelab/packages"
jobs_dir = "/path/to/workspace/.lorelab/state/soota/jobs"
```

新包使用 `schema_version = 3`：`manifest.json`、`context.md`、结构化正文/字幕 JSON、分析及接续文件位于控制包；`body.md`、时间轴字幕、所选字幕导出、媒体、图片和原始数据位于显式的 `raw_root`。manifest 每项产物登记 `storage`（`raw` 或 `control`）、根内相对路径、大小和 SHA-256。两根不得重叠，不允许 `..`、绝对产物路径或符号链接逃逸。修改原件会使校验和后续分析失败。

程序读取使用 `load_bundle` 和 `artifact_path(folder, bundle, name)`，不能把所有文件都拼在控制目录下；`safe_path` 只负责单根边界检查。`write_bundle(..., raw_root=...)` 显式创建 v3，既有 v1/v2 包不会被重新标记成 v3，也不会因偏好改变而搬动。CLI 结果的 `output`、`manifest`、`context` 指向控制包，v3 另返回 `raw`。知识来源输入接受 v2/v3，冻结实际原件路径及哈希，源包保持只读。

新请求冻结 `TaskSpec.output` 和 `TaskSpec.control_dir`。恢复先读取原 job 记录的 `spec_path`，继续使用同一请求目录、预算、来源及 task/item 身份。更换 jobs 配置后，可以用原 `<jobs>/<id>.json`、原任务目录或其 `request.json` 的绝对路径恢复；仅传 ID 时也会检查原 `data_dir/jobs`。不手改冻结 manifest 或复制旧任务后重开预算。

`lorelab content ingest --control-output PATH` 可为一次任务明确处理记录目录，不修改全局偏好。知识批次把来源快照的工作副本放在任务内 `raw/`，处理包放在同批 `bundles/`，校验仍限定在本批目录内；用户提供的原始资料保持原位。

Soota 全局 `[soota].preferences_file` 可指向可选用户 TOML；`SOOTA_PREFERENCES_FILE` 优先。偏好文件只覆盖显式填写的配置键，不把未填写的默认值覆盖回全局设置，环境变量仍优先；路径型偏好相对该 TOML 所在目录解析。`settings.preferences_path` 暴露实际文件路径，文件尚不存在时保持原设置，语法损坏时报错停止。凭据、全局账本目录与独立付款策略不从偏好文件迁移。独立 Soota 与 LoreLab 使用同一加载器。`SOOTA_CONTROL_DIR`、`SOOTA_JOBS_DIR`、`SOOTA_OUTPUT_DIR` 可分别覆盖三处路径；只应为新任务选择新布局。

## 选择入口和目标

| 请求 | 入口 |
| --- | --- |
| 获取视频、音频、字幕、原文、图片或数据 | `soota ingest`；恢复使用 `soota jobs resume` |
| 单来源分析、笔记、阅读文章或大纲 | `lorelab content ingest`；提交使用 `lorelab content resume` |
| 对已有包校验并保存分析结果 | `lorelab content render` |
| 将已有包导出到明确目录 | `lorelab content export` |
| 列出本地 Markdown 原件，或核对整理前后的原件保全 | `lorelab content check FILE [--before OLD]` |
| 将选定 Cubox 收藏或内容包组织成知识文章并核对交付 | `lorelab knowledge`，见[知识流程](knowledge.md) |
| 从明确选定的已有文章制作幕布学习树 | `lorelab study`，见[独立学习任务](knowledge.md#独立学习任务-study) |

兼容采集任务支持 `video/audio/transcript/context/markdown/images/data`；新 source 和可读文稿使用本文开头的新流程。`markdown` 保存源正文，不意味着语义改写。`note/article/analysis/outline` 由 LoreLab content 处理；它也可组合采集目标，例如 `context,note`。知识归档、幕布交付和来源清理都不是单来源分析的隐含步骤。

## 获取来源并接续写作

以下路径与 ID 均为占位符，执行时使用实际输入及返回值。

```sh
lorelab content ingest "https://example.org/article" --want context,note
lorelab content ingest /path/to/source-bundle/manifest.json --want analysis
lorelab content resume JOB --analysis /path/to/submission.json
```

`ingest [INPUT]` 的来源获取复用 Soota 的输入解析、Provider、预算、缓存和产物校验；不另建下载或正文解析流程。已有内容包可复用符合请求的原文与媒体。采集条件、输入清单和费用规则见 [Soota 采集任务](../modules/soota/docs/tasks.md)。本地 TXT 是正文输入，`--inputs-file` 是链接或路径清单；粘贴的正文先原样保存为独立 TXT，不把它当成分享链接清单。

原文就绪后，语义任务以 `waiting_analysis` 等待 Agent。内容包里的 `analysis-request.json` 给出所选目标、真实 task/item 身份、当前 context 指纹、提交 schema 和接续信息。Agent 读取实际 context，按本次请求写作，提交后由 CLI 校验与登记产物。不能以交接文件存在、来源非空或文件 hash 通过代替写作完成和来源完整性判断。

`resume` 使用原 JOB，保留 `task_id/item_id`、来源证据、原路径、费用预留和已有有效产物；恢复参数中的费用、条数和页数仍表示累计总上限，不清零重开。一个 JSON 文件可提交单项结果，多个条目的提交可放在同一目录。并行草拟使用独立文件，由一个协调者接续同一任务，避免并发写同一 JOB。知识批次冻结后由 `knowledge submit` 接续，不独立替换它的来源分析。已有 `analysis-request.json` 的 `task_id`、`item_id`、`context_fingerprint` 和 `requested_outputs` 一致时逐字节保留，不因命令改名重写交接，旧冻结 hash 保持不变。旧交接的 resume 提示可能仍是 Soota 命令；直接使用正式 content 入口，不手工修改该文件。

## Agent 提交契约

v2/v3 内容包使用 `AnalysisSubmission`，以实际 `analysis-request.json` 的 schema 为准，不另造包装字段。`Analysis`、`KeyPoint`、`Chapter` 定义及全部语义渲染实现位于 LoreLab 的 `src/lorelab/content/`；旧 v1 Analysis 的 schema 位于 LoreLab 主仓 `schemas/analysis.v1.json`，不再位于 Soota 组件。

| 字段 | 用途与约束 |
| --- | --- |
| `task_id`、`item_id` | 接续任务时必须与当前交接一致；不能移用另一任务的身份 |
| `context_fingerprint` | 当前 context 的字节 SHA-256；来源改变后必须重新阅读和写作 |
| `analysis` | 结构化 Analysis 对象，含 `summary`，可含带证据的 `key_points`、`chapters`、`tags`、`language` |
| `note_markdown` | 用户请求的笔记正文 |
| `article_markdown` | 用户请求的详细阅读文章正文 |
| `outline_markdown` | 用户请求的独立大纲正文 |

至少提供一项语义输出，只填写本次所需产物。引用当前来源真实存在的 `seg-*` 或 `para-*` 证据 ID；结构化要点使用 `key_points[].evidence`，Markdown 可链接 `context.md#para-ID` 或 `transcript.md#seg-ID`。渲染检查正文指纹和引用的证据，任务恢复额外检查 task/item 身份。CLI 的格式、身份和证据检查不能证明全文覆盖、结论正确或分类合理，这些由 Agent 实读审阅。

摘要或分析直接使用 context，不先写完整文章；详细阅读文章仅在明确要求时生成。自定义写作结构不必挤进摘要 schema，可以选用对应 Markdown 字段。不要强加“三点结论”、固定长度或额外的一份文章。语义取舍和示例见 [LoreLab 内容处理 Skill 引用](../skills/lorelab/references/content.md)。

## 渲染与已有文件

```sh
lorelab content render --bundle /path/to/bundle --analysis /path/to/submission.json
# 已授权替换该包既有语义产物时：
lorelab content render --bundle /path/to/bundle --analysis /path/to/submission.json --force
```

v2/v3 保存所请求的 `analysis.md`、`note.md`、`outline.md` 或 `content.md`，并登记 `analysis.json` 和 manifest；没有请求的产物不以空文件冒充。旧 v1 包继续接受原 Analysis JSON，将阅读结果写到 `content.md`，不需要改写历史包格式。

显式 render 不重写 context、字幕或过滤前原文。覆盖已有语义产物需要明确 `--force`，无效提交不能覆盖。任务接续可复用相同的已提交结果；有未完成任务时优先使用 `content resume --analysis`，独立 render 不代表原任务记录或交付已完成。

采集保留已有语义产物；来源变化可将其标记过时，但不会自动重写。Soota 的旧 `TaskSpec` 语义词/目标字段、`AnalysisManifest` 状态（含 `AnalysisStatus`）及历史产物名只用于数据兼容，没有对应的语义生成、校验或导出实现。

## 导出与知识分类

```sh
lorelab content export --bundle /path/to/bundle --destination /path/to/archive
lorelab content export --bundle /path/to/bundle --vault /path/to/KnowledgeVault --subdir 收件箱
```

选择显式 `--destination`，或 `--vault` 与 `--subdir` 组成的目的地。即使只导出 context 原文包，导出也归 LoreLab content。Soota 的 `--output` / `SOOTA_OUTPUT_DIR` 指定采集保存位置；启用分离存储时只指定原件根，不执行知识库交付。

导出按来源生成稳定目录，保留包内相对附件链接，以历史文件名 `.soota-export.json` 记录受管文件 SHA。已有未登记文件或人工修改导致冲突时保留原文件；采集或渲染的 `--force` 不绕过导出保护。v3 显式导出保留双根格式：生成的来源目录内 `raw/` 保存原件，`.lorelab/` 保存控制包与导出回执；返回实际控制包路径。仅副本 manifest 的 `raw_root` 改为交付位置，原件及语义产物字节、指纹不变，源包不改写。v1/v2 导出仍沿用原布局。整包复制不等于按主题写成文章，也不等于完成分类、查重或知识合并。

分类由 Agent 先读取指定目的地的 `AGENTS.md`、所引用的本地规则及相关既有笔记，再判断新增、补充、重复或分歧。需要合并已有笔记时，在当前授权内单独审阅修改并回读，保全人工内容，不为避开冲突另存重复主题。CLI 不解释个人规则、不推断分类，也不重组知识库。`knowledge publish` 只接受新路径或字节完全相同的已有文件，不会自动覆盖、合并或更新旧笔记。

## 只读原件检查

```sh
lorelab content check /path/to/article.md
lorelab content check /path/to/article.md --before /path/to/original.md --json
# 布局检查按需启用；标题和来源 URL 均由调用者明确指定：
lorelab content check /path/to/article.md --h1-matches-filename \
  --source-heading "References" --source-url "https://example.org/source"
```

`check` 只读取本地 UTF-8 Markdown，默认输出 JSON（也接受 `--json`），不读取用户配置、不调用模型或网络、不创建任务、不修改文件。通过时退出 `0`；原件缺失或改动、可选布局不符、参数、文件读取或编码错误均以 JSON 报告并退出 `1`。结果沿用 content 的 `CommandResult`：`data.artifacts` 列出原件及行范围，`data.issues` 列出问题；`--before` 指定的文件只作为比较基线。

解析使用 [markdown-it-py token API](https://markdown-it-py.readthedocs.io/en/latest/using.html)。原件包括围栏及缩进代码、行内代码、普通/引用式链接、自动链接、图片目标和显式 HTTP(S) 裸 URL。支持 `~~~`、三个或更多反引号、较长围栏包住较短围栏，以及列表/引用容器内的代码。代码原件内部不再递归解释 Markdown；其中的标题与链接不会参与正文布局检查。

代码记录正文 `content`、完整语言信息 `info`、语言名 `language`（块代码）、原文 `raw` 和行范围。JSON 清单保留所读取的本地原件值，不套用采集日志的脱敏改写。比较保留正文空白、换行形式、行内代码内部的空格以及语言/附加信息；围栏符号和长度、`info` 两端空白不参与比较。块代码的 `raw` 保留原始包装，逻辑正文移除列表/引用前缀；遇到 Markdown 的制表符缩进展开时，逻辑正文沿用解析器结果，原始行仍在 `raw` 中。行内原件的行范围定位到其所属正文块。

`--before` 按完整原件值检查，不用前缀或子串判断；`--port 8` 改成 `--port 80` 会失败。代码必须继续作为代码原件存在；将行内代码改为普通叙述不会视为保全。链接比较解析后的完整目标，包含参数和片段；引用式、普通及裸 URL 可以互换，链接标签和提示标题不作为保全对象。重复原件允许合并为一次，但每个不同的原件都必须保留；新增原件允许存在，不按数量或字数变化评分。

可选布局参数彼此独立于原件比较：

- `--h1-matches-filename`：正文根层级必须恰有一个 H1，其完整可见标题等于文件名（去扩展名），不限制语言或长度。
- `--source-heading TEXT`：正文根层级必须恰有一个与 TEXT 完全相同的标题，且它是最后一个正文标题；不猜测“来源”的名字或站点。
- `--source-url URL`：可重复，需同时指定 `--source-heading`。每个完整链接必须位于该来源区，且不能在来源区之前出现；代码原件内的 URL 不算正文链接，也不能代替来源区引用。未指定的链接没有位置约束。

检查只覆盖显式 Markdown 原件，不证明论证、条件、含义或全文覆盖。HTML 内的代码/链接、Obsidian 专有语法和无协议的域名不在保证范围；裸 URL 按正文边界及配对括号识别，句末标点视为叙述标点，需要保留有歧义的 URL 尾字符时使用普通链接或 `<URL>`。CommonMark 允许未闭合围栏延续至容器或文件末尾，此命令按该规则提取内容，不另作 Markdown 语法审计。

## 旧入口与恢复

| 旧入口 | 兼容行为 |
| --- | --- |
| `soota ingest` 带语义目标或 `--destination/--vault/--subdir` | 隐藏兼容桥转交 `lorelab content ingest` |
| `soota jobs resume` 接续旧语义或交付任务 | 隐藏兼容桥转交 `lorelab content resume` |
| `soota render` | 隐藏兼容桥转交 `lorelab content render` |
| `soota knowledge/study` | 隐藏兼容桥转交 `lorelab knowledge/study` |

新操作使用 LoreLab 的正式入口。旧内容 ingest/resume/render 仅动态调用同一 Python 环境中的 LoreLab，不从 PATH 另选可执行文件。独立 Soota 该环境未安装 LoreLab 时，旧语义或交付入口必须明确报告需要安装，并在修改任务、预算或产物前停止。受管安装缺少绑定入口时不替换成其他产品版本。原有任务按原 ID/路径继续，source 证据、预算、已保存产物及知识任务冻结与清理条件保持，不要求搬迁或重建。

采集和原文内容包独立运行，不依赖 LoreLab。兼容字段可读取，不构成在 Soota 重建语义执行的理由。
