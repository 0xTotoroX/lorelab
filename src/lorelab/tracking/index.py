"""[INPUT]: Soota 目录快照、规范账号身份及用户指定阶段的实际产物。
[OUTPUT]: 基线/新增/元数据变动、待处理队列和可回读的文件回执。
[POS]: 纯本地追踪积木；不推断跨平台同一期，不生成文章或清理来源。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from pydantic import ValidationError
from soota.models import MediaItem

from lorelab import workspace
from lorelab.knowledge.workflow_state import check_file, digest, encoded, immutable, read_json, require

from .store import TrackingStore, identity, now, public_source, selected_creators


def _snapshot(payload: dict) -> tuple[dict, list[dict]]:
    require(isinstance(payload, dict) and payload.get("schema_version") == 1
            and isinstance(payload.get("source"), dict) and isinstance(payload.get("items"), list)
            and payload.get("item_count") == len(payload["items"]), "需要完整格式的 Soota catalog.json。")
    source = public_source(payload["source"].get("canonical_url"))
    require(identity(source) == identity(payload["source"]), "目录账号身份与 URL 不一致。")
    require(payload.get("status") in {"running", "paused", "completed", "failed"}
            and isinstance(payload.get("processing"), dict)
            and payload["processing"].get("completeness") in {"paginated", "unknown"}, "目录状态或覆盖范围无效。")
    items, seen = [], set()
    for raw in payload["items"]:
        try:
            media = MediaItem.model_validate(raw)
        except ValidationError as exc:
            raise ValueError("目录视频格式无效。") from exc
        video = public_source(media.source.canonical_url, account=False)
        key = identity(video)
        require(video["platform"] == source["platform"] and key == media.source.cache_identity,
                "视频平台、ID 与 URL 不一致。")
        require(key not in seen, "目录内含重复视频 ID。")
        seen.add(key)
        items.append({"id": key, "source": video, "title": media.title,
                      "published_at": media.published_at.isoformat() if media.published_at else None,
                      "published_label": media.extras.get("published_label"),
                      "duration_seconds": media.duration_seconds})
    return source, items


def merge_snapshot(store: TrackingStore, account_id: str, payload: dict, *, resolved: bool = False) -> dict:
    """调用者持有 store.guard；快照先落盘，索引/差异在同一个原子写入中提交。"""
    creator, account = store.account(account_id)
    source, items = _snapshot(payload)
    state = store.state()
    previous = state["accounts"].get(account_id, {})
    allowed = [account["source"], previous.get("resolved_source")]
    if not any(ref and identity(ref) == identity(source) for ref in allowed):
        require(resolved and source["platform"] == account["source"]["platform"],
                "目录不属于该账号；别名仅接受原 Soota 子任务解析所得身份。")
    if previous.get("resolved_source"):
        require(identity(source) == identity(previous["resolved_source"]), "账号解析身份改变；保留旧基线，先核对账号。")
    for key, observation in state["accounts"].items():
        require(key == account_id or not observation.get("resolved_source")
                or identity(observation["resolved_source"]) != identity(source), "该规范账号已由另一追踪项管理。")
    data = encoded(payload)
    fingerprint = digest(data)
    receipt_key = account_id + ":" + fingerprint
    if receipt_key in state["snapshots"]:
        return {**state["snapshots"][receipt_key], "replayed": True}
    initialized = bool(previous.get("initialized_at"))
    observed_at = now()
    initial, added, changed = [], [], []
    for item in items:
        old = state["items"].get(item["id"])
        if old:
            require(old["account_id"] == account_id, "同一视频出现在不同账号；需要先核对来源。")
            if any(old.get(key) != value for key, value in item.items()):
                changed.append(item["id"])
            old.update(item)
            old["last_seen_at"] = observed_at
        else:
            state["items"][item["id"]] = {**item, "creator_id": creator["id"], "account_id": account_id,
                                          "discovered_at": observed_at, "last_seen_at": observed_at, "outputs": {}}
            (added if initialized else initial).append(item["id"])
    complete = payload["status"] == "completed" and payload["processing"]["completeness"] == "paginated"
    full = complete and not payload.get("incremental") and payload.get("stop_reason") == "end"
    snapshot_path = store.path(f"state/tracking/snapshots/{account_id}/{fingerprint}.json")
    immutable(snapshot_path, data)
    receipt = {"ok": True, "account_id": account_id, "creator_id": creator["id"],
               "snapshot": str(snapshot_path), "sha256": fingerprint, "observed_at": observed_at,
               "initial_items": initial, "new_items": added, "changed_items": changed,
               "catalog_status": payload["status"], "completeness": payload["processing"]["completeness"],
               "stop_reason": payload.get("stop_reason"), "incremental": bool(payload.get("incremental")),
               "check_complete": complete, "full_history": full, "replayed": False}
    state["accounts"][account_id] = {
        **previous, "resolved_source": source, "last_checked_at": observed_at,
        "initialized_at": previous.get("initialized_at") or (observed_at if items or complete else None),
        "baseline_complete": previous.get("baseline_complete", False) or full, "last_result": receipt,
    }
    state["snapshots"][receipt_key] = receipt
    store.save_state(state)
    return receipt


def import_catalog(store: TrackingStore, account_id: str, path: Path) -> dict:
    require(path.is_file() and path.stat().st_size <= 32 * 1024 * 1024, "目录文件不存在或超过 32 MiB。")
    payload = read_json(path)
    with store.guard():
        _, account = store.account(account_id)
        return merge_snapshot(store, account["id"], payload)


def _stage(stage: str):
    require(isinstance(stage, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", stage),
            "阶段名使用小写英文、数字、横线或下划线，最长 40 字符。")


def _receipt_valid(receipt: dict | None) -> bool:
    if not receipt or not receipt.get("files"):
        return False
    try:
        for file in receipt["files"]:
            check_file(Path(file["path"]), file["sha256"])
    except (RuntimeError, OSError, KeyError, TypeError):
        return False
    return True


def pending(store: TrackingStore, stage: str, names: list[str] | None = None, output: Path | None = None) -> dict:
    _stage(stage)
    creators = {row["id"]: row for row in selected_creators(store.registry(), names) if row["enabled"]}
    rows = []
    for item in store.state()["items"].values():
        if item["creator_id"] in creators and not _receipt_valid(item["outputs"].get(stage)):
            rows.append({**item, "creator": creators[item["creator_id"]]["name"],
                         "reason": "output_changed_or_missing" if stage in item["outputs"] else "not_recorded"})
    urls = [row["source"]["canonical_url"] for row in rows]
    result = {"ok": True, "stage": stage, "count": len(rows), "items": rows, "input_urls": urls}
    if output is not None:
        path = output.expanduser().absolute()
        require(not path.is_symlink(), "输出清单不能是符号链接。")
        path = path.parent.resolve() / path.name
        workspace._separate_from_product(path)
        if path.is_relative_to(store.root):
            workspace._no_links(store.root, path)
            require(path.is_relative_to(store.root / "reports"), "工作区内的输入清单须保存到 reports/。")
        immutable(path, ("\n".join(urls) + ("\n" if urls else "")).encode())
        result["inputs_file"] = str(path)
    return result


def record(store: TrackingStore, item_id: str, stage: str, paths: list[Path]) -> dict:
    _stage(stage)
    require(bool(paths), "至少登记一个真实产物文件。")
    with store.guard():
        state = store.state()
        require(item_id in state["items"], "视频未登记；先导入或检查目录。")
        files = []
        for value in dict.fromkeys(paths):
            path = value.expanduser().absolute()
            require(not path.is_symlink() and path.is_file() and path.stat().st_size > 0, "产物必须是非空真实文件。")
            path = path.parent.resolve() / path.name
            workspace._separate_from_product(path)
            with path.open("rb") as stream:
                sha = hashlib.file_digest(stream, "sha256").hexdigest()
            check_file(path, sha)
            files.append({"path": str(path), "sha256": sha})
        receipt = {"recorded_at": now(), "files": files}
        state["items"][item_id]["outputs"][stage] = receipt
        store.save_state(state)
        return {"ok": True, "item_id": item_id, "stage": stage, "receipt": receipt,
                "scope": "已核对文件和指纹；语义完整性仍由调用者审阅，不等于知识发布或清理授权。"}
