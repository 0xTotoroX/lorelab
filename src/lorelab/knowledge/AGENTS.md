# knowledge/

> L2 | 父级: ../AGENTS.md

LoreLab 负责知识流程的唯一实现；采集任务仍归 Soota 的 `tasks/`，单来源分析与产物校验调用相邻 `content/`，跨来源知识文章与学习任务在此独立保存状态。此模块复用 Soota 内容包契约，不调用服务私有 API。

- `__init__.py`：知识模块入口。
- `cli.py`：LoreLab knowledge/study、collection 参数、配置及 init/batch 别名。
- `collection.py`：离线冻结 X 导出清单、同帖多收藏身份、Agent 逐帖开放审阅与 reviewed-no-yield、外部文章/仓库核对及策略版本；状态区分部分交付与未登记交付，逐项显示输出数、已存理由和范围，不推断内容无价值。核心/非核心缺口保留依据，无新知识不造文章，反馈仍要求真实交付。
- `collection_github.py`：冻结来源候选、仓库身份查重、本机串行单次保存与逐项回读；未决意图绑定原计划，交付绑定仓库 ID，审阅及清理前重查。输出供 Agent 审阅，不标记原帖完成或执行删除。
- `repositories.py`：显式 GitHub 地址及根仓库提取、官方 API 身份与受限重定向检查；不从名称猜地址。
- `collection_cleanup.py`：精确收藏及失效/无新知识授权、完整 active/archived 快照和只读对账；首批派发前阻塞可按精确保全确认追加非目标变化，或以旧快照证明文章完整保留的追加，原基线/意图/review不改，另行明确 resume。目标变化、正文改写、无真实他批删除证据的缺失继续阻塞。文本收藏可无网址，旧授权缺少 no_yield_ids 按空数组处理。
- `collection_cleanup_batches.py`：默认每批 100 的串行删除；逐批预览、持久意图、回读与人工元数据保护；失败停批，同 JOB 显式 resume 才继续原名单仍存在项，历史意图与回执保留。
- `library.py`：共享分类表、目录树、只读书目，以及冻结分类和归档前的跨目录重复校验。
- `library_metadata.py`：定位 v2 自有库的分类设置与内部编号；外部库及旧任务保留原路径，演进任务冻结归属。
- `library_taxonomy.py`：自适应分类 v2，稳定身份、名称、显示顺序、原文归属和路径相互独立。
- `library_allocation.py`：共享的单调编号记录；回滚分类保留已分配 ID，防止旧任务误认新类别。
- `library_evolution.py`：内容与反馈观察、Agent 审阅、影响预览、幂等应用及冲突保护回退；不搬文章。
- `markdown.py`：图书馆和 study 共用的 H1 提取，支持 ATX/Setext 并忽略属性及代码围栏。
- `world_taxonomy.json`：历史固定分类的可选模板；默认改为从空分类按实际需要生长，旧 v1 任务继续兼容。
- `runtime.py`：独立 CLI 发现或受管绑定单次调用；旧配置兼容与 v2 局部设置覆盖；全局选择器不复制到局部文件；JSON 回执、非 JSON/超时的私有有界诊断与无 shell 的 argv。
- `workflow.py`：文章批次、可选组合交付、核对与授权清理入口。
- `bundles.py`：已审阅 context 回执及旧 v2/v3 正文/字幕包输入；源文件、可读文稿和回执只读核验并冻结。
- `workflow_sources.py`：Cubox 来源与保护范围、补抓及 LoreLab content 采集/分析任务交接；工作副本和处理包明确限定在批次内。
- `workflow_review.py`：来源覆盖、证据映射、Agent 提交与完成产物冻结。
- `workflow_publish.py`：Markdown 交付与幕布单次派发、整树核对；保持旧共享锁。
- `workflow_cleanup.py`：仅 Cubox 的适用授权清理和删除回查，未知结果不重发。
- `workflow_state.py`：不可变任务、路径、指纹、锁、工作区新任务定位和旧 schema 默认语义。
- `study.py`：只读选定文章、冻结学习大纲和按需幕布交付。

默认采集止于来源文件，资料文稿由 LoreLab 提取并组织 Agent 审阅后交付；用户明确要求知识整理才调用此流程。语义理解归 Skill/Agent，程序不自动生成文章。旧 JOB 按绝对路径原地读取，不搬迁来源/回执或改写冻结 spec；旧任务缺少 with_outline/cleanup_after 时保留组合交付门槛。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
