"""[INPUT]: Soota 来源文件包和 Agent 实读后提交的来源文稿。
[OUTPUT]: 内部提取/证据、保真整理请求、按原标题命名的资料文稿、属性及核验通过后才更新的移动回执。
[POS]: 单来源文件到可读文稿的边界；支持口语阅读稿与严格原话策略，保护原件与人工修改。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import yaml
from markdown_it import MarkdownIt
from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
from soota.artifacts.bundle import artifact_path, file_sha256, load_bundle, verify_artifacts
from soota.artifacts.models import BundleV3
from soota.errors import InputError, SootaError, SourceError
from soota.models import CaptionPayload, CommandResult, TranscriptMode
from soota.storage.atomic import atomic_write
from soota.tasks.state import _bundle_lock

from lorelab.knowledge.workflow_state import WorkflowError

from .fidelity import (
    INSTRUCTIONS as TRANSCRIPT_INSTRUCTIONS,
)
from .fidelity import (
    POLICY,
    READING_INSTRUCTIONS,
    READING_POLICY,
    SUMMARY_BLOCK_RE,
    check_transcript,
    check_transcript_reading,
    strip_managed_summary,
    transcript_reference,
)


class ContextSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_fingerprint: str
    reviewed_complete: StrictBool
    context_markdown: str | None = None
    reading_markdown: str | None = None
    transcript_policy: str | None = None


def _safe_segment(value: str, *, label: str = "目录名") -> str:
    replacements = str.maketrans('/\\:*?"<>|', "／＼：＊？＂＜＞｜")
    name = re.sub(r"[\x00-\x1f]", " ", value).translate(replacements).strip().rstrip(". ")
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        raise InputError(f"{label}不能用作安全路径片段。")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", name.split(".", 1)[0], re.IGNORECASE):
        name = "_" + name
    return name


def _truncate_utf8(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    out = encoded[:max_bytes].decode("utf-8", errors="ignore").rstrip(". ")
    return out


def _filename(title: str, *, suffix_tag: str | None = None) -> str:
    # 保留原题，仅对跨平台文件系统禁止的字符作最小替换；标题过长时采用可读截断消歧名（正文 H1 仍保留完整原标题）。
    base_name = _safe_segment(title, label="来源标题")
    tag_part = f"（{_safe_segment(suffix_tag, label='消歧标识')}）" if suffix_tag else ""
    full_name = f"{base_name}{tag_part}"
    if len(full_name.encode("utf-8")) > 240:
        digest8 = hashlib.sha256(title.encode()).hexdigest()[:8]
        tail = tag_part if tag_part else f"（{digest8}）"
        budget = max(32, 240 - len(f"…{tail}".encode()))
        full_name = f"{_truncate_utf8(base_name, budget)}…{tail}"
    return full_name + ".md"


def split_note_parts(text: str) -> tuple[dict, str | None, str]:
    """拆分受管阅读稿为 (frontmatter_dict, managed_summary_block, pure_reading_body)。"""
    properties: dict = {}
    rest = text
    match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)", rest, re.DOTALL)
    if match:
        try:
            loaded = yaml.safe_load(match[1]) or {}
        except yaml.YAMLError as exc:
            raise InputError("文稿的笔记属性不是有效 YAML。") from exc
        if not isinstance(loaded, dict):
            raise InputError("文稿的笔记属性必须是键值对象。")
        properties = dict(loaded)
        rest = rest[match.end() :].lstrip("\r\n")
    summary_match = SUMMARY_BLOCK_RE.search(rest)
    summary_block = summary_match.group(0).strip() + "\n" if summary_match else None
    pure_body = SUMMARY_BLOCK_RE.sub("", rest).strip() + "\n" if rest.strip() else ""
    pure_body = re.sub(r"\n{3,}", "\n\n", pure_body)
    return properties, summary_block, pure_body


def compute_body_sha256(text: str) -> str:
    _, _, pure_body = split_note_parts(text)
    return hashlib.sha256(pure_body.encode("utf-8")).hexdigest()


def compute_summary_sha256(text: str) -> str | None:
    _, summary_block, _ = split_note_parts(text)
    if not summary_block:
        return None
    return hashlib.sha256(summary_block.encode("utf-8")).hexdigest()


def compose_note(
    properties: dict,
    pure_body: str,
    summary_block: str | None = None,
) -> str:
    frontmatter = "---\n" + yaml.safe_dump(properties, allow_unicode=True, sort_keys=False).rstrip() + "\n---\n\n"
    body = pure_body.strip()
    if summary_block:
        summary_clean = summary_block.strip()
        lines = body.splitlines()
        if lines and lines[0].startswith("# "):
            h1 = lines[0]
            remainder = "\n".join(lines[1:]).lstrip("\r\n")
            if remainder:
                body = f"{h1}\n\n{summary_clean}\n\n{remainder}"
            else:
                body = f"{h1}\n\n{summary_clean}"
        else:
            body = f"{summary_clean}\n\n{body}"
    return frontmatter + body + "\n"


def _with_properties(
    text: str,
    title: str,
    bundle,
    *,
    existing_properties: dict | None = None,
    existing_summary_block: str | None = None,
) -> str:
    properties, inline_summary, pure_body = split_note_parts(text)
    merged = dict(existing_properties or {})
    merged.update(properties)
    merged.update(
        title=title,
        url=bundle.source.canonical_url,
        platform=bundle.source.platform,
        source_id=bundle.source.cache_identity,
    )
    if bundle.metadata.get("creator"):
        merged["author"] = bundle.metadata["creator"]
    summary_to_keep = inline_summary if inline_summary is not None else existing_summary_block
    return compose_note(merged, pure_body, summary_to_keep)


def _source_descriptors(folder: Path):
    bundle = load_bundle(folder)
    if verify_artifacts(folder, bundle):
        raise InputError("来源包文件缺失或发生变化，未提取或接收文稿。")
    artifacts = bundle.artifacts
    active = bundle.metadata.get("source_file")
    known = next((a for a in artifacts if a.kind == "source" and (active is None or a.path == active)), None)
    if active is not None and known is None:
        raise InputError("当前来源文件未登记，未回退到其他历史载荷。")
    if known is None:
        # 历史包按现有文件读取，不移动、重写或要求补齐其他字幕格式。
        known = next((a for a in artifacts if a.path == "transcript.json"), None)
        known = known or next((a for a in artifacts if a.path in {"body.md", "transcript.md"}), None)
    if known is None:
        raise SourceError("来源包没有可提取的来源文件。")
    path = artifact_path(folder, bundle, known.path)
    format = known.attributes.get("source_format", known.format)
    if known.path == "transcript.json":
        format = "soota-segments-document"
    elif known.path == "transcript.md":
        format = "soota-transcript-markdown"
    clean_meta = {k: v for k, v in bundle.metadata.items() if k != "task"}
    stable_descriptor = {
        "source": bundle.source.model_dump(mode="json"),
        "metadata": clean_meta,
        "path": known.path,
        "sha256": known.sha256,
        "format": format,
        "attributes": known.attributes,
    }
    legacy_descriptor = {
        **stable_descriptor,
        "path": str(path),
    }
    fingerprint = hashlib.sha256(json.dumps(stable_descriptor, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    legacy_fp = hashlib.sha256(json.dumps(legacy_descriptor, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return bundle, path, format, fingerprint, legacy_fp


def _source(folder: Path):
    bundle, path, format, fingerprint, _ = _source_descriptors(folder)
    return bundle, path, format, fingerprint


def _extract(bundle, path: Path, format: str) -> dict:
    # 格式提取在 LoreLab 发起；复用独立字幕格式库，Soota source 不调用它。
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeError as exc:
        raise SourceError("该来源需要专用文档或音视频提取器；未将二进制文件冒充正文。") from exc
    title = bundle.metadata.get("title") or bundle.source.id
    if format in {"md", "markdown", "txt", "text"}:
        scope = bundle.content.scope if bundle.content and bundle.content.scope != "unknown" else "full"
        return {"kind": "article", "title": title, "text": text, "scope": scope}
    if format in {"html", "wechat-html"}:
        if bundle.source.platform == "wechat_mp" or format == "wechat-html":
            from soota.content.wechat import parse_article

            article = parse_article(text, bundle.source.canonical_url)
            raw_meta = article.raw if isinstance(article.raw, dict) else {}
            scope = raw_meta.get("content_scope", "full")
            return {"kind": "article", "title": article.title or title, "text": article.body, "scope": scope}
        from bs4 import BeautifulSoup
        from markdownify import markdownify

        page = BeautifulSoup(text, "html.parser")
        article_body = page.find("article") or page.find("main")
        heading = article_body.find("h1") if article_body else None
        article_title = heading.get_text(" ", strip=True) if heading else ""
        document_title = page.title.get_text(strip=True) if page.title else ""
        for element in page.select("script, style, nav, footer, header"):
            element.decompose()
        body = page.find("article") or page.find("main") or page.body
        if body is None:
            raise SourceError("HTML 没有可提取的正文；不能把页面元数据当作完整文章。")
        return {
            "kind": "article",
            "title": article_title or document_title or title,
            "text": markdownify(str(body), heading_style="ATX").strip(),
            "scope": "unknown",
        }
    if format == "soota-transcript-markdown":
        from soota.transcripts.captions import parse_transcript_markdown

        segments = parse_transcript_markdown(text, bundle.transcript).segments
    else:
        from soota.transcripts.conversion import parse_payload

        structured = format in {
            "json3",
            "bilibili-json",
            "opencli-youtube",
            "opencli-bilibili",
            "opencli-mcp",
            "whisper-json",
            "soota-segments",
            "soota-segments-document",
            "youtube-transcript",
            "crawl4ai-youtube",
            "scrapecreators-youtube",
        }
        try:
            raw = json.loads(text) if structured else text
            if format == "soota-segments-document":
                raw, format = raw["segments"], "soota-segments"
        except (ValueError, KeyError, TypeError) as exc:
            raise SourceError("来源 JSON 格式无效或缺少字幕片段，未创建可读文稿。") from exc
        segments = parse_payload(CaptionPayload(format=format, body=raw))
    if not segments:
        raise SourceError("来源文件没有可提取的字幕正文。")
    return {
        "kind": "transcript",
        "title": title,
        "scope": "full",
        "segments": [s.model_dump(mode="json") for s in segments],
    }


def _normalize_creator_key(name: str) -> str:
    return re.sub(r"\s+", "", name).lower()


def resolve_creator_name(root: Path, bundle) -> str | None:
    """按已核验/已登记的关注名单与追踪索引决定博主目录名；未命中则返回 None（归入单篇收藏）。"""
    from lorelab import workspace

    paths = workspace.layout(root)
    registry_path = paths["tracking_registry"]
    if not registry_path.is_file():
        return None
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    creators = registry.get("creators", [])
    if not isinstance(creators, list):
        return None
    by_id = {c["id"]: c["name"] for c in creators if isinstance(c, dict) and "id" in c and "name" in c}
    cache_id = bundle.source.cache_identity

    # 1. 先查 tracking 状态索引中已归属的条目
    state_index = paths["tracking_state"] / "index.json"
    if state_index.is_file():
        try:
            state_data = json.loads(state_index.read_text(encoding="utf-8"))
            item_row = state_data.get("items", {}).get(cache_id)
            if isinstance(item_row, dict) and item_row.get("creator_id") in by_id:
                return _safe_segment(by_id[item_row["creator_id"]], label="博主目录名")
        except (OSError, ValueError):
            pass

    # 2. 查公众号 __biz 关联
    prov = bundle.metadata.get("provenance", {})
    wechat_meta = prov.get("wechat", {}) if isinstance(prov, dict) else {}
    biz = wechat_meta.get("__biz") or bundle.metadata.get("wechat_biz") or bundle.metadata.get("__biz")
    if biz:
        for creator in creators:
            for acc in creator.get("accounts", []):
                if acc.get("wechat_biz") == biz:
                    return _safe_segment(creator["name"], label="博主目录名")

    # 3. 查来源上的作者/频道名与同平台已登记博主（及标题中明确标注的栏目名）
    creator_raw = (
        bundle.metadata.get("creator")
        or bundle.metadata.get("author")
        or (bundle.content.title if bundle.content else "")
        or ""
    )
    title_raw = str(bundle.metadata.get("title") or "")
    for candidate_text in (creator_raw, title_raw):
        if not isinstance(candidate_text, str) or not candidate_text.strip():
            continue
        norm = _normalize_creator_key(candidate_text)
        for creator in creators:
            cname = creator.get("name", "")
            if not cname:
                continue
            cnorm = _normalize_creator_key(cname)
            if cnorm == norm or (len(cnorm) >= 3 and cnorm in norm):
                accounts = creator.get("accounts", [])
                if not accounts or any(a.get("source", {}).get("platform") == bundle.source.platform for a in accounts):
                    return _safe_segment(cname, label="博主目录名")
    return None


def resolve_materials_dir(root: Path, bundle) -> Path:
    from lorelab import workspace

    materials = workspace.layout(root)["materials"]
    creator_dir = resolve_creator_name(root, bundle)
    platform_dir = materials / "微信公众号" if bundle.source.platform == "wechat_mp" else materials
    target = platform_dir / (creator_dir or "单篇收藏")
    if not target.resolve().is_relative_to(materials.resolve()):
        raise InputError("资料输出目录越界。")
    return target


def _resolve_imported_record(folder: Path, root: Path | None) -> tuple[Path, dict] | None:
    """受约束地解析批量导入的 migration-record.json（仅定位同源正文，不视作 reviewed_complete=true）。"""
    if root is None:
        return None
    rec_path = folder / "migration-record.json"
    if not rec_path.is_file() or rec_path.is_symlink():
        return None
    from lorelab import workspace

    try:
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        if not isinstance(rec, dict) or rec.get("schema_version") != 1:
            return None
        bundle, _, _, fp, legacy_fp = _source_descriptors(folder)
        if rec.get("source_id") != bundle.source.cache_identity:
            return None
        if rec.get("source_fingerprint") not in {fp, legacy_fp}:
            return None
        note_rel = rec.get("note_relpath")
        if not isinstance(note_rel, str) or not note_rel:
            return None
        note_path = (root / note_rel).resolve()
        materials = workspace.layout(root)["materials"].resolve()
        if note_path.is_symlink() or not note_path.is_file() or not note_path.is_relative_to(materials):
            return None
        return note_path, rec
    except (OSError, ValueError, KeyError, TypeError, SootaError):
        return None


def _source_dirs(root: Path, platform: str, ident: str):
    if any(part in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._-]+", part) for part in (platform, ident)):
        return
    root = root.resolve()
    for base in (".lorelab/content", ".lorelab/state/content/source-files", ".lorelab/state/content"):
        folder = root / base / platform / ident
        if folder.resolve() == folder:
            yield folder


def _resolve_source_from_imported_note(note_path: Path, root: Path | None) -> Path | None:
    """从已导入的资料 Markdown 按 source_id 定位原件来源包。"""
    if root is None or not note_path.is_file() or note_path.is_symlink():
        return None
    try:
        props, _, _ = split_note_parts(note_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, InputError):
        return None
    source_id = props.get("source_id")
    if not isinstance(source_id, str) or source_id.count(":") != 2:
        return None
    plat, _, ident = source_id.split(":", 2)
    folder = next(_source_dirs(root, plat, ident), None)
    if folder is None or not (folder / "manifest.json").is_file():
        return None
    resolved = _resolve_imported_record(folder, root)
    if resolved is None:
        return None
    rec_note, _ = resolved
    if rec_note.resolve() != note_path.expanduser().resolve():
        return None
    return folder


def resolve_source_folder(input_value: str, root: Path | None = None) -> Path | None:
    """支持直接传入包目录、manifest.json、context-receipt.json、阅读稿 .md 或来源键如 youtube/L3-4Kc4qpcQ。"""
    candidate = Path(input_value).expanduser()
    if candidate.is_file() and candidate.name == "manifest.json":
        return candidate.parent.resolve()
    if candidate.is_dir() and (candidate / "manifest.json").is_file():
        return candidate.resolve()
    if candidate.is_file() and candidate.name == "context-receipt.json":
        folder, _, _, _ = verified_context(candidate, root=root)
        return folder.resolve()
    if candidate.is_file() and candidate.suffix.lower() == ".md":
        try:
            folder, _, _, _ = verified_context(candidate, root=root)
            return folder.resolve()
        except InputError:
            imported_folder = _resolve_source_from_imported_note(candidate, root)
            if imported_folder is not None:
                return imported_folder
    if root is not None:
        key = input_value.strip().strip("/")
        if ":" in key and "/" not in key:
            parts = key.split(":")
            if len(parts) == 3:
                key = f"{parts[0]}/{parts[2]}"
        if key.count("/") == 1:
            plat, ident = key.split("/", 1)
            for probe in _source_dirs(root, plat, ident):
                if (probe / "manifest.json").is_file():
                    return probe
    return None


def _resolve_output_filepath(output_dir: Path, title: str, bundle) -> Path:
    base = output_dir / _filename(title)
    if not base.exists():
        return base
    try:
        props, _, _ = split_note_parts(base.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, InputError):
        return base
    existing_sid = props.get("source_id")
    existing_url = props.get("url")
    # 仅当目标文件明确登记了另一来源的身份或不同 URL 时，才当作同名异源作品消歧；未登记文件留给 write_context 报人工冲突。
    if (existing_sid and existing_sid != bundle.source.cache_identity) or (
        existing_url and bundle.source.canonical_url and existing_url != bundle.source.canonical_url
    ):
        tag = f"{bundle.source.platform}-{bundle.source.storage_id}"
        return output_dir / _filename(title, suffix_tag=tag)
    return base


def _relpath_if_inside(path: Path, root: Path | None) -> str | None:
    if root is None:
        return None
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return None


def _find_receipt_for_note(note_path: Path, root: Path | None) -> Path | None:
    note_resolved = note_path.expanduser().resolve()
    props = {}
    if note_resolved.is_file():
        try:
            props, _, _ = split_note_parts(note_resolved.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, InputError):
            props = {}
    source_id = props.get("source_id")
    if root is not None and isinstance(source_id, str) and source_id.count(":") == 2:
        plat, _, ident = source_id.split(":", 2)
        for folder in _source_dirs(root, plat, ident):
            cand = folder / "context-receipt.json"
            if cand.is_file() and not cand.is_symlink():
                return cand
    if root is not None:
        for base in (root / ".lorelab/content", root / ".lorelab/state/contexts", root / ".lorelab/state/content"):
            if not base.is_dir() or base.resolve() != base.absolute():
                continue
            for rpath in base.rglob("context-receipt.json"):
                if rpath.is_symlink():
                    continue
                try:
                    data = json.loads(rpath.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(data, dict) or not isinstance(data.get("context"), str):
                    continue
                rel = data.get("context_relpath")
                ctx = (root / rel).resolve() if isinstance(rel, str) else Path(data.get("context", "")).resolve()
                if ctx == note_resolved or (source_id and data.get("source_id") == source_id):
                    return rpath
    return None


def prepare_context(
    settings,
    input: str,
    *,
    output: Path | None = None,
    provider: str = "auto",
    max_cost=0,
    policy: str = "auto",
):
    from soota.config import StorageConfig
    from soota.tasks.entry import ingest

    from lorelab import workspace

    root = workspace.resolve_workspace()
    folder = resolve_source_folder(input, root)
    acquisition = None
    if folder is None:
        ingest_settings = settings
        if root is not None:
            source_root = workspace.layout(root)["source"]
            ingest_settings = settings.model_copy(
                update={
                    "output_dir": source_root,
                    "storage": StorageConfig(control_dir=None, jobs_dir=settings.jobs_dir),
                }
            )
        acquisition = ingest(
            ingest_settings,
            input,
            want="source",
            provider=provider,
            max_cost=max_cost,
            transcript=TranscriptMode.CAPTIONS_ONLY,
            max_items=1,
            prefer_youtube=False,
            exclude_promotions=False,
        )
        if not acquisition.ok:
            return acquisition
        folder = Path(acquisition.data["manifest"]).parent.resolve()
    bundle, path, format, fingerprint, _ = _source_descriptors(folder)
    imported_pair = _resolve_imported_record(folder, root)
    imported_note = imported_pair[0] if imported_pair is not None else None
    if output is None:
        if imported_note is not None:
            output = imported_note.parent
        elif root is not None:
            output = resolve_materials_dir(root, bundle)
        elif isinstance(bundle, BundleV3):
            output = bundle.raw_root
        else:
            raise InputError("请用 --output 指定资料文稿目录；不猜测或覆盖来源文件目录。")
    output = output.expanduser().absolute()
    if output.resolve() != output or output.is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(output):
        raise InputError("资料文稿目录必须与来源控制包分离，且不能经过符号链接。")
    state_root = workspace.layout(root)["state"] if root else settings.data_dir
    identity = hashlib.sha256(
        json.dumps([str(folder.resolve()), str(output)], ensure_ascii=False).encode()
    ).hexdigest()[:24]
    state = state_root / "contexts" / identity
    extraction = _extract(bundle, path, format)
    if extraction.get("scope") == "preview":
        raise SourceError("来源仅取得分享简介或预览卡片（scope=preview），未创建完整阅读稿请求；请补齐全文原件。")
    if not (extraction.get("text", "").strip() or extraction.get("segments")):
        raise SourceError("来源提取结果为空；未创建可交付文稿。")
    if imported_note is not None and imported_note.parent.resolve() == output.resolve():
        target_file = imported_note
    else:
        target_file = _resolve_output_filepath(output, extraction["title"], bundle)
    request = {
        "schema_version": 2,
        "source_id": bundle.source.cache_identity,
        "source_bundle": str(folder.resolve()),
        "source_fingerprint": fingerprint,
        "source_file": str(path),
        "source_format": format,
        "source_url": bundle.source.canonical_url,
        "source_sha256": file_sha256(path),
        "scope": extraction.get("scope", "unknown"),
        "extraction": str(state / "extraction.json"),
        "title": extraction["title"],
        "output": str(target_file),
        "submission_schema": ContextSubmission.model_json_schema(),
        "instructions": (
            "实读完整来源并核对可用范围。已有文章保留原文结构；视频/音频文稿补标点、断句、合段，"
            "保留完整含义、例子、条件、代码与链接，不摘要、不补造事实、不混合其他来源。"
            "正文使用自然段，不展示 seg/para 定位编号、HTML 证据锚点或时间轴。"
            "文件名与来源标题一致，正文标题沿用来源标题。来源地址、作者和平台由 CLI 写入笔记属性，"
            "供 Obsidian Bases 展示；不在正文末尾另加来源或处理过程说明。"
            "不确定或缺失内容在相应内容附近明确说明。完成审阅后才提交 reviewed_complete=true。"
        ),
    }
    use_reading_policy = policy == "reading" or (
        policy == "auto"
        and root is not None
        and (workspace.layout(root)["prompts"] / "资料/阅读稿.md").is_file()
    )
    if extraction["kind"] == "transcript":
        if use_reading_policy:
            request["transcript_policy"] = READING_POLICY
            request["instructions"] = READING_INSTRUCTIONS
        else:
            request["transcript_policy"] = POLICY
            request["formatting_source"] = str(state / "formatting-source.txt")
            request["instructions"] = TRANSCRIPT_INSTRUCTIONS
    state.mkdir(parents=True, exist_ok=True)
    with _bundle_lock(state):
        request_path = state / "context-request.json"
        previous = None
        if request_path.is_file():
            try:
                previous = json.loads(request_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise InputError("已有文稿请求无法读取，请先检查文件。") from exc
            if not isinstance(previous, dict):
                raise InputError("已有文稿请求格式无效，请先检查文件。")
        receipt_candidates = [folder / "context-receipt.json", state / "context-receipt.json"]
        receipt = next((r for r in receipt_candidates if r.is_file()), state / "context-receipt.json")
        if previous is not None and previous != request and receipt.exists():
            prompt_fields = {
                "instructions",
                "transcript_policy",
                "formatting_source",
                "submission_schema",
                "source_id",
                "scope",
            }
            same_request = {
                k: v for k, v in previous.items() if k not in prompt_fields
            } == {k: v for k, v in request.items() if k not in prompt_fields}
            if not same_request or extraction["kind"] != "transcript":
                raise InputError("来源或请求已变化，已有资料文稿未覆盖；请独立审阅后选择新的交付位置。")
            # 只更新同一来源、同一交付的字幕整理规则；已交付正文不随提示词升级改写。
            _, _, existing, _ = verified_context(receipt, repair=False)
            if existing != Path(request["output"]):
                raise InputError("旧文稿与当前请求不一致，未更新整理规则。")
        atomic_write(state / "extraction.json", json.dumps(extraction, ensure_ascii=False, indent=2) + "\n")
        if extraction["kind"] == "transcript" and not use_reading_policy:
            atomic_write(state / "formatting-source.txt", transcript_reference(extraction["segments"]))
        atomic_write(request_path, json.dumps(request, ensure_ascii=False, indent=2) + "\n")
    return CommandResult(
        ok=False,
        status="partial",
        code="waiting_context",
        exit_code=2,
        message="来源文件已采集并提取，等待 Agent 审阅、整理来源文稿。",
        data={
            "source_id": bundle.source.cache_identity,
            "source_bundle": str(folder),
            "source_file": str(path),
            "source_format": format,
            "scope": extraction.get("scope", "unknown"),
            "context_request": str(request_path),
            "extraction": request["extraction"],
            "context": request["output"],
            "source_fingerprint": fingerprint,
            **(
                {
                    "source_job_id": acquisition.data.get("job_id"),
                    "source_job_status": acquisition.data.get("job_status"),
                }
                if acquisition
                else {}
            ),
        },
    )


def write_context(request_path: Path, submission_path: Path, *, replace_reviewed: bool = False) -> CommandResult:
    from lorelab import workspace

    request_path = request_path.expanduser().absolute()
    state = request_path.parent
    root = workspace.resolve_workspace()
    with _bundle_lock(state):
        try:
            request = json.loads(request_path.read_text(encoding="utf-8"))
            submission = ContextSubmission.model_validate_json(submission_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, ValidationError) as exc:
            raise InputError("文稿请求或提交无效。") from exc
        if (
            not isinstance(request, dict)
            or request.get("schema_version") not in {1, 2}
            or any(
                not isinstance(request.get(key), str) or not request[key]
                for key in ("source_bundle", "source_fingerprint", "output")
            )
        ):
            raise InputError("文稿请求缺少有效的来源身份或输出路径。")
        folder = Path(request["source_bundle"]).resolve()
        bundle, source_path, format, fingerprint, legacy_fp = _source_descriptors(folder)
        valid_fps = {fingerprint, legacy_fp}
        if request["source_fingerprint"] not in valid_fps or submission.source_fingerprint not in valid_fps:
            raise InputError("来源文件或元数据已变化，未接收旧文稿。")
        if not submission.reviewed_complete:
            raise InputError("尚未确认完成全文审阅，未交付文稿。")
        raw_markdown = submission.reading_markdown or submission.context_markdown
        if not isinstance(raw_markdown, str) or not raw_markdown.strip():
            raise InputError("文稿提交内容不能为空。")
        text = raw_markdown.strip() + "\n"
        audit = None
        extraction = _extract(bundle, source_path, format) if request["schema_version"] == 2 else None
        if extraction and extraction.get("scope") == "preview":
            raise InputError("来源仅为分享简介或预览卡片（scope=preview），不能作为完整阅读稿交付。")
        transcript = extraction is not None and extraction["kind"] == "transcript"
        visible = strip_managed_summary(text).splitlines()
        for token in MarkdownIt().parse(strip_managed_summary(text)):
            if token.type in {"fence", "code_block"} and token.map:
                start, end = token.map
                visible[start:end] = [""] * (end - start)
        reading_text = "\n".join(visible)
        if not re.search(r"(?m)^# .+", reading_text) or len(text.splitlines()) < 3:
            raise InputError("文稿需要标题和正文。")
        if not transcript and re.search(
            r"\[(?:seg|para)-[A-Za-z0-9_-]+\]|<a\b[^>]*\bid=[\"\'](?:seg|para)-"
            r"|(?m:^#{1,6}\s+(?:seg|para)-)|\d{2}:\d{2}:\d{2}[,.]\d{3}\s*(?:-->|-)",
            reading_text,
        ):
            raise InputError("资料文稿不能包含定位编号或字幕时间轴。")
        if request["schema_version"] == 1 and bundle.source.canonical_url not in text:
            raise InputError("文稿缺少可追溯的来源链接。")
        target = Path(request["output"])
        expected_names = {"context.md"}
        existing_props: dict = {}
        existing_summary_block: str | None = None
        if target.is_file():
            try:
                existing_props, existing_summary_block, _ = split_note_parts(target.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, InputError):
                pass
        imported_pair = _resolve_imported_record(folder, root)
        imported_matches_unmodified = (
            imported_pair is not None
            and imported_pair[0].resolve() == target.resolve()
            and target.is_file()
            and file_sha256(target) == imported_pair[1].get("note_sha256")
        )
        if request["schema_version"] == 2:
            title = request.get("title")
            if not isinstance(title, str) or not title.strip():
                raise InputError("文稿请求缺少来源标题。")
            expected_names = {
                _filename(title),
                _filename(title, suffix_tag=f"{bundle.source.platform}-{bundle.source.storage_id}"),
            }
            heading = re.search(r"(?m)^# (.+)$", reading_text)
            if heading is None or heading[1] != title:
                raise InputError("文稿正文标题必须与来源标题一致。")
            if transcript:
                effective_policy = (
                    submission.transcript_policy
                    or (READING_POLICY if submission.reading_markdown else None)
                    or request.get("transcript_policy")
                    or POLICY
                )
                if effective_policy == READING_POLICY:
                    audit = check_transcript_reading(extraction["segments"], text)
                else:
                    audit = check_transcript(extraction["segments"], text)
            preserve_existing = replace_reviewed or imported_matches_unmodified
            text = _with_properties(
                text,
                title,
                bundle,
                existing_properties=existing_props if preserve_existing else None,
                existing_summary_block=existing_summary_block if preserve_existing else None,
            )
        if not target.is_absolute() or target.resolve() != target or target.name not in expected_names:
            raise InputError("文稿输出路径无效。")
        if target.is_relative_to(folder) or folder.is_relative_to(target.parent):
            raise InputError("资料文稿与来源控制包不能重叠。")
        content = text.encode("utf-8")
        replace = target.exists() and (not target.is_file() or target.read_bytes() != content)
        receipt_in_bundle = root is not None and folder.is_relative_to(root.resolve())
        primary_receipt = (folder / "context-receipt.json") if receipt_in_bundle else (state / "context-receipt.json")
        existing_receipt = (
            primary_receipt
            if primary_receipt.is_file()
            else (state / "context-receipt.json" if (state / "context-receipt.json").is_file() else primary_receipt)
        )
        if replace:
            if imported_matches_unmodified and not existing_receipt.is_file():
                # 首次对未人工改动的批量导入正文完成显式审阅，允许原位升格并签发正式回执。
                pass
            else:
                if not replace_reviewed:
                    raise InputError("已有文稿内容不同，未覆盖人工内容；需要单独审阅合并。")
                _, _, existing, receipt = verified_context(existing_receipt, repair=False)
                if existing != target or receipt["source_fingerprint"] not in valid_fps:
                    raise InputError("旧文稿与当前请求不一致，未替换。")
        target.parent.mkdir(parents=True, exist_ok=True)
        if replace:
            atomic_write(target, text)
        elif not target.exists():
            with target.open("xb") as stream:
                stream.write(content)
        receipt = {
            "schema_version": 1,
            "source_id": bundle.source.cache_identity,
            "source_bundle": str(folder),
            "source_file": str(source_path),
            "source_fingerprint": fingerprint,
            "context": str(target),
            "context_sha256": file_sha256(target),
            "body_sha256": compute_body_sha256(text),
            "summary_sha256": compute_summary_sha256(text),
            "reviewed_complete": True,
        }
        bundle_rel = _relpath_if_inside(folder, root)
        file_rel = _relpath_if_inside(source_path, root)
        ctx_rel = _relpath_if_inside(target, root)
        if bundle_rel:
            receipt["source_bundle_relpath"] = bundle_rel
        if file_rel:
            receipt["source_file_relpath"] = file_rel
        if ctx_rel:
            receipt["context_relpath"] = ctx_rel
        if audit is not None:
            receipt["transcript_fidelity"] = audit
        atomic_write(primary_receipt, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    # 检查是否有挂起待保存的总结（waiting_context 工作流自动接续）
    if root is not None:
        from .summary import apply_pending_summary_if_any

        apply_pending_summary_if_any(root, folder, primary_receipt, fingerprint, valid_fps)
    return CommandResult(
        ok=True,
        status="success",
        code="ok",
        exit_code=0,
        message="来源文稿已保存到资料目录；采集源文件保持不变。",
        data={"context": str(target), "receipt": str(primary_receipt), "source_bundle": str(folder)},
    )


def _locate_moved_note(root: Path, receipt: dict) -> Path | None:
    from lorelab import workspace

    materials = workspace.layout(root)["materials"]
    if not materials.is_dir():
        return None
    expected_sid = receipt.get("source_id")
    expected_body_sha = receipt.get("body_sha256")
    expected_file_sha = receipt.get("context_sha256")
    by_source_id: list[Path] = []
    by_hash: list[Path] = []
    for md in materials.rglob("*.md"):
        if md.is_symlink():
            continue
        try:
            raw = md.read_text(encoding="utf-8")
            props, _, _ = split_note_parts(raw)
        except (OSError, UnicodeError, InputError):
            continue
        if expected_sid and props.get("source_id") == expected_sid:
            by_source_id.append(md.resolve())
        elif (expected_body_sha and compute_body_sha256(raw) == expected_body_sha) or (
            expected_file_sha and file_sha256(md) == expected_file_sha
        ):
            by_hash.append(md.resolve())
    candidates = by_source_id if by_source_id else by_hash
    unique = list(dict.fromkeys(candidates))
    if len(unique) > 1:
        raise InputError("发现多份匹配同一来源标识的阅读稿候选，存在冲突，未自动修复。")
    return unique[0] if len(unique) == 1 else None


def _receipt_path(receipt: dict, key: str, root: Path | None) -> Path:
    """工作区移动后优先按相对路径定位，兼容早期回执和显式指定的外部路径。"""
    rel = receipt.get(f"{key}_relpath")
    if root is not None and isinstance(rel, str) and rel and not Path(rel).is_absolute():
        candidate = root / rel
        if candidate.resolve() == candidate and (candidate.is_dir() if key == "source_bundle" else candidate.is_file()):
            return candidate
    return Path(receipt[key])


def verified_context(receipt_path: Path, *, root: Path | None = None, repair: bool = True):
    """供知识与总结流程读取已审阅文稿；支持回执文件、来源包目录或阅读稿路径，分开校验原文与总结区。"""
    from lorelab import workspace

    if root is None:
        try:
            root = workspace.resolve_workspace()
        except (OSError, ValueError, WorkflowError):
            root = None
    else:
        root = Path(root).expanduser().resolve()
    receipt_path = Path(receipt_path).expanduser()
    requested_note = None
    if receipt_path.is_dir():
        receipt_path = receipt_path / "context-receipt.json"
        if not receipt_path.is_file():
            raise InputError("来源包缺少 context-receipt.json 审阅回执。")
    elif receipt_path.is_file() and receipt_path.suffix.lower() == ".md":
        requested_note = receipt_path.resolve()
        found = _find_receipt_for_note(requested_note, root)
        if found is None:
            raise InputError("找不到该阅读稿对应的审阅回执。")
        receipt_path = found
    try:
        original = receipt_path.read_bytes()
        receipt = json.loads(original)
        if not isinstance(receipt, dict):
            raise InputError("资料文稿回执格式无效。")
        folder = _receipt_path(receipt, "source_bundle", root)
        bundle, _, _, fingerprint, legacy_fp = _source_descriptors(folder)
        context = _receipt_path(receipt, "context", root)
        moved = None
        if not context.is_file() and root is not None:
            moved = _locate_moved_note(root, receipt)
            if moved is not None:
                context = moved
        if (
            receipt.get("schema_version") not in {1, 2}
            or receipt.get("reviewed_complete") is not True
            or receipt.get("source_fingerprint") not in {fingerprint, legacy_fp}
            or (requested_note is not None and context != requested_note)
            or not context.is_absolute()
            or context.is_symlink()
            or context.resolve() != context
            or not context.is_file()
        ):
            raise InputError("资料文稿、来源或审阅回执已变化。")
        current_file_sha = file_sha256(context)
        if current_file_sha != receipt.get("context_sha256"):
            expected_body_sha = receipt.get("body_sha256")
            if not expected_body_sha or compute_body_sha256(context.read_text(encoding="utf-8")) != expected_body_sha:
                raise InputError("资料文稿、来源或审阅回执已变化。")
        if moved is not None and repair:
            with _bundle_lock(receipt_path.parent):
                if receipt_path.read_bytes() != original or file_sha256(context) != current_file_sha:
                    raise InputError("阅读稿或回执在核验期间已变化，请重试。")
                receipt["context"] = str(context)
                receipt["context_relpath"] = str(context.relative_to(root))
                atomic_write(receipt_path, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        return folder, bundle, context, receipt
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise InputError("资料文稿回执无效或文件不可读。") from exc
