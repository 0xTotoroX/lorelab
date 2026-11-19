"""[INPUT]: 来源文件包、工作区《选用》与《总结》模板、Agent 实读后提交的单篇总结。
[OUTPUT]: 单篇总结提取请求、模板分流结构核验、聊天交付或同篇折叠写入、两张跨篇分类汇总表。
[POS]: 单来源按需总结边界；默认聊天不写盘，显式保存时与阅读正文分开校验并保护人工修改。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
from soota.artifacts.bundle import file_sha256
from soota.errors import InputError, SourceError
from soota.models import CommandResult
from soota.storage.atomic import atomic_write
from soota.tasks.state import _bundle_lock

from .context import (
    _extract,
    _filename,
    _find_receipt_for_note,
    _relpath_if_inside,
    _resolve_output_filepath,
    _source_descriptors,
    compose_note,
    compute_body_sha256,
    compute_summary_sha256,
    prepare_context,
    resolve_materials_dir,
    resolve_source_folder,
    split_note_parts,
    verified_context,
)
from .fidelity import SUMMARY_BLOCK_RE

DEFAULT_TEMPLATE_FALLBACK = """# 单篇内容总结
按来源原标题 → 一两句概览 → 有意义的分段小标题与段内细节组织。
文末可选栏目按顺序判断：1. 金句；2. 可复用知识（类别｜适用情境｜做法或判断依据）；3. 专有名词（类别｜名词与释义，第二列统一写作 **名词**：本篇释义）。
"""

GEMINI_TEMPLATE_FALLBACK = """# Gemini 侧栏总结
#1. 核心洞察（关键结论、可复用知识、金句）
#2. 结构化提纲
#3. 详细摘要
#4. 术语词典
"""

END_SECTION_ORDER = ("金句", "可复用知识", "专有名词")
END_HEADING_RE = re.compile(
    r"^#{2,4}\s*(?:[一二三四五六七八九十\d]+[、.\s]*)?(金句|可复用知识|专有名词)\s*$"
)
TIMESTAMP_LOCATOR_RE = re.compile(r"\[(\d{1,2}:\d{2}:\d{2})\]")
TIMESTAMP_RANGE_RE = re.compile(
    r"\[\d{1,2}:\d{2}(?::\d{2})?\]\s*(?:-->|-|~|—|–|至|到)\s*\[\d{1,2}:\d{2}(?::\d{2})?\]"
)
ESCAPED_TIMESTAMP_RE = re.compile(r"\\\[\d{1,2}:\d{2}(?::\d{2})?\\\]")
GLOSSARY_CELL_RE = re.compile(r"^\*\*([^*]+)\*\*：(.+)$")


class SummarySubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_fingerprint: str
    reviewed_complete: StrictBool
    summary_markdown: str
    template: str | None = None
    locate: bool | None = None
    context_markdown: str | None = None
    reading_markdown: str | None = None


def resolve_summary_template(root: Path | None, template: str = "default") -> tuple[str, str, str, str | None]:
    """返回 (template_key, template_text, template_sha256, template_path_str)。"""
    from lorelab import workspace

    norm = template.strip().lower()
    if norm in {"default", "总结", "单篇内容总结"}:
        key = "default"
        rel_candidates = ["资料/总结/总结.md", "总结.md"]
    elif norm in {"gemini", "gemini原版", "总结（gemini原版）"}:
        key = "gemini"
        rel_candidates = ["资料/总结/总结（Gemini原版）.md"]
    else:
        key = template.strip()
        rel_candidates = [key, f"资料/总结/{key}", f"资料/总结/{key}.md"]

    template_path: Path | None = None
    if root is not None:
        prompts_dir = workspace.layout(root)["prompts"]
        for rel in rel_candidates:
            candidate = (prompts_dir / rel).resolve()
            if not candidate.is_relative_to(prompts_dir.resolve()):
                raise InputError("模板路径不能越出工作区提示词目录。")
            if candidate.is_file() and not candidate.is_symlink():
                template_path = candidate
                break

    if template_path is not None:
        text = template_path.read_text(encoding="utf-8")
        shared_parts = [text]
        for shared_rel in ("选用.md", "资料/来源取文.md"):
            shared_file = workspace.layout(root)["prompts"] / shared_rel
            if shared_file.is_file() and not shared_file.is_symlink():
                shared_parts.append(shared_file.read_text(encoding="utf-8"))
        sha = hashlib.sha256("\n---\n".join(shared_parts).encode("utf-8")).hexdigest()
        return key, text, sha, str(template_path)

    if key == "default":
        text = DEFAULT_TEMPLATE_FALLBACK
    elif key == "gemini":
        text = GEMINI_TEMPLATE_FALLBACK
    else:
        raise InputError(f"找不到指定的总结模板：{template}")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return key, text, sha, None


def _parse_markdown_table(lines: list[str]) -> tuple[list[str], list[list[str]]]:
    table_lines = [line.strip() for line in lines if line.strip().startswith("|") and line.strip().endswith("|")]
    if len(table_lines) < 2:
        return [], []
    headers = [cell.strip() for cell in table_lines[0].strip("|").split("|")]
    sep_cells = [cell.strip() for cell in table_lines[1].strip("|").split("|")]
    if len(sep_cells) != len(headers) or not all(re.fullmatch(r":?-{2,}:?", c) for c in sep_cells):
        return [], []
    rows: list[list[str]] = []
    for raw_row in table_lines[2:]:
        cells = [cell.strip() for cell in raw_row.strip("|").split("|")]
        if len(cells) != len(headers):
            raise InputError(f"总结表格列数与表头不一致：{raw_row}")
        rows.append(cells)
    return headers, rows


def validate_summary_markdown(
    markdown: str,
    *,
    title: str,
    template: str = "default",
    locate: bool = False,
) -> dict:
    """按模板分流校验单篇总结结构，返回解析出的结构化条目（金句、可复用知识、专有名词）。"""
    text = markdown.strip()
    if not text:
        raise InputError("总结内容不能为空。")
    if re.search(r"\[(?:seg|para)-[A-Za-z0-9_-]+\]|<a\b[^>]*\bid=[\"\'](?:seg|para)-", text):
        raise InputError("总结不能包含内部定位编号 [seg-...] 或 [para-...]。")
    if ESCAPED_TIMESTAMP_RE.search(text) or TIMESTAMP_RANGE_RE.search(text):
        raise InputError("定位时间戳须为单个 [HH:MM:SS]，禁止输出起止时间范围或转义反斜杠。")
    if not locate and TIMESTAMP_LOCATOR_RE.search(text):
        raise InputError("未开启定位（--locate）时，总结不得包含回查时间戳 [HH:MM:SS]。")

    if template == "gemini":
        required_markers = ("核心洞察", "结构化提纲", "详细摘要", "术语词典")
        positions = []
        for marker in required_markers:
            match = re.search(rf"(?m)^(?:#+\s*\d*\.?\s*|\*\*\d*\.?\s*){re.escape(marker)}", text)
            if match is None:
                raise InputError(f"Gemini 原版总结缺少必需章节：{marker}")
            positions.append(match.start())
        if positions != sorted(positions):
            raise InputError("Gemini 原版总结章节顺序必须为：核心洞察 → 结构化提纲 → 详细摘要 → 术语词典。")
        return {
            "template": "gemini",
            "quotes": [],
            "reusable_knowledge": [],
            "glossary_terms": [],
        }

    # 默认《总结》模板校验
    lines = text.splitlines()
    idx = 0
    while idx < len(lines) and not lines[idx].strip():
        idx += 1
    if idx < len(lines) and lines[idx].startswith("# "):
        h1_title = lines[idx][2:].strip()
        if h1_title != title:
            raise InputError(f"总结首行标题（{h1_title}）必须与来源原标题（{title}）一致。")
        idx += 1

    # 检查概览段（第一个二级标题前须有一两句概览，或短文只有一段）
    overview_lines: list[str] = []
    while idx < len(lines) and not re.match(r"^#{2,6}\s+", lines[idx].strip()):
        if lines[idx].strip():
            overview_lines.append(lines[idx].strip())
        idx += 1
    if not overview_lines:
        raise InputError("默认总结在原标题后、分段小标题前必须有一两句概览。")

    # 解析文末三个可选栏目
    sections: list[tuple[str, list[str]]] = []
    current_name: str | None = None
    current_buf: list[str] = []
    for line in lines[idx:]:
        m = END_HEADING_RE.match(line.strip())
        if m:
            if current_name is not None:
                sections.append((current_name, current_buf))
            current_name = m.group(1)
            current_buf = []
        elif current_name is not None:
            if re.match(r"^#{2,4}\s+", line.strip()):
                raise InputError(f"文末可选栏目『{current_name}』之后不能再出现其他普通正文小标题：{line.strip()}")
            current_buf.append(line)
    if current_name is not None:
        sections.append((current_name, current_buf))

    seen_names = [name for name, _ in sections]
    if len(seen_names) != len(set(seen_names)):
        raise InputError("文末可选栏目不能重复出现。")
    order_indices = [END_SECTION_ORDER.index(name) for name in seen_names]
    if order_indices != sorted(order_indices):
        raise InputError("文末可选栏目顺序必须为：金句 → 可复用知识 → 专有名词。")

    quotes: list[str] = []
    reusable_rows: list[dict] = []
    glossary_rows: list[dict] = []

    for name, body_lines in sections:
        non_empty = [ln.strip() for ln in body_lines if ln.strip()]
        if not non_empty or all(ln in {"无", "略", "（无）", "（略）", "-", "暂无"} for ln in non_empty):
            raise InputError(f"可选栏目『{name}』无实质内容时应直接省去整栏，不得留空或写“无/略”。")
        if name == "金句":
            quotes = [re.sub(r"^[-*>+\d.)\s]+", "", ln).strip() for ln in non_empty if ln.strip()]
        elif name == "可复用知识":
            headers, rows = _parse_markdown_table(non_empty)
            if headers != ["类别", "适用情境", "做法或判断依据"] or not rows:
                raise InputError("『可复用知识』必须使用「类别｜适用情境｜做法或判断依据」三列表且包含有效条目。")
            for cat, scenario, practice in rows:
                if not (cat and scenario and practice):
                    raise InputError("『可复用知识』表格单元格不能为空。")
                reusable_rows.append({"category": cat, "scenario": scenario, "practice": practice})
        elif name == "专有名词":
            headers, rows = _parse_markdown_table(non_empty)
            if headers != ["类别", "名词与释义"] or not rows:
                raise InputError("『专有名词』必须使用「类别｜名词与释义」两列表且包含有效条目。")
            for cat, term_def in rows:
                m_cell = GLOSSARY_CELL_RE.match(term_def)
                if not cat or not m_cell or not m_cell.group(1).strip() or not m_cell.group(2).strip():
                    raise InputError(
                        f"『专有名词』第二列必须严格写作『**名词**：本篇释义』（使用中文全角冒号）：{term_def}"
                    )
                glossary_rows.append(
                    {
                        "category": cat,
                        "term": m_cell.group(1).strip(),
                        "definition": m_cell.group(2).strip(),
                        "cell": term_def,
                    }
                )

    return {
        "template": "default",
        "quotes": quotes,
        "reusable_knowledge": reusable_rows,
        "glossary_terms": glossary_rows,
    }


def format_managed_summary_block(
    summary_markdown: str,
    *,
    title: str,
    template: str,
    template_sha256: str,
    source_fingerprint: str,
    locate: bool,
) -> str:
    lines = summary_markdown.strip().splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and lines[0].startswith("# ") and lines[0][2:].strip() == title:
        lines.pop(0)
        while lines and not lines[0].strip():
            lines.pop(0)
    meta = json.dumps(
        {
            "template": template,
            "template_sha256": template_sha256,
            "source_fingerprint": source_fingerprint,
            "locate": locate,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    label = "单篇总结" if template == "default" else f"单篇总结（{template}）"
    callout_lines = [f"<!-- lorelab:summary:start {meta} -->", f"> [!summary]- {label}"]
    for line in lines:
        callout_lines.append(f"> {line}" if line.strip() else ">")
    callout_lines.append("<!-- lorelab:summary:end -->")
    return "\n".join(callout_lines) + "\n"


def extract_managed_summary(note_text: str) -> tuple[dict | None, str | None]:
    """从阅读稿提取已保存的受管总结元数据与去除 `> ` 后的内部 Markdown。"""
    match = SUMMARY_BLOCK_RE.search(note_text)
    if not match:
        return None, None
    block = match.group(0).strip()
    lines = block.splitlines()
    header_match = re.match(r"^<!--\s*lorelab:summary:start\s+(\{.*?\})\s*-->$", lines[0].strip())
    meta = {}
    if header_match:
        try:
            meta = json.loads(header_match.group(1))
        except ValueError:
            meta = {}
    inner_lines: list[str] = []
    for line in lines[1:-1]:
        stripped = line.lstrip()
        if stripped.startswith("> [!summary]"):
            continue
        if stripped.startswith("> "):
            inner_lines.append(stripped[2:])
        elif stripped == ">":
            inner_lines.append("")
        else:
            inner_lines.append(line)
    return meta, "\n".join(inner_lines).strip()


def _existing_receipt_for_folder(folder: Path, root: Path | None) -> Path | None:
    if (folder / "context-receipt.json").is_file():
        return folder / "context-receipt.json"
    if root is not None:
        contexts_dir = root / ".lorelab/state/contexts"
        if contexts_dir.is_dir():
            for rpath in contexts_dir.rglob("context-receipt.json"):
                try:
                    data = json.loads(rpath.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if Path(data.get("source_bundle", "")).resolve() == folder.resolve():
                    return rpath
    return None


def prepare_summary(
    settings,
    input: str,
    *,
    template: str = "default",
    locate: bool = False,
    save: bool = False,
    provider: str = "auto",
    max_cost: float = 0,
) -> CommandResult:
    from soota.config import StorageConfig
    from soota.models import TranscriptMode
    from soota.tasks.entry import ingest

    from lorelab import workspace

    root = workspace.resolve_workspace()
    folder = resolve_source_folder(input, root)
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
        if (
            root is not None
            and folder.parent.name == "source-files"
            and folder.parent.parent == workspace.layout(root)["source"].resolve()
        ):
            target_folder = workspace.layout(root)["source"].resolve() / folder.relative_to(folder.parent)
            if not target_folder.exists():
                target_folder.parent.mkdir(parents=True, exist_ok=True)
                folder.rename(target_folder)
                folder = target_folder

    bundle, source_path, format, fingerprint, legacy_fp = _source_descriptors(folder)
    extraction = _extract(bundle, source_path, format)
    if extraction.get("scope") == "preview":
        raise SourceError("来源仅取得分享简介或预览卡片（scope=preview），未创建全文总结请求；请补齐全文原件。")
    if not (extraction.get("text", "").strip() or extraction.get("segments")):
        raise SourceError("来源提取结果为空；未创建总结请求。")

    template_key, template_text, template_sha, template_path = resolve_summary_template(root, template)
    receipt_path = _existing_receipt_for_folder(folder, root)
    context_note: Path | None = None
    reusable_summary: str | None = None
    if receipt_path is not None:
        try:
            _, _, context_note, _ = verified_context(receipt_path)
            meta, inner = extract_managed_summary(context_note.read_text(encoding="utf-8"))
            if (
                meta
                and inner
                and meta.get("template") == template_key
                and meta.get("template_sha256") == template_sha
                and meta.get("source_fingerprint") in {fingerprint, legacy_fp}
                and bool(meta.get("locate", False)) == bool(locate)
            ):
                reusable_summary = f"# {extraction['title']}\n\n{inner}\n"
        except InputError:
            context_note = None
    if context_note is None and root is not None:
        out_dir = resolve_materials_dir(root, bundle)
        context_note = _resolve_output_filepath(out_dir, extraction["title"], bundle)

    state_root = workspace.layout(root)["state"] if root else settings.data_dir
    identity = hashlib.sha256(
        json.dumps([str(folder.resolve()), template_key, bool(locate)], ensure_ascii=False).encode()
    ).hexdigest()[:24]
    state = state_root / "summaries" / identity
    state.mkdir(parents=True, exist_ok=True)
    request_path = state / "summary-request.json"
    request = {
        "schema_version": 1,
        "source_id": bundle.source.cache_identity,
        "source_bundle": str(folder.resolve()),
        "source_fingerprint": fingerprint,
        "source_file": str(source_path),
        "source_format": format,
        "source_url": bundle.source.canonical_url,
        "title": extraction["title"],
        "scope": extraction.get("scope", "full"),
        "template": template_key,
        "template_sha256": template_sha,
        "template_path": template_path,
        "template_instructions": template_text,
        "locate": bool(locate),
        "save": bool(save),
        "context_note": str(context_note) if context_note else None,
        "context_ready": bool(context_note and context_note.is_file() and receipt_path is not None),
        "extraction": str(state / "extraction.json"),
        "submission_schema": SummarySubmission.model_json_schema(),
    }
    with _bundle_lock(state):
        atomic_write(state / "extraction.json", json.dumps(extraction, ensure_ascii=False, indent=2) + "\n")
        atomic_write(request_path, json.dumps(request, ensure_ascii=False, indent=2) + "\n")

    return CommandResult(
        ok=False,
        status="partial",
        code="waiting_summary",
        exit_code=2,
        message="来源已提取并绑定总结模板，等待 Agent 实读全文并提交单篇总结。",
        data={
            "source_id": bundle.source.cache_identity,
            "source_bundle": str(folder),
            "source_file": str(source_path),
            "source_fingerprint": fingerprint,
            "title": extraction["title"],
            "template": template_key,
            "template_sha256": template_sha,
            "locate": bool(locate),
            "save": bool(save),
            "context_note": str(context_note) if context_note else None,
            "context_ready": request["context_ready"],
            "reusable_summary": reusable_summary,
            "summary_request": str(request_path),
            "extraction": str(state / "extraction.json"),
        },
    )


def _fold_summary_into_note(
    *,
    root: Path | None,
    folder: Path,
    note_path: Path,
    receipt_path: Path,
    title: str,
    summary_markdown: str,
    template: str,
    template_sha256: str,
    fingerprint: str,
    valid_fps: set[str],
    locate: bool,
    force_replace_summary: bool,
) -> dict:
    _, _, verified_note, receipt = verified_context(receipt_path)
    if verified_note.resolve() != note_path.resolve():
        note_path = verified_note
    raw_note = note_path.read_text(encoding="utf-8")
    props, existing_summary_block, pure_body = split_note_parts(raw_note)
    current_sum_sha = compute_summary_sha256(raw_note)
    recorded_sum_sha = receipt.get("summary_sha256")
    if existing_summary_block is not None and current_sum_sha != recorded_sum_sha:
        if not force_replace_summary:
            raise InputError("阅读稿中的总结区存在未登记的人工修改，未覆盖；请先审阅冲突或显式使用 --force-replace-summary。")
        # 强制重写也不丢弃人工编辑过的旧总结块：将其转为普通历史备份折叠块保留在正文中
        _, old_inner = extract_managed_summary(raw_note)
        backup_lines = ["> [!note]- 历史人工修订总结备份"]
        for ln in (old_inner or existing_summary_block).splitlines():
            backup_lines.append(f"> {ln}" if ln.strip() else ">")
        backup_callout = "\n".join(backup_lines)
        body_lines = pure_body.strip().splitlines()
        if body_lines and body_lines[0].startswith("# "):
            h1 = body_lines[0]
            rest = "\n".join(body_lines[1:]).lstrip("\r\n")
            pure_body = f"{h1}\n\n{backup_callout}\n\n{rest}\n"

    new_summary_block = format_managed_summary_block(
        summary_markdown,
        title=title,
        template=template,
        template_sha256=template_sha256,
        source_fingerprint=fingerprint,
        locate=locate,
    )
    updated_note = compose_note(props, pure_body, new_summary_block)
    atomic_write(note_path, updated_note)

    receipt["source_fingerprint"] = fingerprint
    receipt["context"] = str(note_path)
    ctx_rel = _relpath_if_inside(note_path, root)
    if ctx_rel:
        receipt["context_relpath"] = ctx_rel
    receipt["context_sha256"] = file_sha256(note_path)
    receipt["body_sha256"] = compute_body_sha256(updated_note)
    receipt["summary_sha256"] = compute_summary_sha256(updated_note)
    receipt["summary_meta"] = {
        "template": template,
        "template_sha256": template_sha256,
        "source_fingerprint": fingerprint,
        "locate": locate,
    }
    target_receipt = (
        folder / "context-receipt.json"
        if root is not None and folder.is_relative_to(root.resolve())
        else receipt_path
    )
    atomic_write(target_receipt, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    index_path = None
    if root is not None:
        idx_res = rebuild_summary_index(root)
        index_path = idx_res.get("summary_index")
    return {
        "context": str(note_path),
        "receipt": str(target_receipt),
        "summary_sha256": receipt["summary_sha256"],
        "body_sha256": receipt["body_sha256"],
        "summary_index": index_path,
    }


def apply_pending_summary_if_any(
    root: Path,
    folder: Path,
    note_path: Path,
    receipt_path: Path,
    fingerprint: str,
) -> None:
    from lorelab import workspace

    summaries_root = workspace.layout(root)["state"] / "summaries"
    if not summaries_root.is_dir():
        return
    for pending_file in summaries_root.rglob("pending-summary.json"):
        try:
            pending = json.loads(pending_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if Path(pending.get("source_bundle", "")).resolve() != folder.resolve():
            continue
        _fold_summary_into_note(
            root=root,
            folder=folder,
            note_path=note_path,
            receipt_path=receipt_path,
            title=pending["title"],
            summary_markdown=pending["summary_markdown"],
            template=pending["template"],
            template_sha256=pending["template_sha256"],
            fingerprint=fingerprint,
            valid_fps={fingerprint, pending.get("source_fingerprint", fingerprint)},
            locate=bool(pending.get("locate", False)),
            force_replace_summary=bool(pending.get("force_replace_summary", False)),
        )
        pending_file.unlink(missing_ok=True)


def write_summary(
    request_path: Path,
    submission_path: Path,
    *,
    save: bool | None = None,
    force_replace_summary: bool = False,
) -> CommandResult:
    from soota.config import load_settings

    from lorelab import workspace

    request_path = request_path.expanduser().absolute()
    state = request_path.parent
    root = workspace.resolve_workspace()
    with _bundle_lock(state):
        try:
            request = json.loads(request_path.read_text(encoding="utf-8"))
            submission = SummarySubmission.model_validate_json(submission_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, ValidationError) as exc:
            raise InputError("总结请求或提交格式无效。") from exc
        folder = Path(request["source_bundle"]).resolve()
        bundle, source_path, format, fingerprint, legacy_fp = _source_descriptors(folder)
        valid_fps = {fingerprint, legacy_fp}
        if request.get("source_fingerprint") not in valid_fps or submission.source_fingerprint not in valid_fps:
            raise InputError("来源文件或元数据已变化，未接收旧总结。")
        if not submission.reviewed_complete:
            raise InputError("尚未确认读完全篇来源，未交付总结。")
        extraction = _extract(bundle, source_path, format)
        if extraction.get("scope") == "preview":
            raise InputError("来源仅为分享简介或预览卡片（scope=preview），不能作为完整单篇总结交付。")

        template_key = submission.template or request.get("template", "default")
        locate = submission.locate if submission.locate is not None else bool(request.get("locate", False))
        should_save = save if save is not None else bool(request.get("save", False))
        title = request["title"]
        parsed = validate_summary_markdown(
            submission.summary_markdown,
            title=title,
            template=template_key,
            locate=locate,
        )
        normalized_summary = submission.summary_markdown.strip()
        if template_key == "default" and not normalized_summary.startswith("# "):
            normalized_summary = f"# {title}\n\n{normalized_summary}"
        normalized_summary += "\n"

        if not should_save:
            return CommandResult(
                ok=True,
                status="success",
                code="ok",
                exit_code=0,
                message="单篇总结已校验通过（聊天交付，未写盘、未建永久索引）。",
                data={
                    "delivery": "chat",
                    "source_id": bundle.source.cache_identity,
                    "source_bundle": str(folder),
                    "title": title,
                    "template": template_key,
                    "locate": locate,
                    "summary_markdown": normalized_summary,
                    "parsed": parsed,
                },
            )

        # 显式要求保存（--save）：检查对应阅读稿是否已建立
        receipt_path = _existing_receipt_for_folder(folder, root)
        note_candidate = Path(request["context_note"]) if request.get("context_note") else None
        if receipt_path is None and note_candidate and note_candidate.is_file():
            receipt_path = _find_receipt_for_note(note_candidate, root)

        # 若阅读稿尚未建立，检查提交中是否附带了完整阅读稿，否则返回 waiting_context 待写状态并暂存总结
        if receipt_path is None or not (note_candidate and note_candidate.is_file()):
            inline_context = submission.reading_markdown or submission.context_markdown
            if inline_context and inline_context.strip():
                settings = load_settings()
                prep_ctx = prepare_context(
                    settings,
                    str(folder),
                    output=note_candidate.parent if note_candidate else None,
                )
                ctx_req_path = Path(prep_ctx.data["context_request"])
                ctx_sub_path = state / "auto-context-submission.json"
                atomic_write(
                    ctx_sub_path,
                    json.dumps(
                        {
                            "source_fingerprint": prep_ctx.data["source_fingerprint"],
                            "reviewed_complete": True,
                            "context_markdown": inline_context,
                        },
                        ensure_ascii=False,
                    )
                    + "\n",
                )
                from .context import write_context

                ctx_done = write_context(ctx_req_path, ctx_sub_path)
                receipt_path = Path(ctx_done.data["receipt"])
                note_candidate = Path(ctx_done.data["context"])
            else:
                settings = load_settings()
                prep_ctx = prepare_context(
                    settings,
                    str(folder),
                    output=note_candidate.parent if note_candidate else None,
                )
                pending_path = state / "pending-summary.json"
                atomic_write(
                    pending_path,
                    json.dumps(
                        {
                            "source_bundle": str(folder),
                            "source_fingerprint": fingerprint,
                            "title": title,
                            "template": template_key,
                            "template_sha256": request["template_sha256"],
                            "locate": locate,
                            "force_replace_summary": force_replace_summary,
                            "summary_markdown": normalized_summary,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                )
                return CommandResult(
                    ok=False,
                    status="partial",
                    code="waiting_context",
                    exit_code=2,
                    message="总结已校验并暂存；对应完整阅读稿尚未建立，请先按 context_request 交付阅读稿，完成后自动折叠写入总结。",
                    data={
                        "delivery": "pending_context",
                        "source_id": bundle.source.cache_identity,
                        "source_bundle": str(folder),
                        "context_request": prep_ctx.data["context_request"],
                        "context": prep_ctx.data["context"],
                        "pending_summary": str(pending_path),
                        "summary_markdown": normalized_summary,
                    },
                )

        saved_info = _fold_summary_into_note(
            root=root,
            folder=folder,
            note_path=note_candidate,
            receipt_path=receipt_path,
            title=title,
            summary_markdown=normalized_summary,
            template=template_key,
            template_sha256=request["template_sha256"],
            fingerprint=fingerprint,
            valid_fps=valid_fps,
            locate=locate,
            force_replace_summary=force_replace_summary,
        )
        return CommandResult(
            ok=True,
            status="success",
            code="ok",
            exit_code=0,
            message="单篇总结已折叠保存到对应阅读稿，并同步更新总结索引。",
            data={
                "delivery": "saved",
                "source_id": bundle.source.cache_identity,
                "source_bundle": str(folder),
                "title": title,
                "template": template_key,
                "locate": locate,
                "parsed": parsed,
                **saved_info,
            },
        )


def rebuild_summary_index(root: Path | None = None) -> dict:
    """扫描已保存受管总结区的阅读稿，重建 配置/总结索引.md 中的两张独立分类汇总表。"""
    from lorelab import workspace

    root = root or workspace.resolve_workspace()
    if root is None:
        raise InputError("需要先指定或激活 LoreLab 工作区才能重建总结索引。")
    root = root.expanduser().resolve()
    paths = workspace.layout(root)
    materials = paths["materials"]
    index_path = paths["summary_index"]
    link_base = root
    try:
        vault_str = workspace.show(root).get("vault")
        if isinstance(vault_str, str) and vault_str:
            vault_dir = Path(vault_str).expanduser().resolve()
            if root.is_relative_to(vault_dir):
                link_base = vault_dir
    except Exception:
        link_base = root

    reusable_entries: list[dict] = []
    glossary_entries: list[dict] = []

    if materials.is_dir():
        for md in sorted(materials.rglob("*.md")):
            if md.is_symlink():
                continue
            try:
                raw = md.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            if "<!-- lorelab:summary:start" not in raw:
                continue
            props, _, _ = split_note_parts(raw)
            meta, inner = extract_managed_summary(raw)
            if not inner or (meta and meta.get("template") == "gemini"):
                continue
            note_title = props.get("title") or md.stem
            try:
                parsed = validate_summary_markdown(
                    f"# {note_title}\n\n{inner}",
                    title=note_title,
                    template="default",
                    locate=True,
                )
            except InputError:
                continue
            rel_base = link_base if md.resolve().is_relative_to(link_base) else root
            rel_no_ext = str(md.resolve().relative_to(rel_base)).removesuffix(".md")
            backlink = f"[[{rel_no_ext}\\|{note_title}]]"
            for row in parsed["reusable_knowledge"]:
                reusable_entries.append(
                    {
                        "category": row["category"],
                        "source": backlink,
                        "scenario": row["scenario"],
                        "practice": row["practice"],
                    }
                )
            for row in parsed["glossary_terms"]:
                glossary_entries.append(
                    {
                        "category": row["category"],
                        "term": row["term"],
                        "cell": row["cell"],
                        "source": backlink,
                    }
                )

    reusable_entries.sort(key=lambda r: (r["category"], r["source"], r["scenario"]))
    glossary_entries.sort(key=lambda r: (r["category"], r["term"], r["source"]))

    lines = [
        "# 总结索引",
        "",
        "仅汇集已显式保存到资料阅读稿中的受管总结条目；聊天试跑与未保存草稿不建索引。两张表各自按类别归并并回链原篇。",
        "",
        "## 可复用知识汇总",
        "",
        "| 类别 | 适用情境 | 做法或判断依据 | 来源 |",
        "| --- | --- | --- | --- |",
    ]
    if reusable_entries:
        for row in reusable_entries:
            lines.append(f"| {row['category']} | {row['scenario']} | {row['practice']} | {row['source']} |")
    else:
        lines.append("| - | 暂无已保存条目 | - | - |")

    lines.extend(
        [
            "",
            "## 专有名词汇总",
            "",
            "| 类别 | 名词与释义 | 来源 |",
            "| --- | --- | --- |",
        ]
    )
    if glossary_entries:
        for row in glossary_entries:
            lines.append(f"| {row['category']} | {row['cell']} | {row['source']} |")
    else:
        lines.append("| - | 暂无已保存条目 | - |")

    lines.extend(
        [
            "",
            "> [!tip]- Obsidian Dataview 动态核验查询",
            "> ```dataviewjs",
            '> // 仅扫描资料目录下包含受管总结标记 <!-- lorelab:summary:start ... --> 的阅读笔记',
            '> const pages = dv.pages(\'"_AI/LoreLab/资料"\');',
            '> dv.paragraph(`当前资料区笔记数：${pages.length}`);',
            "> ```",
            "",
        ]
    )

    index_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(index_path, "\n".join(lines))
    return {
        "ok": True,
        "summary_index": str(index_path),
        "reusable_count": len(reusable_entries),
        "glossary_count": len(glossary_entries),
    }
