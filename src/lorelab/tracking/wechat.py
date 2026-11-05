"""[INPUT]: Soota 微信目录或 wx biz-articles JSON，以及已登记的账号。
[OUTPUT]: 本地快照归一、账号证据校验和编号连续性报告。
[POS]: tracking 的目录导入与核对边界；文章身份复用 Soota，不抓取网页。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

from collections import Counter, defaultdict

from soota.errors import SootaError
from soota.wechat import article_identity, catalog_item, query

from lorelab.knowledge.workflow_state import require


def wx_snapshot(payload: list, account: dict) -> dict:
    source = account["source"]
    require(source["platform"] == "wechat_mp" and source["kind"] == "user",
            "wx 导出需要登记公众号 gh_xxx 账号。")
    require(all(isinstance(row, dict) and isinstance(row.get("account_username"), str) for row in payload),
            "wx 导出须为包含 account_username 的 biz-articles 数组。")
    selected = [row for row in payload if row["account_username"] == source["id"]]
    require(bool(selected), "wx 导出没有匹配该公众号的记录，不能据此建立空目录。")
    try:
        items = [catalog_item({**row, "create_time": row.get("timestamp")}, username=source["id"])
                 .model_dump(mode="json") for row in selected]
    except SootaError as exc:
        raise ValueError(exc.message) from exc
    return {"schema_version": 1, "source": source, "items": items, "item_count": len(items),
            "status": "completed", "stop_reason": "local_snapshot", "incremental": False,
            "processing": {"provider": "wx-local", "completeness": "unknown"},
            "ignored_other_accounts": len(payload) - len(selected)}


def validate_account(source: dict, items: list[dict], account: dict, previous: dict) -> str | None:
    """gh → biz 仅接受匹配 username 的目录或用户明确登记的 biz；合集不猜账号。"""
    if source["platform"] != "wechat_mp":
        return None
    parts = [article_identity(row["source"]["canonical_url"]) for row in items]
    businesses = {part["__biz"] for part in parts}
    if source["kind"] == "album":
        businesses.add(query(source["canonical_url"])["__biz"])
    require(len(businesses) <= 1, "公众号目录混有不同 __biz。")
    observed = next(iter(businesses), None)
    expected = account.get("wechat_biz") or previous.get("wechat_biz")
    if account["source"]["kind"] == "album":
        expected = query(account["source"]["canonical_url"])["__biz"]
    if expected and observed:
        require(observed == expected, "目录 __biz 与已登记公众号不一致。")
    if source["kind"] == "album" and account["source"]["kind"] == "user":
        require(bool(expected), "导入合集前须通过全号/wx 目录核实 __biz，或 add --wechat-biz 明确登记。")
    return observed or expected


def continuity(source: dict, items: list[dict], total: int | None) -> dict:
    if source["platform"] != "wechat_mp":
        return {}
    groups: dict[str, set[int]] = defaultdict(set)
    positions, unknown_positions = [], 0
    for item in items:
        parts = article_identity(item["source"]["canonical_url"])
        groups[parts["__biz"] + ":" + parts["mid"]].add(int(parts["idx"]))
        pos = item.get("wechat", {}).get("pos_num")
        if pos is None:
            unknown_positions += 1
        else:
            require(str(pos).isdigit() and 1 <= int(pos) <= 1_000_000, "合集 pos_num 无效。")
            positions.append(int(pos))
    # 闭区间缺口不证明群发末尾不存在更大的 idx，合集也可能只收录部分群发。
    gaps = []
    for group, indices in groups.items():
        require(max(indices) <= 1000, "群发 idx 超出可核对范围。")
        missing = sorted(set(range(1, max(indices) + 1)) - indices)
        if missing:
            gaps.append({"group": group, "missing_idx": missing})
    album = None
    if source["kind"] == "album":
        require(total is None or type(total) is int and 0 <= total <= 1_000_000, "合集 total_items 无效。")
        upper = max([total or 0, *positions], default=0)
        missing = sorted(set(range(1, upper + 1)) - set(positions))
        duplicates = sorted(value for value, count in Counter(positions).items() if count > 1)
        album = {"missing_pos_num": missing, "duplicate_pos_num": duplicates,
                 "unknown_positions": unknown_positions, "expected_total": total,
                 "continuous": not missing and not duplicates and not unknown_positions,
                 "total_matches": total is None or total == len(items)}
    return {"album": album, "broadcast_gaps": gaps, "broadcast_tail_known": False,
            "scope": "album" if source["kind"] == "album" else "account",
            "continuous": (album["continuous"] and album["total_matches"]) if album is not None else not gaps}
