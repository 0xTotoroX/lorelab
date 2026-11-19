"""[INPUT]: 本地 UTF-8 Markdown、可选旧文件和显式布局条件；markdown-it-py token。
[OUTPUT]: 原件清单、逐项保全和可选布局检查的 CommandResult；只读、离线。
[POS]: content 的确定性原件检查，不判断语义完整性或内容质量。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.rules_inline.backticks import backtick
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.token import Token
from soota.models import CommandResult

_BARE_URL = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_TRAILING_PUNCTUATION = ".,;:!?，。；：！？、"


@dataclass(frozen=True)
class Artifact:
    kind: str
    content: str
    line: int
    end_line: int
    syntax: str
    info: str = ""
    raw: str = ""

    @property
    def key(self) -> tuple[str, str, str]:
        # 围栏样式和 info 两端空白是包装；正文及完整 info 均参与比较。
        return self.kind, self.info.strip(), self.content

    def to_dict(self) -> dict:
        result = asdict(self)
        if self.kind == "code_block":
            result["language"] = self.info.split()[0] if self.info.split() else ""
        return result


@dataclass
class Inspection:
    artifacts: list[Artifact] = field(default_factory=list)
    headings: list[dict] = field(default_factory=list)


def _lines(source: str) -> list[str]:
    # 与 CommonMark 一致，只把 CR/LF 视为换行，不拆开代码里的其他 Unicode 字符。
    return re.findall(r"[^\r\n]*(?:\r\n|\r|\n|$)", source)[:-1]


def _restore_lines(content: str, lines: list[str], start: int) -> str:
    """按 token 的逻辑行还原原文换行/NUL，容器前缀仍由 Markdown 解析器移除。"""
    restored = []
    for offset, logical in enumerate(_lines(content)):
        original = lines[start + offset]
        body = original.rstrip("\r\n")
        value = logical.removesuffix("\n")
        pos = body.replace("\0", "\ufffd").find(value)
        restored.append(body[pos : pos + len(value)] if pos >= 0 else value)
        if logical.endswith("\n"):
            restored.append(original[len(body) :])
    return "".join(restored)


def _raw_slice(restored: str, start: int, end: int) -> str:
    """inline token 偏移使用 LF；映射回保留 CRLF/CR 的文本。"""
    offsets = [0]
    pos = 0
    while pos < len(restored):
        pos += 2 if restored[pos : pos + 2] == "\r\n" else 1
        offsets.append(pos)
    return restored[offsets[start] : offsets[end]]


def _backticks_with_range(state: StateInline, silent: bool) -> bool:
    start, count = state.pos, len(state.tokens)
    accepted = backtick(state, silent)
    if accepted and not silent and len(state.tokens) > count and state.tokens[-1].type == "code_inline":
        token = state.tokens[-1]
        token.meta["raw_range"] = (start, state.pos)
        token.meta["content_range"] = (start + len(token.markup), state.pos - len(token.markup))
    return accepted


def _bare_urls(text: str):
    for match in _BARE_URL.finditer(text):
        value = match.group().rstrip(_TRAILING_PUNCTUATION)
        while value and value[-1] in ")]}":
            opener = {")": "(", "]": "[", "}": "{"}[value[-1]]
            if value.count(value[-1]) <= value.count(opener):
                break
            value = value[:-1].rstrip(_TRAILING_PUNCTUATION)
        if value.lower() not in {"http://", "https://"}:
            yield value


def _visible_text(children: list[Token]) -> str:
    return "".join(
        " " if token.type in {"softbreak", "hardbreak"} else token.content
        for token in children
        if token.type in {"text", "code_inline", "image", "softbreak", "hardbreak"}
    )


def _inline_artifacts(md: MarkdownIt, token: Token, lines: list[str]) -> list[Artifact]:
    start, end = token.map
    restored = _restore_lines(token.content, lines, start)
    artifacts = []
    link_depth = 0
    for child in token.children or []:
        if child.type == "code_inline":
            artifacts.append(
                Artifact(
                    "inline_code",
                    _raw_slice(restored, *child.meta["content_range"]),
                    start + 1,
                    end,
                    "backticks",
                    raw=_raw_slice(restored, *child.meta["raw_range"]),
                )
            )
        elif child.type in {"link_open", "image"}:
            destination = child.attrGet("href" if child.type == "link_open" else "src")
            artifacts.append(Artifact("link", destination, start + 1, end, child.type))
            if child.type == "link_open":
                link_depth += 1
        elif child.type == "link_close":
            link_depth -= 1
        elif child.type == "text" and not link_depth:
            artifacts.extend(
                Artifact("link", md.normalizeLink(url), start + 1, end, "bare_url", raw=url)
                for url in _bare_urls(child.content)
            )
    return artifacts


def inspect_markdown(source: str) -> Inspection:
    """列出每次出现的原件；代码内部不再递归解释标题或链接，受管总结折叠区不混入原文检查。"""
    from .fidelity import strip_managed_summary

    source = strip_managed_summary(source)
    md = MarkdownIt("commonmark")
    md.inline.ruler.at("backticks", _backticks_with_range)
    env = {}
    tokens = md.parse(source, env)
    lines = _lines(source)
    inspection = Inspection()
    for index, token in enumerate(tokens):
        if token.type in {"fence", "code_block"}:
            start, end = token.map
            body_start = start + (token.type == "fence")
            inspection.artifacts.append(
                Artifact(
                    "code_block",
                    _restore_lines(token.content, lines, body_start),
                    start + 1,
                    end,
                    token.type,
                    info=token.info,
                    raw="".join(lines[start:end]),
                )
            )
        elif token.type == "inline":
            inspection.artifacts.extend(_inline_artifacts(md, token, lines))
        elif token.type == "heading_open" and token.level == 0:
            inspection.headings.append(
                {
                    "level": int(token.tag[1:]),
                    "title": _visible_text(tokens[index + 1].children or []),
                    "line": token.map[0] + 1,
                    "end_line": token.map[1],
                }
            )
    # 未使用的有效引用定义也是显式链接；同目标的多次出现不增加保全要求。
    for reference in env.get("references", {}).values():
        start, end = reference["map"]
        inspection.artifacts.append(
            Artifact("link", reference["href"], start + 1, end, "reference_definition", raw="".join(lines[start:end]))
        )
    return inspection


def _missing_artifacts(before: Inspection, after: Inspection) -> list[dict]:
    present = {artifact.key for artifact in after.artifacts}
    missing = {}
    for artifact in before.artifacts:
        if artifact.key not in present:
            missing.setdefault(artifact.key, artifact.to_dict())
    return list(missing.values())


def _layout_issues(
    inspection: Inspection,
    file: Path,
    source_heading: str | None,
    source_urls: list[str],
    h1_matches_filename: bool,
) -> list[dict]:
    issues = []
    if h1_matches_filename:
        titles = [heading["title"] for heading in inspection.headings if heading["level"] == 1]
        if titles != [file.stem]:
            issues.append({"code": "h1_filename_mismatch", "expected": file.stem, "actual": titles})
    if source_heading is not None:
        headings = [heading for heading in inspection.headings if heading["title"] == source_heading]
        if len(headings) != 1:
            issues.append({"code": "source_heading_count", "expected": source_heading, "actual": len(headings)})
        elif headings[0] != inspection.headings[-1]:
            issues.append({"code": "source_section_not_last", "line": headings[0]["line"]})
        else:
            heading = headings[0]
            md = MarkdownIt("commonmark")
            for url in dict.fromkeys(source_urls):
                links = [a for a in inspection.artifacts if a.kind == "link" and a.content == md.normalizeLink(url)]
                if not any(link.line > heading["end_line"] for link in links):
                    issues.append({"code": "source_url_missing_at_end", "url": url})
                if any(link.line <= heading["end_line"] for link in links):
                    issues.append({"code": "source_url_outside_section", "url": url})
    return issues


def check_file(
    file: Path,
    *,
    before: Path | None = None,
    source_heading: str | None = None,
    source_urls: list[str] | None = None,
    h1_matches_filename: bool = False,
) -> CommandResult:
    """只读检查，文件/参数/检查错误统一返回 exit_code=1。"""
    source_urls = source_urls or []
    data = {"file": str(file), "before": str(before) if before is not None else None, "artifacts": [], "issues": []}
    if (source_heading is not None and not source_heading.strip()) or (source_urls and source_heading is None):
        data["issues"].append({"code": "invalid_options", "message": "来源 URL 检查需要非空的 --source-heading。"})
    else:
        try:
            after = inspect_markdown(file.read_bytes().decode("utf-8"))
            data["artifacts"] = [artifact.to_dict() for artifact in after.artifacts]
            if before is not None:
                old = inspect_markdown(before.read_bytes().decode("utf-8"))
                for artifact in _missing_artifacts(old, after):
                    data["issues"].append({"code": "artifact_missing_or_modified", "artifact": artifact})
            data["issues"].extend(_layout_issues(after, file, source_heading, source_urls, h1_matches_filename))
        except (OSError, UnicodeError, ValueError) as exc:
            data["issues"].append({"code": "read_error", "message": str(exc)})
    ok = not data["issues"]
    return CommandResult(
        ok=ok,
        status="success" if ok else "error",
        code="ok" if ok else "content_check_failed",
        exit_code=0 if ok else 1,
        message="显式原件检查通过；不代表语义完整。" if ok else "显式原件或可选布局检查未通过。",
        data=data,
    )
