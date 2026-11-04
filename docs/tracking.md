# 关注账号与视频差异

`lorelab tracking` 提供关注名单、目录检查、差异比较和阶段回执。个人步骤、产物和写作要求位于工作区 `profile/workflows/`，由 Agent 实读后组合功能；CLI 不执行 Markdown，不决定是否生成文章或上传幕布。

当前支持 Soota 已适配的 YouTube 频道和 Bilibili UP 主目录，复用同一 Python 环境的 Soota，不另写网站 API，不调用模型或创建定时任务。账号关联由用户声明；同名账号和相似标题不自动证明同一人或同一期。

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

`--max-cost` 是全部账号共享的美元总上限，默认 0，不为每个博主重新分配额度。零上限不能使用计费目录接口时明确失败，不假称没有更新。`--provider auto|tikhub|monid|treg` 只选择已有来源，不启用服务或改变支付策略。`--dry-run` 仅本地结构和报价快照估算，不读取网站。预留不等于账单，`actual_cost_usd` 未核对时保持 null。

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

## 私有位置与验收

| 位置 | 内容 |
| --- | --- |
| `profile/tracking.json` | 公开账号名单，不含密码或 Cookie |
| `state/tracking/index.json` | 账号基线、视频索引、阶段回执和快照差异 |
| `state/tracking/checks/` | 检查批次和子任务绑定 |
| `state/tracking/snapshots/` | 原目录证据 |
| `state/tracking/acquisition/` | 每账号的 Soota 目录任务与费用记录 |
| `materials/tracking/` | Soota 生成的目录文件 |

以上按使用创建，不要求 Git 或 Obsidian。状态原子写入并共用跨进程锁，拒绝内部符号链接。旧工作区与旧任务不迁移，安装更新不覆盖个人流程。

测试使用临时工作区、合成目录和真实 Soota 执行器的替身请求，覆盖多博主差异、基线、失败隔离、共享费用、恢复、个人阶段和文件漂移；不代表真实网站、历史全量或账单已验收。
