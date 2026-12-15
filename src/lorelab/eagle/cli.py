"""[INPUT]: 直链或 Cubox 目录，以及用户选定的 Eagle 目标和标签。
[OUTPUT]: 只读预览、逐项写入回读结果和未处理原因。
[POS]: 产品层独立交付入口，不触发文章、模型或收藏清理。
[PROTOCOL]: 参数和状态变化时更新 AGENTS.md、Skill 与公开文档。
"""

import argparse
import re
from pathlib import Path
from urllib.parse import urlsplit

from lorelab import runtime
from lorelab.knowledge.workflow_state import lock

from . import library, sources


def register(sub):
    p = sub.add_parser("eagle", help="从 URL 或 Cubox 目录收录静态设计预览，默认只读")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("url", nargs="?")
    group.add_argument("--cubox-folder", metavar="PATH", help="目录 ID、唯一名称或完整路径，不递归")
    p.add_argument("--local-cubox", action="store_true", help="显式使用本机 Mac 同步副本，只读，可能滞后")
    p.add_argument("--card-id", help="只处理所选目录内这一张卡片")
    p.add_argument("--limit", type=int, default=3, help="只看前 N 张，最多 20 张")
    p.add_argument("--to", required=True, metavar="FOLDER", help="现有 Eagle 目录，支持完整路径、唯一名称或 ID")
    p.add_argument("--library", type=Path, help="限定 Eagle 活动图库路径")
    p.add_argument("--title", help="指定单件作品标题")
    p.add_argument("--tag", action="append", default=[], help="附加标签，可重复")
    p.add_argument("--note", help="单件作品说明")
    p.add_argument("--cover", type=Path, help="为特定单链接或卡片指定已选图片")
    p.add_argument("--ego", action="store_true", help="小红书图集使用本机 Ego 当前会话")
    p.add_argument("--slide", type=int, choices=range(1, 6), help="Ego 读取的小红书图序，从 1 开始")
    p.add_argument("--apply", action="store_true", help="写入 Eagle 并回读，缺省只预览")


def inputs(args):
    if (args.slide and not args.ego) or (args.ego and args.cover):
        raise ValueError("--slide 需要 --ego，--ego 与 --cover 互斥。")
    if not 1 <= args.limit <= 20:
        raise ValueError("--limit 应为 1 到 20。")
    if args.url:
        if args.card_id or args.local_cubox:
            raise ValueError("直链不可传 Cubox 参数。")
        return "url", "", [sources.Source(args.url)]
    if args.card_id is not None and not args.card_id.isdigit():
        raise ValueError("卡片 ID 应为数字。")
    if not args.card_id and (args.cover or args.title or args.note):
        raise ValueError("指定图片、标题或说明需要 --card-id，避免覆盖多条。")
    reader = sources.local if args.local_cubox else sources.cloud
    folder, rows = reader(args.cubox_folder, args.limit, args.card_id)
    if args.card_id and (len(rows) != 1 or rows[0].card != args.card_id):
        raise ValueError("该目录里没有这张卡片。")
    return "cubox-local" if args.local_cubox else "cubox", folder["nested_name"], rows


def title_for(value):
    value = re.sub(r"https?://\S+", "", value)
    value = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", value)
    return " ".join(value.split())[:85].strip(" .") or "设计参考"


def process(args, rows, root, folder):
    from soota.errors import SootaError
    from soota.media.preview import preview

    found = library.index()
    results = []
    for source in rows:
        out = {"card_id": source.card or None}
        results.append(out)
        try:
            identity = sources.key(source.url)
            out["site"] = urlsplit(source.url).hostname
            if identity in found:
                items = found[identity]
                existing = next((x for x in items if folder["id"] in x["folders"]), None)
                out.update(status="existing" if existing else "other-folder", ids=[x["id"] for x in items])
                if not items:
                    out["status"] = "duplicate-input"
                continue
            asset = preview(source.url, args.cover, ego=args.ego, slide=args.slide or 1)
            title = title_for(args.title or source.title or asset.title or asset.platform)
            tags = list(
                dict.fromkeys([asset.platform, asset.kind.split()[0], *[t.strip() for t in args.tag if t.strip()]])
            )
            note = "\n".join(t for t in [args.note, asset.kind, "Cubox #" + source.card if source.card else ""] if t)
            out.update(title=title, tags=tags, preview=asset.kind, bytes=len(asset.image))
        except (SootaError, ValueError, TypeError, IndexError, AttributeError, KeyError, OSError) as exc:
            out.update(status="skipped", reason=str(exc) if isinstance(exc, SootaError) else "来源或预览不可用")
            continue
        if not args.apply:
            found[identity] = []
            out["status"] = "ready"
            continue
        try:
            item = library.deliver(root, folder, source, asset, title, tags, note)
        except (RuntimeError, OSError, ValueError, TypeError, KeyError) as exc:
            out.update(status="unconfirmed", reason=str(exc) if isinstance(exc, RuntimeError) else "回读异常，请先对账")
            break
        found[identity] = [item]
        out.update(status="imported", ids=[item["id"]])
    return results


def dispatch(args: argparse.Namespace):
    kind, src, rows = inputs(args)
    with lock(runtime.global_config_path().parent / "eagle.lock"):
        root = library.library()
        if args.library and root != args.library.expanduser().resolve():
            raise ValueError("活动 Eagle 图库与指定路径不同。")
        folder = library.destination(args.to)
        results = process(args, rows, root, folder)
    return {
        "ok": all(r["status"] in {"imported", "ready", "existing", "duplicate-input"} for r in results),
        "source": kind,
        "folder": src,
        "destination": folder["nested_name"],
        "library": str(root),
        "apply": args.apply,
        "selected": len(rows),
        "not_attempted": len(rows) - len(results),
        "items": results,
    }
