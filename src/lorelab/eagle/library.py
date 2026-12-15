"""[INPUT]: 当前本机 Eagle 库、精确文件夹、来源与静态预览。
[OUTPUT]: 按来源去重、写入后核对的素材 ID。
[POS]: 仅调用 Eagle localhost API，拒绝重定向和切库，无覆盖及删除操作。
[PROTOCOL]: API 或回读语义变化时同步 AGENTS.md 和测试。
"""

import base64
import hashlib
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from soota.media.preview import image_type

from .sources import key, select


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api(endpoint, *, data=None, **params):
    url = "http://127.0.0.1:41595/api/" + endpoint
    if params:
        url += "?" + urlencode(params)
    body = None if data is None else json.dumps(data).encode()
    req = Request(url, body, {"Content-Type": "application/json"})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=15) as f:
            obj = json.load(f)
        if obj.get("status") == "success":
            return obj.get("data")
    except (OSError, ValueError, AttributeError):
        pass
    raise RuntimeError(f"Eagle 本机接口 {endpoint} 未确认成功，请先回查图库。")


def folders(tree, prefix=""):
    for node in tree:
        path = prefix + node["name"]
        yield {"id": node["id"], "name": node["name"], "nested_name": path}
        yield from folders(node.get("children") or [], path + "/")


def library():
    return Path(api("library/info")["library"]["path"]).resolve(strict=True)


def index():
    found = {}
    offset = 0
    seen_pages = set()
    while True:
        rows = api("item/list", limit=200, offset=offset)
        if not isinstance(rows, list) or len(rows) > 200:
            raise RuntimeError("Eagle 列表不可用。")
        for item in rows:
            if item.get("isDeleted"):
                continue
            try:
                identity = key(item.get("url") or "")
            except ValueError:
                continue
            found.setdefault(identity, []).append(item)
        if len(rows) < 200:
            return found
        if rows[0]["id"] in seen_pages:
            raise RuntimeError("Eagle 列表没有翻页。")
        seen_pages.add(rows[0]["id"])
        offset += len(rows)


def destination(name):
    return select(folders(api("folder/list")), name)


def verify(root, folder, source, asset, title, tags, note, item_id):
    # 新建的书签可能忽略初始备注。核对所有身份字段后只补空白备注一次，不重发导入。
    filled = False
    for delay in [0, 0.25, 0.5, 1, 2, 3]:
        time.sleep(delay)
        try:
            row = api("item/info", id=item_id)
        except RuntimeError:
            continue
        if not row or row.get("id") != item_id:
            continue
        if (
            row.get("url") != source.url
            or row.get("name") != title
            or folder["id"] not in row.get("folders", [])
            or not set(tags) <= set(row.get("tags", []))
        ):
            continue
        if row.get("annotation") != note:
            if not filled and note and row["ext"] == "url" and not row.get("annotation"):
                if library() != root:
                    raise RuntimeError("核对书签时图库发生变化。")
                filled = True
                api("item/update", data={"id": item_id, "annotation": note})
            continue
        try:
            thumb = api("item/thumbnail", id=item_id)
        except RuntimeError:
            continue
        if not thumb:
            continue
        path = Path(unquote(thumb))
        if not path.is_file() or path.stat().st_size < 24:
            continue
        if library() != root or not path.resolve().is_relative_to(root / "images" / (item_id + ".info")):
            raise RuntimeError("Eagle 预览不在原目标库。")
        if row["ext"] != "url":
            saved = path.parent / (row["name"] + "." + row["ext"])
            if (
                not saved.is_file()
                or saved.stat().st_size != len(asset.image)
                or hashlib.sha256(saved.read_bytes()).digest() != hashlib.sha256(asset.image).digest()
            ):
                continue
        return row
    raise RuntimeError("Eagle 写入尚未核实，先按来源查重，勿直接重发。")


def deliver(root, folder, source, asset, title, tags, note):
    if library() != root or destination(folder["nested_name"])["id"] != folder["id"]:
        raise RuntimeError("目标图库或文件夹已变化。")
    meta = {"name": title, "tags": tags, "annotation": note}
    ext = image_type(asset.image)
    with TemporaryDirectory(prefix="lorelab-eagle-") as tmp:
        if asset.kind in ("网页分享图", "视频封面"):
            encoded = base64.b64encode(asset.image).decode("ascii")
            mime = "jpeg" if ext == "jpg" else ext
            item_id = api(
                "item/addBookmark",
                data=dict(**meta, url=source.url, folderId=folder["id"], base64=f"data:image/{mime};base64,{encoded}"),
            )
        else:
            path = Path(tmp) / ("image." + ext)
            path.write_bytes(asset.image)
            ids = api(
                "item/addFromPaths",
                data={"folderId": folder["id"], "items": [dict(**meta, path=str(path), website=source.url)]},
            )
            item_id = ids[0] if isinstance(ids, list) and len(ids) == 1 else None
        item_id = resolve_id(item_id, source, folder, title)
        return verify(root, folder, source, asset, title, tags, note, item_id)


def resolve_id(reply, source, folder, title):
    # 新建书签可能只应答成功。只读查询精确网址、标题、目录，等异步索引完成。
    if isinstance(reply, str) and reply.isalnum() and len(reply) > 5:
        return reply
    for delay in (0, 0.35, 0.75, 1.5, 3):
        time.sleep(delay)
        matches = [
            r
            for r in index().get(key(source.url), [])
            if r.get("url") == source.url and folder["id"] in r["folders"] and r.get("name") == title
        ]
        if len(matches) > 1:
            break
        if len(matches) == 1:
            return matches[0]["id"]
    raise RuntimeError("Eagle 未回传明确素材 ID，先核对来源。")
