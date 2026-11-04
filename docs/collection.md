# X 导出集合的逐帖知识整理

`knowledge collection` 保存来源、Agent 决策、实际交付和策略版本，适合已经取得一批 X 导出、需要按 Cubox 收藏 ID 管理的任务。CLI 不生成全文、不调用模型、不推断帖子类型。普通 `knowledge prepare --source-bundles` 已能绑定 Cubox 与 Soota v2 补抓包；它仍适用于由 LoreLab 发布文章的批次，严格来源门槛不变。collection 补充的是开放决策、外部交付登记和整批完成检查，不要求每帖建立 Soota job。

GitHub 提取、身份查重和项目卡交付已有产品命令 `knowledge collection github scan/plan/save/verify`，完整步骤见[GitHub 提取与清理](github-extraction.md)。它提供可核验的 repository outputs，原帖覆盖、review、authorize 和 cleanup 继续使用本页契约，不额外维护私人删除脚本。

新 GitHub 流程输出在基础 `kind/url/cubox_id` 上增加 `repository_id` 和 `github_verification`，须原样复制到 review。后者绑定本 JOB 冻结的交付记录及来源；审阅、verify 和 cleanup 再次查询当前仓库 ID。不能去掉新增字段绕过身份核对。未使用新流程的既有三字段引用仍按历史契约读取。

## 命令与准备

```text
lorelab knowledge collection prepare --file /private/materials/manifest.json --state-root /private/state/collections
lorelab knowledge collection review JOB --file /private/materials/review.json
lorelab knowledge collection verify JOB
lorelab knowledge collection status JOB
lorelab knowledge collection feedback JOB --file /private/materials/feedback.json
lorelab knowledge collection authorize JOB --file /private/materials/authorization.json
lorelab knowledge collection cleanup JOB
lorelab knowledge collection cleanup JOB --execute
lorelab knowledge collection preservation JOB
```

`submit` 是 `review` 的别名，`ready` 是 `verify` 的别名。源码环境在仓库根目录使用 `.venv/bin/python -m lorelab.cli ...`，或 `uv run python -m lorelab.cli ...`；前者要求已有依赖，后者可能同步环境。未更新的安装版不会自动使用工作区改动。

prepare 完全离线，读取 JSON 清单、UTF-8 原文和原始文件，返回绝对 JOB 和 `review-template.json`。示例中的路径和 ID 均为占位：

```json
{
  "schema_version": 1,
  "destination": "/private/knowledge",
  "materials_root": "/private/materials",
  "sources": [{
    "id": "1001",
    "status_id": "2001",
    "url": "https://x.com/example/status/2001",
    "availability": "collected",
    "text_file": "/private/materials/2001.txt",
    "raw_files": [{"path": "/private/materials/export.jsonl", "sha256": "原始文件SHA256"}]
  }]
}
```

`id` 是真实 Cubox 卡片 ID，`status_id` 是 X 数字 ID。重复 Cubox ID 拒绝；同一帖的多个卡片可共用相同 `status_id`、`text_file` 和 `raw_files`，清理仍按卡片逐一授权。URL 必须指向该 status，接受 X/Twitter 的 `/user/status/id` 与 `/i/web/status/id` 形式；非 status URL、GitHub URL 和没有真实 Cubox 身份的增量帖子不能成为本集合来源或删除目标。全批 ready 只覆盖 prepare 冻结的集合，不能证明遗漏在清单外的收藏已处理。

`availability` 为 `collected` 或 `missing`；后者的 `text_file` 必须为 null，原始导出/失败文件仍须登记。`collected` 只表示取得了非空文本，不能证明原帖或长文完整。Agent 必须实读，并按授权补齐链接、长文或缓存正文，不能以描述和摘要冒充。目标目录必须已存在；材料和状态与知识目录、产品仓库分离，不能使用符号链接。材料默认位于 manifest 所在目录，可显式设置其共同 `materials_root`，manifest 也须位于其中。

清单、正文、原始导出及后续 review 均保存指纹。共享原始导出在每次核对中仅 hash 一次。来源内容改变须准备新集合，旧任务不降级。补充资料应先完成再冻结，或者以完整证据准备后继集合；不要删除原始任务或改写已冻结证据。

## 开放 review 与实际交付

### 先交付可靠内容，再补核心缺口

先按来源实际类型确定能解决的问题，读取相关旧文，能复用则补充而不逐帖复制。正文已能独立说明方法、观点或工具用途时先交付；推荐项目可以是简洁的功能、适用边界与真实链接，不必扩写成长教程。不因缺少旁支评论或其他版本阻塞已有可靠知识。

