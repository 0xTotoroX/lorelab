"""[INPUT]: 显式目录、LORELAB_WORKSPACE 与既有 runtime 配置。
[OUTPUT]: register/dispatch、initialize/show、个人流程/追踪位置、任务目的地与状态分离校验。
[POS]: 用户资料与个人规则的本地工作区；不读取 runbook，不执行自然语言。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import os
from pathlib import Path

from . import runtime
from .knowledge.workflow_state import atomic, encoded, parts, path_key, read_json, require

DIRECTORIES = (
    "profile", "materials", "knowledge", "state", "state/jobs", "state/collections",
    "state/studies", "state/library-evolution", "reports",
)
# 新目录只为新工作区创建；旧 v1 工作区继续有效，不借初始化重写个人文件。
OPTIONAL_DIRECTORIES = ("profile/workflows",)
TEMPLATES = {
    "AGENTS.md": """# 用户工作区

个人规则在 `profile/AGENTS.md` 和 `profile/extraction.md`，由 Agent 按当前任务读取。
这些文档是可编辑的偏好，不是 CLI 脚本；不依赖额外操作手册。

- `profile/workflows/` 保存用户自己的流程说明，由 Agent 读取并组合通用 CLI；不自动执行。
- `profile/tracking.json` 在首次登记时创建关注名单；`state/tracking/` 按使用生成差异和回执。

- `materials/` 保存原材料与来源证据，`knowledge/` 是默认文章交付目录。
- `state/` 保存任务身份、指纹和回执；按原绝对路径恢复任务，不手工移动。
- `reports/` 保存核验结果；文章交付后须回读，保留人工修改与来源证据。
- 原材料默认保留。删除必须另有明确授权，并通过既有流程核验。
- 实际文章目的地以 workspace show 及任务冻结的目的地为准。
""",
    "profile/AGENTS.md": """# 个人规则

可在这里记录语言、篇幅、关注领域与交付偏好，不填写登录凭据或密钥。
具体提炼偏好见 `extraction.md`。空白项不代表额外指令或删除授权。
个人流程放 `workflows/`，公开关注账号由 `tracking` 管理；个人流程不会自动成为产品模板。

- 语言：简体中文。
- 保留可追溯的来源，区分原文事实、推断与尚未核实的内容。
- 合并既有文章前实读全文，保护人工修改；交付后回读确认。
- 当前任务的明确要求优先；CLI 只处理结构化参数与配置。
""",
    "profile/extraction.md": """# 提炼偏好

这是给 Agent 的个人规则模板，可按需要编辑。CLI 不解析或执行本文件。

- 关注的主题：待填写。
- 希望保留的细节：事实、条件、例外和来源依据。
- 文章形式：完整、连贯，按材料需要组织，不固定段数或分支数。
- 分类与合并：先查看已有知识，再决定新增或合并；保留人工修改。
- 学习大纲：仅在明确要求学习时生成。
- 核验：回读交付，记录未完成与无法核实的内容。
- 原材料：默认保留，个人偏好本身不授予删除权限。
""",
    ".gitignore": """# 个人规则、材料、任务与交付默认保持私有；CLI 不初始化 Git。
