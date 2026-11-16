# 阅读目录与内部状态

新建工作区默认使用 v2：根目录就是 LoreLab 文件夹，`知识/` 保存主题综合文章，`资料/` 保存原版文章或整理成文的单来源 context 及必要附件，`配置/` 保存实际设置与个人要求，`.lorelab/` 保存状态、证据与项目记录。配置了外部知识目的地时，不创建重复的 `知识/` 空目录。

```text
LoreLab/
├── 知识/                       # 默认文章目的地；选择外部知识库时不创建
├── 资料/                       # 可读来源文章、视频文稿及必要附件
├── 配置/
│   ├── 个人要求/
│   ├── 交付设置.json
│   ├── 采集偏好.toml
│   ├── 关注名单.json            # 首次登记时创建
│   └── 分类体系.json            # 自有知识库初始化时创建
└── .lorelab/
    ├── workspace.json
    ├── 规则/个人要求.md        # Agent 指令，workspace show 返回 agent_rules
    ├── state/                  # 任务、控制包、追踪证据和分类编号
    └── 项目记录/               # 核验报告；本机维护手册也可收在内部目录
```

新 source 文件和获取记录进入 `.lorelab/state/content/source-files/`，LoreLab 的提取证据与审阅回执进入 `.lorelab/state/contexts/`，可读 context 以来源原标题命名为 Markdown，保存在资料中的来源目录；来源 URL、作者、平台在笔记属性中，可由 Obsidian Bases 展示，正文不追加来源及处理说明。Soota 取得一种可提取格式即可，不凑齐 SRT/JSON/MD。历史资料中的字幕、媒体和旧包原位保留；目录职责更新不触发存量迁移。

`workspace show` 是所有调用方共同使用的目录解析结果。v2 的身份文件是 `.lorelab/workspace.json`，个人要求位于 `配置/个人要求/`，名单位于 `配置/关注名单.json`。新任务位于 `.lorelab/state/`；知识全局选择器只保存当前工作区，局部 `配置/交付设置.json` 只保存明确设置的值，其他服务默认沿用现有配置。局部配置不能更改工作区选择或继承旧目录的删除授权。`配置/采集偏好.toml` 明确原件、内容包控制文件与新采集任务位置，激活时只切换全局 Soota 的偏好文件指针；其余全局设置、凭据与账本保留。独立 Soota 和配置台因此读取同一选择。

`workspace init PATH --activate` 创建新版本；`--layout-version 1` 仅供明确需要旧布局的调用方。已存在的 v1 工作区仍按原路径读取，重复初始化不会升级布局或重写个人文件。旧冻结任务、来源包、共享锁和费用账本不自动迁移。目录迁移必须先建立备份和逐文件校验，分别处理可变资料与冻结状态，再切换当前选择。

新建 v2 的身份文件包含 `config_layout: "flat"`。已有 v2 未声明该字段时仍使用原来的 `配置/知识/`、`配置/资料/` 分组；重复初始化和激活不会搬动文件或修改元数据。Agent 通过 `workspace show` 返回的 `agent_rules` 读取规则，不猜测 `profile/AGENTS.md`。显式目录迁移须同步更新身份文件、配置、偏好指针与对应说明，保留未知字段。

以下章节记录 v1 兼容契约，其中路径仅适用于 v1；新代码必须通过 `workspace.layout()` 或 `workspace show` 获取实际位置。

# 用户工作区

工作区是用户拥有的读写交互目录，保存个人流程、规则、原材料、产物和任务状态。通用功能随产品代码与 Skill 提供；个人流程由 Agent 实读后组合功能，不自动收编为公共流程。初始化只需要本地文件系统，不读取个人 runbook、不连接账号、不安装组件，也不执行 Markdown 中的自然语言。

## 命令

```sh
lorelab workspace init /path/to/workspace --layout-version 1
lorelab workspace init /path/to/workspace --layout-version 1 --activate
lorelab workspace init /path/to/workspace --layout-version 1 --activate --vault /path/to/vault --subdir _AI/知识
lorelab workspace show
lorelab workspace show /path/to/workspace
```

