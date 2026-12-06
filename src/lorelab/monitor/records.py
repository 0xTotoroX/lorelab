"""[INPUT]: Soota jobs/*.json 与 LoreLab 状态目录中的 job.json。
[OUTPUT]: 白名单任务、步骤衔接、产物名称和执行记录；工作区不可用时仍可读独立任务记录。
[POS]: GUI 只读适配层；不实例化会创建目录/锁的 JobStore 或 open_job。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections import Counter
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from soota.config import default_dirs, load_settings
from soota.secrets import redact_text

from lorelab.knowledge.workflow_state import WorkflowError, default_root

MAX_RECORD_BYTES = 16 * 1024 * 1024
MAX_EVENTS = 500
ACQUISITION_STEPS = ("native", "media", "content", "subtitle-export", "data", "images")
STEP_ORDER = ("inputs", *ACQUISITION_STEPS, "analysis-request", "analysis", "export")
STEP_NAMES = {
    "inputs": "展开来源", "native": "读取原始数据", "media": "采集媒体", "images": "提取图片",
    "content": "采集原文", "data": "采集数据", "subtitle-export": "导出字幕",
    "analysis-request": "准备分析", "analysis": "分析与审阅", "render": "整理笔记", "export": "导出内容",
}
STATUS_NAMES = {
    "recorded": "已登记", "stored": "已归档", "remote_deleted": "来源已删除", "planned": "已计划",
    "linked": "已核对关联", "unlinked": "关联待核对", "pending": "等待", "running": "运行中（记录）", "completed": "已完成", "cached": "已缓存",
    "failed": "失败", "partial": "部分完成", "blocked": "受阻", "waiting_analysis": "等待分析",
    "waiting_review": "等待审阅", "preparing": "准备中（记录）", "prepare_failed": "准备失败",
    "submitting": "提交中（记录）", "approved": "已审阅", "publishing": "交付中（记录）",
    "verified": "已核对", "publish_uncertain": "交付待核对", "cleaning": "清理中（记录）",
    "cleaned": "已清理", "cleanup_uncertain": "清理待核对", "cleanup_blocked": "清理受阻",
    "applying": "应用中（记录）", "applied": "已应用", "rolling_back": "撤回中（记录）",
    "rolled_back": "已撤回", "unknown": "状态未记录", "intent": "已登记意图", "uncertain": "待核对",
}


def text(value, limit=1200) -> str:
    """只向本机界面提供必要文字，移除凭据和 URL 参数。"""
    if not isinstance(value, (str, int, float)):
        return ""
    value = redact_text(str(value))
    def clean_url(match):
        try:
            url = urlsplit(match[0])
            return urlunsplit((url.scheme, url.hostname or "", url.path, "", ""))
        except ValueError:
            return "[URL]"
    value = re.sub(r"https?://[^\s<>\"')]+", clean_url, value)
    value = re.sub(r"(?i)(cookie|password|secret|access_token|session_token)(\s*[:=]\s*)\S+", r"\1\2[redacted]", value)
    return value[:limit]


def phase(raw) -> str:
    if raw in {"stored", "linked", "completed", "cached", "approved", "verified", "cleaned", "applied", "rolled_back", "ok", "success"}:
        return "complete"
    if raw in {"failed", "error", "prepare_failed"}:
        return "failed"
    if raw in {"running", "preparing", "submitting", "publishing", "cleaning", "applying", "rolling_back"}:
        return "running"
    if raw in {"remote_deleted", "unlinked", "partial", "blocked", "publish_uncertain", "cleanup_uncertain", "cleanup_blocked", "uncertain"}:
        return "attention"
    if raw in {"planned", "pending", "waiting_analysis", "waiting_review", "intent"}:
        return "waiting"
    return "unknown"


def status_label(raw) -> str:
    return STATUS_NAMES.get(raw, text(raw, 80) or STATUS_NAMES["unknown"])


def read_record(path: Path, *, require_status: bool = True) -> dict:
    """不跟随记录符号链接，也不读取私有 request、配置或正文。"""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RECORD_BYTES:
        raise ValueError("记录类型或大小不符合要求")
    # O_NOFOLLOW 避免检查后文件被替换成符号链接；fstat 再核对打开的对象。
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("记录不是普通文件")
        raw = handle.read(MAX_RECORD_BYTES + 1)
    if len(raw) > MAX_RECORD_BYTES:
        raise ValueError("记录过大")
    result = json.loads(raw)
    if not isinstance(result, dict) or require_status and not isinstance(result.get("status"), str):
        raise TypeError("记录格式无效")
    return result


def _rows(value) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def _error(value) -> str:
    if isinstance(value, dict):
        return "\n".join(filter(None, (text(value.get("message")), text(value.get("hint")))))
    return text(value)


def _event(key, step, message, detail="", raw="pending") -> dict:
    return {"id": key, "step": step, "message": text(message), "detail": text(detail, 2400), "status": phase(raw)}


def _step(key, name, values: list[str], providers=(), artifacts=()) -> dict:
    counts = Counter(values)
    statuses = {phase(value) for value in values}
    # 混合结果必须保留为部分完成，不能把整批标成成功。
    if len(statuses) > 1 and "running" not in statuses:
        raw = "partial"
    elif "running" in statuses:
        raw = "running"
    else:
        raw = values[0] if values else "unknown"
    # 只投影步骤自己登记的文件名，不访问路径，也不猜测其他产物的归属。
    files = sorted({text(p.replace("\\", "/").rsplit("/", 1)[-1], 160) for p in artifacts if isinstance(p, str) and p})
    return {
        "id": key, "name": name, "status": phase(raw), "statusLabel": status_label(raw),
        "counts": [{"label": status_label(k), "count": v} for k, v in counts.items()],
        "providers": sorted({text(p, 80) for p in providers if p}),
        "artifacts": files[:20], "artifactCount": len(files),
    }


def soota_connections(record: dict) -> list[dict]:
    """当前执行器内的逻辑衔接，不把多个输入串成一条时间线。

    采集阶段顺序来自 soota.tasks.runner._execute_item；可选获取与续跑
    可以多次经过这些阶段。分析是外部交接，导出不以分析完成为前提。
    """
    edges = set()
    for item in _rows(record.get("items")):
        present = {key for key, value in _mapping(item.get("steps")).items() if isinstance(value, dict)}
        chain = (["inputs"] if record.get("expanded") is True else [])
        chain += [key for key in ACQUISITION_STEPS if key in present]
        if "analysis-request" in present:
            chain.append("analysis-request")
        edges.update(pairwise(chain))
        if "analysis-request" in present and "analysis" in present:
            edges.add(("analysis-request", "analysis"))
        if "export" in present and chain:
            edges.add((chain[-1], "export"))
    return [{"from": source, "to": target} for source, target in sorted(edges)]


def soota_detail(record: dict) -> tuple[list[dict], list[dict]]:
    steps, events, grouped = [], [], {}
    items = _rows(record.get("items"))
    if "expanded" in record:
        raw = "completed" if record["expanded"] is True else "pending"
        steps.append(_step("inputs", STEP_NAMES["inputs"], [raw]))
        events.append(_event("inputs", "inputs", f"来源展开：{status_label(raw)}", raw=raw))
    for item_index, item in enumerate(items):
        item_id = text(item.get("item_id"), 100) or str(item_index + 1)
        step_errors = set()
        for key, value in _mapping(item.get("steps")).items():
            if not isinstance(value, dict):
                continue
            raw = value.get("status") if isinstance(value.get("status"), str) else "unknown"
            name = STEP_NAMES.get(key, text(key, 80))
            group = grouped.setdefault(key, {"states": [], "providers": [], "artifacts": []})
            group["states"].append(raw)
            group["providers"].append(value.get("provider"))
            error = _error(value.get("error"))
            if error:
                step_errors.add(error)
            artifacts = value.get("artifacts", [])
            if isinstance(artifacts, list):
                group["artifacts"].extend(artifacts)
            detail = "\n".join(filter(None, [
                f"项目：{item_id}",
                f"执行器：{text(value['provider'], 80)}" if value.get("provider") else "",
                f"已记录 {len(artifacts)} 份产物" if isinstance(artifacts, list) and artifacts else "",
                error,
            ]))
            events.append(_event(f"{item_index}:{key}", key, error.split("\n")[0] if error else f"{name}：{status_label(raw)}", detail, raw))
        for index, error in enumerate(_rows(item.get("errors"))):
            message = _error(error)
            if message and message not in step_errors:
                events.append(_event(f"{item_index}:error:{index}", None, message, f"项目：{item_id}", "failed"))
        for index, warning in enumerate(item.get("warnings", []) if isinstance(item.get("warnings"), list) else []):
            events.append(_event(f"{item_index}:warning:{index}", None, text(warning), f"项目：{item_id}", "blocked"))
    for key in sorted(grouped, key=lambda key: STEP_ORDER.index(key) if key in STEP_ORDER else len(STEP_ORDER)):
        group = grouped[key]
        steps.append(_step(key, STEP_NAMES.get(key, text(key, 80)), group["states"], group["providers"], group["artifacts"]))
    if not steps:
        raw = record["status"]
        steps.append(_step("result", "任务结果", [raw], [record.get("provider")]))
        events.append(_event("result", "result", f"任务结果：{status_label(raw)}", _error(record.get("error")), raw))
    for index, warning in enumerate(record.get("warnings", []) if isinstance(record.get("warnings"), list) else []):
        events.append(_event(f"warning:{index}", None, text(warning), raw="blocked"))
    if record.get("error"):
        events.append(_event("error", None, _error(record["error"]), raw="failed"))
    if record.get("stop_reason"):
        events.append(_event("stop", None, text(record["stop_reason"]), raw=record["status"]))
    return steps, events


def knowledge_detail(record: dict) -> tuple[list[dict], list[dict]]:
    """呈现冻结记录与当前阶段；不运行会加锁或回读远端的 status 命令。"""
    names = {
        "spec.json": "准备任务", "sources.json": "冻结来源", "articles.json": "选定文章",
        "handoffs.json": "采集交接", "approved.json": "审阅提交", "outline.json": "学习大纲",
        "before.json": "记录原状态", "observed.json": "收集反馈",
    }
    steps, events = [], []
    for file in _mapping(record.get("sealed")):
        if file not in names:
            continue
        steps.append(_step(file, names[file], ["completed"]))
        events.append(_event(file, file, f"{names[file]}已记录", f"状态文件已登记 {file} 的冻结指纹。", "completed"))
    for key, name in [("article", "文章交付"), ("mubu", "幕布交付"), ("cleanup", "来源清理")]:
        value = _mapping(record.get(key))
        if not value:
            continue
        raw = value.get("status", "unknown")
        if not isinstance(raw, str):
            raw = "unknown"
        steps.append(_step(key, name, [raw]))
        events.append(_event(key, key, f"{name}：{status_label(raw)}", raw=raw))
    raw = record["status"]
    steps.append(_step("current", "当前状态", [raw]))
    events.append(_event("current", "current", status_label(raw), raw=raw))
    return steps, events


def tracking_detail(record: dict) -> tuple[list[dict], list[dict]]:
    """只呈现登记过的账号/阶段回执；不读取产物验证完整性。"""
    steps, events = [], []
    if isinstance(record.get("items"), dict):
        stages = {}
        for item_id, item in record["items"].items():
            for stage, receipt in _mapping(_mapping(item).get("outputs")).items():
                receipt = _mapping(receipt)
                raw = receipt.get("status", "unknown")
                if not isinstance(raw, str):
                    raw = "unknown"
                files = [f.get("path") for f in _rows(receipt.get("files"))]
                stages.setdefault(stage, []).append((raw, files))
                events.append(_event(f"{item_id}:{stage}", stage, _mapping(item).get("title", item_id),
                                     _error(receipt.get("error")) or status_label(raw), raw=raw))
        for stage, rows in stages.items():
            steps.append(_step(stage, {"text": "原文归档", "article": "知识交付", "transcript": "字幕归档"}.get(stage, text(stage)),
                               [raw for raw, _ in rows], artifacts=[p for _, files in rows for p in files]))
    else:
        rows = _rows(record.get("accounts")) or _rows(record.get("rows"))
        for index, row in enumerate(rows):
            key = str(index)
            raw = row.get("status", "unknown")
            if not isinstance(raw, str):
                raw = "unknown"
            name = text(row.get("creator") or row.get("provider") or row.get("id") or "已登记账号")
            steps.append(_step(key, name, [raw]))
            events.append(_event(key, key, f"{name}：{status_label(raw)}", _error(row.get("error")), raw=raw))
    if not steps:
        raw = record.get("status", "unknown")
        steps.append(_step("record", "登记状态", [raw]))
        events.append(_event("record", "record", status_label(raw), raw=raw))
    return steps, events


class RecordStore:
    def __init__(self, soota_data: Path | None = None, knowledge_roots: list[Path] | None = None,
                 tracking_roots: list[Path] | None = None):
        self.soota_jobs = (soota_data or default_dirs()[2]).expanduser().resolve() / "jobs"
        self._soota_explicit = soota_data is not None
        self._knowledge_roots = knowledge_roots
        self._tracking_roots = tracking_roots

    @property
    def tracking_roots(self):
        if self._tracking_roots is not None:
            return self._tracking_roots
        if self._knowledge_roots is not None:
            return []
        from lorelab.workspace import layout, resolve_workspace

        try:
            root = resolve_workspace()
        except (OSError, ValueError, WorkflowError):
            return []
        return [layout(root)["tracking_state"]] if root else []

    @property
    def knowledge_roots(self):
        if self._knowledge_roots is not None:
            roots = self._knowledge_roots
        else:
            # 每次重新解析，GUI 更换个人目录后，新任务立即可见；历史默认根仍可读取。
            roots = [Path.home() / ".local/state/lorelab/jobs"]
            try:
                current = default_root()
                studies = default_root("studies")
            except (OSError, ValueError, WorkflowError):
                return roots
            roots = [current, studies, current.parent / "collections", current.parent / "library-evolution", *roots]
        return list(dict.fromkeys(path.expanduser().resolve() for path in roots))

    def _files(self):
        jobs = [self.soota_jobs]
        if not self._soota_explicit:
            jobs.append(load_settings().jobs_dir)
        for root in dict.fromkeys(jobs):
            for path in root.glob("*.json"):
                if re.fullmatch(r"\d{8}T\d{6}-[0-9a-f]{8}\.json", path.name):
                    yield "soota", path
        seen = set()
        for root in self.knowledge_roots:
            for path in root.glob("*/job.json"):
                if path.parent.is_symlink() or path in seen:
                    continue
                seen.add(path)
                yield "knowledge", path

        for root in self.tracking_roots:
            if root.is_symlink():
                continue
            for directory in ("checks", "comparisons", "identities"):
                folder = root / directory
                if folder.is_symlink():
                    continue
                for path in folder.glob("*.json"):
                    if re.fullmatch(r"[0-9a-f]{32}\.json", path.name):
                        yield "tracking", path
            index = root / "index.json"
            if index.exists() or index.is_symlink():
                yield "tracking", index

    @staticmethod
    def key(path: Path) -> str:
        return hashlib.sha256(str(path).encode()).hexdigest()[:24]

    def _load(self, kind: str, path: Path) -> tuple[dict, dict]:
        record = read_record(path, require_status=kind != "tracking" or path.name != "index.json")
        if kind == "tracking":
            if path.name == "index.json":
                if record.get("version") != 1 or not all(isinstance(record.get(k), dict) for k in ("items", "accounts", "snapshots")):
                    raise ValueError("追踪索引格式无效")
                record = {**record, "status": "recorded"}
                times = [r.get("recorded_at") for item in record["items"].values()
                         for r in _mapping(_mapping(item).get("outputs")).values() if isinstance(r, dict)]
                record["updated_at"] = max((t for t in times if isinstance(t, str)), default="")
            elif record.get("id") != path.stem or record.get("version") != 1:
                raise ValueError("追踪记录身份不符")
        if kind == "soota" and record.get("id") != path.stem:
            raise ValueError("任务身份不符")
        if kind == "knowledge" and record.get("job") != str(path.parent):
            raise ValueError("任务目录身份不符")
        raw = record["status"]
        item_count = len(_rows(record.get("items")))
        title = "学习任务" if record.get("kind") == "study" else "知识任务" if kind == "knowledge" else "采集任务"
        if kind == "tracking":
            title = {"checks": "目录检查", "comparisons": "采集比较", "identities": "账号核对"}.get(path.parent.name, "归档回执")
            item_count = len(record.get("items", {})) if path.name == "index.json" else len(_rows(record.get("accounts")) or _rows(record.get("rows")))
        identifier = path.parent.name if kind == "knowledge" else path.stem
        summary = {
            "id": self.key(path), "name": f"{title} · {identifier}", "recordId": identifier,
            "kind": kind, "status": phase(raw), "statusLabel": status_label(raw), "rawStatus": text(raw, 80),
            "updatedAt": text(record.get("updated_at"), 80) or datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
            "itemCount": item_count,
        }
        return record, summary

    def list(self) -> dict:
        runs, unreadable = [], 0
        for kind, path in self._files():
            try:
                _, summary = self._load(kind, path)
                runs.append(summary)
            except (OSError, ValueError, TypeError):
                unreadable += 1
        runs.sort(key=lambda run: run["updatedAt"], reverse=True)
        return {"runs": runs, "unreadable": unreadable, "readOnly": True}

    def detail(self, key: str) -> dict:
        for kind, path in self._files():
            if self.key(path) != key:
                continue
            record, summary = self._load(kind, path)
            steps, events = (soota_detail(record) if kind == "soota" else tracking_detail(record)
                             if kind == "tracking" else knowledge_detail(record))
            # 出错记录优先保留；大批次在界面明确标注截断数量。
            ordered = sorted(events, key=lambda event: event["status"] not in {"failed", "attention"})
            return {**summary, "steps": steps, "connections": soota_connections(record) if kind == "soota" else [],
                    "events": ordered[:MAX_EVENTS], "eventCount": len(events),
                    "recordPath": str(path), "historyAvailable": False}
        raise KeyError(key)
