# content/

> L2 | 父级：[项目约定](../../../AGENTS.md)

单份或批量来源的分析、笔记、文章和内容包交付。Agent 负责理解与写作，CLI 负责身份、来源指纹、证据及落盘核验。知识分类与文章交付由 LoreLab Skill 和相邻 `knowledge/` 统一组织。Soota 是单向采集依赖；此模块不复制 Provider 或下载实现。

- `__init__.py`：包入口。
- `api.py`：请求目标解析与内容任务入口；复用 Soota 原始参数验证，允许单任务明确处理记录目录。
- `context.py`：单格式来源提取、保真整理交接与按原标题命名的资料文稿及笔记属性交付；支持按追踪博主或单篇收藏定位输出，公众号正文归入 `资料/微信公众号/`，并支持同名异源消歧、原文与折叠总结区三段哈希分离校验、移动后按 `source_id` 修复及人工修改保护；审阅回执供知识与总结流程只读接入。
- `fidelity.py`：支持工作区口语阅读稿策略（`transcript-reading-v1`，允许顺句、去纯口头停顿与合并同义重复，技术粗筛仅作辅助，语义保真由 Agent 双向核对负责）及旧版严格原话策略（`transcript-format-only-v1`）。
- `summary.py`：单篇按需 `/总结` 的准备、模板分流（默认《总结》与点名《总结（Gemini原版）》）结构校验、默认聊天交付、显式同篇折叠写入（缺少阅读稿时返回 `waiting_context` 接续）、手改区块备份保护与 `配置/总结索引.md` 两张分类汇总表同步。
- `migrate.py`：工作区历史双稿/旧包只读盘点预演、幂等迁移执行与回退账本恢复，解除 `verbatim.md` 运行依赖并保护冻结任务与唯一原件。
- `cli.py`：`content prepare-context/write-context/prepare-summary/write-summary/rebuild-summary-index/migrate-workspace/rollback-migration/ingest/resume/render/export/check`；来源文稿与总结显式修订均保护人工修改，旧参数继续兼容，check 离线只读。
- `check.py`：基于 Markdown token 列出代码与链接，核对原件保全（自动剥离受管总结折叠块）；来源区及 H1 文件名检查显式启用，不判断语义完整性。
- `models.py`：语义提交类型、内容任务和纯采集请求投影。
- `tasks.py`：复用 Soota 获取阶段，接续分析与导出，保留任务身份和累计预算。
- `outputs.py`：Agent 交接、身份和指纹校验；旧冻结交接内容不无故重写。
- `analysis.py`：v2/v3 语义产物与证据校验，原文保持不变。
- `render.py`：v1/v2/v3 渲染分流与回执。
- `legacy.py`：旧 v1 `content.md` 写入和原始上下文保全。
- `load_analysis.py`：旧 v1 Analysis JSON 校验。
- `markdown.py`：旧 v1 派生 Markdown 与证据链接。
- `export.py`：显式目的地、v3 双根副本、冲突预检和兼容旧导出回执。

旧任务仍在其原存储路径中恢复，沿用 job/item 身份、原文指纹、预算和锁；默认不迁移或复制用户数据。完成采集不代表分析或知识交付完成。导出保护不被 render/采集的 `--force` 绕过。

[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
