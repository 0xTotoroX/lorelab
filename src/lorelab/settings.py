"""[INPUT]: 全局工作区选择器、v1/v2 本地覆盖、Soota 生效偏好与路径布局。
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
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit

import tomlkit
from pydantic import ValidationError
from soota.config import load_settings
from soota.errors import InputError
from soota.proxy import config_path as proxy_path
from soota.proxy import configuration_lock

from . import runtime, settings_proxy, workspace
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
        preferences = settings.preferences_file
        paths = {"global": runtime.global_config_path().expanduser().absolute(),
                 "lorelab": config_path, "soota-global": settings.config_path,
                 "soota": preferences or settings.config_path,
                 "providers": settings.config_dir / "providers.json",
                 "payment": settings.config_dir / "payment-policy.json", "proxy": proxy_path(settings)}
        root = workspace.resolve_workspace()
        report = workspace.show() if root else None
        if root:
            layout = workspace.layout(root)
            paths.update(profile=layout["profile"] / "extraction.md", manifest=layout["manifest"])
        paths = {name: path.expanduser().absolute() for name, path in paths.items()}
        raw = {name: _bytes(path) for name, path in paths.items()}
        config = runtime.read_config()
        values = settings.model_dump(mode="json")
        if root:
            config = {**config, **{key: report[key] for key in ("workspace", "vault", "subdir")}}
            config["delete_verified"] = workspace.task_config().get("delete_verified", False)
        defaults = {"workspace": "", "vault": "", "subdir": "", "runbook": "", "mubu_doc": "",
                    "mubu_parent": "", "mubu_auth": "desktop", "cleanup_after": "article", "delete_verified": False}
        field_values = {}
        for field in FIELDS:
            if field.key == "proxy":
                try:
                    field_values[field.key] = settings_proxy.snapshot(raw["proxy"])
                except ValueError as exc:
                    raise SettingsError(str(exc)) from None
            elif field.key.startswith("soota."):
                field_values[field.key] = _get(values, field.key.split(".")[1:])
            elif field.key == "profile":
                field_values[field.key] = (raw.get("profile") or b"").decode("utf-8")
            else:
                field_values[field.key] = config.get(field.key, defaults[field.key])
        identity = {"paths": {name: str(path) for name, path in paths.items()},
                    "hashes": {name: hashlib.sha256(data).hexdigest() if data is not None else None
                               for name, data in raw.items()},
                    "values": field_values}
        revision = hashlib.sha256(encoded(identity)).hexdigest()
        return settings, config, report, paths, raw, field_values, revision

    def _target(self, field, paths, raw):
        if field.key == "proxy":
            return "proxy", []
        if field.key == "profile":
            return "profile", []
        if field.key == "workspace":
            return "global", [field.key]
        if not field.key.startswith("soota."):
            return "lorelab", [field.key]
        keys = field.key.split(".")[1:]
        if keys[0] in {"routing", "monid", "treg", "weir"}:
            if paths["soota"] != paths["soota-global"]:
                preferences = tomlkit.parse((raw["soota"] or b"").decode())
                if keys[1] in preferences.get(keys[0], {}):
                    return "soota", keys
            return "providers", keys
        if keys[0] == "payment":
            return "payment", keys[1:]
        if len(keys) == 1 and (paths["soota"] != paths["soota-global"]
                              or "soota" in tomlkit.parse((raw["soota"] or b"").decode())):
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

            location("source", "LoreLab 程序", runtime.root(), "程序源码与公共功能。")
            if report:
                location("workspace", "LoreLab 目录", report["workspace"], "当前选择的个人工作区。")
                location("destination", "知识目录", report["destination"], "")
                location("materials", "资料目录", report["materials"], "")
                location("config", "配置目录", report["config"], "")
                for key, label, purpose in [
                    ("profile", "个人要求", "分类偏好与提炼要求。"),
                    ("workflows", "我的流程", "你自己的步骤与产物要求，由 Agent 读取并组合通用功能。"),
                    ("tracking_registry", "关注名单", "公开博主账号和启用状态；首次登记时创建。"),
                    ("tracking_state", "追踪进度", "目录基线、新视频差异、检查批次与产物回执。"),
                    ("state", "任务进度", "新任务的步骤、核验和恢复记录。"), ("reports", "核验报告", "批次结果和检查证据。"),
                ]:
                    location(key, label, report[key], purpose)
            elif config.get("vault") and config.get("subdir"):
                location("destination", "知识目录", Path(config["vault"]) / config["subdir"], "")
            location("runbook", "操作手册", config.get("runbook"), "Agent 的可选操作说明；不属于程序依赖。")
            for name, path in paths.items():
                if name not in {"profile", "manifest"}:
                    if any(row["path"] == str(path) for row in locations):
                        continue
                    location("config-" + name, {"global": "工作区选择与全局设置", "lorelab": "知识交付设置",
                             "soota-global": "Soota 全局配置", "soota": "采集偏好",
                             "providers": "来源策略", "payment": "费用策略", "proxy": "代理节点"}[name], path, "本机配置文件。")
            location("soota-output", "单独设置的采集目录", settings.output_dir.resolve(), "Soota 的输出覆盖；工作区资料目录保持原位置。")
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
        before = {paths[name]: data for name, data in raw.items()}
        documents = {key: (tomlkit.parse((raw[key] or b"").decode()) if key.startswith("soota") else _json(raw[key]))
                     for key in ("global", "lorelab", "soota-global", "soota", "providers", "payment")}
        # v1 的选择器与知识设置是同一个文件，必须共享同一个待写对象。
        if paths["global"] == paths["lorelab"]:
            documents["lorelab"] = documents["global"]
        if paths["soota-global"] == paths["soota"]:
            documents["soota"] = documents["soota-global"]
        updated = dict(config)
        touched = set()
        switching = "workspace" in changes and changes["workspace"] != values["workspace"]
        if switching:
            if self._readonly(BY_KEY["workspace"], report) or not isinstance(changes["workspace"], str) or not changes["workspace"].strip():
                raise SettingsError("请选择已初始化的 LoreLab 目录。")
            if "profile" in changes:
                raise SettingsError("先保存 LoreLab 目录，再编辑新目录中的个人要求。")
            root = workspace.resolve_workspace(changes["workspace"])
            layout = workspace.layout(root)
            manifest = workspace._load(root)
            target = (layout["config_file"] if manifest["version"] == 2 else paths["global"]).expanduser().absolute()
            before.setdefault(target, _bytes(target))
            before[layout["manifest"]] = _bytes(layout["manifest"])
            paths["lorelab"], raw["lorelab"] = target, before[target]
            local = _json(raw["lorelab"]) if target != paths["global"] else {}
            if "workspace" in local:
                raise SettingsError("工作区选择只能保存在全局配置。")
            documents["lorelab"] = local if target != paths["global"] else documents["global"]
            vault, subdir, _ = workspace._destination(root, manifest, local)
            updated = {**documents["global"], **local, "workspace": str(root), "vault": str(vault), "subdir": subdir}
            if target == paths["global"]:
                documents["global"].update(vault=str(vault), subdir=subdir)
            # 切换目录只保存新选择与明确覆盖，不把继承设置复制进局部文件。
            documents["lorelab"]["delete_verified"] = False
            touched.add("lorelab")
            selection = workspace._collection_selection(root, manifest)
            if selection:
                selection_path, selection_bytes = selection
                if selection_path.expanduser().absolute() != paths["soota-global"]:
                    raise SettingsError("采集配置位置已变化，请重新读取。", 409)
                selected = tomlkit.parse(selection_bytes.decode())
                pointer = selected.get("soota", {}).get("preferences_file")
                preferences = Path(pointer).expanduser() if pointer else None
                if preferences is not None:
                    preferences = (settings.config_dir / preferences if not preferences.is_absolute() else preferences).resolve()
                if os.environ.get("SOOTA_PREFERENCES_FILE") and settings.preferences_file != preferences:
                    raise SettingsError("采集偏好由 SOOTA_PREFERENCES_FILE 指定；请先解除环境覆盖，再切换 LoreLab 目录。")
                documents["soota-global"] = selected
                touched.add("soota-global")
                target = preferences or paths["soota-global"]
                before.setdefault(target, _bytes(target))
                paths["soota"], raw["soota"] = target, before[target]
                documents["soota"] = (selected if target == paths["soota-global"]
                                      else tomlkit.parse((raw["soota"] or b"").decode()))
        previous_doc = updated.get("mubu_doc", "")
        for key, value in changes.items():
            field = BY_KEY.get(key)
            if not field or self._readonly(field, report):
                raise SettingsError("此设置不可在界面修改，请重新读取配置。")
            if key == "proxy":
                try:
                    documents["proxy"] = settings_proxy.prepare(raw["proxy"], value)
                except ValueError as exc:
                    raise SettingsError(str(exc)) from None
                touched.add("proxy")
                continue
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
            if not key.startswith("soota.") and key != "profile":
                updated[key] = value
            name, keys = self._target(field, paths, raw)
            if name == "profile":
                documents[name] = value
            else:
                _set(documents[name], keys, value, remove_none=name == "soota")
            touched.add(name)
        try:
            load_settings(
                config_document=documents["soota-global"],
                preferences_document=documents["soota"] if paths["soota"] != paths["soota-global"] else None,
                providers_document=documents["providers"], payment_document=documents["payment"],
            )
        except (InputError, ValidationError, ValueError, TypeError):
            raise SettingsError("采集设置校验未通过，请检查目标库的采集偏好和来源、费用设置。") from None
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
            workspace._separate(paths["global"].resolve(), root)
        if "runbook" in changes and updated["runbook"]:
            path = Path(updated["runbook"]).expanduser()
            if not path.is_absolute() or not path.exists():
                raise SettingsError("操作手册须填写已存在的完整路径，也可以留空。")
        if "mubu_doc" in changes and changes["mubu_doc"] != previous_doc and "mubu_parent" not in changes:
            if paths["lorelab"] != paths["global"]:
                # 空覆盖阻止旧全局父节点在切换目标文档后重新生效。
                documents["lorelab"]["mubu_parent"] = ""
            else:
                documents["lorelab"].pop("mubu_parent", None)
        output = {}
        # 先准备目标文件，最后更换全局选择器。
        for name in ("lorelab", "soota", "providers", "payment", "profile", "proxy", "soota-global", "global"):
            if name not in touched:
                continue
            document = documents[name]
            data = (document if name == "proxy" else tomlkit.dumps(document).encode() if name.startswith("soota") else
                    document.encode() if name == "profile" else encoded(document))
            if data != raw.get(name):
                output[paths[name]] = data
        return output, before

    def save(self, revision, changes, *, check=False):
        with self.lock:
            try:
                output, before = self._prepare(revision, changes)
                if check:
                    return {"ok": True, "message": "设置和目录检查通过；尚未保存。"}
                with configuration_lock(load_settings()) if "proxy" in changes else nullcontext():
                    return self._write(output, before)
            except WorkflowError as exc:
                raise SettingsError(str(exc)) from None

    def _write(self, output, before):
        written = []
        expected = dict(before)
        try:
            for path, data in output.items():
                if any(_bytes(source) != content for source, content in expected.items()):
                    raise SettingsError("配置刚被其他程序修改，请重新读取。", 409)
                atomic(path, data)
                written.append(path)
                expected[path] = data
            if any(_bytes(source) != content for source, content in expected.items()):
                raise SettingsError("配置刚被其他程序修改，请重新读取。", 409)
            result = self.snapshot()
        except Exception:
            for path in reversed(written):
                # 只恢复自己写下的字节；不覆盖并发外部修改。
                if _bytes(path) == output[path]:
                    atomic(path, before[path]) if before[path] is not None else path.unlink()
            raise
        return result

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