`delivery_scope` 可记录本次实际交付范围；`gaps` 只放影响有价值核心内容的阻塞项。非核心缺失另存 `non_blocking_gaps: [{"gap":"未取得的旁支材料","reason":"为何不影响当前理解和使用"}]`，非空时必须同时填写非空交付范围，每项理由不得省略。旧 review 未提供这些可选字段时保持原语义，不修改历史文件。CLI 校验结构、冻结判断依据，核心性仍由 Agent 实读决定，不能只按关键词或标题推断。

已有部分内容可以独立使用、但原帖还有核心缺失时，使用 `retain` 登记真实 outputs 并先行交付；补抓只针对明确的核心问题及可验收的材料。status 的 `delivery_counts` 分别展示有产物、已部分交付但保留、核心缺口阻塞、非核心缺口来源数，不能把 retain 都称为“没有整理”。

核心性按原帖的实际贡献判断：作品展示可提炼可见的构图、状态变化或分镜，不自动要求作者未承诺的完整工程；推荐项目须确认所荐对象的真实身份与用途；承诺提供的提示词、方法步骤、比较答案或名单仍是该来源的核心，不能用另一项已经读到的方法替代。找到作者同串后续只证明取得材料，读完且回答原问题后才关闭缺口。作者邻近时间发布的无关内容不拼入同串。

补证后回读整篇受影响文章，更新“仍缺正文、未知项目、命令为空”等过时判断，保留仍有效的条件和人工修改；不要只在文末追加相反结论。未经来源支持的安装命令可以省略，真实入口和用途已足够时不为凑教程而补造。是否取得原文、是否实际运行、是否证明当前效果分别说明。

`processed` 仍要求所有有价值的核心内容适当覆盖、`complete=true`、`gaps=[]` 和真实交付回读。不能通过缩小交付范围、把关键视频/完整提示词/真实项目身份列为非核心而获得删除资格。没有新增知识不凑文章；未读关键媒体也不能标为无新增知识。新增可选判断字段不放宽原有授权、保护目录、指纹与清理门禁。

review 文件为 `{"schema_version":1,"sources":[...]}`，可以只包含本轮实读的来源子集。每项完整提交；重复/越界 ID 拒绝。同一 ID 的更正新增不可变 review 文件并切换当前指针，历史不覆盖。字段如下：

```json
{
  "id": "1001",
  "source_sha256": "prepare返回的text_sha256",
  "read_sha256": "Agent实际读过的同一文本指纹",
  "decision": "processed",
  "strategy": "本帖实际采用的处理方法",
  "rationale": "为什么这样处理",
  "coverage": "原帖各部分、长文和链接的实际去向与边界",
  "complete": true,
  "gaps": [],
  "outputs": [
    {"kind":"article","path":"主题/文章.md","sha256":"实际文章SHA256"},
    {"kind":"repository","url":"https://github.com/example/repo","cubox_id":"9001"}
  ]
}
```

`strategy/rationale/coverage` 是开放文字，`gaps` 是文字数组。一帖可对应多文章、多仓库，多帖可共用一篇文章。文章由 Agent 按目标规则编写或合并后登记；collection 仅在固定 destination 内回读真实 Markdown 和 hash，不改写目标。仓库必须提供直接 GitHub 仓库 URL 与真实 Cubox 卡片 ID，经 Cubox 当前数据核对存在和 URL；标题提及 GitHub、只有链接或没有保存的卡片均不能算仓库交付。仓库卡片不允许与来源 ID 重叠。

识别仓库时还要核对实际读到的图片、长文和带空格的地址，不能只用正文 URL 正则便宣称已经找全。图片中的地址须由实际视读确认；项目名没有真实地址时不猜仓库。旧地址若跳转到已有收藏，先用 GitHub 返回的仓库身份确认是同一个项目，再复用卡片并保留原标签、文件夹、标题、描述和已读状态。新增项目保存后，用活动及归档清单回读核对，再补入相关来源的交付记录。

