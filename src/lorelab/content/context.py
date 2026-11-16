"""[INPUT]: Soota 来源文件包和 Agent 实读后提交的来源文稿。
[OUTPUT]: 内部提取/证据、可恢复审阅请求和资料目录的 context.md。
[POS]: 单来源文件到可读文稿的边界；不综合其他来源、不修改历史原件。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from markdown_it import MarkdownIt
from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
from soota.artifacts.bundle import artifact_path, file_sha256, load_bundle, verify_artifacts
from soota.artifacts.models import BundleV3
from soota.errors import InputError, SourceError
from soota.models import CaptionPayload, CommandResult, TranscriptMode
from soota.storage.atomic import atomic_write
from soota.tasks.state import _bundle_lock


class ContextSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_fingerprint: str
    reviewed_complete: StrictBool
    context_markdown: str


def _source(folder: Path):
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
    descriptor = {
        "source": bundle.source.model_dump(mode="json"),
        "metadata": bundle.metadata,
        "path": str(path),
        "sha256": known.sha256,
        "format": format,
        "attributes": known.attributes,
    }
    # 任务状态可变，不属于正文；文稿请求绑定来源身份、元数据和实际来源字节。
    descriptor["metadata"] = {k: v for k, v in bundle.metadata.items() if k != "task"}
    fingerprint = hashlib.sha256(json.dumps(descriptor, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return bundle, path, format, fingerprint


def _extract(bundle, path: Path, format: str) -> dict:
    # 格式提取在 LoreLab 发起；复用独立字幕格式库，Soota source 不调用它。
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeError as exc:
        raise SourceError("该来源需要专用文档或音视频提取器；未将二进制文件冒充正文。") from exc
    title = bundle.metadata.get("title") or bundle.source.id
    if format in {"md", "markdown", "txt", "text"}:
        return {"kind": "article", "title": title, "text": text, "scope": "unknown"}
    if format in {"html", "wechat-html"}:
        if bundle.source.platform == "wechat_mp":
            from soota.content.wechat import parse_article

            article = parse_article(text, bundle.source.canonical_url)
            return {"kind": "article", "title": article.title or title, "text": article.body, "scope": "unknown"}
        from bs4 import BeautifulSoup
        from markdownify import markdownify

        page = BeautifulSoup(text, "html.parser")
        for element in page.select("script, style, nav, footer, header"):
            element.decompose()
        body = page.find("article") or page.find("main") or page.body
        if body is None:
            raise SourceError("HTML 没有可提取的正文；不能把页面元数据当作完整文章。")
        return {
            "kind": "article",
            "title": page.title.get_text(strip=True) if page.title else title,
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
        "scope": "unknown",
        "segments": [s.model_dump(mode="json") for s in segments],
    }


def prepare_context(settings, input: str, *, output: Path | None = None, provider: str = "auto", max_cost=0):
    from soota.tasks.entry import ingest

    from lorelab import workspace

    candidate = Path(input).expanduser()
    folder = candidate.parent if candidate.name == "manifest.json" else candidate
    acquisition = None
    if not (folder.is_dir() and (folder / "manifest.json").is_file()):
        acquisition = ingest(
            settings,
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
        folder = Path(acquisition.data["manifest"]).parent
    bundle, path, format, fingerprint = _source(folder)
    if output is None:
        if not isinstance(bundle, BundleV3):
            raise InputError("请用 --output 指定资料文稿目录；不猜测或覆盖来源文件目录。")
        output = bundle.raw_root
    output = output.expanduser().absolute()
    if output.resolve() != output or output.is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(output):
        raise InputError("资料文稿目录必须与来源控制包分离，且不能经过符号链接。")
    root = workspace.resolve_workspace()
    state_root = workspace.layout(root)["state"] if root else settings.data_dir
    identity = hashlib.sha256(
        json.dumps([str(folder.resolve()), str(output)], ensure_ascii=False).encode()
    ).hexdigest()[:24]
    state = state_root / "contexts" / identity
    extraction = _extract(bundle, path, format)
    if not (extraction.get("text", "").strip() or extraction.get("segments")):
        raise SourceError("来源提取结果为空；未创建可交付文稿。")
    request = {
        "schema_version": 1,
        "source_bundle": str(folder.resolve()),
        "source_fingerprint": fingerprint,
        "source_file": str(path),
        "source_format": format,
        "source_url": bundle.source.canonical_url,
        "source_sha256": file_sha256(path),
        "extraction": str(state / "extraction.json"),
        "output": str(output / "context.md"),
        "submission_schema": ContextSubmission.model_json_schema(),
        "instructions": (
            "实读完整来源并核对可用范围。已有文章保留原文结构；视频/音频文稿补标点、断句、合段，"
            "保留完整含义、例子、条件、代码与链接，不摘要、不补造事实、不混合其他来源。"
            "正文使用自然段，不展示 seg/para 定位编号、HTML 证据锚点或时间轴。"
            "保留标题与来源链接；不确定或缺失内容明确说明。完成审阅后才提交 reviewed_complete=true。"
        ),
    }
    state.mkdir(parents=True, exist_ok=True)
    with _bundle_lock(state):
        request_path = state / "context-request.json"
        previous = json.loads(request_path.read_text()) if request_path.is_file() else None
        receipt = state / "context-receipt.json"
        if previous and previous != request and receipt.exists():
            raise InputError("来源或请求已变化，已有资料文稿未覆盖；请独立审阅后选择新的交付位置。")
        atomic_write(state / "extraction.json", json.dumps(extraction, ensure_ascii=False, indent=2) + "\n")
        atomic_write(request_path, json.dumps(request, ensure_ascii=False, indent=2) + "\n")
    return CommandResult(
        ok=False,
        status="partial",
        code="waiting_context",
        exit_code=2,
        message="来源文件已采集并提取，等待 Agent 审阅、整理来源文稿。",
        data={
            "source_bundle": str(folder),
            "source_file": str(path),
            "source_format": format,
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


def write_context(request_path: Path, submission_path: Path) -> CommandResult:
    request_path = request_path.expanduser().absolute()
    state = request_path.parent
    with _bundle_lock(state):
        try:
            request = json.loads(request_path.read_text(encoding="utf-8"))
            submission = ContextSubmission.model_validate_json(submission_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, ValidationError) as exc:
            raise InputError("文稿请求或提交无效。") from exc
        if (
            not isinstance(request, dict)
            or request.get("schema_version") != 1
            or any(
                not isinstance(request.get(key), str) or not request[key]
                for key in ("source_bundle", "source_fingerprint", "output")
            )
        ):
            raise InputError("文稿请求缺少有效的来源身份或输出路径。")
        bundle, source_path, _, fingerprint = _source(Path(request["source_bundle"]))
        if fingerprint != request["source_fingerprint"] or fingerprint != submission.source_fingerprint:
            raise InputError("来源文件或元数据已变化，未接收旧文稿。")
        if not submission.reviewed_complete:
            raise InputError("尚未确认完成全文审阅，未交付文稿。")
        text = submission.context_markdown.strip() + "\n"
        visible = text.splitlines()
        for token in MarkdownIt().parse(text):
            if token.type in {"fence", "code_block"} and token.map:
                start, end = token.map
                visible[start:end] = [""] * (end - start)
        reading_text = "\n".join(visible)
        if not re.search(r"(?m)^# .+", reading_text) or len(text.splitlines()) < 3:
            raise InputError("文稿需要标题和正文。")
        if re.search(
            r"\[(?:seg|para)-[A-Za-z0-9_-]+\]|<a\b[^>]*\bid=[\"\'](?:seg|para)-"
            r"|(?m:^#{1,6}\s+(?:seg|para)-)|\d{2}:\d{2}:\d{2}[,.]\d{3}\s*(?:-->|-)",
            reading_text,
        ):
            raise InputError("资料文稿不能包含定位编号或字幕时间轴。")
        if bundle.source.canonical_url not in text:
            raise InputError("文稿缺少可追溯的来源链接。")
        target = Path(request["output"])
        if not target.is_absolute() or target.resolve() != target or target.name != "context.md":
            raise InputError("文稿输出路径无效。")
        folder = Path(request["source_bundle"]).resolve()
        if target.is_relative_to(folder) or folder.is_relative_to(target.parent):
            raise InputError("资料文稿与来源控制包不能重叠。")
        content = text.encode("utf-8")
        if target.exists() and (not target.is_file() or target.read_bytes() != content):
            raise InputError("已有文稿内容不同，未覆盖人工内容；需要单独审阅合并。")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            with target.open("xb") as stream:
                stream.write(content)
        receipt = {
            "schema_version": 1,
            "source_bundle": str(folder),
            "source_file": str(source_path),
            "source_fingerprint": fingerprint,
            "context": str(target),
            "context_sha256": file_sha256(target),
            "reviewed_complete": True,
        }
        atomic_write(state / "context-receipt.json", json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    return CommandResult(
        ok=True,
        status="success",
        code="ok",
        exit_code=0,
        message="来源文稿已保存到资料目录；采集源文件保持不变。",
        data={"context": str(target), "receipt": str(state / "context-receipt.json"), "source_bundle": str(folder)},
    )


def verified_context(receipt_path: Path):
    """供知识流程读取已审阅文稿；原来源、回执与文稿字节一并冻结。"""
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        folder = Path(receipt["source_bundle"])
        bundle, _, _, fingerprint = _source(folder)
        context = Path(receipt["context"])
        if (
            receipt.get("schema_version") != 1
            or receipt.get("reviewed_complete") is not True
            or fingerprint != receipt["source_fingerprint"]
            or not context.is_absolute()
            or context.resolve() != context
            or file_sha256(context) != receipt["context_sha256"]
        ):
            raise InputError("资料文稿、来源或审阅回执已变化。")
        return folder, bundle, context, receipt
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise InputError("资料文稿回执无效或文件不可读。") from exc