/profile/
/materials/
/knowledge/
/state/
/reports/
/workspace.json
.DS_Store
""",
}


def _absolute(value: str | Path) -> Path:
    require(isinstance(value, (str, Path)) and bool(str(value).strip()), "工作区路径不能为空。")
    path = Path(value).expanduser().absolute()
    require(not path.is_symlink(), f"拒绝符号链接：{path}")
    # 只规范化工作区外的父路径（例如 macOS 的 /var）；不跟随工作区自身的链接。
    return path.parent.resolve() / path.name


def _no_links(root: Path, path: Path):
    require(path.is_relative_to(root), "路径超出工作区。")
    current = root
    for part in ("", *path.relative_to(root).parts):
        current = current / part
        require(not current.is_symlink(), f"拒绝工作区内部符号链接：{current}")


def _scan(root: Path):
    def unreadable(error):
        raise error

    for parent, dirs, files in os.walk(root, followlinks=False, onerror=unreadable):
        for name in dirs + files:
            path = Path(parent) / name
            require(not path.is_symlink(), f"拒绝工作区内部符号链接：{path}")


def _manifest(root: Path) -> tuple[Path, dict]:
    candidates = [root / ".lorelab/workspace.json", root / "workspace.json"]
    found = [p for p in candidates if p.exists() or p.is_symlink()]
    require(len(found) == 1, "工作区必须有且只有一个有效 workspace.json。")
    path = found[0]
    _no_links(root, path)
    require(path.is_file(), "workspace.json 必须是文件。")
    value = read_json(path)
    expected = 2 if path == candidates[0] else 1
    require(isinstance(value, dict) and type(value.get("version")) is int
            and value["version"] == expected, "workspace.json 版本无效。")
    return path, value


def layout(root: Path, *, version: int | None = None, config_layout: str | None = None) -> dict[str, Path]:
    """只在这里解释目录版本；旧路径的语义不改变。"""
    root = Path(root)
    if version is None or (version == 2 and config_layout is None and (root / ".lorelab/workspace.json").is_file()):
        _, manifest = _manifest(root)
        version = manifest["version"]
        config_layout = manifest.get("config_layout", "grouped")
    require(version in (1, 2), "工作区版本无效。")
    config_layout = "grouped" if config_layout is None else config_layout
    require(isinstance(config_layout, str) and config_layout in {"grouped", "flat"}, "配置目录布局无效。")
    if version == 1:
        paths = {name: root / name for name in ("profile", "materials", "knowledge", "state", "reports")}
        paths.update(config=root / "profile", manifest=root / "workspace.json",
                     config_file=root / "profile/delivery.json", tracking_registry=root / "profile/tracking.json",
                     source=root / "materials", prompts=root / "profile/prompts",
                     summary_index=root / "profile/summary-index.md")
    else:
        paths = {
            "profile": root / "配置/知识/个人要求", "materials": root / "资料", "knowledge": root / "知识",
            "state": root / ".lorelab/state", "reports": root / ".lorelab/项目记录", "config": root / "配置",
            "manifest": root / ".lorelab/workspace.json", "config_file": root / "配置/知识/交付设置.json",
            "tracking_registry": root / "配置/资料/关注名单.json",
            "source": root / ".lorelab/content", "prompts": root / "配置/提示词",
            "summary_index": root / "配置/总结索引.md",
        }
    paths["preferences"] = paths["config"] / "资料/采集偏好.toml" if version == 2 else paths["config"] / "capture.toml"
    paths["agent_rules"] = paths["profile"] / "AGENTS.md"
    if version == 2:
        paths["taxonomy"] = paths["config"] / "知识/分类体系.json"
        if config_layout == "flat":
            paths.update(profile=paths["config"] / "个人要求", config_file=paths["config"] / "交付设置.json",
                         tracking_registry=paths["config"] / "关注名单.json", preferences=paths["config"] / "采集偏好.toml",
                         taxonomy=paths["config"] / "分类体系.json", agent_rules=root / ".lorelab/规则/个人要求.md")
    paths.update(raw=paths["materials"], workflows=paths["profile"] / "workflows",
                 tracking_state=paths["state"] / "tracking")
    paths.update({name: paths["state"] / name for name in ("jobs", "collections", "studies", "library-evolution")})
    return paths


def _templates(version: int, config_layout: str = "grouped") -> dict[str, str]:
    if version == 1:
        return TEMPLATES
    templates = {
        ".lorelab/AGENTS.md": """# LoreLab 内部文件

