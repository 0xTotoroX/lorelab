"""[INPUT]: 已冻结 collection 来源、显式媒体候选、GitHub 身份与 Cubox CLI。
[OUTPUT]: 可追溯候选、按仓库 ID 查重的交付计划、单次保存意图与回读产物。
[POS]: 通用 GitHub 项目提取；不替 Agent 审阅原帖，不新增删除授权或执行清理。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

from . import collection as c
from . import collection_cleanup as cleanup
from . import repositories, runtime
from .workflow_publish import writer
from .workflow_state import (
    WorkflowError,
    call,
    digest,
    encoded,
    lock,
    read_json,
    require,
    rows,
    seal,
    unseal,
    write_json,
)
from .workflow_state import (
    save as save_state,
)


def register(commands):
    group = commands.add_parser("github", help="提取真实 GitHub 仓库、查重保存和回读；清理仍走 collection")
    actions = group.add_subparsers(dest="github_action", required=True)
    scan_cmd = actions.add_parser("scan", help="离线提取显式地址，媒体候选须有冻结证据")
    scan_cmd.add_argument("job")
    scan_cmd.add_argument("--extra", type=Path, help="Agent 实读媒体后补充的候选 JSON")
    plan_cmd = actions.add_parser("plan", help="查询 GitHub 身份并对照 Cubox 活动及归档卡片")
    plan_cmd.add_argument("job")
    plan_cmd.add_argument("--scan", type=Path, required=True)
    plan_cmd.add_argument("--folder", required=True, help="新项目卡的现有 Cubox 文件夹名称；已有卡片原样复用")
    for name in ("save", "verify"):
        command = actions.add_parser(name)
        command.add_argument("job")
        command.add_argument("--plan", type=Path, required=True)
        if name == "save":
            command.add_argument("--execute", action="store_true", help="执行已核对的项目卡保存，不清理原帖")


def dispatch(args):
    if args.github_action == "scan":
        return scan(args.job, args.extra)
    if args.github_action == "plan":
        return plan(args.job, args.scan, args.folder)
    if args.github_action == "save":
        return save(args.job, args.plan, execute=args.execute)
    return verify(args.job, args.plan)


def _record(job, state, group, value):
    name = f"github/{group}/{digest(encoded(value))}.json"
    seal(job, state, name, value)
    save_state(job, state)
    return str(job / name)


def _frozen(job, state, file, kind):
    path = Path(file).expanduser().absolute()
    require(path.is_relative_to(job), "只能使用本 collection 内的冻结 GitHub 记录。")
    value = unseal(job, state, str(path.relative_to(job)))
    require(value.get("kind") == kind and value.get("job") == str(job), "GitHub 记录种类或任务身份不符。")
    return value


def scan(job: str, extra: Path | None = None):
    with c.opened(job) as (folder, state, _spec):
        c.mutable(state)
        sources = {s["id"]: s for s in unseal(folder, state, "sources.json")}
        found = {}

        def add(url, evidence):
            key = url.casefold()
            item = found.setdefault(key, {"url": url, "source_ids": [], "evidence": []})
            if evidence["source_id"] not in item["source_ids"]:
                item["source_ids"].append(evidence["source_id"])
            if evidence not in item["evidence"]:
                item["evidence"].append(evidence)

        for source in sources.values():
            if source["text_file"]:
                for item in repositories.candidates(Path(source["text_file"]).read_text(encoding="utf-8")):
                    add(item["url"], {"source_id": source["id"], "kind": "text", "path": source["text_file"],
                                      "sha256": source["text_sha256"], "line": item["line"], "literal": item["literal"]})
        if extra is not None:
            value = read_json(extra)
            require(isinstance(value, dict) and value.get("schema_version") == 1
                    and isinstance(value.get("candidates"), list), "补充候选须为 schema_version=1 的 candidates 数组。")
            for item in value["candidates"]:
                require(isinstance(item, dict) and item.get("source_id") in sources, "候选不能引用集合外来源。")
                source = sources[item["source_id"]]
                proof = {"path": item.get("evidence_path"), "sha256": item.get("evidence_sha256")}
                require(proof in source["raw_files"], "媒体候选必须绑定该来源已冻结的原始文件及指纹。")
                reason = c.text(item.get("reason"), "实际视读/核对依据")
                add(repositories.repository_url(item.get("url")),
                    {"source_id": source["id"], "kind": "agent", **proof, "reason": reason,
                     "literal": item["url"]})
        value = {"schema_version": 1, "kind": "github-scan", "job": str(folder),
                 "candidates": list(found.values()), "source_count": len(sources),
                 "sources_without_text": [s["id"] for s in sources.values() if not s["text_file"]],
                 "semantic_review_required": True}
        path = _record(folder, state, "scans", value)
        return {"ok": True, "scan": path, **value,
                "scope": "只提取实际出现的地址；图片、视频、长文与原帖其余内容仍需 Agent 实读。"}


class Resolver:
    def __init__(self, job, state):
        self.job, self.state = job, state
        self.cache = state.setdefault("github_identities", {})
        self.live = {}

    def get(self, url, *, fresh=False):
        key = repositories.repository_url(url, direct=True).casefold()
        if fresh and key in self.live:
            return self.live[key]
        if not fresh and key in self.cache:
            return unseal(self.job, self.state, self.cache[key])
        value = repositories.resolve(url)
        self.live[key] = value
        self.live[value["url"].casefold()] = value
        name = f"github/identities/{digest(encoded(value))}.json"
        seal(self.job, self.state, name, value)
        self.cache[key] = name
        self.cache[value["url"].casefold()] = name
        save_state(self.job, self.state)
        return value


def _snapshot(job):
    return cleanup.inventory(runtime.run_json, job, "github-" + uuid4().hex)


def _source_identity(cards, sources, deleted=()):
    for source in sources:
        if source["id"] not in deleted:
            require(source["id"] in cards, "来源收藏已缺失，先核对原 collection 状态。")
            c.x_status(cards[source["id"]].get("url"), source["status_id"])


def _repository_cards(cards, resolver):
    identities, unresolved = {}, []
    for key, card in cards.items():
        try:
            url = repositories.repository_url(card.get("url"))
        except (WorkflowError, ValueError):
            continue
        try:
            identities[key] = resolver.get(url)["id"]
        except repositories.RepositoryError as exc:
            if exc.status != 404:
                raise
            unresolved.append({"cubox_id": key, "url": card["url"], "reason": str(exc)})
    return identities, unresolved


def _usable(card):
    try:
        c.repository(card["url"])
        return True
    except WorkflowError:
        return False


def plan(job: str, scan_file: Path, folder_name: str):
    with c.opened(job) as (folder, state, _spec):
        c.mutable(state)
        scanned = _frozen(folder, state, scan_file, "github-scan")
        resolver = Resolver(folder, state)
        cards = _snapshot(folder)
        _source_identity(cards, unseal(folder, state, "sources.json"))
        folders = rows(call(runtime.run_json, folder, "cubox", ["folder", "list", "-o", "json"],
                           "github-folders-" + uuid4().hex), "Cubox 文件夹")
        targets = [f for f in folders if f.get("nested_name") == folder_name]
        require(len(targets) == 1 and isinstance(targets[0].get("id"), str), "请指定唯一且已存在的 Cubox 文件夹。")
        known, unresolved = _repository_cards(cards, resolver)
        grouped, blocked = {}, []
        for candidate in scanned["candidates"]:
            try:
                identity = resolver.get(candidate["url"])
            except repositories.RepositoryError as exc:
                if exc.status != 404:
                    raise
                blocked.append({"url": candidate["url"], "source_ids": candidate["source_ids"], "reason": str(exc)})
                continue
            item = grouped.setdefault(identity["id"], {"repository": identity, "source_ids": [], "aliases": []})
            item["source_ids"] = sorted(set(item["source_ids"] + candidate["source_ids"]))
            item["aliases"].append(candidate["url"])
        items = []
        for repo_id, item in grouped.items():
            matches = sorted((key for key, value in known.items() if value == repo_id), key=int)
            usable = [key for key in matches if _usable(cards[key])]
            if matches and not usable:
                blocked.append({"url": item["repository"]["url"], "source_ids": item["source_ids"],
                                "reason": "已存在同一仓库，但卡片不是 collection 接受的直接 HTTPS 地址；保留原字段，需单独审阅。"})
                continue
            if not usable and unresolved:
                blocked.append({"url": item["repository"]["url"], "source_ids": item["source_ids"],
                                "reason": "已有项目卡身份尚未查清，无法排除重命名仓库重复；先解决 unresolved_existing。"})
                continue
            items.append({**item, "action": "reuse" if usable else "create", "cubox_id": usable[0] if usable else None})
        value = {"schema_version": 1, "kind": "github-plan", "job": str(folder),
                 "scan": str(Path(scan_file).absolute()), "folder": {"id": targets[0]["id"], "name": folder_name},
                 "items": items, "blocked": blocked, "unresolved_existing": unresolved,
                 "existing_identities": known, "baseline": {key: cleanup.metadata(card) for key, card in cards.items()}}
        path = _record(folder, state, "plans", value)
        return {"ok": not blocked, "plan": path, "items": items, "blocked": blocked,
                "unresolved_existing": unresolved, "creates": sum(i["action"] == "create" for i in items),
                "reuses": sum(i["action"] == "reuse" for i in items), "source_review_changed": False}


def _preserved(plan, cards, state):
    deleted = set(state.get("cleanup", {}).get("absent_ids", []))
    for key, original in plan["baseline"].items():
        if key not in deleted:
            require(key in cards and cleanup.metadata(cards[key]) == original,
                    f"计划后既有收藏发生变化：{key}；保留现场，重新核对计划。")


def _matches(item, cards, plan, resolver):
    repo_id = item["repository"]["id"]
    found, unusable = [], []
    for key, card in cards.items():
        try:
            url = repositories.repository_url(card.get("url"))
        except (WorkflowError, ValueError):
            continue
        known = plan["existing_identities"].get(key)
        if known is None and key in plan["baseline"]:
            # 计划已保留的不可核实旧卡片不会被写入；存在它们时计划也不会安排新建。
            continue
        try:
            # 持久缓存用于继续规划；保存/核验须重新核实当前地址，避免旧名被其他仓库占用。
            known = resolver.get(url, fresh=True)["id"]
        except repositories.RepositoryError:
            raise WorkflowError("GitHub 卡片当前身份尚未查清；停止保存，先只读核对。") from None
        if known == repo_id:
            (found if _usable(card) else unusable).append(key)
    require(not unusable or found, "同一仓库已存在，但其 URL 不符合交付契约；不改写已有卡片。")
    if item["cubox_id"]:
        require(item["cubox_id"] in found, "计划复用的项目卡已变化。")
        return item["cubox_id"]
    return min(found, key=int) if found else None


def _live_identity(item, resolver):
    actual = resolver.get(item["repository"]["url"], fresh=True)
    require(actual["id"] == item["repository"]["id"], "仓库地址指向了不同身份；停止并重新规划。")


def _folder_present(job, target):
    current = rows(call(runtime.run_json, job, "cubox", ["folder", "list", "-o", "json"],
                        "github-folder-check-" + uuid4().hex), "Cubox 文件夹")
    require(any(row.get("id") == target["id"] and row.get("nested_name") == target["name"] for row in current),
            "计划文件夹已改名或移除；停止保存，不自动新建替代文件夹。")


def _preserved_history(folder, state, plan, cards):
    _preserved(plan, cards, state)
    resolved = state.get("github_resolved_intents", {})
    for key, name in state.get("github_write_intents", {}).items():
        if key not in resolved:
            intent = unseal(folder, state, name)
            original = _frozen(folder, state, intent["plan"], "github-plan")
            _preserved(original, cards, state)


def _delivery(folder, state, plan_file, item, card_id, cards, resolver):
    require(card_id not in {s["id"] for s in unseal(folder, state, "sources.json")},
            "项目卡不能复用原帖收藏 ID。")
    key = str(item["repository"]["id"])
    intent_name = state.get("github_write_intents", {}).get(key)
    if intent_name and key not in state.get("github_resolved_intents", {}):
        intent = unseal(folder, state, intent_name)
        original = _frozen(folder, state, intent["plan"], "github-plan")
        _preserved(original, cards, state)
        require((cards[card_id].get("folder") or {}).get("id") == intent["folder"]["id"],
                "新项目卡文件夹尚未核对成功；不可重新保存，先检查已有卡片。")
    actual = resolver.get(cards[card_id]["url"], fresh=True)
    require(actual["id"] == item["repository"]["id"], "已存卡片的真实仓库身份不符。")
    proof = {"kind": "github-delivery", "job": str(folder), "plan": str(Path(plan_file).expanduser().absolute()),
             "repository_id": actual["id"], "url": cards[card_id]["url"], "cubox_id": card_id,
             "source_ids": item["source_ids"]}
    path = _record(folder, state, "deliveries", proof)
    paths = state.setdefault("github_deliveries", {}).setdefault(card_id, [])
    if path not in paths:
        paths.append(path)
    if intent_name:
        state.setdefault("github_resolved_intents", {})[key] = path
    save_state(folder, state)
    return {"kind": "repository", "url": proof["url"], "cubox_id": card_id,
            "repository_id": actual["id"], "github_verification": path}


def verify_bound_output(folder, state, output, source_id, identities):
    """collection 的审阅、核验和每次清理均沿此处重新查 GitHub 身份。"""
    require(set(output) == {"kind", "url", "cubox_id", "repository_id", "github_verification"},
            "新 GitHub 交付必须保留 repository_id/github_verification，不能降级为仅 URL 核对。")
    path = output["github_verification"]
    require(path in state.get("github_deliveries", {}).get(output["cubox_id"], []), "GitHub 核验记录未登记。")
    proof = _frozen(folder, state, path, "github-delivery")
    require(all(proof[key] == output[key] for key in ("url", "cubox_id", "repository_id"))
            and source_id in proof["source_ids"], "GitHub 交付身份或来源不符。")
    require(type(output["repository_id"]) is int and output["repository_id"] > 0, "仓库 ID 无效。")
    if output["url"] not in identities:
        identities[output["url"]] = repositories.resolve(output["url"])["id"]
    require(identities[output["url"]] == output["repository_id"], "GitHub 仓库身份已变化；保留原帖，停止清理。")


def save_card(item, target, receipt):
    """Cubox save 输出为文字；只保存进程结果元数据，交付成功以随后回读为准。"""
    repo = item["repository"]
    payload = [{"url": repo["url"], "title": repo["full_name"], "description": repo["description"]}]
    args = ["save", "--json", json.dumps(payload, ensure_ascii=False), "--folder", target["name"], "--skip-existing"]
    try:
        result = subprocess.run(runtime.tool_command("cubox") + args, capture_output=True, timeout=240,
                                env=runtime.tool_environment(), check=False)
        value = {"returncode": result.returncode, "stdout_bytes": len(result.stdout), "stderr_bytes": len(result.stderr)}
    except (subprocess.TimeoutExpired, OSError):
        value = {"returncode": None, "uncertain": True}
    write_json(receipt, value)
    return value


def _outputs(folder, state, plan, plan_file, cards, resolver):
    _preserved_history(folder, state, plan, cards)
    outputs, pending = {}, list(plan["blocked"])
    for item in plan["items"]:
        _live_identity(item, resolver)
        card_id = _matches(item, cards, plan, resolver)
        if card_id is None:
            pending.append({"url": item["repository"]["url"], "reason": "项目卡尚未实际回读；保留原帖。"})
            continue
        output = _delivery(folder, state, plan_file, item, card_id, cards, resolver)
        for source in item["source_ids"]:
            outputs.setdefault(source, []).append(output)
    value = {"schema_version": 1, "kind": "github-verification", "job": str(folder),
             "ok": not pending, "outputs_by_source": outputs, "pending": pending,
             "semantic_review_required": True, "source_review_changed": False}
    value["report"] = _record(folder, state, "verifications", value)
    return value


def verify(job: str, plan_file: Path):
    with c.opened(job) as (folder, state, spec), writer(spec):
        value = _frozen(folder, state, plan_file, "github-plan")
        return _outputs(folder, state, value, plan_file, _snapshot(folder), Resolver(folder, state))


def save(job: str, plan_file: Path, *, execute=False):
    # 所有本机 GitHub 保存串行派发；未知写结果仍只在原 JOB 中对账。
    locks = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "lorehub/locks"
    with c.opened(job) as (folder, state, spec), writer(spec), lock(locks / "cubox-github.lock"):
        c.mutable(state)
        value = _frozen(folder, state, plan_file, "github-plan")
        if not execute:
            return {"ok": not value["blocked"], "execute": False, "items": value["items"],
                    "blocked": value["blocked"], "scope": "冻结计划预览；执行时重新核对，未保存或清理任何收藏。"}
        resolver, cards = Resolver(folder, state), _snapshot(folder)
        _preserved_history(folder, state, value, cards)
        intents = state.setdefault("github_write_intents", {})
        for item in value["items"]:
            _live_identity(item, resolver)
            existing = _matches(item, cards, value, resolver)
            if existing is not None:
                _delivery(folder, state, plan_file, item, existing, cards, resolver)
                continue
            key = str(item["repository"]["id"])
            require(key not in intents, "该仓库已有保存意图但尚未回读；只运行 github verify 对账，不重发保存。")
            _folder_present(folder, value["folder"])
            # 同一集合跨计划共享写意图，超时后重新 plan 也不能绕过防重发。
            intent = {"repository": item["repository"], "folder": value["folder"],
                      "plan": str(Path(plan_file).absolute())}
            name = f"github/intents/{key}.json"
            seal(folder, state, name, intent)
            intents[key] = name
            save_state(folder, state)
            save_card(item, value["folder"], folder / f"receipts/github-save-{key}.json")
            cards = _snapshot(folder)
            _preserved_history(folder, state, value, cards)
            card_id = _matches(item, cards, value, resolver)
            require(card_id is not None,
                    "保存结果尚未回读；已保留意图，停止后续保存。稍后仅运行 github verify。")
            _delivery(folder, state, plan_file, item, card_id, cards, resolver)
        return _outputs(folder, state, value, plan_file, cards, resolver)