- `processed`：非空来源已实读、`complete=true`、`gaps=[]`、至少一个真实输出。
- `reviewed-no-yield`：来源文本非空，`source_sha256` 与 `read_sha256` 一致，`complete=true`、`gaps=[]`、`outputs=[]`，另须非空 `no_yield_reason`。Agent 在 `coverage` 中说明文字及媒体如何核对，例如完整阅读的未获回复投票、重复感叹确无新知识时使用，不为满足产物要求编空文章。无法取得来源、文字截断、关键媒体未读或无法访问时仍须保留缺口，不能使用此状态。CLI 校验字段与指纹，内容价值和媒体覆盖仍由 Agent 实读判断，不以关键词判断。
- `retain`：`complete=false`，保留来源。可以记录部分交付和缺口；要通过全批 ready 仍须有实际文本和相符的 `read_sha256`，不能用 retain 绕过未读来源。retain 永不进入删除集合。
- `confirmed-unavailable`：独立的远端不可用判断，必须 `complete=false`、非空 gaps、`outputs=[]`；不计为正文完整、已总结或有交付。还须附 `unavailable_evidence`：`code` 为 `NotFound/HTTP404/HTTP410`、同帖 `url`、具体 `reason`、带时区 `observed_at`，以及 `files` 的绝对 path/sha256 数组。文件须真实存在于 materials_root。`AuthorizationError`、超时和登录失败不能作为失效依据；有缓存正文时继续读取，否则保留并阻塞 ready。失效语义仍由 Agent 对照原始响应判断。

review 接受前会核对全部当前输出，verify 会再次核对实际文章、仓库以及本批尚未删除的 X 卡片身份。至多 100 个卡片使用 `card batch`；更多卡片使用当前 `card list --all` 与 `card list --archived --all` 的完整分页快照，按固定 ID 核对 URL 和文件夹，避免反复请求已保存的全文。快照中的纯文本收藏可以没有 URL，保留在快照中且不扩大本批范围；目标 X 帖子和仓库输出仍须逐项通过准确 URL 校验。快照读取失败、缺少真实 ID 或文件夹信息、URL 类型错误、ID 重复均停止，不使用旧缓存冒充当前状态，也不把元数据核验当作全文实读。整体 ready 要求每个冻结来源都有有效 review，未读或缺失来源阻塞。程序校验不能证明语义理解或价值覆盖。

status 只读取本地证据，不联网；返回来源数、status 数、待审阅 ID、当前 review 文件、最近 ready 记录、策略版本及清理状态。`reviewed_source_count` 是已登记审阅的数量；`review_counts` 分别统计 processed、retain、confirmed-unavailable、reviewed-no-yield，`pending_source_count` 单列尚未审阅的数量。`retained_sources` 给出保留来源的收藏 ID、status ID、正文路径及原样缺口，不能把已审阅总数当成已提炼或可删除总数。已保存的 ready 仅是上次核对结果；verify/cleanup 必须实时核对。所有任务操作沿用 workflow_state 的锁与原子写入，交付核对沿用共享目的地锁。

清理前复查保留清单：区分真实缺失、采集失败与尚未处理的可读材料。媒体未出现在某读者的交接表，不证明原图或视频不可获取；回查冻结原始记录里的真实媒体地址和已有内容包，能补的先采集并审阅。已有媒体也可能只有低清图、局部抽帧或失败转写，保留具体证据边界。CLI 展示 Agent 的缺口记录，不按关键词自动闭合缺口，也不把文件存在当作已理解内容。

### 未登记交付的保留项

`delivery_counts.retained_without_outputs` 只统计 retain 且 outputs 为空；`partial_retained` 统计 retain 且已有真实交付。前者不表示内容无价值或不可提炼，后者也不表示核心完整。`retained_sources` 同时返回 `output_count`、已保存的 `rationale` 和可选 `delivery_scope`（旧 review 未提供时为 null），方便逐项回到原文复核；不推断、补写或迁移旧判断。

