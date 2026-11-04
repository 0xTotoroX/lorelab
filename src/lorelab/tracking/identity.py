"""[INPUT]: 明确登记的账号、可信起点、少量视频及 Soota 公开资料。
[OUTPUT]: 跨平台账号关联证据、待核对原因与冻结报告。
[POS]: tracking 的身份核验；名字用于辅助，不按同名合并或替换来源。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import re
from itertools import combinations
from pathlib import Path
from uuid import uuid4

from soota.accounts import inspect_account
from soota.config import load_settings
from soota.counterpart import links, normalized, same_episode
from soota.errors import SootaError
from soota.models import MediaItem
from soota.providers.opencli import OpenCLIProvider
from soota.providers.ytdlp import YtDlpProvider
from soota.routing import recognize
from soota.secrets import redact_any

from lorelab.knowledge.workflow_state import digest, encoded, read_json, require, write_json

from .store import TrackingStore, now, public_source, selected_creators


def key(url: str) -> str | None:
    try:
        source = recognize(url.rstrip(".,;，。；】]"))
    except (SootaError, ValueError):
        return None
    if source.platform not in {"youtube", "bilibili"}:
        return None
    ident = source.id.casefold() if source.id.startswith("@") else source.id
    return f"{source.platform}:{source.kind}:{ident}"


def owner(item: MediaItem) -> str | None:
    values = [item.extras.get("channel_url"), item.extras.get("uploader_url")]
    if item.source.platform == "youtube" and item.extras.get("channelId"):
        values.append("https://www.youtube.com/channel/" + str(item.extras["channelId"]))
    if item.source.platform == "bilibili":
        ident = item.extras.get("uploader_id")
        match = re.search(r"\(mid:\s*(\d+)\)\s*$", item.creator or "")
        if ident and str(ident).isdigit() or match:
            values.append("https://space.bilibili.com/" + (str(ident) if ident and str(ident).isdigit() else match[1]))
    for value in values:
        try:
            source = public_source(value)
        except (RuntimeError, ValueError, TypeError):
            continue
        if source["platform"] == item.source.platform:
            return key(source["canonical_url"])
    return None


def _path(store: TrackingStore, report_id: str) -> Path:
    require(isinstance(report_id, str) and re.fullmatch(r"[0-9a-f]{32}", report_id), "身份核验 ID 无效。")
    return store.path(f"state/tracking/identities/{report_id}.json")


def load(store: TrackingStore, report_id: str) -> tuple[dict, dict]:
    report = read_json(_path(store, report_id))
    require(report.get("version") == 1 and report.get("id") == report_id
            and report.get("workspace") == str(store.root), "身份报告不属于当前工作区。")
    path = store.path(f"materials/tracking/identity/{report_id}.json")
    require(digest(path.read_bytes()) == report["snapshot_sha256"], "身份证据已改变，不能沿用旧结论。")
    snapshot = read_json(path)
    creator = selected_creators(store.registry(), [report["creator_id"]])[0]
    require(creator["accounts"] == snapshot["accounts"], "账号名单或身份已改变，请重新核验。")
    return report, snapshot


def status(store: TrackingStore, report_id: str) -> dict:
    return load(store, report_id)[0]


def _capture(store: TrackingStore, creator: dict, samples: list[str], provider: str) -> dict:
    settings = load_settings().model_copy(update={"cache_dir": store.path("state/tracking/identity-cache")})
    snapshot = {"accounts": creator["accounts"], "profiles": [], "videos": [], "errors": []}
    for account in creator["accounts"]:
        try:
            result = inspect_account(settings, account["source"]["canonical_url"], provider=provider)
            snapshot["profiles"].append({"account_id": account["id"], **result})
        except (SootaError, OSError) as exc:
            snapshot["errors"].append({"account_id": account["id"], "code": getattr(exc, "code", "io_error"),
                                       "message": str(redact_any(str(exc)))})
    for url in samples:
        try:
            client = YtDlpProvider(settings) if provider == "yt-dlp" else OpenCLIProvider(settings)
            item = (client.inspect(recognize(url), include_captions=False) if provider == "yt-dlp"
                    else client.inspect(recognize(url)))
            snapshot["videos"].append({"item": item.model_dump(mode="json"),
                                       "requests": [r.model_dump(mode="json") for r in client.records]})
        except (SootaError, OSError) as exc:
            snapshot["errors"].append({"url": url, "code": getattr(exc, "code", "io_error"),
                                       "message": str(redact_any(str(exc)))})
    return snapshot


def evaluate(snapshot: dict, anchor_id: str) -> dict:
    accounts = snapshot["accounts"]
    aliases = {a["id"]: {key(a["source"]["canonical_url"])} for a in accounts}
    evidence, observed, names = [], set(), {}
    descriptions = []
    for profile in snapshot["profiles"]:
        ident = profile["account_id"]
        aliases[ident].update(filter(None, (key(url) for url in profile["aliases"])))
        observed.add(ident)
        names[ident] = profile.get("name")
        descriptions.append((ident, profile["source"]["canonical_url"], profile["description"]))
    samples = []
    for row in snapshot["videos"]:
        item = MediaItem.model_validate(row["item"])
        owners = [ident for ident, values in aliases.items() if owner(item) in values]
        if len(owners) != 1:
            continue
        ident = owners[0]
        observed.add(ident)
        if not names.get(ident):
            names[ident] = re.sub(r"\s*\(mid:\s*\d+\)\s*$", "", item.creator or "").strip()
        aliases[ident].add(key(item.source.canonical_url))
        descriptions.append((ident, item.source.canonical_url, str(item.extras.get("description") or "")))
        samples.append({"account_id": ident, "item": row["item"]})
    for origin, url, description in descriptions:
        for link in links(description):
            for target, values in aliases.items():
                if target != origin and key(link) is not None and key(link) in values:
                    evidence.append({"from": origin, "to": target, "source_url": url, "linked_url": link,
                                     "kind": "exact_public_crosslink"})
    relations = []
    for account in accounts:
        ident = account["id"]
        if ident == anchor_id:
            state = "anchor" if ident in observed else "unavailable"
        else:
            outgoing = [e for e in evidence if e["from"] == anchor_id and e["to"] == ident]
            same_name = bool(names.get(anchor_id) and names.get(ident)
                             and normalized(names[anchor_id]) == normalized(names[ident]))
            state = "linked" if outgoing and same_name and ident in observed else (
                "unavailable" if ident not in observed else "needs_review")
        relations.append({"account_id": ident, "name": names.get(ident), "status": state})
    candidates = []
    for left, right in combinations(samples, 2):
        a, b = MediaItem.model_validate(left["item"]), MediaItem.model_validate(right["item"])
        if a.source.platform != b.source.platform:
            candidates.append({"left": a.source.canonical_url, "right": b.source.canonical_url,
                               "metadata_match": same_episode(a, b),
                               "scope": "标题、时长和日期筛选；不能证明剪辑版本或全文完全一致。"})
    return {"status": "linked" if all(r["status"] in {"anchor", "linked"} for r in relations)
            and len(relations) > 1 else "needs_review", "relations": relations, "evidence": evidence,
            "samples": samples, "episode_candidates": candidates}


def verify(store: TrackingStore, name: str, *, anchor: str | None = None,
           samples: list[str] | None = None, provider: str = "yt-dlp") -> dict:
    require(provider in {"yt-dlp", "opencli"}, "身份核验须选择免费 yt-dlp/opencli。")
    samples = list(dict.fromkeys(public_source(url, account=False)["canonical_url"] for url in samples or []))
    require(len(samples) <= 10, "单次身份核验最多 10 个明确样本，不做全量采集。")
    with store.guard():
        creator = selected_creators(store.registry(), [name])[0]
        require(len(creator["accounts"]) >= 2, "至少登记两个账号再比较跨平台关联。")
        anchor_id = creator["accounts"][0]["id"] if anchor is None else store.account(anchor)[1]["id"]
        require(any(a["id"] == anchor_id for a in creator["accounts"]), "可信起点必须属于所选博主。")
        snapshot = _capture(store, creator, samples, provider)
        result = evaluate(snapshot, anchor_id)
        report_id = uuid4().hex
        evidence_path = store.path(f"materials/tracking/identity/{report_id}.json")
        write_json(evidence_path, snapshot)
        report = {"version": 1, "id": report_id, "workspace": str(store.root), "creator_id": creator["id"],
                  "creator": creator["name"], "created_at": now(), "anchor_id": anchor_id, "provider": provider,
                  "snapshot": str(evidence_path), "snapshot_sha256": digest(evidence_path.read_bytes()),
                  "accounts_sha256": digest(encoded(creator["accounts"])), "requested_samples": samples,
                  "ok": result["status"] == "linked", **result, "errors": snapshot["errors"],
                  "actual_cost_usd": 0, "cost_scope": "所选免费资料读取的服务费用，不含本机与网络成本",
                  "scope": "从指定可信起点核对公开账号关联；无证据保持待审，不按同名认定，不修改关注关系。"}
        write_json(_path(store, report_id), report)
        return report
