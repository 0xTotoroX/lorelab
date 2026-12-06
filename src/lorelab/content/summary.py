"""[INPUT]: 来源文件包、工作区《选用》与《总结》模板、Agent 实读后提交的单篇总结。
[OUTPUT]: 单篇总结请求、模板和来源核验、聊天交付或同篇折叠写入、按工作区定位的分类汇总表。
[POS]: 单来源按需总结边界；默认聊天不写盘，显式保存时与阅读正文分开校验并保护人工修改。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
from soota.artifacts.bundle import file_sha256
from soota.errors import InputError, SourceError
from soota.models import CommandResult
from soota.storage.atomic import atomic_write
from soota.tasks.state import _bundle_lock

from lorelab.knowledge.workflow_state import WorkflowError

from .context import (
    _extract,
    _find_receipt_for_note,
    _relpath_if_inside,
    _resolve_imported_record,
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

用户输入 `/总结` 或明确要求总结时，用简体中文为每份选定材料独立写一篇，按选定顺序交付。读者看完首段能把握全貌，扫过一级提纲能复述主线，展开其中一点就能看懂细节。以下小节供写作时使用。成稿小标题根据本篇命名，文末选用的栏目沿用栏名。

## 读全本篇

先从来源包 `manifest.json` 定位并打开实际正文、字幕或转写，从头读到结尾。若只有简介、缺页或截断，在该篇原标题下交代已取得的范围和已知缺口，随后处理下一篇。只有用户明确要总结节选时，才标明范围并总结该节选。

## 成稿的阅读顺序

1. **原标题和概览。** 沿用来源原标题，接一两句话，直接写本篇讲清了什么、发生了什么变化，或各方在哪件事上仍有分歧。评论要能看出是谁的判断。开场轶事、引语、例子和数字通常放到下层；某个数值本身就是发现，或省去某个条件会改变原意时，才在概览保留。
2. **分段标题。** 让标题说出本篇具体的判断、问题、动作或转折。主线用 Markdown 小标题（如 `##`），某段确有独立分支时再用下一级（如 `###`）。步骤有先后才编号。短文在首段已经讲清就收住。段内只需区分两三项时，也可以用“**覆盖范围**”“**配送时限**”这样的行首短标题，直接接细节。
3. **段内细节。** 连续的经过或推理用短段，几项并列证据用列表，同一组对象需要逐项对照时可用小表。评论带上理由和反例，教程带上必要条件和完成标志，数字带上单位和比较基准。形式以能让读者看懂关系为准。

## 一级提纲怎样分

先看作者怎样把事情讲清楚，再定提纲。以下是可选的组织方式。财经、科技等题材，以及视频、播客等载体，都不能单独决定分法。

| 原文在做什么 | 一级怎样展开 |
| --- | --- |
| 提出判断、回应质疑 | 写清判断从何而来、哪些理由撑得住、哪个反例或条件会改变判断。 |
| 对谈、辩论 | 围绕有实质内容的议题展开，点出谁在哪里同意、在哪里分歧。把各方的回答及相互回应放回该议题，保留尚无共识之处。 |
| 教人完成一件事 | 按实际操作顺序给步骤小标题连续编号（`## 1. …`、`## 2. …`），用动词写清每步做什么。把原文提供的前提、关键操作、怎样判断这步完成放在该步下面。分支写在做选择的那一步，几个可选方案并列放置。步数随原文而定。 |
| 演示或解释现象 | 沿操作、观察和解释展开。写出改变了什么、看到了什么、作者如何解释，区分实测结果和估算用途。 |
| 新闻、调查报道 | 开头交代核心事件、最新进展或最重要的已知发现。读者需要前情才能理解时，先补谁、何时、此前发生了什么，再展开调查；背景已明时可直接写发现。按线索、证据或关键转折分段，标清哪些已核实、谁提出了何种说法、各方如何回应，以及哪些仍待核实。原文有记者判断或评论时，把它归给作者并交代依据；纯事实报道可以止于最新进展或未决问题。 |
| 叙事 | 沿改变事情走向的关键事件展开，保留人物当时知道什么、后来为何改变行动。 |
| 比较几种方案或对象 | 各方放在相同的比较维度下，写出差异对结果或选择有什么影响。 |

一篇里有几种写法时，用贯穿全文的那条线组织一级，把局部的故事、争论或演示放进相应分支。原文确有几条并列议题时，让它们并列。各点用本篇的具体内容命名。

## 正文之后的可选栏目

三个栏目分别判断，可全有、只留其中几栏，也可全部省去。保留的栏目按以下顺序出现。每栏收几条，取决于本篇有几条各有价值的内容。

1. **金句**可以零句、单句或多句。判断原话是否抓住本篇要义、关键分歧或有意义的表达，以及脱离前后文会不会误读。几句话各有贡献就分条收录；同义的只取最贴切的一句。逐句核准原措辞和说话人，保留必要语境。只能靠改写才显得精彩，或整篇只有操作口令时，省去本栏。
2. **可复用知识**只收换个类似场景仍能用的判断方法或检查点。写清何时适用、怎么判断或验证，只保留原文直接支持的适用范围。作者明确教的做法可以直接归给作者；从本篇案例提炼的检查点，要让读者看出依据。具体操作步骤已在正文讲过，就不再抄一遍。只有一次性结果、个人态度或泛泛道理时，省去本栏。有条目时单独成表，用「类别｜适用情境｜做法或判断依据」三列。按用途分类，如判断方法、排查方法、验证方法。
3. **专有名词**看读者会不会因不认识、容易混淆某个名称而误解本篇，或确实需要它来追溯关键来源。有必要才收，按本篇语境简释它指什么、起什么作用。正文已说清且无回查价值的就省略。有条目时单独成表，用「类别｜名词与释义」两列。按名称所指分类，如人物、机构、作品、工具、技术概念。第二列统一写作「**名词**：本篇释义」，例如「**RTSS**：把采集到的硬件读数叠加到游戏画面的组件。」

两张表各用自己的类别，同表内同类条目排在一起。类别名尽量沿用，只列本篇实际用到的类别。

## 回读与交付

只读概览和一级小标题，能否说出各点为什么并列、相承或转折？再看段内细节，对照原文中段和结尾，确认重要例外、转折和后来的修正都有归属。核准引语与说话人，分清已发生的事实、当事人的承诺、作者的判断与估算。只用本篇材料，批次末尾不做跨篇综合。

仅在用户明确要求定位时，在相关要点旁附一个能从原件核实的位置。音视频取该要点首次出现的单个时间戳 `[HH:MM:SS]`，文章用原有小节、原有段号或可搜索的原句。缺少可靠位置时每篇说明一次。影响理解的日期、时长和先后顺序仍随事实保留。

默认在聊天中回复，术语按本篇释义。明确要求保存时，把总结折叠放入对应阅读稿，保留正文、笔记属性和人工编辑。同一来源版本、模板版本和要求下可复用已有总结，用户要求重写时重新生成。
"""

