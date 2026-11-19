"""[INPUT]: 原始字幕片段与候选资料文稿（支持严格原话策略及口语阅读稿双向核对辅助粗筛）。
[OUTPUT]: 字符/符号/数值/词串的保真核验记录及辅助粗筛回执。
[POS]: 资料字幕文稿的保真边界；技术粗筛仅作辅助，语义保真由 Agent 双向核对负责。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache

from opencc import OpenCC
from soota.errors import InputError

POLICY = "transcript-format-only-v1"
READING_POLICY = "transcript-reading-v1"
SUMMARY_BLOCK_RE = re.compile(
    r"(?m)^[ \t]*<!--\s*lorelab:summary:start\b.*?-->[ \t]*\r?\n.*?^[ \t]*<!--\s*lorelab:summary:end\s*-->[ \t]*(?:\r?\n|$)",
    re.DOTALL,
)
ADDED_PUNCTUATION = frozenset("，。！？；：、…“”‘’（）《》【】〔〕〈〉「」『』—,.!?;:'\"()[]")
INSTRUCTIONS = (
    "视频/音频的资料文稿只允许繁体转简体、补标点、断句和合段。严格按原字幕顺序，"
    "逐句保留原话，不删减、去重、概括、换词、弱化或纠错，不添加解释、判断或新小标题。"
    "重复、口头语、寒暄、玩笑、广告、人名、数值、单位、英文、原有符号和可能的字幕错误均保留。"
    "不得把 number one 改成领先、13改成十几、MBP扩写为MacBook Pro、飞机改成无人机，"
    "不得补写未明确的单位或替原作者纠正技术说法。"
    "仅去除字幕结构中的时间轴与定位编号，台词中的同名内容仍保留；"
    "不确定或疑似错误也保留原话，不在文稿中添加编者说明。"
    "正文仅使用原标题和自然段，来源信息留在笔记属性。完成逐句回读后才提交 reviewed_complete=true。"
)
READING_INSTRUCTIONS = (
    "按工作区《阅读稿》规则将口语字幕整理为连贯自然段：允许繁体转简体、补标点、顺句、合段、"
    "去掉无意义的纯口头停顿、合并纯同义重复。必须完整保留全部实质信息、限定条件与例外、"
    "判断强弱与估算语气、具体事实与例子、归属、数字与单位原值；维持原本口吻，不代作者纠错或加外部评论。"
    "剥离字幕结构中的时间戳与片段编号（台词中说出的时间或编号仍保留）。"
    "成稿后对照原件完成『来源→阅读稿、阅读稿→来源』双向核对，确认无遗漏无新增后提交 reviewed_complete=true。"
)


def strip_managed_summary(markdown: str) -> str:
    return SUMMARY_BLOCK_RE.sub("", markdown)


@lru_cache(maxsize=1)
def _converter():
    # tw2s 只处理繁简与台湾字形；不用会替换地区词汇的 tw2sp。
    return OpenCC("tw2s.json")


def simplified(text: str) -> str:
    return _converter().convert(text)


def transcript_reference(segments: list[dict]) -> str:
    return "\n".join(simplified(segment["text"]) for segment in segments) + "\n"


def _body(markdown: str) -> str:
    text = re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|$)", "", markdown, count=1, flags=re.DOTALL).lstrip()
    text = strip_managed_summary(text).lstrip()
    lines = text.splitlines()
    if not lines or not re.fullmatch(r"# .+", lines[0]):
        raise InputError("保真文稿只能在原标题后保留原字幕正文。")
    return "\n".join(lines[1:]).strip()


def check_transcript(segments: list[dict], markdown: str) -> dict:
    source_text = "\n".join(segment["text"] for segment in segments)
    body = _body(markdown)
    # 先按原片段转换，再消除排版空白；不让合段、补标点改变繁简词典的匹配边界。
    # 候选必须直接匹配简体基准，不能再次转换而掩盖候选对字形的改动。
    source = re.sub(r"\s+", "", transcript_reference(segments))
    candidate = re.sub(r"\s+", "", body)
    if not source:
        raise InputError("原字幕为空，不能核验资料文稿。")
    offset, additions = 0, 0
    for character in candidate:
        if offset < len(source) and source[offset] == character:
            offset += 1
        elif character in ADDED_PUNCTUATION:
            additions += 1
        else:
            raise InputError("字幕保真核验失败：原话有删减、替换、顺序变化或新增内容；只允许繁简、补标点和分段。")
    if offset != len(source):
        raise InputError("字幕保真核验失败：文稿未完整保留原字幕。")

    # 保留原有英文词边界及数值写法，禁止 number one 合成 numberone 或 13 改成 1.3。
    def tokens(value):
        return re.findall(r"[A-Za-z0-9_]+", value)

    if tokens(source_text) != tokens(body):
        raise InputError("字幕保真核验失败：数字或英文词串发生变化。")
    # 小数点可以是补写标点，但不能把 13 变为 .13；句末的 13. 仍可作正常句号。
    numbers = r"\d+(?:\.\d+)*|\.\d+"
    if re.findall(numbers, source_text) != re.findall(numbers, body):
        raise InputError("字幕保真核验失败：数值写法发生变化。")
    return {
        "policy": POLICY,
        "source_segments": len(segments),
        "matched_characters": len(source),
        "added_punctuation": additions,
        "source_text_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "ascii_tokens_match": True,
        "numeric_tokens_match": True,
        "conversion": "opencc:1.4.2:tw2s",
    }


def check_transcript_reading(segments: list[dict], markdown: str) -> dict:
    """口语阅读稿辅助技术粗筛：允许顺句、去纯口头停顿与合并纯同义重复；语义保真由 Agent 双向核对负责。"""
    source_text = "\n".join(segment["text"] for segment in segments)
    body = _body(markdown)
    source = re.sub(r"\s+", "", transcript_reference(segments))
    candidate = re.sub(r"\s+", "", body)
    if not source:
        raise InputError("原字幕为空，不能核验资料文稿。")
    if not candidate:
        raise InputError("字幕保真核验失败：阅读稿正文为空。")
    framing = re.compile(
        r"\[(?:seg|para)-[A-Za-z0-9_-]+\]|<a\b[^>]*\bid=[\"\'](?:seg|para)-"
        r"|(?m:^#{1,6}\s+(?:seg|para)-)|\d{2}:\d{2}:\d{2}[,.]\d{3}\s*(?:-->|-)"
    )
    for match in framing.finditer(body):
        if match.group(0) not in source_text:
            raise InputError("字幕保真核验失败：资料文稿不能包含定位编号或字幕时间轴。")
    numbers = r"\d+(?:\.\d+)*|\.\d+"
    source_numbers = list(dict.fromkeys(re.findall(numbers, source_text)))
    body_numbers = list(dict.fromkeys(re.findall(numbers, body)))
    missing_numbers = [n for n in source_numbers if n not in body_numbers]
    added_numbers = [n for n in body_numbers if n not in source_numbers]
    if added_numbers:
        raise InputError(f"字幕保真核验失败：口语阅读稿出现了原字幕未包含的新增数值 {added_numbers}。")
    if missing_numbers:
        raise InputError(f"字幕保真核验失败：口语阅读稿遗漏了原字幕中的数值 {missing_numbers}。")
    if len(source) >= 10 and len(candidate) < int(len(source) * 0.80):
        raise InputError("字幕保真核验失败：文稿未完整保留原字幕。")
    return {
        "policy": READING_POLICY,
        "verification_role": "auxiliary_mechanical_screening_only",
        "semantic_fidelity_requires": "agent_bidirectional_review",
        "source_segments": len(segments),
        "source_characters": len(source),
        "reading_characters": len(candidate),
        "source_text_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "numeric_set_match": True,
        "conversion": "opencc:1.4.2:tw2s",
    }
