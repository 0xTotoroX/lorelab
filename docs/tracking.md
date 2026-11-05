# 关注账号与内容差异

`lorelab tracking` 提供关注名单、目录检查、差异比较和阶段回执。个人步骤、产物和写作要求位于工作区 `profile/workflows/`，由 Agent 实读后组合功能；CLI 不执行 Markdown，不决定是否生成文章或上传幕布。

当前支持 Soota 已适配的 YouTube 频道、Bilibili UP 主、微信公众号全号和公开合集目录，复用同一 Python 环境的 Soota，不另写网站 API，不调用模型或创建定时任务。账号关联由用户声明；同名账号和相似标题不自动证明同一人或同一期。

## 名单

先选择工作区。以下名称、URL、路径均为示例，执行时替换为实际值：

```sh
lorelab workspace init /path/to/personal --activate
lorelab tracking add "作者甲" --account "https://www.youtube.com/@example"
lorelab tracking add "作者乙" --account "https://space.bilibili.com/123456"
lorelab tracking list
lorelab tracking disable "作者甲"
lorelab tracking enable "作者甲"
```

`--account` 可重复。同名再次登记只补充账号，同一规范账号不能分属不同博主。优先使用稳定频道 ID；YouTube 别名经绑定的 Soota 子任务解析后记录实际身份，身份改变会阻止合并。关联不代表官方身份已核实，也不合并两站视频。

暂停后保留材料和进度，不进入检查或待处理队列；暂停账号的未完成检查也不再发送请求。`list` 显示名单、最后取得的目录观测及最近 20 次检查。初始名单为空，不从聊天猜关注关系。所有动作可在 `tracking` 后、动作前加 `--workspace PATH`。

## 检查与恢复

```sh
lorelab tracking check --dry-run
lorelab tracking check --max-cost 0
lorelab tracking check --creator "作者甲" --max-cost 0
lorelab tracking status CHECK_ID
lorelab tracking resume CHECK_ID
```

默认检查所有启用账号，`--creator` 可重复。首次建立已观察视频的基线；以后按平台与 ID 比较新发现内容，另列标题、日期、时长等变化。首轮续跑剩余条目仍算基线；补录旧视频也可能成为新发现，不因此声称刚发布。未知日期保持未知，局部快照未出现的旧视频不删除。

每账号默认最多 100 条、10 页，可用 `--max-items`、`--max-pages` 调整。有基线后增量检查，`--full` 从头核对，仍受限制。增量整页已知即停止，依赖页面排序；补档、重排或覆盖未知时需全目录核对。`check_complete` 表示本次目录窗口完成；`full_history` 只在非增量且到达末页时为真。部分结果不证明整个账号或历史已追平。

`--max-cost` 是全部账号共享的美元总上限，默认 0，不为每个博主重新分配额度。零上限不能使用计费目录接口时明确失败，不假称没有更新。`--provider auto|http|tikhub|monid|treg` 只选择已有来源，不启用服务或改变支付策略；http 目录只支持微信合集，全号标准目录只绑定 TikHub。`--dry-run` 仅本地结构和报价快照估算，不读取网站。预留不等于账单，`actual_cost_usd` 未核对时保持 null。

同批继续用 `resume CHECK_ID`。恢复参数是新的累计总上限，不能降低或清零，扩大额度须在授权范围内。完成账号不重抓，未完成账号保留原子任务、游标和费用预留；首个请求前保存子任务关联。目录完成但索引中断时，恢复只读原目录。一个账号失败后，在剩余额度内检查其他已选账号，总结果为 partial；失败项不自动重试。`check` 创建新批次，不能代替恢复未完成批次。

## 导入、队列与回执

```sh
lorelab tracking import /path/to/catalog.json --account ACCOUNT_ID
lorelab tracking pending --stage my_stage
lorelab tracking pending --stage my_stage --creator "作者甲" --output /path/to/inputs.txt
lorelab tracking record PLATFORM:video:ID --stage my_stage --file /path/to/result.md
```

`import` 接受 Soota `catalog.json`，账号 ID 或规范主页从 `list` 获取。离线检查账号、平台、URL/ID、条数和重复项，并保存快照。重复导入返回原差异及 `replayed=true`，不重复修改索引；这不是第二批新增。外部目录文件修改不会改掉已保存证据。

阶段名由个人流程指定，例如 `transcript`、`text`、`article`。待处理队列包含启用博主中所有尚无该阶段有效文件的项，包括之前已发现但没处理完的视频。文件丢失、改变或成为符号链接时回到队列，保留原回执。`--output` 导出 Soota `--inputs-file` 接受的逐行 URL 清单，不覆盖已有不同内容；工作区内清单只写 `reports/`。