GEMINI_TEMPLATE_FALLBACK = """简体中文回答。分析当前网页内容（视频上下文），并完成以下任务：  

#1. 核心洞察  
以极简形式识别视频的核心论点或主要要点。  
提取核心知识，输出为：
1. 关键结论：
2. 可复用知识：
3. 金句：

#2. 结构化提纲  
将视频核心内容以多层次、逻辑清晰的方式呈现为提纲，使用清晰的标题和项目符号，类似思维导图，需要简洁，一眼能知道大概内容板块，便于阅读。

#3. 详细摘要  
提供视频内容的深度全流程梳理。为防止跳过中段内容或概括过于笼统，必须严格遵循以下执行标准：
1. 全程时间轴阶段化拆解：
   - 严禁仅概括片头和片尾，必须自 00:00:00 起至视频终点通盘扫描，按叙事演进与主题转折划分为 6～8 个明确的起止阶段（格式：【阶段名称】（大致起止时间））。
2. 高颗粒度论据详述（拒绝假大空）：
   - 每个阶段内列出 3～5 条具体事实展开，必须详细交代视频中提及的“关键人物姓名、引用文献/日记/书信、历史事件原委、具体数字与推论逻辑”。
3. 时间戳引用铁律：
   - 格式必须严格为 `[HH:MM:SS]`，紧随在所引用事实或观点的句末，不得在方括号前添加任何转义反斜杠（\\）。
   - 每一条事实或论据只能标注一个单一的时间戳，严禁输出时间范围（如 [00:01:23]-[00:01:45] 绝对禁止）。
   - 若上下文针对同一论述出现连续多个时间戳（如 [00:02:11], [00:02:15]），必须只保留首个时间戳 [00:02:11]，并立刻丢弃其余所有后续时间戳。

#4. 术语词典  
说明视频中提到的任何技术或专业术语、历史事件及特定文化概念。

【选用约定覆盖】默认省去回查用的时间码与段落标注；仅在用户明确要求定位（--locate）时，音视频在相应要点旁给一个可核实的单一 `[HH:MM:SS]`，覆盖上文关于阶段起止时间和默认逐条时间戳的要求。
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
        cells = [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", raw_row[1:-1])]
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
    expected_source_id: str | None = None,
) -> CommandResult:
    from soota.config import StorageConfig
    from soota.models import TranscriptMode
    from soota.tasks.entry import ingest

    from lorelab import workspace

    root = workspace.resolve_workspace()
    folder = resolve_source_folder(input, root)
    if folder is None:
        if expected_source_id is not None:
            from soota.routing import recognize

            if recognize(input).cache_identity != expected_source_id:
                raise InputError("当前链接与指定的来源身份不一致，未开始采集。")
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

    bundle, source_path, format, fingerprint, legacy_fp = _source_descriptors(folder)
    if expected_source_id is not None and bundle.source.cache_identity != expected_source_id:
        raise InputError("采集结果与指定的来源身份不一致，未创建总结请求。")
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
        imported_pair = _resolve_imported_record(folder, root)
        if imported_pair is not None:
            context_note = imported_pair[0]
        else:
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
    verified_folder, _, note_path, receipt = verified_context(receipt_path, root=root, repair=False)
    if verified_folder.resolve() != folder.resolve() or receipt["source_fingerprint"] not in valid_fps:
        raise InputError("总结与阅读稿的来源不一致，未写入。")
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
        elif pure_body.strip():
            pure_body = f"{backup_callout}\n\n{pure_body.strip()}\n"
        else:
            pure_body = f"{backup_callout}\n"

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
    receipt_path: Path,
    fingerprint: str,
    valid_fps: set[str],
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
        if not isinstance(pending, dict) or not isinstance(pending.get("source_bundle"), str):
            continue
        if Path(pending["source_bundle"]).resolve() != folder.resolve():
            continue
        pending_fp = pending.get("source_fingerprint")
        if not isinstance(pending_fp, str) or pending_fp not in valid_fps:
            continue
        _fold_summary_into_note(
            root=root,
            folder=folder,
            receipt_path=receipt_path,
            title=pending["title"],
            summary_markdown=pending["summary_markdown"],
            template=pending["template"],
            template_sha256=pending["template_sha256"],
            fingerprint=fingerprint,
            valid_fps=valid_fps,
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
        if (
            not isinstance(request, dict)
            or any(
                not isinstance(request.get(key), str) or not request[key]
                for key in ("source_bundle", "source_fingerprint", "title", "template_sha256")
            )
        ):
            raise InputError("总结请求缺少有效的来源或模板信息。")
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

        request_template = request.get("template", "default")
        template_key = submission.template or request_template
        template_sha = request["template_sha256"]
        if template_key != request_template:
            template_key, _, template_sha, _ = resolve_summary_template(root, template_key)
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
        if receipt_path is None:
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
                            "template_sha256": template_sha,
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
            receipt_path=receipt_path,
            title=title,
            summary_markdown=normalized_summary,
            template=template_key,
            template_sha256=template_sha,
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
    except (OSError, ValueError, WorkflowError):
        link_base = root

    reusable_entries: list[dict] = []
    glossary_entries: list[dict] = []

    cache_path = paths["state"] / "summaries/scan-cache.json"
    scan_cache: dict[str, list] = {}
    if cache_path.is_file():
        try:
            loaded_cache = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(loaded_cache, dict):
                scan_cache = loaded_cache
        except (OSError, ValueError):
            scan_cache = {}
    new_cache: dict[str, list] = {}
    summary_candidates: list[Path] = []
    marker_bytes = b"<!-- lorelab:summary:start"

    if materials.is_dir():
        for dirpath, dirnames, filenames in os.walk(materials, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for fname in sorted(filenames):
                if not fname.endswith(".md"):
                    continue
                md = Path(dirpath) / fname
                if md.is_symlink():
                    continue
                try:
                    st = md.stat()
                except OSError:
                    continue
                rel = str(md.relative_to(materials))
                cached = scan_cache.get(rel)
                if (
                    isinstance(cached, list)
                    and len(cached) == 3
                    and cached[0] == st.st_mtime_ns
                    and cached[1] == st.st_size
                ):
                    has_summary = bool(cached[2])
                    new_cache[rel] = cached
                else:
                    try:
                        raw_bytes = md.read_bytes()
                    except OSError:
                        continue
                    has_summary = marker_bytes in raw_bytes
                    new_cache[rel] = [st.st_mtime_ns, st.st_size, has_summary]
                if has_summary:
                    summary_candidates.append(md)

    if new_cache != scan_cache:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(cache_path, json.dumps(new_cache, ensure_ascii=False) + "\n")

    def _cell(value: str) -> str:
        return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    for md in summary_candidates:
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
        rel_no_ext = md.resolve().relative_to(rel_base).with_suffix("").as_posix()
        backlink = f"[[{_cell(rel_no_ext)}\\|{_cell(str(note_title))}]]"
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
            lines.append(
                f"| {_cell(row['category'])} | {_cell(row['scenario'])} | {_cell(row['practice'])} | {row['source']} |"
            )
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
            lines.append(f"| {_cell(row['category'])} | {_cell(row['cell'])} | {row['source']} |")
    else:
        lines.append("| - | 暂无已保存条目 | - |")

    # Dataview 的文件夹查询和外层 JavaScript 字符串各转义一次。
    dv_folder = materials.relative_to(link_base).as_posix()
    dv_query = json.dumps(json.dumps(dv_folder, ensure_ascii=False), ensure_ascii=False)
    lines.extend(
        [
            "",
            "> [!tip]- Obsidian Dataview 动态核验查询",
            "> ```dataviewjs",
            f"> const pages = dv.pages({dv_query});",
            "> dv.paragraph(`当前资料区笔记数：${pages.length}`);",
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
