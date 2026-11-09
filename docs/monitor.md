# 本机只读运行观测

运行观测展示脚本已经保存的任务、步骤、错误和警告，不执行任务，不调用模型或外部服务，不修改配置、知识库和任务文件。它是记录观察器，不是进程探针或脚本调度器。同一 HTTP 服务另外提供 [本机设置接口](settings.md)，配置写入不属于运行观测。

## 启动

在源码根执行 `uv run --frozen python -m lorelab.cli monitor`，默认只监听 `127.0.0.1:43177`。前端构建存在时，可直接访问 `http://127.0.0.1:43177/?page=diagnostics&view=runs`。构建方式为进入 `web/` 后运行 `npm ci`、`npm run build`；GUI 产物仍不进入 CLI / Skill 安装包。

开发时 `web/` 的 `npm run dev` 使用43175端口，并将观测请求同源代理到43177。`--port` 可以调整只读服务端口；调整后开发代理也需匹配。`--web-root PATH` 指定已构建前端目录。

## 读取范围

- Soota / LoreLab content：读取 Soota `data_dir/jobs/*.json`。默认同时读取 `soota.config.default_dirs()` 的历史任务及当前生效 `settings.jobs_dir`，包括 `SOOTA_DATA_DIR`；可用 `--soota-data-dir PATH` 显式指定。
- LoreLab knowledge / study：读取任务根目录的 `*/job.json`，默认动态解析 `workflow_state.default_root()`、学习根、同级集合/分类调整目录，并保留历史默认 `~/.local/state/lorelab/jobs`；界面更换个人目录后，新默认根随之更新。其他非默认或旧任务使用 `--knowledge-root PATH` 显式加入，可重复传入多个根目录。不会扫描整个用户目录或迁移任务。
- 追踪记录：读取当前工作区内部 tracking 的 checks/comparisons/identities，以及 index 中已经登记的阶段回执。回执索引显示“已登记”，不把目录覆盖或归档等同于整项知识任务完成；不构造跨阶段连线。
- 不展示账号配置、私有 request、原始正文或记录引用的任意产物文件，不实例化会建目录/锁的存储对象，不调用可能回读远端的 `knowledge status`。

没有记录时显示空态。损坏、身份不符、过大或符号链接记录跳过并计数提示。接口只暴露显示必需的白名单字段；错误中的常见凭据及 URL 参数被移除。

## 显示契约

| 原始数据 | 显示方式 |
| --- | --- |
| `id`、任务目录身份、`status`、`updated_at` | 任务选择、原始状态及更新时间；没有时间时使用状态文件修改时间 |
| `expanded`、`items[].steps` | 只显示实际记录的步骤，不强套示例五步流程 |
| 同一输入的已知步骤 | 按执行器逻辑阶段投影连线；不同输入不互相串联，分析交接与导出分支分开 |
| 步骤的 `artifacts` | 下挂已登记的产物文件名，最多20个名称并附总数；不读取文件、不验证存在性、不猜测其他产物归属 |
| 同一步骤的多个输入状态 | 保留成功/失败等数量；混合结果显示部分完成 |
| 步骤错误、任务错误、warnings | 执行记录及按需详情，同一项目重复汇总的错误去重 |
| knowledge 的 `sealed`、`article`、`mubu`、`cleanup` | 已登记的冻结步骤与明确保存的交付状态，不额外验证外部文件或远端 |

当前记录不是完整的逐行历史日志，步骤没有独立时间戳时不补时间，也不构造开始/完成事件。保存的 `running` 显示为“运行中（记录）”，不等同于确认进程当前存活。大批次最多显示500条执行记录，优先保留错误，明确显示总量和截断数量。

`connections` 只表达 Soota 单个输入内已知阶段的逻辑衔接：采集阶段参照 `tasks.runner._execute_item`，分析交接与导出参照 LoreLab `content.tasks._finish_item`。可选采集与续跑可能多次经过这些阶段，箭头不是时间线或全部数据依赖。未知步骤和 knowledge 状态仍显示节点，但没有已核对关系时不补箭头。

## 接口与生命周期

- `GET /api/runs`：索引、只读标记和无法读取的记录数量。
- `GET /api/runs/{id}`：指定记录的步骤和执行记录；id 为服务从允许读取的文件路径生成的标识，不接收任意路径。
- `/api/runs` 的写入方法返回405；未知资源返回404；暂时不可读返回503。拒绝跨站 Origin、跨站 Fetch Metadata 和非本机 Host，不开启 CORS。
- 页面每两秒串行刷新；请求有超时，切页、后台和换任务取消旧请求。断线保留最后结果并提示，恢复后读取新状态，不以示例数据填充。
- 关闭观测服务或页面只停止查看，不影响脚本。此服务面向本机，不用于公网部署。

后端验证：`uv run --frozen python -m pytest tests/monitor -q`。测试用真实 JobStore 在临时目录写入，验证读取不改变文件、脚本更新可见、混合状态、脱敏、截断、HTTP方法与路径边界。前端检查见 [web/README.md](../web/README.md)。
