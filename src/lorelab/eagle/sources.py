"""[INPUT]: 单链接，或 Cubox 精确目录及可选卡片 ID。
[OUTPUT]: 有限数量的来源，保持卡片身份，绝不回写。
[POS]: Eagle 的只读来源适配，默认走受管 CLI，显式选择时读取 Mac 同步副本。
[PROTOCOL]: 变更目录选择或读取边界时更新 AGENTS.md 和测试。
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from lorelab import runtime


@dataclass(frozen=True)
class Source:
    url: str
    title: str = ""
    card: str = ""


def key(url: str) -> str:
    p = urlsplit(url)
    if p.scheme not in ("https", "http") or not p.hostname or p.username is not None or p.password is not None:
        raise ValueError("仅接受不含账号密码的 HTTP(S) 链接。")
    if p.port not in (None, 80, 443) or any(ord(c) < 32 for c in url):
        raise ValueError("不支持该链接的端口或字符。")
    host = p.hostname.removeprefix("www.")
    parts = p.path.rstrip("/").split("/")
    if host in {"x.com", "twitter.com", "mobile.twitter.com"} and "status" in parts:
        idx = parts.index("status") + 1
        if idx < len(parts) and parts[idx].isdigit():
            return "x:" + parts[idx]
    if (
        host == "xiaohongshu.com"
        and parts[-1]
        and ("/explore/" in p.path or "/user/profile/" in p.path or "/discovery/item/" in p.path)
    ):
        return "xhs:" + parts[-1]
    if host in {"youtu.be", "youtube.com", "m.youtube.com"}:
        v = dict(parse_qsl(p.query)).get("v") or (parts[-1] if host == "youtu.be" or "/shorts/" in p.path else "")
        if v:
            return "yt:" + v
    params = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k not in {"fbclid", "gclid"}
    ]
    return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/"), urlencode(params), p.fragment))


def select(folders, name):
    matches = [
        row
        for row in folders
        if name == row["nested_name"] or name == row["id"] or ("/" not in name and name == row["name"])
    ]
    if len(matches) != 1:
        raise ValueError("目录不存在或同名，请指定完整路径或唯一 ID。")
    return matches[0]


def cloud(name, limit, card):
    folder = select(runtime.run_json("cubox", ["folder", "list"]) or [], name)
    fid = folder["id"]
    if card:
        batch = runtime.run_json("cubox", ["card", "batch", "--id", card])
        rows = [r["card"] for r in batch["items"] if r["id"] == card and r["status"] == "ok"]
    else:
        rows = runtime.run_json("cubox", ["card", "list", "--folder", fid, "--limit", str(limit)]) or []
    if any((r.get("folder") or {}).get("id") != fid for r in rows):
        raise ValueError("卡片不属于所选目录，已停止。")
    return folder, [Source(r.get("url") or "", r.get("title") or "", r["id"]) for r in rows[:limit]]


def _folders(db):
    groups = {
        i: (name, parent)
        for i, name, parent in db.execute("SELECT ZIDSTR,ZNAME,ZPARENTID FROM ZGROUP WHERE ZIDSTR IS NOT NULL")
    }
    for fid, (name, parent) in groups.items():
        path = [name]
        seen = {fid}
        while parent and parent in groups and parent not in seen:
            seen.add(parent)
            label, parent = groups[parent]
            path.append(label)
        if not parent and all(path):
            yield {"id": fid, "name": name, "nested_name": "/".join(reversed(path))}


def local(name, limit, card):
    path = Path.home() / "Library/Group Containers/group.com.guaiqi.cubox/Cubox.sqlite"
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            folder = select(_folders(db), name)
            rows = db.execute(
                """SELECT b.ZURL,b.ZTITLE,b.ZIDSTR FROM ZBOOKMARK b
              JOIN ZGROUP g ON b.ZGROUP=g.Z_PK AND g.ZIDSTR=b.ZGROUPID
              WHERE g.ZIDSTR=? AND (? IS NULL OR b.ZIDSTR=?)
              ORDER BY b.ZIDSTR DESC LIMIT ?""",
                (folder["id"], card, card, limit),
            )
            return folder, [Source(u or "", t or "", i) for u, t, i in rows]
    except sqlite3.Error:
        raise RuntimeError("无法只读打开 Cubox Mac 同步库或版本不兼容。") from None