`record --file` 可重复，检查非空文件并回读 hash。它不证明语义正确、全文覆盖、发布成功或清理授权；调用者审阅与交付完成后才登记。跨平台同一期识别、来源选择、写作与知识合并由明确的个人流程组合其他能力完成。

## 跨平台账号核验

先由 Agent 查找候选主页，再用 `add` 登记明确要比较的账号。名称只用于发现；核验依赖稳定频道/UP 主 ID、公开主页或该账号拥有的视频描述中的精确链接。

```sh
lorelab tracking verify-accounts "作者甲" --anchor ACCOUNT_ID \
  --sample YOUTUBE_VIDEO_URL --sample BILIBILI_VIDEO_URL --provider yt-dlp
lorelab tracking identity-status REPORT_ID
```

`--anchor` 是本次采用的可信起点，默认首个登记账号。核验保存采集时刻、资料原文、样本作者身份、链接和文件指纹。只有起点明确链接到目标账号或已核对归属的视频、目标已实际观察且显示名一致，才标 `linked`。反向提及、同名、相同标题或相似头像不单独通过；没有足够证据是 `needs_review`，读取失败单独记录，不能说账号不存在。这里核验公开账号关联，不是平台实名认证。核验不改变原关注关系、不自动合并视频。

资料采集复用 Soota `accounts.inspect_account` 和现有视频 Provider。默认 yt-dlp，可显式选 opencli；不自动换源。每个主页最多取一条平铺目录项用于取得资料，显式视频样本最多 10 个，只读元数据、不下视频。OpenCLI 当前只支持 YouTube 主页；B 站可使用样本的视频作者证据。报告中的 `episode_candidates` 只是标题、时长和日期筛选，Agent 仍须核对同一期和剪辑版本。

`identity-status` 不联网，并检查证据 hash 和当前账号名单。名单或证据改变后旧报告不能继续作为成本选择依据。旧报告保留，重新核验生成新报告。

## 采集成本小样

```sh
lorelab tracking compare --sample YOUTUBE_VIDEO_URL --sample BILIBILI_VIDEO_URL \
  --identity REPORT_ID --provider yt-dlp --provider opencli --language zh --max-cost 0
lorelab tracking comparison-resume COMPARISON_ID
lorelab tracking comparison-status COMPARISON_ID
```

`compare` 默认只保存方案和离线报价；加 `--execute` 才立即测试，或用 `comparison-resume` 执行已保存方案。支持 2–10 个单视频和一个或多个固定来源，默认 yt-dlp/opencli；其他可选来源为 tikhub/monid/treg，仍须已启用并遵守原支付策略。`--refresh-prices` 允许按需刷新已有报价；零预算继续禁止计费请求，不改费用确认方式。引用身份报告时，每个样本须已核对归属。

测试固定为指定语言、`captions-only`，保存原字幕 Markdown、TXT 和 JSON；不自动 ASR、不下载音视频、不写文章、不替换为另一个平台、不全量枚举。每个来源/样本使用一个独立 Soota 任务；首个请求前持久绑定，全部任务共用 `--max-cost` 上限（默认 0 美元）。每次给任务的上限扣除其他任务的累计预留。显式恢复同一比较，保留任务、预算及每次尝试快照，不重抓完成项；失败不会自行重试。

任何子任务因实扣超过报价等异常冻结费用时，整批停止新的收费派发；提高总上限也不解除冻结。`billing_blocks` 保留原原因，免费来源仍可检查。不得删除账本或另建比较来绕过核对。

报告区分：

- `quote`：当时各必需步骤的报价及是否完整，不能代替账单。
- `reserved_cost_usd`：Soota 持久账本的累计预留，失败和恢复不能清零。
- `actual_cost_usd`：所选免费来源的服务费为 0；计费来源未对账时保持 null。`reported_attempt_cost_usd` 单列 Provider 的当次回执，不冒充多次尝试累计账单。
- `elapsed_seconds`、`cache_hit`：这组实测耗时与缓存情况，不是普遍平台速度排名。
- `quality`：实际文件 hash、来源、非空正文、语言及已知时间轴覆盖；文件改变后重新查看会退出可用结果。通过仍不能证明语义全文覆盖。

`cheapest_usable_rows` 只在本组已成功交付且费用已知的结果中比较；并列最低全部保留，失败不参与。身份已关联且 Agent 用 `--pair-reason TEXT` 保存同一期/版本的实读依据时，`selection_ready` 才成立；它仍不自动切换个人流程。不同内容、平台独占内容和未测收费来源不能从一个样本外推价格胜负。原字幕内容包可供后续流程复用，不必重新采集。

## 私有位置与验收

