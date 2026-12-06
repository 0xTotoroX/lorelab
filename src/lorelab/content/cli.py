"""[INPUT]: 明确的内容目标、原文包、旧任务 ID 与待检查的本地 Markdown。
[OUTPUT]: LoreLab 内容任务命令与只读原件检查；语义由 Agent 提交。
[POS]: content CLI，保留旧 Soota 参数以便迁移。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from soota.artifacts.bundle import bundle_folder
from soota.cli_output import emit, run
from soota.models import CommandResult, TranscriptMode
from soota.platform_support import configure_stdio
from soota.tasks.state import _bundle_lock
from typer.core import TyperCommand

from lorelab.content.api import ingest as ingest_cmd
from lorelab.content.api import render as render_cmd
from lorelab.content.api import resume as resume_task_cmd
from lorelab.content.check import check_file
from lorelab.content.export import _target, export_bundle

try:
    from typer._click.exceptions import UsageError
except ImportError:
    # 早期 Typer 使用外部 Click；当前锁定版本已将其内置。
    from click import UsageError

app = typer.Typer(add_completion=False, no_args_is_help=True, help="分析、笔记、文章、内容交付与旧任务恢复。")


@app.command("prepare-context")
def prepare_context_command(
    input: Annotated[str, typer.Argument(help="来源链接、本地文件、来源键或已有来源包")],
    output: Annotated[
        Path | None, typer.Option("--output", help="资料文稿目录；工作区默认按追踪博主或单篇收藏定位")
    ] = None,
    provider: Annotated[str, typer.Option("--provider")] = "auto",
    max_cost: Annotated[float, typer.Option("--max-cost", help="来源采集累计 USD 上限，默认免费")] = 0,
    policy: Annotated[
        str, typer.Option("--policy", help="口语策略：auto（工作区默认 reading）、reading 或 verbatim")
    ] = "auto",
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """采集一种来源文件，在 LoreLab 提取后等待 Agent 整理可读文稿。"""
    from lorelab.content.context import prepare_context

    run_settings(
        json_output,
        prepare_context,
        input,
        output=output,
        provider=provider,
        max_cost=max_cost,
        policy=policy,
    )


@app.command("write-context")
def write_context_command(
    request: Annotated[Path, typer.Argument(help="prepare-context 返回的 context-request.json")],
    submission: Annotated[Path, typer.Option("--submission", help="经全文审阅的来源文稿提交")],
    replace_reviewed: Annotated[
        bool, typer.Option("--replace-reviewed", help="明确修订与原回执一致的已审阅文稿；未登记的人工改动仍保留")
    ] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """核对原字幕与来源身份，按原标题交付资料文稿；显式修订仍保护人工修改。"""
    from lorelab.content.context import write_context

    run(json_output, write_context, request, submission, replace_reviewed=replace_reviewed)


@app.command("prepare-summary")
def prepare_summary_command(
    input: Annotated[str, typer.Argument(help="来源链接、本地文件、来源键或已有来源包")],
    template: Annotated[str, typer.Option("--template", help="总结模板：default 或 gemini")] = "default",
    locate: Annotated[bool, typer.Option("--locate", help="显式开启单点 [HH:MM:SS] 或段落位置定位")] = False,
    save: Annotated[bool, typer.Option("--save", help="标记本次总结拟折叠保存到对应阅读稿")] = False,
    provider: Annotated[str, typer.Option("--provider")] = "auto",
    max_cost: Annotated[float, typer.Option("--max-cost", help="来源采集累计 USD 上限，默认免费")] = 0,
    source_id: Annotated[str | None, typer.Option("--source-id", help="要求采集结果与期望的来源身份一致")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """从 manifest.json 定位并提取单篇来源，绑定工作区总结模板等待 Agent 提交总结。"""
    from lorelab.content.summary import prepare_summary

    run_settings(
        json_output,
        prepare_summary,
        input,
        template=template,
        locate=locate,
        save=save,
        provider=provider,
        max_cost=max_cost,
        expected_source_id=source_id,
    )


@app.command("write-summary")
def write_summary_command(
    request: Annotated[Path, typer.Argument(help="prepare-summary 返回的 summary-request.json")],
    submission: Annotated[Path, typer.Option("--submission", help="Agent 实读全文后提交的单篇总结 JSON")],
    save: Annotated[
        bool | None, typer.Option("--save/--chat", help="显式折叠写入对应阅读稿并更新总表；默认在聊天交付不写盘")
    ] = None,
    force_replace_summary: Annotated[
        bool,
        typer.Option("--force-replace-summary", help="更新人工编辑过的总结区时，将旧人工块转为历史备份块保留"),
    ] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """校验单篇总结结构；默认聊天交付，显式 --save 时折叠写入阅读稿并同步两张分类汇总表。"""
    from lorelab.content.summary import write_summary

    run(
        json_output,
        write_summary,
        request,
        submission,
        save=save,
        force_replace_summary=force_replace_summary,
    )


@app.command("rebuild-summary-index")
def rebuild_summary_index_command(
    workspace_path: Annotated[Path | None, typer.Option("--workspace", help="指定工作区目录")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """扫描资料目录下已保存受管总结区的阅读稿，重建 配置/总结索引.md 两张分类汇总表。"""
    from lorelab.content.summary import rebuild_summary_index

    def perform():
        data = rebuild_summary_index(workspace_path)
        return CommandResult(
            ok=True,
            status="success",
            code="ok",
            exit_code=0,
            message="总结索引已同步更新。",
            data=data,
        )

    run(json_output, perform)


@app.command("migrate-workspace")
def migrate_workspace_command(
    workspace_path: Annotated[Path | None, typer.Option("--workspace", help="指定工作区目录")] = None,
    sample: Annotated[list[str] | None, typer.Option("--sample", help="仅预演或迁移指定来源键，可重复")] = None,
    execute: Annotated[bool, typer.Option("--execute", help="实际执行幂等迁移并生成回退账本；默认仅只读预演")] = False,
    limit: Annotated[int | None, typer.Option("--limit", help="单批处理上限")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """盘点并迁移历史来源包与已交付阅读稿至 .lorelab/content 及作者/单篇收藏目录。"""
    from lorelab.content.migrate import migrate_workspace

    run(json_output, migrate_workspace, workspace_path, sample=sample, execute=execute, limit=limit)


@app.command("rollback-migration")
def rollback_migration_command(
    workspace_path: Annotated[Path | None, typer.Option("--workspace", help="指定工作区目录")] = None,
    ledger: Annotated[Path | None, typer.Option("--ledger", help="指定迁移账本 JSON")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """按迁移账本回退新增的迁移文件，保留原文件不动。"""
    from lorelab.content.migrate import rollback_migration

    run(json_output, rollback_migration, workspace_path, ledger_file=ledger)


def _emit_check(result: CommandResult, json_output: bool = True) -> None:
    if json_output:
        # 显式读取的本地原件需保留原值，不能套用采集日志的 URL/正文脱敏改写。
        typer.echo(result.model_dump_json(indent=2))
        raise typer.Exit(result.exit_code)
    emit(result, json_output=False)


class _CheckCommand(TyperCommand):
    def parse_args(self, ctx, args):
        try:
            return super().parse_args(ctx, args)
        except UsageError as exc:
            _emit_check(
                CommandResult(
                    ok=False,
                    status="error",
                    code="content_check_failed",
                    exit_code=1,
                    message=exc.format_message(),
                    data={"artifacts": [], "issues": [{"code": "invalid_arguments", "message": exc.format_message()}]},
                ),
            )


@app.command(cls=_CheckCommand)
def check(
    file: Annotated[Path, typer.Argument(help="待检查的 UTF-8 Markdown 文件")],
    before: Annotated[Path | None, typer.Option("--before", help="整理前的文件；逐项检查原件保全")] = None,
    source_heading: Annotated[
        str | None, typer.Option("--source-heading", help="可选：末尾来源区的完整标题，不含 #")
    ] = None,
    source_url: Annotated[
        list[str] | None, typer.Option("--source-url", help="可选：仅允许出现在末尾来源区的完整链接；可重复")
    ] = None,
    h1_matches_filename: Annotated[
        bool, typer.Option("--h1-matches-filename", help="可选：唯一正文 H1 必须等于文件名（不含扩展名）")
    ] = False,
    json_output: Annotated[bool, typer.Option("--json", help="JSON 输出（本命令默认开启）")] = True,
) -> None:
    result = check_file(
        file,
        before=before,
        source_heading=source_heading,
        source_urls=source_url,
        h1_matches_filename=h1_matches_filename,
    )
    _emit_check(result, json_output)


def run_settings(json_output, fn, *args, **kwargs):
    # Content task execution owns online update checks; offline summaries never check websites.
    from soota.config import load_settings

    run(json_output, lambda: fn(load_settings(), *args, **kwargs))


@app.command()
def ingest(
    url: Annotated[str | None, typer.Argument(help="链接、分享文本、本地文件或内容包")] = None,
    want: Annotated[
        str | None,
        typer.Option(
            "--want",
            help="目标产物，逗号分隔：video/audio/transcript/context/markdown/images/data/analysis/note/outline/article",
        ),
    ] = None,
    optional: Annotated[str | None, typer.Option("--optional", help="可选产物，失败不影响必需目标")] = None,
    inputs_file: Annotated[
        Path | None, typer.Option("--inputs-file", help="链接清单、目录 JSON 或 InputSpec 数组")
    ] = None,
    operation: Annotated[
        str | None, typer.Option("--operation", help="显式原生读取操作，如 opencli.youtube.search")
    ] = None,
    param: Annotated[list[str] | None, typer.Option("--param")] = None,
    params_file: Annotated[Path | None, typer.Option("--params-file")] = None,
    expand: Annotated[bool, typer.Option("--expand", help="把已绑定的搜索结果展开为内容任务")] = False,
    language: Annotated[str | None, typer.Option("--language", help="要求的实际字幕语言")] = None,
    subtitle_formats: Annotated[str, typer.Option("--subtitle-format", help="srt/vtt/txt/json，可逗号组合")] = "srt",
    input_format: Annotated[str | None, typer.Option("--input-format", help="本地字幕 wire 格式")] = None,
    min_height: Annotated[int | None, typer.Option("--min-height", help="视频最低高度，不降清晰度交付")] = None,
    allow_silent: Annotated[bool, typer.Option("--allow-silent", help="允许无音轨的视频")] = False,
    max_bytes: Annotated[int, typer.Option("--max-bytes", help="单个媒体文件字节上限")] = 2 * 1024**3,
    max_pages: Annotated[int, typer.Option("--max-pages")] = 10,
    workers: Annotated[int, typer.Option("--workers", min=1, max=8, help="独立条目并发数；枚举仍有序")] = 1,
    destination: Annotated[Path | None, typer.Option("--destination", help="另外导出到指定目录")] = None,
    vault: Annotated[Path | None, typer.Option("--vault", help="显式 Obsidian Vault 目录")] = None,
    subdir: Annotated[str, typer.Option("--subdir", help="Vault 内目录，不猜测分类")] = "Soota",
    provider: Annotated[
        str | None, typer.Option("--provider", help="auto/opencli/yt-dlp/tikhub/monid/http/local/downie")
    ] = None,
    fallback: Annotated[str | None, typer.Option("--fallback", help="显式允许 tikhub 兜底；仅已验证能力")] = None,
    transcript: Annotated[TranscriptMode, typer.Option("--transcript")] = TranscriptMode.AUTO,
    audio_provider: Annotated[
        str | None, typer.Option("--audio-provider", help="转写用的音频来源：auto/yt-dlp/downie/tikhub/monid")
    ] = None,
    output: Annotated[Path | None, typer.Option("--output")] = None,
    control_output: Annotated[
        Path | None, typer.Option("--control-output", help="本任务的处理记录目录；与原件目录分开")
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    max_cost: Annotated[float | None, typer.Option("--max-cost")] = None,
    max_items: Annotated[int | None, typer.Option("--max-items")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    force: Annotated[bool, typer.Option("--force")] = False,
    prefer_youtube: Annotated[
        bool | None,
        typer.Option(
            "--prefer-youtube/--no-prefer-youtube", help="B站视频检查同名YouTube频道及同一期，匹配后优先YouTube字幕"
        ),
    ] = None,
    exclude_promotions: Annotated[
        bool | None,
        typer.Option("--exclude-promotions/--keep-promotions", help="过滤已标注推广；跨平台开关开启时默认启用"),
    ] = None,
    exclude_range: Annotated[
        list[str] | None, typer.Option("--exclude-range", help="人工或Agent核实的推广区间，起秒:止秒，可重复")
    ] = None,
) -> None:
    if max_items is not None and max_items < 1:
        raise typer.Exit(3)
    run_settings(
        json_output,
        ingest_cmd,
        url,
        want=want,
        optional=optional,
        inputs_file=inputs_file,
        operation=operation,
        params=param,
        params_file=params_file,
        expand=expand,
        language=language,
        subtitle_formats=subtitle_formats,
        input_format=input_format,
        min_height=min_height,
        allow_silent=allow_silent,
        max_bytes=max_bytes,
        max_pages=max_pages,
        workers=workers,
        max_items=max_items,
        destination=destination,
        vault=vault,
        subdir=subdir,
        provider=provider,
        fallback=fallback,
        transcript=transcript,
        audio_provider=audio_provider,
        output=output,
        control_output=control_output,
        max_cost=max_cost,
        dry_run=dry_run,
        force=force,
        prefer_youtube=prefer_youtube,
        exclude_promotions=exclude_promotions,
        exclude_ranges=exclude_range,
    )


@app.command()
def render(
    bundle: Annotated[Path, typer.Option("--bundle", help="manifest.json 或内容包目录")],
    analysis: Annotated[Path, typer.Option("--analysis", help="Analysis JSON")],
    json_output: Annotated[bool, typer.Option("--json")] = False,
    force: Annotated[bool, typer.Option("--force")] = False,
) -> None:
    run_settings(json_output, render_cmd, bundle=bundle, analysis=analysis, force=force)


@app.command("resume")
def jobs_resume(
    job_id: Annotated[str, typer.Argument()],
    max_items: Annotated[int | None, typer.Option("--max-items", help="新的累计条数上限")] = None,
    max_pages: Annotated[int | None, typer.Option("--max-pages", help="新的累计页数上限")] = None,
    max_cost: Annotated[float | None, typer.Option("--max-cost", help="新的总费用上限，已有预留不会清零")] = None,
    workers: Annotated[
        int | None, typer.Option("--workers", min=1, max=8, help="覆盖并保存条目并发数；默认沿用任务设置")
    ] = None,
    analysis: Annotated[Path | None, typer.Option("--analysis", help="Agent 提交 JSON，或包含多项提交的目录")] = None,
    force: Annotated[bool, typer.Option("--force")] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    run_settings(
        json_output,
        resume_task_cmd,
        job_id,
        max_items=max_items,
        max_pages=max_pages,
        max_cost=max_cost,
        workers=workers,
        analysis=analysis,
        force=force,
    )


@app.command("export")
def export_command(
    bundle: Annotated[Path, typer.Option("--bundle")],
    destination: Annotated[Path | None, typer.Option("--destination")] = None,
    vault: Annotated[Path | None, typer.Option("--vault")] = None,
    subdir: Annotated[str, typer.Option("--subdir")] = "Soota",
    json_output: Annotated[bool, typer.Option("--json")] = False,
):
    def perform():
        folder = bundle_folder(bundle)
        target = _target(folder, destination, vault, subdir)
        from soota.errors import InputError

        if folder.resolve() == target.resolve():
            raise InputError("导出目标与原内容包相同。")
        with _bundle_lock(folder), _bundle_lock(target):
            result = export_bundle(folder, destination=destination, vault=vault, subdir=subdir)
        return CommandResult(
            ok=True,
            status="success",
            code="ok",
            exit_code=0,
            message="内容包已导出并保留来源链接。",
            data={"export": str(result)},
        )

    run(json_output, perform)


def main(argv=None):
    configure_stdio()
    try:
        result = app(args=argv, prog_name="lorelab content", standalone_mode=True)
        return result if isinstance(result, int) else 0
    except SystemExit as exc:
        return int(exc.code or 0)