知识文章在实际配置的知识目录，单来源可读文稿与原版文章在资料，生效设置与个人要求在配置。
本目录保存新采集源文件、提取证据、运行状态、操作手册和项目记录，不能把冻结任务当临时文件移动。
Agent 先运行 workspace show 定位目录，再实读配置中的个人要求与流程；不执行 Markdown。
""",
        "配置/知识/交付设置.json": "{}\n",
        "配置/资料/采集偏好.toml": "[soota]\noutput_dir = \"../../资料\"\n\n[storage]\ncontrol_dir = \"../../.lorelab/state/content\"\njobs_dir = \"../../.lorelab/state/soota/jobs\"\n",
        "配置/知识/个人要求/AGENTS.md": TEMPLATES["profile/AGENTS.md"],
        "配置/知识/个人要求/extraction.md": TEMPLATES["profile/extraction.md"],
        ".gitignore": "# 私人数据默认不进入产品或父仓库；不初始化 Git。\n/知识/\n/资料/\n/配置/\n/.lorelab/\n.DS_Store\n",
    }
    if config_layout == "flat":
        renamed = {
            "配置/知识/交付设置.json": "配置/交付设置.json",
            "配置/资料/采集偏好.toml": "配置/采集偏好.toml",
            "配置/知识/个人要求/AGENTS.md": ".lorelab/规则/个人要求.md",
            "配置/知识/个人要求/extraction.md": "配置/个人要求/extraction.md",
        }
        templates = {renamed.get(name, name): body for name, body in templates.items()}
        templates["配置/采集偏好.toml"] = templates["配置/采集偏好.toml"].replace("../../", "../")
        templates[".lorelab/规则/个人要求.md"] = templates[".lorelab/规则/个人要求.md"].replace(
            "`extraction.md`", "`配置/个人要求/extraction.md`").replace("`workflows/`", "`配置/个人要求/workflows/`")
    return templates


def _layout_for(root: Path, manifest: dict) -> dict[str, Path]:
    return layout(root, version=manifest["version"], config_layout=manifest.get("config_layout", "grouped"))


def _directories(root: Path, manifest: dict) -> list[Path]:
    if manifest["version"] == 1:
        return [root / name for name in DIRECTORIES]
    paths = _layout_for(root, manifest)
    names = ["profile", "materials", "state", "reports", "config", "jobs", "collections", "studies", "library-evolution"]
    directories = [paths[name] for name in names] + [paths["tracking_registry"].parent, paths["agent_rules"].parent]
    destination = manifest.get("destination", {})
    if destination == {"vault": ".", "subdir": "知识"}:
        directories.append(paths["knowledge"])
    return directories


def _load(root: Path, *, scan: bool = False) -> dict:
    require(root.is_dir() and not root.is_symlink(), "工作区必须是现有真实目录。")
    _, manifest = _manifest(root)
    for path in _directories(root, manifest):
        _no_links(root, path)
        require(path.is_dir(), f"工作区目录缺失或类型冲突：{path}")
    paths = _layout_for(root, manifest)
    _no_links(root, paths["workflows"])
    require(not paths["workflows"].exists() or paths["workflows"].is_dir(), "个人流程目录类型冲突。")
    for name in _templates(manifest["version"], manifest.get("config_layout", "grouped")):
        path = root / name
        _no_links(root, path)
        optional = manifest["version"] == 2 and path in {paths["config_file"], paths["preferences"]}
        require(optional and not path.exists() or path.is_file(), f"工作区文件缺失或类型冲突：{path}")
    _no_links(root, paths["config_file"])
    if scan:
        _scan(root)
    _destination(root, manifest)
    return manifest


def resolve_workspace(path: str | Path | None = None) -> Path | None:
    """显式目录 > 环境变量 > 既有配置；不回退到 cwd，不读取个人规则。"""
    value = path if path is not None else os.environ.get("LORELAB_WORKSPACE")
    if value is None or value == "":
        value = runtime.read_global_config().get("workspace")
    if value is None:
        return None
    root = _absolute(value)
    _load(root)
    return root


def _separate(left: Path, right: Path):
    # 与文章身份规则一致，保守拒绝大小写及 Unicode 等价的目录重叠。
    left, right = Path(path_key(str(left))), Path(path_key(str(right)))
    require(not left.is_relative_to(right) and not right.is_relative_to(left),
            "材料、状态、规则、报告、文章目的地与源码必须分离。")


def _separate_from_product(path: Path):
    # wheel 安装后 __file__ 位于 site-packages；受管源码由 runtime 另外绑定。
    for product in {Path(__file__).resolve().parents[2], runtime.root()}:
        _separate(path, product)


def _check_destination(root: Path, target: Path, version: int | None = None):
    if target.is_relative_to(root):
        _no_links(root, target)
    paths = layout(root, version=version)
    for name in ("config", "materials", "state", "reports", "manifest"):
        _separate(target, paths[name])
    for name in _templates(1 if paths["manifest"].parent == root else 2):
        _separate(target, root / name)
    if paths["manifest"].parent != root:
        _separate(target, root / ".lorelab")
    _separate_from_product(target)


def _destination(root: Path, manifest: dict, config: dict | None = None) -> tuple[Path, str, Path]:
    settings = manifest.get("destination")
    require(isinstance(settings, dict), "workspace.json 缺少 destination。")
    values = {**settings, **{k: config[k] for k in ("vault", "subdir") if config and k in config}}
    vault_value, subdir = values.get("vault"), values.get("subdir")
    require(isinstance(vault_value, str) and bool(vault_value), "vault 必须是路径。")
    require(vault_value == "." or Path(vault_value).expanduser().is_absolute(), "vault 须为绝对路径或 '.'。")
    parts(subdir)
    vault_path = root if vault_value == "." else Path(vault_value).expanduser().absolute()
    if vault_path.is_relative_to(root):
        _no_links(root, vault_path)
    vault = vault_path.resolve()
    require(vault == root or vault.is_dir(), "vault 必须是现有目录。")
    target = vault
    for part in parts(subdir):
        target = target / part
        require(not target.is_symlink(), f"目的地含符号链接：{target}")
        require(not target.exists() or target.is_dir(), f"目的地与现有文件冲突：{target}")
    require(target.resolve() == target, "目的地路径含歧义。")
    _check_destination(root, target, manifest["version"])
    _separate_from_product(root)
    return vault, subdir, target


def _active_config(root: Path, config: dict, version: int | None = None) -> dict:
    paths = layout(root, version=version)
    if paths["manifest"].parent != root:
        _no_links(root, paths["config_file"])
        local = read_json(paths["config_file"]) if paths["config_file"].is_file() else {}
        require(isinstance(local, dict), "交付设置必须是 JSON 对象。")
        return local
    value = config.get("workspace")
    return config if isinstance(value, str) and Path(value).expanduser().absolute() == root else {}


def _report(root: Path, manifest: dict, config: dict) -> dict:
    active = _active_config(root, config, manifest["version"])
    vault, subdir, target = _destination(root, manifest, active)
    paths = _layout_for(root, manifest)
    return {
        "ok": True, "version": manifest["version"], "workspace": str(root),
        **{name: str(path) for name, path in paths.items()},
        "vault": str(vault), "subdir": subdir, "destination": str(target),
    }


def show(path: str | Path | None = None) -> dict:
    root = resolve_workspace(path)
    require(root is not None, "尚未选择工作区；请提供 PATH、LORELAB_WORKSPACE 或先激活。")
    return _report(root, _load(root), runtime.read_config())


def task_config() -> dict:
    """新任务与 show 使用同一目的地；环境选择另一工作区不继承清理授权。"""
    config = runtime.read_config()
    root = resolve_workspace()
    if root is None:
        return config
    manifest = _load(root)
    active = _active_config(root, config, manifest["version"])
    vault, subdir, _ = _destination(root, manifest, active)
    return {**config, "vault": str(vault), "subdir": subdir,
            **({"delete_verified": False} if not active or manifest["version"] == 2
               and "delete_verified" not in active else {})}


def validate_state_location(state: Path, target: Path, workspace: Path):
    """仅供新任务的已选工作区，或学习任务已冻结的工作区身份使用。"""
    _load(workspace)
    require(state.is_relative_to(layout(workspace)["state"]), "状态目录必须位于已配置工作区的 state/ 内。")
    _no_links(workspace, state)
    require(state.resolve() == state, "状态目录含链接或歧义。")
    _separate(state, target)
    _separate_from_product(state)
    _check_destination(workspace, target)


def _config_update(root: Path, manifest: dict, vault: Path | None, subdir: str | None) -> tuple[Path, dict]:
    path = runtime.global_config_path().expanduser().absolute()
    require(not path.is_symlink(), "配置文件不能是符号链接。")
    require(not path.exists() or path.is_file(), "配置文件路径类型冲突。")
    for parent in path.parents:
        require(not (parent.exists() or parent.is_symlink()) or parent.is_dir(), "配置文件父目录类型冲突。")
    config = runtime.read_global_config()
    config["workspace"] = str(root)
    if manifest["version"] == 2:
        _separate(path.resolve(), root)
        return path, config
    if vault is not None:
        config["vault"] = str(vault.expanduser().resolve())
    if subdir is not None:
        config["subdir"] = subdir
    default_vault, default_subdir, _ = _destination(root, manifest)
    config.setdefault("vault", str(default_vault))
    config.setdefault("subdir", default_subdir)
    config.setdefault("delete_verified", False)
    _destination(root, manifest, config)
    # 配置自身不可占用初始化文件、原材料、规则或任务路径。
    _separate(path.resolve(), root)
    return path, config


def _collection_selection(root: Path, manifest: dict) -> tuple[Path, bytes] | None:
    """只切换显式偏好文件；独立 Soota 与设置台使用同一选择，不搬账本/凭据。"""
    import tomlkit
    from soota.config import default_dirs

    path = default_dirs()[0] / "config.toml"
    previous = runtime.read_global_config().get("workspace")
    if manifest["version"] == 1 and (not previous or not (Path(previous) / ".lorelab/workspace.json").is_file()):
        return None
    require(not path.is_symlink() and (not path.exists() or path.is_file()), "采集配置必须是普通文件。")
    _separate(path.resolve(), root)
    data = tomlkit.parse(path.read_text(encoding="utf-8")) if path.exists() else tomlkit.document()
    section = data.setdefault("soota", {})
    if manifest["version"] == 2:
        section["preferences_file"] = str(_layout_for(root, manifest)["preferences"])
    elif section.get("preferences_file") == str(layout(Path(previous), version=2)["preferences"]):
        section.pop("preferences_file")
    else:
        return None
    return path, tomlkit.dumps(data).encode("utf-8")


def _save_activation(updates: list[tuple[Path, bytes]]):
    """配置选择与局部覆盖一同提交；普通写入失败时恢复原字节。"""
    changed = [(path, data) for path, data in updates if not path.exists() or path.read_bytes() != data]
    before = {path: path.read_bytes() if path.exists() else None for path, _ in changed}
    done = []
    try:
        for path, data in changed:
            atomic(path, data)
            done.append(path)
    except BaseException:
        for path in reversed(done):
            if before[path] is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, before[path])
        raise


def initialize(path: str | Path, *, activate: bool = False,
               vault: Path | None = None, subdir: str | None = None, layout_version: int = 2) -> dict:
    root = _absolute(path)
    require(not root.exists() or root.is_dir(), "工作区路径必须是目录。")
    existing = root.exists() and any(root.iterdir())
    if existing:
        require((root / "workspace.json").exists() or (root / ".lorelab/workspace.json").exists(), "只在新空目录初始化；已有内容不是工作区。")
        manifest = _load(root, scan=True)
    else:
        require(layout_version in (1, 2), "工作区版本无效。")
        manifest = {"version": layout_version, "destination": {
            "vault": str(Path(vault).expanduser().resolve()) if vault is not None else ".",
            "subdir": subdir if subdir is not None else ("知识" if layout_version == 2 else "knowledge"),
        }}
        if layout_version == 2:
            manifest["config_layout"] = "flat"
    _destination(root, manifest)
    if existing and not activate and (vault is not None or subdir is not None):
        requested = {k: v for k, v in {
            "vault": str(Path(vault).expanduser().resolve()) if vault is not None else None,
            "subdir": subdir,
        }.items() if v is not None}
        require(_destination(root, manifest, requested) == _destination(root, manifest),
                "已有工作区目的地不同；保留 workspace.json，请显式编辑或通过 --activate 配置。")
    update = _config_update(root, manifest, Path(vault) if vault is not None else None, subdir) if activate else None
    config = update[1] if update else runtime.read_config()
    local_update = None
    if existing and activate and manifest["version"] == 2 and (vault is not None or subdir is not None):
        target_file = layout(root)["config_file"]
        local = read_json(target_file) if target_file.exists() else {}
        require(isinstance(local, dict), "交付设置必须是 JSON 对象。")
        local = {**local, **({"vault": str(Path(vault).expanduser().resolve())} if vault is not None else {}),
                 **({"subdir": subdir} if subdir is not None else {})}
        _destination(root, manifest, local)
        local_update = (target_file, local)
    collection_update = _collection_selection(root, manifest) if activate else None
    result = _report(root, manifest, config)
    if local_update:
        selected_vault, selected_subdir, target = _destination(root, manifest, local_update[1])
        result.update(vault=str(selected_vault), subdir=selected_subdir, destination=str(target))
    if not existing:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        paths = _layout_for(root, manifest)
        for directory in [*_directories(root, manifest), paths["workflows"]]:
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        templates = _templates(manifest["version"], manifest.get("config_layout", "grouped"))
        templates = {**templates, str(paths["manifest"].relative_to(root)): encoded(manifest).decode("utf-8")}
        for name, body in templates.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with (root / name).open("xb") as stream:
                stream.write(body.encode("utf-8"))
    updates = [(local_update[0], encoded(local_update[1]))] if local_update else []
    if collection_update:
        updates.append(collection_update)
    if update:
        updates.append((update[0], encoded(update[1])))
    _save_activation(updates)
    return {**result, "created": not existing, "activated": activate,
            **({"config": str(update[0])} if update else {})}


def register(subparsers):
    command = subparsers.add_parser("workspace", help="初始化或查看用户工作区")
    commands = command.add_subparsers(dest="workspace_action", required=True)
    init = commands.add_parser("init", help="在新空目录创建工作区与个人规则模板")
    init.add_argument("path", type=Path)
    init.add_argument("--activate", action="store_true")
    init.add_argument("--vault", type=Path)
    init.add_argument("--subdir")
    init.add_argument("--layout-version", type=int, choices=(1, 2), default=2,
                      help="新建目录版本；默认 2，旧工作区不自动迁移")
    inspect = commands.add_parser("show", help="显示已选工作区的路径，不执行个人规则")
    inspect.add_argument("path", type=Path, nargs="?")


def dispatch(args):
    if args.workspace_action == "init":
        return initialize(args.path, activate=args.activate, vault=args.vault, subdir=args.subdir, layout_version=args.layout_version)
    if args.workspace_action == "show":
        return show(args.path)
    raise ValueError("未知 workspace 命令。")
