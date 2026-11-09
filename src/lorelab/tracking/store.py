"""[INPUT]: 已选工作区、用户声明的博主与公开账号地址。
[OUTPUT]: TrackingStore、关注名单管理及规范来源身份。
[POS]: tracking 的私有配置与状态边界；复用工作区校验、原子写入和跨进程锁。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from soota.errors import SootaError
from soota.routing import recognize

from lorelab import workspace
from lorelab.knowledge.workflow_state import digest, encoded, lock, read_json, require, write_json


def now() -> str:
    return datetime.now(UTC).isoformat()


def public_source(url: str, *, account: bool = True) -> dict:
    require(isinstance(url, str) and bool(url.strip()), "需要公开来源 URL。")
    parsed = urlsplit(url if "://" in url else "https://" + url)
    require(not parsed.username and not parsed.password, "账号地址不能包含登录信息。")
    try:
        source = recognize(url)
    except SootaError as exc:
        raise ValueError("无法识别公开的视频或账号地址。") from exc
    kinds = {"channel", "user", "album"} if account else {"video", "article"}
    require(source.platform in {"youtube", "bilibili", "wechat_mp"} and source.kind in kinds,
            "追踪支持 YouTube、Bilibili 与微信公众号账号/合集；条目须为视频或文章。")
    return {**source.model_dump(mode="json"), "url": source.canonical_url}


def identity(source: dict) -> str:
    return f"{source['platform']}:{source['kind']}:{source['id']}"


def account_key(source: dict) -> str:
    return digest(identity(source).encode())[:16]


def selected_creators(registry: dict, names: list[str] | None = None) -> list[dict]:
    rows = registry["creators"]
    if names:
        selected = []
        for name in dict.fromkeys(names):
            matches = [row for row in rows if name in (row["id"], row["name"])]
            require(len(matches) == 1, f"找不到唯一的追踪博主：{name}")
            if matches[0] not in selected:
                selected.append(matches[0])
        rows = selected
    return rows


class TrackingStore:
    def __init__(self, path: Path | None = None):
        self.root = workspace.resolve_workspace(path)
        require(self.root is not None, "请先使用 workspace init 创建并选择个人目录。")

    def path(self, relative: str) -> Path:
        require(not Path(relative).is_absolute() and ".." not in Path(relative).parts, "路径必须位于个人工作区。")
        paths = workspace.layout(self.root)
        if relative == "profile/tracking.json":
            path = paths["tracking_registry"]
        else:
            head, _, tail = relative.partition("/")
            # 追踪账号证据与运行快照属于内部材料；原件由采集存储契约另行定位。
            base = paths.get(head, self.root / head)
            if head == "materials" and paths["manifest"].parent != self.root:
                base = paths["tracking_state"] / "materials"
                tail = tail.removeprefix("tracking/")
            path = base / tail
        workspace._no_links(self.root, path)
        return path

    def guard(self):
        return lock(self.path("state/tracking/.lock"))

    def registry(self) -> dict:
        path = self.path("profile/tracking.json")
        value = read_json(path) if path.exists() else {"version": 1, "creators": []}
        require(isinstance(value, dict) and value.get("version") == 1
                and isinstance(value.get("creators"), list), "追踪名单格式无效。")
        ids, names, accounts = set(), set(), set()
        for row in value["creators"]:
            require(isinstance(row, dict) and isinstance(row.get("id"), str)
                    and re.fullmatch(r"[0-9a-f]{32}", row["id"]), "博主身份无效。")
            require(isinstance(row.get("name"), str) and bool(row["name"].strip())
                    and type(row.get("enabled")) is bool and isinstance(row.get("accounts"), list)
                    and bool(row["accounts"]), "博主名称、开关或账号格式无效。")
            require(row["id"] not in ids and row["name"] not in names, "追踪博主重复。")
            ids.add(row["id"])
            names.add(row["name"])
            for account in row["accounts"]:
                require(isinstance(account, dict) and isinstance(account.get("source"), dict), "账号格式无效。")
                source = public_source(account["source"].get("canonical_url"))
                require(account["source"] == source and account.get("id") == account_key(source), "账号身份不一致。")
                if account.get("wechat_biz") is not None:
                    require(source["platform"] == "wechat_mp" and isinstance(account["wechat_biz"], str)
                            and re.fullmatch(r"[A-Za-z0-9+/=_-]{1,256}", account["wechat_biz"]), "公众号 __biz 无效。")
                require(account["id"] not in accounts, "同一账号不能重复登记或分属不同博主。")
                accounts.add(account["id"])
        return value

    def state(self) -> dict:
        path = self.path("state/tracking/index.json")
        value = read_json(path) if path.exists() else {"version": 1, "accounts": {}, "items": {}, "snapshots": {}}
        require(isinstance(value, dict) and value.get("version") == 1
                and all(isinstance(value.get(key), dict) for key in ("accounts", "items", "snapshots")),
                "追踪状态格式无效；保留原文件，不能重置基线。")
        return value

    def save_state(self, value: dict):
        write_json(self.path("state/tracking/index.json"), value)

    def account(self, account_id: str) -> tuple[dict, dict]:
        for creator in self.registry()["creators"]:
            for account in creator["accounts"]:
                if account["id"] == account_id or account["source"]["canonical_url"] == account_id:
                    return creator, account
        raise ValueError("找不到追踪账号；使用 tracking list 查看账号 ID 或规范主页。")


def add(store: TrackingStore, name: str, urls: list[str], *, wechat_biz: str | None = None) -> dict:
    require(bool(name.strip()) and len(name.strip()) <= 200, "博主名称须为 1–200 字。")
    require(bool(urls), "至少提供一个明确属于该博主的账号。")
    sources = [public_source(url) for url in urls]
    if wechat_biz is not None:
        require(len(sources) == 1 and sources[0]["platform"] == "wechat_mp"
                and re.fullmatch(r"[A-Za-z0-9+/=_-]{1,256}", wechat_biz),
                "--wechat-biz 需要一个微信账号及有效 __biz。")
    with store.guard():
        registry = store.registry()
        before = encoded(registry)
        rows = [row for row in registry["creators"] if row["name"] == name.strip()]
        creator = rows[0] if rows else {"id": uuid4().hex, "name": name.strip(), "enabled": True, "accounts": []}
        for source in sources:
            key = account_key(source)
            owners = [row for row in registry["creators"] if any(a["id"] == key for a in row["accounts"])]
            require(not owners or owners[0]["id"] == creator["id"], "账号已归另一博主；不会按名称自动合并。")
            if not any(a["id"] == key for a in creator["accounts"]):
                creator["accounts"].append({"id": key, "source": source, "association": "user_declared"})
            if wechat_biz is not None:
                target = next(a for a in creator["accounts"] if a["id"] == key)
                observed = store.state()["accounts"].get(key, {}).get("wechat_biz")
                require(target.get("wechat_biz", wechat_biz) == wechat_biz and observed in (None, wechat_biz),
                        "公众号 __biz 已绑定，不能静默更换。")
                target["wechat_biz"] = wechat_biz
        if not rows:
            registry["creators"].append(creator)
        if encoded(registry) != before:
            write_json(store.path("profile/tracking.json"), registry)
        return {"ok": True, "creator": creator, "registry": str(store.path("profile/tracking.json")),
                "scope": "只登记用户声明的账号关联；尚未核实官方身份或获取内容。"}


def set_enabled(store: TrackingStore, name: str, enabled: bool) -> dict:
    with store.guard():
        registry = store.registry()
        creator = selected_creators(registry, [name])[0]
        creator["enabled"] = enabled
        write_json(store.path("profile/tracking.json"), registry)
        return {"ok": True, "creator": creator}


def listing(store: TrackingStore) -> dict:
    registry, state = store.registry(), store.state()
    checks = []
    directory = store.path("state/tracking/checks")
    if directory.exists():
        for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)[:20]:
            workspace._no_links(store.root, path)
            run = read_json(path)
            checks.append({key: run[key] for key in ("id", "status", "created_at", "max_cost")})
    recent = {}
    for kind in ("identities", "comparisons"):
        directory = store.path(f"state/tracking/{kind}")
        rows = []
        if directory.exists():
            for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)[:20]:
                workspace._no_links(store.root, path)
                saved = read_json(path)
                rows.append({key: saved[key] for key in ("id", "status", "created_at")})
        recent["recent_" + kind] = rows
    return {"ok": True, "registry": str(store.path("profile/tracking.json")), "recent_checks": checks, **recent, "creators": [
        {**creator, "accounts": [{**account, "observation": state["accounts"].get(account["id"])}
                                  for account in creator["accounts"]]}
        for creator in registry["creators"]
    ], "item_count": len(state["items"])}