宣称某来源没有可用内容前，按[无交付项复核](../skills/lorelab/references/process.md#无交付项复核)检查它是否已有可独立合并的事实、方法、作品观察或准确资源入口。候选只能作为待执行意见；实际写入并回读后才进入 outputs。来源明确承诺但尚未取得的核心继续放 gaps，清理门槛不变。

机器稿不可靠时先查已有画面字幕，定点校读后同步纠正文章及旧缺口；长材料须覆盖主要论证，抽帧、OCR 和 ASR 的实际阅读范围分别记录。能力自述未独立验证属于事实边界，不自动变成作者未承诺的脚本、教程或认证材料缺口。

### 并行阅读、合并与后续增量

并行读者各自保存草稿和逐来源语义判断，按实际问题将相关草稿交给一位编辑。交接时冻结输入文件、指纹和来源集合，指定写入者；原读者后续发现的新来源另作增量，不能在编辑期间改掉交接依据。合并稿须将每个来源映射到有实质内容的段落，说明重复部分、其他主题的去向和仍缺的核心证据。编辑完成一项冻结贡献，不自动代表整帖完成；图片、音轨或引用长文的缺口继续由原来源审阅承担。

一份草稿可以按实际问题拆进几篇已有文章，几份草稿也可以归成一篇。记录应保留输入路径与指纹、具体来源 ID、各输出路径及指纹，不能假定一输入只对应一输出。相同内容或同源转述优先复用已有段落并补来源；只因文件名或路径不同不能重复导入，也不能只因出现同一个来源 ID 就丢弃它的另一项实质贡献。

后续批次只交接本轮新增或修订的贡献，明确哪些旧贡献已发布，不能把先前草稿再次整批追加。先读取当前正式版本，冻结本轮差分及预期指纹；同篇的多份贡献由一个编辑串行合并。已通过的目标可独立发布，未通过的目标保留候选和原因；依赖未发布贡献的来源仍保留，不能因为其他文章已经发布便一起清理。

修改旧文章前读取当前正文和指纹，保存可恢复的原件，再核对候选保留原文与人工修改；对全部目标完成预检后才写入。同一文章只有一个写入者。写入前再次比较预期指纹，写后回读实际字节；若原文已变，重新审阅差异，不能强制覆盖或另建同题副本。交付回执记录修改前后指纹和本次新增来源，阅读正文不混入私有台账路径或内部检查编号。

多个 review 可能引用同一篇文章。经过审阅的后续修改会使旧引用指纹失效，这是保护措施；下一次 review 须一并提交所有受影响的来源完整记录。只有实际文件仍与已审阅的新版本一致、且旧版到新版有可核对交付记录时，才更新引用；不要自动接受当前文件的任意新 hash，也不要重写旧 review 文件。集合提交与目标修改串行进行，避免核验期间文件再次变化。

较大批次可由另一位 Agent 逐篇复核新稿与增量，定向回读原始全文，并记录实际读过的文件指纹、发现和修正。复核结果绑定最终候选版本；作者修正后，只对变更稿补读并刷新凭据。主编辑可以据此完成合并与回读，但交付记录必须区分作者阅读、独立复核和主编辑抽查，不能将委派阅读写成自己逐篇读过。纯格式检查、来源计数和生成了草稿都不等于语义验收。

## 策略反馈与分类演进

```json
{"schema_version":1,"base_version":0,"strategy":"调整后的策略","rationale":"真实交付为什么支持调整","source_ids":["1001"],"rollback_to":null}
```

反馈必须引用已 `processed` 且输出当前可核验的来源，保存对应 review 文件/hash 和交付证据。`base_version` 必须等于当前版本；新版本单调递增，旧版本保留。回退时填当前 base_version、历史 `rollback_to`，strategy 必须与目标历史策略相同。集合策略只存私有任务区，不自动改全局规则。分类调整继续使用 [`knowledge library evolve`](library.md)，本入口不改分类、目录或文章。

## 授权清理与恢复

```json
{"schema_version":1,"reason":"当前用户明确授权的范围","delete_ids":["1001"],"unavailable_ids":[],"no_yield_ids":[]}
```

授权只接受固定集合内已经审阅的精确 ID。失效来源必须另列于 `unavailable_ids`，且该数组须精确等于 delete_ids 中的失效子集；默认缺失、retain 和未声明授权的来源全部保留。CLI 保存的是调用者提交的授权记录，不能代替人类授权。

`reviewed-no-yield` 只有另列在 `no_yield_ids` 中才允许删除，且该数组必须精确等于 `delete_ids` 中此 decision 的子集，不能缺少、重复或夹带其他 ID。`no_yield_ids` 可省略，旧契约省略时按 `[]` 校验，不重写历史授权；若旧授权后续把 review 改成无新知识，cleanup 会停止，须按适用的人类授权重新提交精确名单。此状态可通过全批 ready，但不是文章或仓库交付，也不能用于策略 feedback；feedback 仍只接受有真实输出的 `processed`。

cleanup 先要求全批 ready、核对当前 X 身份及 GitHub 目录保护，再对精确 ID 执行 `delete --dry-run --keep-empty-tags` 并校验完整 ID 列表。`--execute` 默认串行每批 100 条，可设 `--batch-size 1..100`。这是本地保守策略，不代表已知服务端上限。`--max-batches 1` 只运行一批，成功后剩余任务记为 `cleanup_paused`。不删仓库输出卡片，不清理标签，不清空回收站，不删除原始材料。

```text
lorelab knowledge collection cleanup JOB
lorelab knowledge collection cleanup JOB --execute --batch-size 3 --max-batches 1
# 已有删除意图时，用户明确要求继续才使用：
lorelab knowledge collection cleanup JOB --execute --resume --batch-size 100
```

全局 `cleanup-intent.json` 保持不可变，`cleanup-baseline.json` 冻结清理前人工字段。每次显式执行在 `cleanup-attempts/` 留下独立请求，每批单独保存 dry-run、执行前快照、文件夹树、fsync 意图、CLI 回执和执行后快照；同一批意图只派发一次。写前再次核对原授权、审阅指纹、文章字节、真实 GitHub 输出和当前保护目录；比较上一批回读与本批快照，人工元数据变化会停止。写后检查本批 ID 从活动/归档列表消失，其他收藏和人工元数据保全，再继续下一批。CLI 的成功 count 不是逐项删除证明。

完整列表使用 `card list --all --limit 500` 和 `--archived`，CLI 自动分页至空页，保留无 URL 文本收藏；不以旧 URL 查无代替 ID 不存在。列表不是服务端原子快照，观察到缺失、重复、身份或人工字段变化立即停止，不能声称排除了所有并发移动。超时、错误、部分成功或读回失败立即停批并保留 `cleanup_uncertain`；失败后只读回查，不自动重发或继续下一批。子命令非 JSON/超时诊断见[运行时错误](knowledge.md#配置独立组件与兼容入口)。

### 首批派发前的非目标变化

若首次执行在派发前因非目标字段变化而停止，不回退人工修改、不忽略 `article_title` 等字段，也不另建 JOB 绕过保全。先用 `collection preservation JOB` 只读取得精确 proposal：绑定原 JOB、基线和意图指纹，列出完整 before/after 元数据。该命令不写 JOB 或派发删除；字段变化的来源无法确认时如实标未知。

取得人类对保留变化并恢复原清理的明确确认后，在 proposal 填写 `reason`、`human_authorization_ref`，保存为私有文件，再运行 `collection preservation JOB --file FILE`。仅 `cleanup_blocked`、`preflight`、尚无任何批次意图或派发痕迹的任务支持此通道；必须精确枚举当前全部非目标变化，确认前再次实时回读。删除目标有任何变化或缺失、遗漏/多报变化、after 再次变化均拒绝。确认以不可变记录追加，原 baseline、intent、review、授权及状态不改，不自动恢复；之后仍须显式 `cleanup JOB --execute --resume`，继续全部原有门禁。

非目标已被另一个授权任务清理时，不能仅凭查无接受缺失。proposal 中该项的 `other_job_id` 须填写同状态根下真实 collection ID；程序核对其 cleaned 状态、冻结授权/意图、唯一成功批次、执行回执及前后完整快照，并保存指纹。缺失无此证明、已有不确定派发、回执不符或证据后来变化仍阻塞。有效基线只应用这份确认，原基线不覆盖；其他字段的新变化继续停止清理。

若等待期间给交付文章追加了已审阅内容，proposal 的 `article_updates` 精确列出原冻结版本与当前版本。须给出材料目录内 `before_snapshot`，指纹与原 review 完全一致，且当前文章严格以全部旧字节为前缀；确认绑定精确 after 指纹，并与元数据一起再次回读。它只接受完整保留旧文的追加，不能接受原段替换、改摘要或任意当前版本。原 review 不改；每次交付核验继续检查旧快照、全部旧正文和确认后的精确版本，之后任何新变化仍阻塞。追加内容仍由 Agent 实读审阅，程序不证明新内容语义正确。

重复 cleanup（包括只有 `--execute`）仍只读。用户明确要求恢复时，`--execute --resume` 重新读取两类列表并检查交付、保护和原冻结名单，仅为原名单仍存在的 ID 建立新的批次意图；已查无的 ID 不再发送。旧版本一次派发的任务可原地恢复，原授权、review、策略、意图和历史回执不重写。预检拒绝持久化为 `cleanup_blocked`、`ok:false`，已派发后失败为 `cleanup_uncertain`；两者不能继续显示成功暂停。普通对账和空剩余恢复也须通过已保存基线的保全校验，不能仅因目标查无解除其他收藏缺失的异常。`--resume` 是执行者对本次授权的显式声明，不会自行取得人类授权。`cleaned` 只表示固定名单在活动/归档中全部查无，不表示所有来源被删除或回收站已清空。
