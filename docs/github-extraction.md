# GitHub 项目提取与原收藏清理

这条流程随 LoreLab 源码和 Skill 分发，不依赖维护者的笔记库、个人 Runbook 或一次性脚本。`knowledge collection github` 从已冻结的 X 来源集合提取仓库候选，按 GitHub 仓库 ID 查重，保存或复用 Cubox 项目卡并回读；原帖内容判断及最终清理继续由既有 collection 流程完成。

普通网页或内容包的知识整理仍用 `knowledge`；collection 当前接收带真实 Cubox ID 的 X 导出，不把任意文件冒充 X 来源。候选提取只覆盖显式地址；图片、视频、长文、原帖其他有价值内容由 Agent 实读。没有自动调用模型，也不从项目名称猜仓库。

## 准备与提取

先按[用户工作区](workspace.md)准备个人规则、材料和目标知识目录。材料清单、正文和必要媒体放在工作区 `materials/`，按[集合契约](collection.md)准备任务。以下文件名与 JOB 均为占位符，实际执行使用命令返回的路径。

```sh
lorelab knowledge collection prepare --file /path/to/workspace/materials/manifest.json
lorelab knowledge collection github scan JOB
```

`scan` 离线读取冻结正文中的 GitHub 地址，记录来源 ID、原始写法、行号、文件指纹和规范仓库根地址。仓库内文件、issue 等显式链接可用于定位仓库；保留原链接证据，不把项目页地址等同原帖完整覆盖。结果提供冻结的 `scan` 文件，重复扫描同一证据可复用。

Agent 从图片或其他已冻结材料读到额外地址时，以实际证据补充：

```json
{
  "schema_version": 1,
  "candidates": [{
    "source_id": "1001",
    "url": "https://github.com/example/project",
    "evidence_path": "/path/to/workspace/materials/image.png",
    "evidence_sha256": "实际冻结文件的 SHA256",
    "reason": "实际视读的画面、位置及地址依据"
  }]
}
```

```sh
lorelab knowledge collection github scan JOB --extra /path/to/workspace/materials/extra.json
```

补充证据必须属于该来源的 `raw_files`。后补的新材料应先进入后继集合，不改旧来源或伪造指纹。`scan` 不修改 source review，也不声明图片或全文已经读完。

## 查重与计划

```sh
lorelab knowledge collection github plan JOB --scan SCAN_FILE --folder "Projects/GitHub"
```

文件夹必须已存在；只用于新建项目，已有卡片的文件夹、标签、标题、描述、阅读状态保持原样。程序读取 Cubox 活动及归档的完整清单，并查询 GitHub 官方仓库元数据，按稳定数值 ID 识别改名、转移和旧地址。多个来源或地址指向同一仓库时合并为一项交付，逐来源关系仍保留。

GitHub 请求串行执行，支持 `GITHUB_TOKEN` 环境变量；凭据不写入工作区或回执。这里只交付公开仓库。身份查询支持官方 API 内的重定向，不跟随到其他主机。403、429、网络错误停止本轮查询，不自动重试；已成功的身份记录保留在本任务，接续计划时复用。404 仅表示当前无法核实该地址，不视为可删除来源的证据。

无法核实的已有仓库列在 `unresolved_existing`。为了避免把改名仓库另存一份，在排除重复前不安排未匹配项目的新建；已确认的复用项目仍可核验。已有 README、tree、issue 等深层链接也参与仓库身份查重。只有深层链接或其他不符合 collection 直接 HTTPS 地址契约的卡片时，报告需单独审阅，不改原 URL 或另存副本。

计划记录 `create/reuse`、稳定仓库 ID、目标文件夹、原帖对应关系和原有收藏元数据。`ok=false` 或 `blocked` 表示仍有具体缺口，不能宣称全批交付完成。

## 保存与回读

```sh
# 只展示冻结计划，不进行远端写入。
lorelab knowledge collection github save JOB --plan PLAN_FILE
# 适用的项目卡保存授权下，实际保存并回读；不会清理原帖。
lorelab knowledge collection github save JOB --plan PLAN_FILE --execute
# 独立回读，也用于保存超时或异步解析之后的对账。
lorelab knowledge collection github verify JOB --plan PLAN_FILE
```

执行前再次核对原有元数据和仓库身份。实际写入只调用受管 Cubox CLI 的 `save`，已有项目原样复用。每个仓库派发前持久保存意图；同一集合的不同计划共用这份防重发记录。每项的身份、文件夹与原有字段保全全部核对后才保存下一项；未解决的保存失败仍绑定原计划，重新规划不能换掉原文件夹或保全基线。返回文字、退出码 0 或已发请求不代表成功。

保存超时、结果不确定或暂未解析到卡片时停止后续写入。先用 `github verify` 核对；不能重跑一次性脚本、另建集合或删除意图来重发。出现晚到的卡片后可回读复用；仍无法确认时保留原帖，人工或 Agent 核对实际服务状态。本机 GitHub 保存共用串行锁；未知结果的防重发记录仍属于原 JOB，不能代替跨设备或其他客户端的协调。

核验返回 `outputs_by_source`，其内容可直接作为 collection review 的 `outputs` 项。新项目输出包含真实 URL、Cubox ID、稳定 `repository_id` 和冻结的 `github_verification` 记录；审阅、集合核验及每次清理前都会重新查询 GitHub 身份，不能删除新增字段降级为仅 URL 核对。未使用新流程的历史任务保持原契约。部分计划完成时输出可靠部分及 `pending`，不自动把原帖标为 `processed`。

## 回到原帖，再决定是否清理

Agent 实读每帖文字、媒体、长文和相关旧文，将其余有价值内容写入或合并到知识文章。完整覆盖后才提交 `processed`；仅完成部分内容时提交 `retain` 与实际 outputs、剩余 gaps。没有新知识、来源不可得等状态仍按原集合契约登记，不把“只提取到仓库链接”当成“整帖已处理”。

```sh
lorelab knowledge collection review JOB --file /path/to/workspace/materials/review.json
lorelab knowledge collection verify JOB
lorelab knowledge collection authorize JOB --file /path/to/workspace/materials/authorization.json
lorelab knowledge collection cleanup JOB
lorelab knowledge collection cleanup JOB --execute
```

`authorize` 只记录当前适用的用户授权及精确 ID；提取、保存和安装不新增删除授权。清理仍执行既有的完整来源覆盖、实际交付、GitHub 保护、原有元数据保全、逐批回读及失败恢复检查。项目卡、未读或不完整来源继续保留，不清空 Cubox 最近删除。不增加另一套删除器。

GitHub 身份与重定向处理依据：[仓库元数据 API](https://docs.github.com/en/rest/repos/repos#get-a-repository)、[REST API 最佳实践](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api)。原件保全使用 [content check](content.md)，个人写作与目的地要求由工作区 profile 提供。