| 位置 | 内容 |
| --- | --- |
| `profile/tracking.json` | 公开账号名单，不含密码或 Cookie |
| `state/tracking/index.json` | 账号基线、视频索引、阶段回执和快照差异 |
| `state/tracking/checks/` | 检查批次和子任务绑定 |
| `state/tracking/snapshots/` | 原目录证据 |
| `state/tracking/acquisition/` | 每账号的 Soota 目录任务与费用记录 |
| `materials/tracking/` | Soota 生成的目录文件 |
| `state/tracking/identities/`、`materials/tracking/identity/` | 账号核验报告与冻结资料 |
| `state/tracking/comparisons/`、`state/tracking/comparison-jobs/` | 成本比较、Soota 子任务、预算与尝试记录 |
| `materials/tracking/comparisons/` | 小样字幕内容包 |

以上按使用创建，不要求 Git 或 Obsidian。状态原子写入并共用跨进程锁，拒绝内部符号链接。旧工作区与旧任务不迁移，安装更新不覆盖个人流程。

`list` 同时返回最近 20 次账号核验与成本比较 ID，便于找回查看或恢复。

测试使用临时工作区、合成目录和真实 Soota 执行器的替身请求，覆盖多博主差异、基线、失败隔离、共享费用、恢复、个人阶段和文件漂移；不代表真实网站、历史全量或账单已验收。

## 微信公众号导入与完整核对

```sh
lorelab tracking add '示例公众号' --account gh_example
# 已明确知道公众号的 __biz 时可登记；否则从匹配 username 的全号/wx 目录取得证据。
lorelab tracking add '示例公众号' --account gh_example --wechat-biz BIZ
lorelab tracking import /path/to/catalog.json --account ACCOUNT_ID
lorelab tracking import /path/to/wx-export.json --account ACCOUNT_ID
lorelab tracking pending --stage text
lorelab tracking record ITEM_ID --stage text --file /path/to/body.md
lorelab tracking record ITEM_ID --stage text --status remote_deleted --evidence /path/to/soota-result.json
lorelab tracking record ITEM_ID --stage text --status failed --reason verification_required
```

也可直接把公开合集 URL 登记为 `--account`，其核对范围始终是该合集。全号账号导入合集时必须已有匹配的 __biz：由此前匹配 gh_username 的全号/wx 目录建立，或通过 `--wechat-biz` 明确声明。不能用一个未经核实的合集覆盖账号身份，已有 __biz 不能静默改绑。

`wx-export.json` 接受本机 `wx biz-articles --json` 的顶层对象数组：每行含 `account_username/title/url`，`account` 为显示名称，`timestamp` 为文章发布时间（不使用接收时间代替）。导入只选当前 gh_username，报告忽略的其他账号数；没有匹配项则拒绝建立空基线。外部格式参考 [wxcli 的 biz-articles 说明](https://github.com/anyshu/wxcli#公众号文章)。本机记录覆盖范围为 `local/unknown`，即使文件全部落盘也不代表完整历史。

按 `__biz + mid + idx` 去重，分享参数和 sn 差异不重复计数；同一作者的多个合集可以共用同篇文章及已有阶段回执。原始快照不可变保存，重新导入相同快照不制造新发现，目录中消失的文章不自动删除。

每次导入返回 `continuity`：合集检查 `pos_num` 从 1 到已知末位/声明总数的缺口、重复和未知位置；群发按 `__biz/mid` 分组，检查从 1 到最大已见 idx 的缺口。群发最后一篇序号未知时明确 `broadcast_tail_known=false`。合集可以只收一条群发中的部分文章，因此群发缺口是独立提示；全号目录存在这些缺口时不能宣称完整。仅靠连续编号不能证明上游未遗漏整次群发。

`record` 默认 `stored`，只接受非空真实文件并记录 SHA-256；`pending` 每次重新回读文件。`remote_deleted` 要求 Soota 错误或任务结果 JSON 中有同篇身份、明确删除原因、非重试标记、响应哈希和状态文字；冻结证据后才计为确认删除。验证页、超时、HTTP 错误、目录中找不到都不能登记成删除。`failed` 必须说明原因，继续留在队列中。已存文件或冻结删除证据损坏也回到待补。

`pending` 和 `record` 返回 `reconciliation`，区分 `stored_valid_count/remote_deleted_count/failed_count`。已登记文章满足 **应有总数 = 已存有效数 + 确认已删数，失败数 = 0** 时 `balanced=true`；每个目录另有计数，把已知缺失的合集位置计入该目录的待补数。缺口没有 URL 时不会编造一个可抓取的队列条目。只有目录覆盖也完整时 `complete=true`，导入回执中的 `coverage_scope` 区分 account/album/local，`scope_complete` 不把截断目录、未知本机覆盖或无完整基线的增量窗口称为完整历史。合集的 `full_history` 始终为 false。

有效文件的哈希只证明文件仍在且未变；全文和图片内容是否完整仍需调用者审阅。以上能力不生成文章、不调用模型、不运行 wx、不读取微信数据库、不修改或删除远端内容。
