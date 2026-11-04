"""[INPUT]: 现有产品配置、Soota 配置、已选择的个人目录。
[OUTPUT]: 白名单设置、真实文件位置、经过校验的局部保存和目录检查。
[POS]: GUI 配置适配层；复用原配置模型，不执行采集、模型调用或服务操作。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit

import tomlkit
from pydantic import ValidationError
from soota.config import SootaSettings, load_settings

from . import runtime, workspace
from .knowledge import runtime as knowledge_runtime
from .knowledge.workflow_state import WorkflowError, atomic, default_root, encoded
from .settings_fields import BY_KEY, FIELDS

LIMIT = 256 * 1024


class SettingsError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _bytes(path: Path) -> bytes | None:
    if path.is_symlink() or path.exists() and not path.is_file():
        raise SettingsError(f"请先检查配置文件类型：{path}")
    if not path.exists():
        return None
    if path.stat().st_size > LIMIT:
        raise SettingsError(f"配置文件过大，请在文件中编辑：{path}")
    return path.read_bytes()


def _get(value, keys):
    for key in keys:
        value = value[key]
    return value


def _set(value, keys, item, *, remove_none=False):
    for key in keys[:-1]:
        value = value.setdefault(key, {})
    if item is None and remove_none:
        value.pop(keys[-1], None)
    else:
        value[keys[-1]] = item


def _json(raw):
    value = json.loads(raw) if raw else {}
    if not isinstance(value, dict):
        raise SettingsError("配置必须是对象；原文件未改动。")
    return value


class SettingsStore:
    def __init__(self):
        self.lock = RLock()

    def _state(self):
        settings = load_settings()
        config_path = runtime.config_path().expanduser().absolute()
        paths = {"lorelab": config_path, "soota": settings.config_path,
                 "providers": settings.config_dir / "providers.json",
                 "payment": settings.config_dir / "payment-policy.json"}
        config = _json(_bytes(config_path))
        root = workspace.resolve_workspace()
        report = workspace.show() if root else None
        if root:
            paths.update(profile=root / "profile/extraction.md", manifest=root / "workspace.json")
        raw = {name: _bytes(path) for name, path in paths.items()}
        values = settings.model_dump(mode="json")
        if root:
            config = {**config, **{key: report[key] for key in ("workspace", "vault", "subdir")}}
            config["delete_verified"] = workspace.task_config().get("delete_verified", False)
        defaults = {"workspace": "", "vault": "", "subdir": "", "runbook": "", "mubu_doc": "",
                    "mubu_parent": "", "mubu_auth": "desktop", "cleanup_after": "article", "delete_verified": False}
        field_values = {}
        for field in FIELDS:
            if field.key.startswith("soota."):
                field_values[field.key] = _get(values, field.key.split(".")[1:])
            elif field.key == "profile":
                field_values[field.key] = (raw.get("profile") or b"").decode("utf-8")
            else:
                field_values[field.key] = config.get(field.key, defaults[field.key])
        identity = {"paths": {name: str(path) for name, path in paths.items()},
                    "hashes": {name: hashlib.sha256(data or b"").hexdigest() for name, data in raw.items()},
                    "values": field_values}
        revision = hashlib.sha256(encoded(identity)).hexdigest()
        return settings, config, report, paths, raw, field_values, revision

    def _target(self, field, paths, raw):
        if field.key == "profile":
            return "profile", []
        if not field.key.startswith("soota."):
            return "lorelab", [field.key]
        keys = field.key.split(".")[1:]
        if keys[0] in {"routing", "monid", "treg", "weir"}:
            return "providers", keys
        if keys[0] == "payment":
            return "payment", keys[1:]
        if len(keys) == 1 and "soota" in tomlkit.parse((raw["soota"] or b"").decode()):
            keys = ["soota", *keys]
        return "soota", keys

    def _readonly(self, field, report):
        if field.readonly:
            return "在具体任务中设置"
        if field.env and os.environ.get(field.env) is not None:
            return f"由环境变量 {field.env} 指定"
        if field.key == "profile" and not report:
            return "先选择个人工作目录"
        if field.key in {"vault", "subdir"} and os.environ.get("LORELAB_WORKSPACE"):
            return "工作目录由环境变量指定；请先通过 CLI 选择工作目录"
        return ""

    def snapshot(self):
        with self.lock:
            settings, config, report, paths, raw, values, revision = self._state()
            fields = []
            for field in FIELDS:
                target, _ = self._target(field, paths, raw)
                fields.append({**asdict(field), "value": values[field.key],
                               "source": str(paths.get(target, "")), "locked": self._readonly(field, report)})
            locations = []

            def location(key, label, path, purpose):
                if path:
                    path = Path(path).expanduser()
                    locations.append({"key": key, "label": label, "path": str(path), "purpose": purpose,
                                      "exists": path.exists(), "directory": path.is_dir()})

            location("source", "LoreLab 程序", runtime.root(), "通用功能、检查与经明确选入的公共流程在这里开发。")
            if report:
                location("workspace", "个人工作目录", report["workspace"], "普通文件夹；规则、材料、任务和报告留在这里。")
                location("destination", "文章保存位置", report["destination"], "完成并核验的文章交付到这里。")
                for key, label, purpose in [
                    ("profile", "个人规则", "分类偏好与提炼要求。"), ("materials", "原始材料", "待处理内容和来源副本。"),
                    ("workflows", "我的流程", "你自己的步骤与产物要求，由 Agent 读取并组合通用功能。"),
                    ("tracking_registry", "关注名单", "公开博主账号和启用状态；首次登记时创建。"),
                    ("tracking_state", "追踪进度", "目录基线、新视频差异、检查批次与产物回执。"),
                    ("state", "任务进度", "新任务的步骤、核验和恢复记录。"), ("reports", "核验报告", "批次结果和检查证据。"),
                    ("knowledge", "工作目录内的文章目录", "初始化保留位置；实际文章去向以上面的保存位置为准。"),
                ]:
                    location(key, label, report[key], purpose)
            elif config.get("vault") and config.get("subdir"):
                location("destination", "文章保存位置", Path(config["vault"]) / config["subdir"], "新任务默认文章去向。")
            destination = next((row["path"] for row in locations if row["key"] == "destination"), None)
            if destination:
                from .knowledge.library import TAXONOMY_FILE
                for key, label, name in [("taxonomy", "知识分类", TAXONOMY_FILE),
                                         ("target-rules", "文章目录规则", "AGENTS.md"),
                                         ("index", "知识导航", "图书馆目录.md")]:
                    location(key, label, Path(destination) / name, "Agent 分类和合并时参考；修改须审阅已有知识。")
            location("runbook", "操作手册", config.get("runbook"), "Agent 的可选操作说明；不属于程序依赖。")
            for name, path in paths.items():
                if name not in {"profile", "manifest"}:
                    location("config-" + name, {"lorelab": "LoreLab 配置", "soota": "Soota 配置",
                             "providers": "来源策略", "payment": "费用策略"}[name], path, "本机配置文件。")
            location("soota-output", "采集产物", settings.output_dir, "Soota 采集的原文、字幕和媒体。")
            location("soota-cache", "采集缓存", settings.cache_dir, "由 SOOTA_CACHE_DIR 或系统目录决定。")
            location("soota-state", "采集任务", settings.jobs_dir, "Soota 的独立任务与恢复记录。")
            for key, label, path in [
                ("jobs", "知识任务实际位置", default_root()),
                ("studies", "学习任务实际位置", default_root("studies")),
                ("collections", "集合任务实际位置", default_root().parent / "collections"),
                ("library", "分类调整实际位置", default_root().parent / "library-evolution"),
            ]:
                location("tasks-" + key, label, path, "已计入环境变量的覆盖；旧任务保留原路径。")
            tools = []
            for name, label, purpose in [("lorelab", "LoreLab", "流程、校验、交付和恢复"),
                                           ("soota", "Soota", "采集网页、音视频和原文"),
                                           ("cubox", "Cubox CLI", "读取和整理 Cubox 收藏"),
                                           ("mubu", "幕布 CLI", "明确学习目标后的大纲交付")]:
                try:
                    command = knowledge_runtime.tool_command(name)
                    tools.append({"name": label, "purpose": purpose, "available": True, "path": command[0]})
                except (knowledge_runtime.ToolError, OSError, ValueError):
                    tools.append({"name": label, "purpose": purpose, "available": False, "path": ""})
            return {"version": 1, "revision": revision, "fields": fields, "locations": locations, "tools": tools,
                    "workspaceReady": report is not None}

    def _prepare(self, revision, changes):
        settings, config, report, paths, raw, values, current = self._state()
        if revision != current:
            raise SettingsError("配置已在其他地方修改。请重新读取后再保存；你的草稿仍保留。", 409)
        if not isinstance(changes, dict) or not changes:
            raise SettingsError("没有需要保存的修改。")
        documents = {key: (tomlkit.parse((data or b"").decode()) if key == "soota" else _json(data))
                     for key, data in raw.items() if key not in {"profile"}}
        effective = settings.model_dump(mode="json")
        updated = dict(config)
        touched = set()
        for key, value in changes.items():
            field = BY_KEY.get(key)
            if not field or self._readonly(field, report):
                raise SettingsError("此设置不可在界面修改，请重新读取配置。")
            if field.kind == "boolean" and type(value) is not bool:
                raise SettingsError(f"{field.label}需要开关值。")
            if field.kind == "number" and value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise SettingsError(f"{field.label}需要有效数字。")
            if key.endswith("timeout_seconds") and (value is None or value <= 0):
                raise SettingsError(f"{field.label}须大于零。")
            if (field.kind in {"text", "path", "multiline", "select"}
                    and (not isinstance(value, str) or "\0" in value or len(value.encode()) > LIMIT)):
                raise SettingsError(f"请检查{field.label}。")
            if field.kind == "select" and value not in field.options:
                raise SettingsError(f"{field.label}选项无效。")
            if field.kind == "list" and (not isinstance(value, list) or any(v not in field.options for v in value)):
                raise SettingsError(f"{field.label}包含未知来源。")
            if field.kind == "json" and not isinstance(value, dict):
                raise SettingsError(f"{field.label}必须是 JSON 对象。")
            if key.endswith("base_url"):
                url = urlsplit(value)
                if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password or url.query:
                    raise SettingsError("服务地址须为不含密码或查询参数的 HTTP(S) 地址。")
            if key.startswith("soota."):
                _set(effective, key.split(".")[1:], value)
            elif key != "profile":
                updated[key] = value
            name, keys = self._target(field, paths, raw)
            if name == "profile":
                if "workspace" in changes:
                    raise SettingsError("先保存个人工作目录，再编辑新目录中的个人规则。")
                documents[name] = value
            else:
                _set(documents[name], keys, value, remove_none=name == "soota")
            touched.add(name)
        try:
            SootaSettings.model_validate(effective)
        except ValidationError as exc:
            names = ["soota." + ".".join(str(x) for x in e["loc"]) for e in exc.errors()]
            labels = [BY_KEY[name].label if name in BY_KEY else name for name in names]
            raise SettingsError("请检查设置值：" + "、".join(labels)) from None
        if "soota.output_dir" in changes:
            output = Path(changes["soota.output_dir"]).expanduser()
            if not output.is_absolute():
                raise SettingsError("采集产物目录须为绝对路径。")
            workspace._separate_from_product(output.resolve())
        if any(k in changes for k in ("workspace", "vault", "subdir")):
            if not updated.get("workspace"):
                raise SettingsError("请先通过 lorelab workspace init 初始化个人工作目录，再在这里选择。")
            root = workspace.resolve_workspace(updated["workspace"])
            workspace._destination(root, workspace._load(root), updated)
            workspace._separate(paths["lorelab"].resolve(), root)
            if "workspace" in changes and changes["workspace"] != values["workspace"]:
                # 新目录不得继承旧目录的清理许可；旧任务中的授权仍由原记录管理。
                documents["lorelab"]["delete_verified"] = False
        if "runbook" in changes and updated["runbook"]:
            path = Path(updated["runbook"]).expanduser()
            if not path.is_absolute() or not path.exists():
                raise SettingsError("操作手册须填写已存在的完整路径，也可以留空。")
        if "mubu_doc" in changes and changes["mubu_doc"] != values["mubu_doc"] and "mubu_parent" not in changes:
            documents["lorelab"].pop("mubu_parent", None)
        output = {}
        for name in touched:
            document = documents[name]
            data = (tomlkit.dumps(document).encode() if name == "soota" else
                    document.encode() if name == "profile" else encoded(document))
            if data != raw.get(name):
                output[paths[name]] = data
        return output, {paths[name]: data for name, data in raw.items()}

    def save(self, revision, changes, *, check=False):
        with self.lock:
            try:
                output, before = self._prepare(revision, changes)
                if check:
                    return {"ok": True, "message": "设置和目录检查通过；尚未保存。"}
                written = []
                try:
                    for path, data in output.items():
                        if _bytes(path) != before[path]:
                            raise SettingsError("配置刚被其他程序修改，请重新读取。", 409)
                        atomic(path, data)
                        written.append(path)
                except Exception:
                    for path in reversed(written):
                        # 只恢复自己写下的字节；不覆盖并发外部修改。
                        if _bytes(path) == output[path]:
                            atomic(path, before[path]) if before[path] is not None else path.unlink()
                    raise
                return self.snapshot()
            except WorkflowError as exc:
                raise SettingsError(str(exc)) from None

    def open_location(self, key):
        location = next((row for row in self.snapshot()["locations"] if row["key"] == key), None)
        if not location or not location["exists"]:
            raise SettingsError("此位置尚不存在，请先检查目录设置。")
        path = Path(location["path"])
        # 文件显示在文件管理器中，不执行文件或交给可执行关联程序。
        folder = path if path.is_dir() else path.parent
        if sys.platform == "win32":
            os.startfile(str(folder))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "message": "已打开所在文件夹。"}