`init` 接受不存在的目录或已有空目录；重复初始化同一完整 v1 工作区时保持已有文件的字节与修改时间，包括人工编辑的规则、忽略规则及 `workspace.json` 的未知字段。非空的普通目录、缺失结构、类型冲突、无效版本或内部符号链接会报错。所有结构、目的地和待激活配置的冲突均在写入前检查，不覆盖已有内容。运行中不应由其他进程同时改动初始化目录；磁盘故障等写入中断不保证跨文件事务恢复。

已有工作区上的 `--activate --vault/--subdir` 只更新运行配置，保留原有 `workspace.json`。没有 `--activate` 时，显式目的地写入新工作区的元数据；已有工作区若目的地不同会拒绝，避免重写人工配置。外部 vault 必须已经存在；文章子目录可以稍后由既有交付流程创建。

## 目录与元数据

```text
workspace/
├── workspace.json
├── AGENTS.md
├── .gitignore
├── profile/
│   ├── AGENTS.md
│   ├── extraction.md
│   └── workflows/             # 空目录，用户自己的流程
├── materials/
├── knowledge/
├── state/
│   ├── jobs/
│   ├── collections/
│   ├── studies/
│   └── library-evolution/
└── reports/
```

`profile/` 提供个人偏好与提炼规则，`profile/workflows/` 保存用户自己的 Markdown 流程，供 Agent 按任务实读。新流程目录为空，不包含维护者的博主、流程或文章。旧 v1 工作区没有此目录仍有效，重复 init 保持原样，保存首份流程时再创建。`materials/` 保存原始证据，`knowledge/` 是默认文章目录，`reports/` 保存核验结果。启用外部知识目的地后，空的 `knowledge/` 目录仍保留。

首次使用 [tracking](tracking.md) 才按需创建 `profile/tracking.json`、`state/tracking/` 和 `materials/tracking/`。这里是普通文件夹，不创建 `.git` 或 `.obsidian`。只安装产品不会创建个人工作区，也不要求安装 Obsidian；明确执行 init 时才创建上述空结构。

新建 `workspace.json`：

```json
{
  "version": 1,
  "destination": {
    "vault": ".",
    "subdir": "knowledge"
  }
}
```

`vault` 为 `.` 时指工作区本身；外部 vault 存绝对路径。`subdir` 是非空、无路径穿越的相对目录。固定目录名不接受重定向。规则模板不含个人账号、密钥或个人路径；初始化程序不会读取规则正文。

新工作区默认 `.gitignore` 排除 `profile/`、`materials/`、`knowledge/`、`state/`、`reports/` 和可能包含本机绝对路径的 `workspace.json`；已有忽略规则保持原字节。用户可自行选择备份方式，CLI 不执行 `git init`。初始化检查仅遍历工作区内部，不跟随其中的符号链接；工作区外某份 runbook 指向 `profile/` 的链接不属于其检查范围。`show` 检查固定结构及实际返回路径，不遍历全部原材料正文。

## 激活与读取优先级

`--activate` 写入既有 `runtime.config_path()` 指向的配置，包括历史兼容配置位置。只合并工作区绝对路径、显式传入的 `vault/subdir` 及缺失字段的默认值：

- 已有且未显式指定的 `vault/subdir` 保持原值；缺失时分别补工作区默认 vault 和 subdir。
- `delete_verified` 缺失时补 `false`；已有值、`cleanup_after`、幕布设置及未知字段原样保留。不触发删除或扩大清理条件。
- 不激活时不写运行配置。配置文件不可与工作区内部路径重叠，也不接受符号链接配置文件。

工作区选择依次为：显式 `PATH`、`LORELAB_WORKSPACE`、运行配置中的 `workspace`。没有选择时 `show` 报错，不猜测当前目录。已选择但损坏的工作区报错，不静默回退。`show` 返回 `workspace/profile/materials/knowledge/state/reports`、四类状态目录，以及 `vault/subdir/destination` 的绝对路径。所选工作区与运行配置中的 `workspace` 相同时，实际目的地采用运行配置；其他工作区采用自己的元数据。新任务读取同一目的地，显式任务参数继续优先；仅通过环境变量选择另一工作区时不继承原配置的 `delete_verified=true`。返回结果不包含未知配置或个人规则正文。

