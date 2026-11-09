"""[INPUT]: Soota/wx 目录快照、规范账号身份及阶段产物或明确删除证据。
[OUTPUT]: 基线/新增/元数据变动、连续性核对、待补队列及文件/删除/失败回执。
[POS]: 纯本地追踪积木；不推断跨平台同一期，不生成文章或清理来源。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from pydantic import ValidationError
from soota.models import MediaItem
from soota.wechat import article_identity

from lorelab import workspace
from lorelab.knowledge.workflow_state import check_file, digest, encoded, immutable, read_json, require

from .store import TrackingStore, identity, now, public_source, selected_creators
from .wechat import continuity, validate_account, wx_snapshot


def _snapshot(payload: dict) -> tuple[dict, list[dict]]:
    require(isinstance(payload, dict) and payload.get("schema_version") == 1
            and isinstance(payload.get("source"), dict) and isinstance(payload.get("items"), list)
            and payload.get("item_count") == len(payload["items"]), "需要完整格式的 Soota catalog.json。")
    source = public_source(payload["source"].get("canonical_url"))
    require(identity(source) == identity(payload["source"]), "目录账号身份与 URL 不一致。")
    require(payload.get("status") in {"running", "paused", "completed", "failed"}
            and isinstance(payload.get("processing"), dict)
            and payload["processing"].get("completeness") in {"paginated", "unknown"}, "目录状态或覆盖范围无效。")
    items, seen, by_id = [], set(), {}
    for raw in payload["items"]:
        try:
            media = MediaItem.model_validate(raw)
        except ValidationError as exc:
            raise ValueError("目录视频格式无效。") from exc
        video = public_source(media.source.canonical_url, account=False)
        key = identity(video)
        require(video["platform"] == source["platform"] and key == media.source.cache_identity,
                "视频平台、ID 与 URL 不一致。")
        if key in seen and source["platform"] == "wechat_mp":
            previous = by_id[key]
            require(previous["wechat"].get("pos_num") == media.extras.get("pos_num"),
                    "同一文章在合集中有矛盾的 pos_num。")
            continue
        require(key not in seen, "目录内含重复视频 ID。")
        seen.add(key)
        item = {"id": key, "source": video, "title": media.title,
                      "published_at": media.published_at.isoformat() if media.published_at else None,
                      "published_label": media.extras.get("published_label"),
                      "duration_seconds": media.duration_seconds}
        if source["platform"] == "wechat_mp":
            item["wechat"] = {**media.extras, **article_identity(video["canonical_url"], media.extras)}
            if source["kind"] == "user":
                require(media.extras.get("username") == source["id"], "文章缺少匹配的公众号 username。")
        items.append(item)
        by_id[key] = item
    return source, items


def merge_snapshot(store: TrackingStore, account_id: str, payload: dict | list, *, resolved: bool = False) -> dict:
    """调用者持有 store.guard；快照先落盘，索引/差异在同一个原子写入中提交。"""
    creator, account = store.account(account_id)
    original = payload
    if isinstance(payload, list):
        payload = wx_snapshot(payload, account)
    source, items = _snapshot(payload)
    state = store.state()
    previous = state["accounts"].get(account_id, {})
    biz = validate_account(source, items, account, previous)
    album_import = source["platform"] == "wechat_mp" and source["kind"] == "album"
    album_for_account = album_import and account["source"]["kind"] == "user"
    allowed = [account["source"], previous.get("resolved_source")]
    if not album_for_account and not any(ref and identity(ref) == identity(source) for ref in allowed):
        require(resolved and source["platform"] == account["source"]["platform"],
                "目录不属于该账号；别名仅接受原 Soota 子任务解析所得身份。")
    if previous.get("resolved_source") and not album_for_account:
        require(identity(source) == identity(previous["resolved_source"]), "账号解析身份改变；保留旧基线，先核对账号。")
    for key, observation in state["accounts"].items():
        require(key == account_id or not observation.get("resolved_source")
                or identity(observation["resolved_source"]) != identity(source), "该规范账号已由另一追踪项管理。")
    data = encoded(original)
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
            require(old["account_id"] == account_id or source["platform"] == "wechat_mp"
                    and old["creator_id"] == creator["id"], "同一条目出现在不同账号；需要先核对来源。")
            if source["platform"] == "wechat_mp":
                old["account_ids"] = sorted(set(old.get("account_ids", [old["account_id"]])) | {account_id})
            if any(old.get(key) != value for key, value in item.items()):
                changed.append(item["id"])
            old.update(item)
            old["last_seen_at"] = observed_at
        else:
            state["items"][item["id"]] = {**item, "creator_id": creator["id"], "account_id": account_id,
                                          "discovered_at": observed_at, "last_seen_at": observed_at, "outputs": {}}
            (added if initialized else initial).append(item["id"])
    complete = payload["status"] == "completed" and payload["processing"]["completeness"] == "paginated"
    audit = continuity(source, items, payload.get("total_items"))
    if audit:
        complete = complete and audit["continuous"]
    full = complete and not payload.get("incremental") and payload.get("stop_reason") == "end"
    snapshot_path = store.path(f"state/tracking/snapshots/{account_id}/{fingerprint}.json")
    immutable(snapshot_path, data)
    receipt = {"ok": True, "account_id": account_id, "creator_id": creator["id"],
               "snapshot": str(snapshot_path), "sha256": fingerprint, "observed_at": observed_at,
               "initial_items": initial, "new_items": added, "changed_items": changed,
               "catalog_status": payload["status"], "completeness": payload["processing"]["completeness"],
               "stop_reason": payload.get("stop_reason"), "incremental": bool(payload.get("incremental")),
               "check_complete": complete, "full_history": full and not album_import, "replayed": False,
               "item_ids": [item["id"] for item in items], "continuity": audit,
               "coverage_scope": "album" if album_import else "local" if isinstance(original, list) else "account",
               "ignored_other_accounts": payload.get("ignored_other_accounts", 0)}
    old_catalog = previous.get("catalogs", {}).get(identity(source), {})
    receipt["scope_complete"] = full or (complete and bool(payload.get("incremental"))
                                          and old_catalog.get("scope_complete", False))
    state["accounts"][account_id] = {
        **previous, "resolved_source": account["source"] if album_for_account else source, "last_checked_at": observed_at,
        "initialized_at": previous.get("initialized_at") or (observed_at if items or complete else None),
        "baseline_complete": previous.get("baseline_complete", False) or full and not album_for_account,
        "last_result": receipt,
        "catalogs": {**previous.get("catalogs", {}), identity(source): receipt},
    }
    if biz:
        state["accounts"][account_id]["wechat_biz"] = biz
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


def _deletion_valid(receipt: dict | None) -> bool:
    if not receipt or receipt.get("status") != "remote_deleted":
        return False
    evidence = receipt.get("evidence", {})
    try:
        check_file(Path(evidence["path"]), evidence["sha256"])
    except (RuntimeError, OSError, KeyError, TypeError):
        return False
    return True


def pending(store: TrackingStore, stage: str, names: list[str] | None = None, output: Path | None = None) -> dict:
    _stage(stage)
    creators = {row["id"]: row for row in selected_creators(store.registry(), names) if row["enabled"]}
    state = store.state()
    rows, stored, deleted = [], [], []
    for item in state["items"].values():
        if item["creator_id"] not in creators:
            continue
        receipt = item["outputs"].get(stage)
        if _receipt_valid(receipt):
            stored.append(item["id"])
        elif _deletion_valid(receipt):
            deleted.append(item["id"])
        else:
            rows.append({**item, "creator": creators[item["creator_id"]]["name"],
                         "result_status": "failed" if receipt and receipt.get("status") == "failed" else "pending",
                         "reason": receipt.get("reason") if receipt and receipt.get("status") == "failed" else
                         "output_changed_or_missing" if receipt else "not_recorded"})
    urls = [row["source"]["canonical_url"] for row in rows]
    audits = []
    for creator in creators.values():
        for account in creator["accounts"]:
            observed = state["accounts"].get(account["id"], {})
            catalogs = observed.get("catalogs") or {"legacy": observed.get("last_result", {})}
            audits.extend({"account_id": account["id"], "catalog": key, "coverage_scope": value.get("coverage_scope"),
                           "check_complete": value.get("check_complete", False),
                           "scope_complete": value.get("scope_complete", value.get("full_history", False)),
                           "full_history": value.get("full_history", False), "continuity": value.get("continuity", {})}
                          for key, value in catalogs.items())
            for audit in audits:
                if audit["account_id"] != account["id"]:
                    continue
                receipt = catalogs[audit["catalog"]]
                ids = set(receipt.get("item_ids", []))
                album = audit["continuity"].get("album") or {}
                missing = len(album.get("missing_pos_num", []))
                expected = max(album.get("expected_total") or 0, len(ids) + missing)
                valid = len(ids.intersection(stored))
                removed = len(ids.intersection(deleted))
                audit["reconciliation"] = {"expected_count": expected, "known_item_count": len(ids),
                                           "stored_valid_count": valid, "remote_deleted_count": removed,
                                           "failed_count": expected - valid - removed,
                                           "missing_catalog_positions": missing}
    result = {"ok": True, "stage": stage, "count": len(rows), "items": rows, "input_urls": urls,
              "reconciliation": {"expected_count": len(rows) + len(stored) + len(deleted),
                                 "stored_valid_count": len(stored), "remote_deleted_count": len(deleted),
                                 "failed_count": len(rows), "balanced": not rows,
                                 "complete": not rows and bool(audits) and all(a["scope_complete"] for a in audits),
                                 "stored_item_ids": stored, "remote_deleted_item_ids": deleted, "catalogs": audits}}
    if output is not None:
        path = output.expanduser().absolute()
        require(not path.is_symlink(), "输出清单不能是符号链接。")
        path = path.parent.resolve() / path.name
        workspace._separate_from_product(path)
        if path.is_relative_to(store.root):
            workspace._no_links(store.root, path)
            require(path.is_relative_to(workspace.layout(store.root)["reports"]), "工作区内的输入清单须保存到 reports/。")
        immutable(path, ("\n".join(urls) + ("\n" if urls else "")).encode())
        result["inputs_file"] = str(path)
    return result


def _deletion_evidence(store: TrackingStore, path: Path, item_id: str) -> dict:
    path = path.expanduser().absolute()
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 32 * 1024 * 1024,
            "删除证据须为 Soota 错误或任务 JSON，最大 32 MiB。")
    payload = read_json(path)
    candidates = []
    if isinstance(payload, dict):
        candidates = [payload]
        if isinstance(payload.get("errors"), list):
            candidates.extend(payload["errors"])
        data = payload.get("data", payload)
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            for item in data["items"]:
                if isinstance(item, dict) and isinstance(item.get("errors"), list):
                    candidates.extend(item["errors"])
    for error in candidates:
        if not isinstance(error, dict) or error.get("code") != "remote_deleted":
            continue
        detail = error.get("details", {})
        if not isinstance(detail, dict):
            continue
        if (detail.get("retryable") is not False or detail.get("reason") not in {"publisher_deleted", "policy_removed"}
                or not re.fullmatch(r"[0-9a-f]{64}", str(detail.get("response_sha256", "")))
                or not detail.get("evidence_text")):
            continue
        try:
            source = public_source(detail.get("source_url"), account=False)
        except (ValueError, RuntimeError):
            continue
        if source["platform"] != "wechat_mp" or identity(source) != item_id:
            continue
        data = encoded(error)
        sha = digest(data)
        saved = store.path(f"state/tracking/evidence/{sha}.json")
        immutable(saved, data)
        return {"path": str(saved), "sha256": sha, "reason": detail["reason"]}
    raise ValueError("没有与此文章身份匹配的 remote_deleted 证据；验证页或缺失不能登记为删除。")


def record(store: TrackingStore, item_id: str, stage: str, paths: list[Path], *, status: str = "stored",
           evidence: Path | None = None, reason: str = "") -> dict:
    _stage(stage)
    require(status in {"stored", "remote_deleted", "failed"}, "未知回执状态。")
    require(bool(paths) if status == "stored" else not paths, "有效文件回执需要文件；失败或删除不能冒充已存文件。")
    require(status != "remote_deleted" or evidence is not None, "确认远端删除必须提供 --evidence。")
    require(status != "failed" or bool(reason.strip()), "失败回执需要 --reason。")
    with store.guard():
        state = store.state()
        require(item_id in state["items"], "条目未登记；先导入或检查目录。")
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
        receipt = {"recorded_at": now(), "status": status, "files": files}
        if status == "remote_deleted":
            receipt["evidence"] = _deletion_evidence(store, evidence, item_id)
        if reason:
            receipt["reason"] = reason
        state["items"][item_id]["outputs"][stage] = receipt
        store.save_state(state)
        return {"ok": True, "item_id": item_id, "stage": stage, "receipt": receipt,
                "reconciliation": pending(store, stage)["reconciliation"],
                "scope": "已记录阶段结果并核对产物或证据指纹；语义完整性仍须审阅，不等于发布或清理授权。"}
