"""[INPUT]: collection 全批审阅、真实交付、固定 X 收藏及失效/无新知识的单独删除授权。
[OUTPUT]: 授权、完整收藏快照、只读对账及首批派发前保全确认；确认不恢复或派发。
[POS]: collection 清理的共用校验；无网址的文本收藏保留，CLI 自动分页至空页。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from . import collection as c
from .workflow_sources import batch
from .workflow_state import call, check_file, digest, encoded, read_json, require, rows, save, seal, unseal


def validate_authorization(value, selected, sources):
    require(isinstance(value, dict) and value.get("schema_version") == 1, "删除授权版本无效。")
    c.text(value.get("reason"), "用户明确删除授权的理由/范围")
    for field in ("delete_ids", "unavailable_ids", "no_yield_ids"):
        ids = value.get(field, []) if field == "no_yield_ids" else value.get(field)
        require(isinstance(ids, list) and all(isinstance(x, str) for x in ids) and len(set(ids)) == len(ids),
                "删除授权必须是无重复的明确 ID 数组。")
    ids, unavailable = value["delete_ids"], value["unavailable_ids"]
    require(ids and set(ids) <= set(sources) and set(ids) <= set(selected), "删除目标为空、越界或尚未审阅。")
    expected = {key for key in ids if selected[key]["decision"] == "confirmed-unavailable"}
    require(set(unavailable) == expected, "失效来源必须有单独且精确的 unavailable_ids 删除授权。")
    expected_no_yield = {key for key in ids if selected[key]["decision"] == "reviewed-no-yield"}
    require(set(value.get("no_yield_ids", [])) == expected_no_yield,
            "无新知识来源必须有单独且精确的 no_yield_ids 删除授权。")
    require(all(selected[key]["decision"] in {"processed", "confirmed-unavailable", "reviewed-no-yield"} for key in ids),
            "retain/缺失来源必须保留。")
    return ids


def authorize(job, file):
    value = read_json(file)
    with c.opened(job) as (folder, state, _spec):
        c.mutable(state)
        sources = {s["id"]: s for s in unseal(folder, state, "sources.json")}
        validate_authorization(value, c.reviews(folder, state), sources)
        name = f"authorizations/{digest(encoded(value))}.json"
        seal(folder, state, name, value)
        state["authorization"] = name
        state.pop("cleanup_preview", None)
        save(folder, state)
        return c.report(folder, state)


def inventory(run, job, name, *, persist=True):
    """读取完整元数据；文本收藏可无 URL，目标 X/仓库身份由调用方逐项核对。"""
    cards = {}
    for archived in (False, True):
        args = ["card", "list", "--all", "--limit", "500", "-o", "json"]
        if archived:
            args.append("--archived")
        result = call(run, job, "cubox", args, f"{name}-{int(archived)}") if persist else run("cubox", args)
        values = rows(result, "完整收藏列表")
        for value in values:
            key = value.get("id")
            require(isinstance(key, str) and key.isdigit(), "收藏快照缺少真实 ID。")
            require(key not in cards, "收藏快照存在重复 ID；状态可能在分页期间改变。")
            require(value.get("url") is None or isinstance(value["url"], str), "收藏快照 URL 类型无效。")
            require("folder" in value and (value["folder"] is None or isinstance(value["folder"], dict)),
                    "收藏快照缺少文件夹信息，无法核实保护范围。")
            cards[key] = value
    return cards


def live_sources(run, job, sources, ids, name):
    if not ids:
        return {}
    if len(ids) > 100:
        snapshot = inventory(run, job, name)
        require(set(ids) <= snapshot.keys(), "X 收藏无法实际回读，停止清理。")
        for key in ids:
            c.x_status(snapshot[key].get("url"), sources[key]["status_id"])
        return {key: snapshot[key] for key in ids}
    cards = {}
    for offset in range(0, len(ids), 100):
        result = batch(run, job, ids[offset:offset + 100], f"{name}-{offset}")
        for item in result["items"]:
            require(item["status"] == "ok", "X 收藏无法实际回读，停止清理。")
            c.x_status(item["card"].get("url"), sources[item["id"]]["status_id"])
            cards[item["id"]] = item["card"]
    return cards


def metadata(card):
    return {key: card.get(key) for key in
            ("title", "article_title", "description", "url", "domain", "read", "starred", "tags", "folder")}


def ensure_baseline(job, state, cards):
    name = "cleanup-baseline.json"
    if name not in state.get("sealed", {}):
        # 兼容曾完成试删但尚未保存基线的开发版本，优先采用第一批派发前的完整快照。
        batches = state.get("cleanup", {}).get("batches", [])
        if batches:
            prefix = batches[0]["receipt"].removesuffix("-execute.json")
            cards = {}
            for archived in (0, 1):
                for card in rows(read_json(job / f"{prefix}-before-{archived}.json"), "原批前快照"):
                    key = card.get("id")
                    require(isinstance(key, str) and key.isdigit() and key not in cards, "原批前快照 ID 无效。")
                    cards[key] = card
        seal(job, state, name, {key: metadata(card) for key, card in cards.items()})
        save(job, state)


def preservation(job, state, cards):
    name = "cleanup-baseline.json"
    if name not in state.get("sealed", {}):
        return  # 旧版本未保存基线时，不虚构历史保全证据。
    baseline = _effective_baseline(job, state)
    targets = set(state["cleanup"]["ids"])
    if state.get("preservation_confirmations") and not state["cleanup"].get("batches"):
        require(targets <= cards.keys(), "未派发的原删除目标缺失；保全确认不能将其记为已删除。")
    require(baseline.keys() - targets <= cards.keys(), "非删除目标有收藏缺失；保全问题尚未解决。")
    require(all(metadata(cards[key]) == original for key, original in baseline.items() if key in cards),
            "收藏人工元数据与清理基线不同；保全问题尚未解决。")


def reconcile(run, job, state, spec):
    intent = state["cleanup"]
    sources = {s["id"]: s for s in unseal(job, state, "sources.json")}
    # 未知写入只查询；即使删除回执失败或进程曾中断，也绝不重发。
    from uuid import uuid4

    cards = inventory(run, job, "collection-lookup-" + uuid4().hex)
    preservation(job, state, cards)
    remaining = set(intent["ids"]) & cards.keys()
    retained = [key for key in sources if key not in intent["ids"]]
    require(set(retained) <= cards.keys(), "保留来源缺失，停止清理。")
    for key in retained:
        c.x_status(cards[key].get("url"), sources[key]["status_id"])
    result = c.inspect(run, job, state, spec, cards=cards)
    require(result["ready"], "删除后交付核对失效。")
    paused = bool(remaining) and intent.get("status") == "paused"
    intent.update(status=("paused" if paused else "uncertain") if remaining else "verified", remaining_ids=sorted(remaining),
                  absent_ids=[key for key in intent["ids"] if key not in remaining], retained_ids=retained)
    state["status"] = ("cleanup_paused" if paused else "cleanup_uncertain") if remaining else "cleaned"
    state.pop("cleanup_error", None)
    save(job, state)


def cleanup(job, execute=False, *, batch_size=100, max_batches=None, resume=False):
    from .collection_cleanup_batches import cleanup as clean_batches

    return clean_batches(job, execute, batch_size=batch_size, max_batches=max_batches, resume=resume)


def _preservation_binding(job, state):
    return {"job": str(job), "baseline_sha256": state["sealed"]["cleanup-baseline.json"],
            "intent_sha256": state["sealed"]["cleanup-intent.json"]}


def _preservation_gate(job, state):
    from .collection_cleanup_batches import _frozen
    require(state.get("status") == "cleanup_blocked"
            and state.get("cleanup_error", {}).get("phase") == "preflight"
            and state.get("cleanup", {}).get("status") == "blocked",
            "仅允许派发前阻塞的原 JOB 确认保全变化。")
    require(not state["cleanup"].get("batches"), "已有批次意图，不能确认保全变化。")
    # 不信任可变 batches 列表被遗漏：磁盘意图/派发回执也拒绝。
    require(not list(job.glob("cleanup-attempts/**/batch-*-intent.json"))
            and not list(job.glob("receipts/cleanup-attempts/**/batch-*-execute.json*"))
            and not list(job.glob("receipts/collection-cleanup-execute.json*")),
            "发现批次意图或派发证据，不能确认保全变化。")
    unseal(job, state, "cleanup-baseline.json")
    _frozen(job, state, state["cleanup"]["ids"])


def _other_cleanup_proof(job, key, other_job_id, original):
    """只接受同状态根真实 collection 的已核实删除，不接受裸缺失/任意路径。"""
    import re

    from .collection_cleanup_batches import _frozen
    from .workflow_state import check_file, data, inside
    require(isinstance(other_job_id, str) and re.fullmatch(r"[a-f0-9]{32}", other_job_id),
            "缺失项必须引用真实 collection JOB ID。")
    other = job.parent / other_job_id
    require(other != job and other.resolve() == other, "不能引用自身或链接 JOB。")
    with c.opened(str(other)) as (folder, state, _spec):
        clean = state.get("cleanup", {})
        require(state.get("status") == "cleaned" and clean.get("status") == "verified"
                and not clean.get("remaining_ids") and key in clean.get("absent_ids", [])
                and key in clean.get("ids", []), "所引 JOB 没有核实删除该精确 ID。")
        _frozen(folder, state, clean["ids"])
        auth = unseal(folder, state, state["authorization"])
        sources = {s["id"]: s for s in unseal(folder, state, "sources.json")}
        require(validate_authorization(auth, c.reviews(folder, state), sources) == clean["ids"],
                "所引 JOB 删除授权与意图不一致。")
        proofs = []
        for item in clean.get("batches", []):
            if key not in item.get("ids", []):
                continue
            intent = unseal(folder, state, item["intent"])
            require(item.get("status") == "verified" and item.get("receipt_valid") is True
                    and not item.get("remaining_ids")
                    and intent["ids"] == item["ids"] and key in intent["ids"]
                    and intent["original_intent_sha256"] == state["sealed"]["cleanup-intent.json"]
                    and intent["authorization_sha256"] == state["sealed"][state["authorization"]]
                    and intent["receipt"] == item["receipt"], "所引批次未核实或冻结范围不符。")
            receipt = inside(folder, item["receipt"])
            require(receipt.name.endswith("-execute.json"), "执行回执路径无效。")
            result = data(read_json(receipt))
            require(result.get("dry_run") is False and type(result.get("count")) is int
                    and result["count"] == len(intent["ids"]), "所引删除回执无效。")
            evidence = [receipt]
            snapshots = []
            prefix = item["receipt"].removesuffix("-execute.json")
            for phase in ("before", "after"):
                cards = {}
                for archived in (0, 1):
                    path = inside(folder, f"{prefix}-{phase}-{archived}.json")
                    evidence.append(path)
                    for card in rows(read_json(path), "他批完整快照"):
                        card_id = card.get("id")
                        require(isinstance(card_id, str) and card_id.isdigit() and card_id not in cards,
                                "他批快照缺少 ID 或有重复。")
                        cards[card_id] = card
                snapshots.append(cards)
            before, after = snapshots
            require(set(intent["ids"]) <= before.keys()
                    and not (set(intent["ids"]) & after.keys())
                    and before[key].get("url") == original.get("url"),
                    "他批前后快照未证明删除精确收藏。")
            files = []
            for path in evidence:
                sha = digest(path.read_bytes())
                check_file(path, sha)
                files.append({"path": str(path.relative_to(folder)), "sha256": sha})
            proofs.append({"job_id": other_job_id,
                           "intent_sha256": state["sealed"]["cleanup-intent.json"],
                           "authorization_sha256": state["sealed"][state["authorization"]],
                           "batch_intent_sha256": state["sealed"][item["intent"]], "files": files})
        require(len(proofs) == 1, "缺失项没有唯一已核实派发批次。")
        return proofs[0]


def _effective_baseline(job, state):
    baseline = dict(unseal(job, state, "cleanup-baseline.json"))
    binding = _preservation_binding(job, state)
    targets = set(state["cleanup"]["ids"])
    for name in state.get("preservation_confirmations", []):
        record = unseal(job, state, name)
        require(all(record.get(k) == v for k, v in binding.items()), "保全确认绑定已改变。")
        for change in record["changes"]:
            key = change["id"]
            require(key not in targets and key in baseline
                    and change["before_sha256"] == digest(encoded(baseline[key])),
                    "保全确认越界或 before 不匹配。")
            if change["after_metadata"] is None:
                proof = _other_cleanup_proof(job, key, change["other_job_id"], baseline[key])
                require(proof == change["deletion_proof"], "他批删除证据已改变。")
                del baseline[key]
            else:
                baseline[key] = change["after_metadata"]
    return baseline


def _preservation_changes(job, state, cards):
    baseline = _effective_baseline(job, state)
    targets = set(state["cleanup"]["ids"])
    require(targets <= cards.keys() and targets <= baseline.keys(), "删除目标缺失，拒绝确认。")
    require(all(metadata(cards[key]) == baseline[key] for key in targets),
            "删除目标已变化，拒绝确认。")
    changes = []
    for key, before in sorted(baseline.items()):
        after = metadata(cards[key]) if key in cards else None
        if before != after:
            changes.append({"id": key, "before_sha256": digest(encoded(before)),
                            "before_metadata": before, "after_metadata": after,
                            **({"other_job_id": None} if after is None else {})})
    return changes


def _article_updates(job, state, spec):
    """只列冻结交付的版本变化；是否仅追加须由明确确认的旧快照证明。"""
    updates = {}
    for review in c.reviews(job, state).values():
        for output in review["outputs"]:
            if output["kind"] != "article":
                continue
            expected = confirmed_article_sha(job, state, spec, output)
            current = digest(c.destination(spec, output["path"]).read_bytes())
            if current != expected:
                entry = {"path": output["path"], "before_sha256": expected,
                         "after_sha256": current, "before_snapshot": None}
                require(output["path"] not in updates or updates[output["path"]] == entry,
                        "同一文章冻结了不同的旧版本，不能确认。")
                updates[output["path"]] = entry
    return [updates[key] for key in sorted(updates)]


def _check_append(spec, update):
    snapshot = c.absolute(update["before_snapshot"])
    require(snapshot.is_relative_to(c.absolute(spec["materials_root"])), "文章旧快照超出材料目录。")
    check_file(snapshot, update["before_sha256"])
    path = c.destination(spec, update["path"])
    check_file(path, update["after_sha256"])
    before, after = snapshot.read_bytes(), path.read_bytes()
    require(before and len(after) > len(before) and after.startswith(before),
            "文章不是完整保留原字节的追加，不能沿用冻结交付。")


def confirmed_article_sha(job, state, spec, output):
    expected = output["sha256"]
    for name in state.get("preservation_confirmations", []):
        record = unseal(job, state, name)
        require(all(record.get(k) == v for k, v in _preservation_binding(job, state).items()),
                "交付确认绑定已改变。")
        for update in record.get("article_updates", []):
            if update["path"] == output["path"] and update["before_sha256"] == expected:
                _check_append(spec, update)
                expected = update["after_sha256"]
    return expected


def preservation_confirmation(job, file=None):
    """无 file 只读返回 proposal；有 file 只追加确认，不恢复或派发。"""
    from . import runtime
    with c.opened(job) as (folder, state, spec):
        _preservation_gate(folder, state)
        # receipt=None：不向原 JOB 写查询回执/预览，也不改变状态。
        cards = inventory(runtime.run_json, folder, "preservation-proposal", persist=False)
        binding = _preservation_binding(folder, state)
        changes = _preservation_changes(folder, state, cards)
        article_updates = _article_updates(folder, state, spec)
        proposal = {"schema_version": 1, **binding, "reason": "", "human_authorization_ref": "",
                    "changes": changes, "article_updates": article_updates}
        if file is None:
            return proposal
        value = read_json(file)
        require(isinstance(value, dict) and set(value) == set(proposal)
                and value["schema_version"] == 1
                and all(value.get(k) == v for k, v in binding.items()), "确认文件绑定或字段不符。")
        c.text(value.get("reason"), "保全确认理由")
        c.text(value.get("human_authorization_ref"), "人类授权引用")
        submitted = value.get("changes")
        require(isinstance(submitted, list) and len(submitted) == len(changes)
                and (changes or article_updates),
                "必须完整枚举当前非目标变化。")
        accepted = []
        for actual, entry in zip(changes, submitted):
            require(isinstance(entry, dict) and set(entry) == set(actual)
                    and all(entry.get(k) == v for k, v in actual.items() if k != "other_job_id"),
                    "变化遗漏、多报、顺序或精确 after 不匹配。")
            if actual["after_metadata"] is None:
                entry = {**entry, "deletion_proof": _other_cleanup_proof(
                    folder, entry["id"], entry["other_job_id"], actual["before_metadata"])}
            accepted.append(entry)
        submitted_updates = value.get("article_updates")
        require(isinstance(submitted_updates, list) and len(submitted_updates) == len(article_updates),
                "必须完整枚举文章版本变化。")
        for actual, entry in zip(article_updates, submitted_updates):
            require(isinstance(entry, dict) and set(entry) == set(actual)
                    and isinstance(entry.get("before_snapshot"), str)
                    and all(entry.get(k) == v for k, v in actual.items() if k != "before_snapshot"),
                    "文章版本确认与当前精确变化不符。")
            _check_append(spec, entry)
        # 再读取一次以拒绝确认期间新漂移；后续 resume 仍会重新读云端。
        latest = inventory(runtime.run_json, folder, "preservation-confirm-recheck", persist=False)
        require(_preservation_changes(folder, state, latest) == changes,
                "确认期间元数据已变化，请重新生成 proposal。")
        require(_article_updates(folder, state, spec) == article_updates,
                "确认期间文章已变化，请重新生成 proposal。")
        record = {**value, "changes": accepted}
        name = f"preservation-confirmations/{digest(encoded(record))}.json"
        seal(folder, state, name, record)
        state.setdefault("preservation_confirmations", []).append(name)
        save(folder, state)  # status/cleanup_error/intent/reviews 保持原值；无派发。
        return {"ok": True, "job": str(folder), "status": state["status"], "confirmation": name,
                "resume_required": True, "dispatched": False}