## 新任务与旧任务

`show` 还返回 `workflows`、`tracking_registry`、`tracking_state` 的预定路径；这些可选位置可以尚未创建，查看不会创建它们。GUI 文件位置列表沿用相同路径。

`default_root()` 保留全部既有环境变量的优先级：

1. `LORELAB_STATE_DIR`
2. `SOOTA_KNOWLEDGE_STATE_DIR`
3. `LOREHUB_STATE_DIR`
4. `SOOTA_DATA_DIR` 下的 `knowledge/jobs`
5. `XDG_STATE_HOME` 下的 `lorelab/jobs`
6. 已选工作区的 `state/jobs`
7. 原有 `~/.local/state/lorelab/jobs`

显式任务 `state_root` 继续优先。仅在工作区决定默认位置时，学习任务使用 `state/studies`；没有工作区或由旧环境变量指定位置时，study 保留原位置。collection 与 library evolution 继续使用 `default_root().parent` 下的同级目录。

激活不查找、迁移或重封旧任务。旧 JOB 继续以原绝对路径、身份与冻结指纹恢复。使用 Vault 内工作区例外创建的学习任务会额外冻结 `workspace` 和 `article_destination`，因此切换活动工作区不改变该任务的文章边界；没有这些字段的历史任务保持原校验。

## Obsidian 中的分离边界

允许工作区位于 Vault 的 `_AI/资料/workspace`，实际文章交付到 `_AI/知识`。默认的 `workspace/knowledge` 也可运行知识批次、学习和分类演进准备；学习仍须显式选择文章，分类演进仍须先初始化知识分类，所需服务参数遵循原有 CLI 契约。

新任务原本要求状态目录与整个 vault 分离。例外只在已选择有效工作区时生效：状态必须位于该工作区的 `state/` 内，与实际文章目录及产品源码互不包含。文章目的地也不得与工作区的 `materials/`、`profile/`、`state/` 或 `reports/` 重叠。工作区和文章目的地均不可放入产品源码目录。不接受另一个工作区的状态目录、状态目录中的链接、把整个 vault 当文章目的地，或从材料目录创建学习任务来绕过这些边界。

未选择工作区时保留原有状态目录与 vault 分离检查。已经冻结的任务不因新增默认位置而重新分配目录。源码边界同时检查当前 Python 包目录和受管安装绑定的源码快照，wheel 安装后不因两者分离而失去保护。

## 主 CLI 接入 API

主 CLI 已通过以下接口注册和分发：

```python
from lorelab import workspace

# parser.add_subparsers(dest="command", required=True) 的返回值
workspace.register(subparsers)

# 主 dispatch 中
if args.command == "workspace":
    return workspace.dispatch(args)
```

`register` 注册 `workspace init PATH [--activate] [--vault PATH] [--subdir NAME]` 和 `workspace show [PATH]`，子命令字段名为 `workspace_action`。`dispatch` 返回可序列化字典，不自行打印；失败沿用 `RuntimeError/ValueError/OSError` 错误边界。

可直接调用 `initialize(path, *, activate=False, vault=None, subdir=None)`、`show(path=None)` 和 `resolve_workspace(path=None)`。`resolve_workspace` 返回已验证的 `Path`，没有工作区时返回 `None`；`initialize/show` 返回上述结果字典。`task_config()` 为新任务合并所选工作区目的地；`workflow_state.validate_state_root(value, vault, target)` 校验新任务边界。主 CLI 知识初始化保留未知配置字段，避免后续初始化丢掉 `workspace`。

离线验收使用临时目录、合成资料和 fake CLI，覆盖实际 prepare/status、旧任务冻结文件保全、符号链接、冲突预检、删除默认值及配置字段保全。它不代表真实账号或云端发布已验收。
