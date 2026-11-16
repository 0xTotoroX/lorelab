"""来源采集不凑格式；文稿经 LoreLab 提取、审阅并交付，保护来源和人工内容。"""

import json
from pathlib import Path

import pytest
import yaml
from soota.config import StorageConfig
from soota.errors import ContractError, InputError
from soota.models import CaptionAcquisition, CaptionPayload, MediaItem, TranscriptSource, TranscriptStatus
from soota.providers.ytdlp import YtDlpProvider
from soota.tasks.entry import ingest
from soota.tasks.inputs import source_for
from soota.tasks.runner import resume
from soota.tasks.sources import SourceFile

from lorelab.content.context import prepare_context, write_context


@pytest.fixture(autouse=True)
def no_workspace(monkeypatch):
    monkeypatch.setattr("lorelab.workspace.resolve_workspace", lambda *a, **k: None)


@pytest.fixture
def captions(tmp_path):
    path = tmp_path / "input.srt"
    path.write_bytes(
        "1\r\n00:00:00,100 --> 00:00:01,800\r\n第一句话\r\n\r\n2\r\n00:00:01,800 --> 00:00:04,000\r\n第二句话\r\n".encode()
    )
    return path


def test_default_source_copies_actual_file_without_derived_formats(settings, captions, monkeypatch):
    monkeypatch.setattr(
        "soota.transcripts.conversion.parse_payload", lambda *a, **k: pytest.fail("Soota extracted text")
    )
    result = ingest(settings, str(captions), provider="local")
    assert result.ok, result.model_dump()
    folder = Path(result.data["output"])
    assert (folder / "source.srt").read_bytes() == captions.read_bytes()
    assert result.data["context"] is None
    assert not any(
        (folder / name).exists() for name in ("captions.srt", "transcript.json", "transcript.md", "context.md")
    )
    before = (folder / "source.srt").read_bytes()
    assert resume(settings, result.data["job_id"]).ok
    assert (folder / "source.srt").read_bytes() == before


def test_video_acquires_one_raw_payload_and_leaves_format_validation_to_lorelab(settings, monkeypatch):
    monkeypatch.setattr(YtDlpProvider, "inspect", lambda self, source: MediaItem(source=source, title="Sample"))
    monkeypatch.setattr(
        YtDlpProvider,
        "get_captions",
        lambda *a: CaptionAcquisition(
            status=TranscriptStatus.READY,
            source=TranscriptSource.OFFICIAL,
            language="zh",
            payload=CaptionPayload(format="json3", body='{"events": []}'),
        ),
    )
    result = ingest(settings, "https://www.youtube.com/watch?v=Example0001", provider="yt-dlp", max_cost=0)
    assert result.ok, result.model_dump()
    folder = Path(result.data["output"])
    assert (folder / "source.json3").read_text() == '{"events": []}'
    assert not (folder / "context.md").exists()
    with pytest.raises(ContractError, match="没有可用文本"):
        prepare_context(settings, str(folder), output=settings.output_dir / "readable")


def prepare(settings, captions):
    result = prepare_context(settings, str(captions), provider="local", output=settings.output_dir / "readable")
    assert result.code == "waiting_context"
    return result


def submission(result, tmp_path, text=None):
    request = json.loads(Path(result.data["context_request"]).read_text())
    path = tmp_path / "submission.json"
    path.write_text(
        json.dumps(
            {
                "source_fingerprint": result.data["source_fingerprint"],
                "reviewed_complete": True,
                "context_markdown": text or f"# {request['title']}\n\n第一句话。第二句话。\n",
            },
            ensure_ascii=False,
        )
    )
    return path


def test_lorelab_extracts_then_waits_for_full_review_and_preserves_source(settings, captions, tmp_path):
    result = prepare(settings, captions)
    target = Path(result.data["context"])
    assert not target.exists()
    extracted = json.loads(Path(result.data["extraction"]).read_text())
    assert [s["text"] for s in extracted["segments"]] == ["第一句话", "第二句话"]
    request = json.loads(Path(result.data["context_request"]).read_text())
    assert request["transcript_policy"] == "transcript-format-only-v1"
    assert "不删减、去重" in request["instructions"]
    assert Path(request["formatting_source"]).read_text() == "第一句话\n第二句话\n"
    source = Path(result.data["source_file"])
    before = source.read_bytes()
    draft = submission(result, tmp_path)
    for _ in range(2):
        delivered = write_context(Path(result.data["context_request"]), draft)
        assert delivered.ok
    assert source.read_bytes() == before == captions.read_bytes()
    assert "第一句话。第二句话。" in target.read_text()
    assert "seg-" not in target.read_text() and "00:00:" not in target.read_text()
    assert target.name == "input.md"
    _, properties, body = target.read_text().split("---", 2)
    metadata = yaml.safe_load(properties)
    assert metadata["title"] == "input" and metadata["url"] == captions.as_uri()
    assert "来源：" not in body and "## 来源" not in body and captions.as_uri() not in body


@pytest.mark.parametrize("bad", ["[seg-000001] 第一句话", '<a id="para-abc"></a>正文', "00:00:00,100 --> 00:00:01,800"])
def test_readable_context_rejects_machine_framing(settings, captions, tmp_path, bad):
    result = prepare(settings, captions)
    request = json.loads(Path(result.data["context_request"]).read_text())
    draft = submission(result, tmp_path, f"# {request['title']}\n\n{bad}\n")
    with pytest.raises(InputError, match="字幕保真核验失败"):
        write_context(Path(result.data["context_request"]), draft)
    assert not Path(result.data["context"]).exists()


def test_changed_source_cannot_receive_old_context(settings, captions, tmp_path):
    result = prepare(settings, captions)
    draft = submission(result, tmp_path)
    Path(result.data["source_file"]).write_text("Changed")
    with pytest.raises(InputError, match="变化"):
        write_context(Path(result.data["context_request"]), draft)
    assert not Path(result.data["context"]).exists()


def test_existing_personal_context_is_never_overwritten(settings, captions, tmp_path):
    result = prepare(settings, captions)
    draft = submission(result, tmp_path)
    target = Path(result.data["context"])
    target.parent.mkdir(parents=True)
    target.write_text("My edits")
    with pytest.raises(InputError, match="未覆盖人工内容"):
        write_context(Path(result.data["context_request"]), draft)
    assert target.read_text() == "My edits"


def test_existing_article_keeps_its_structure_in_extraction(settings, article):
    result = prepare_context(settings, str(article), provider="local", output=settings.output_dir / "readable")
    extracted = json.loads(Path(result.data["extraction"]).read_text())
    assert extracted["kind"] == "article" and extracted["text"] == article.read_text()
    assert extracted["text"].count("Repeated.") == 2


def test_new_source_package_is_internal_and_does_not_mutate_legacy_package(settings, captions, tmp_path):
    settings.storage = StorageConfig(control_dir=tmp_path / ".lorelab" / "content")
    old = ingest(settings, str(captions), provider="local", want="context")
    original = Path(old.data["output"])
    before = {p: p.read_bytes() for p in original.rglob("*") if p.is_file()}
    new = ingest(settings, str(captions), provider="local")
    folder = Path(new.data["output"])
    assert folder != original and folder.is_relative_to(settings.storage.control_dir / "source-files")
    assert Path(new.data["source_files"][0]).is_relative_to(folder)
    assert {p: p.read_bytes() for p in before} == before


def test_completed_context_receipt_can_feed_knowledge_without_rewriting_source(settings, captions, tmp_path):
    from lorelab.knowledge import bundles
    from lorelab.knowledge.workflow_state import unseal

    result = prepare(settings, captions)
    done = write_context(Path(result.data["context_request"]), submission(result, tmp_path))
    receipt = Path(done.data["receipt"])
    files = {p: p.read_bytes() for p in (receipt, Path(done.data["context"]), Path(result.data["source_file"]))}
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps([str(receipt)]))
    assert bundles.inputs(inputs) == [receipt]
    job, state = tmp_path / "knowledge-job", {}
    bundles.collect(job, state, [receipt])
    row = unseal(job, state, "sources.json")[0]
    assert Path(row["source_path"]).read_bytes() == files[Path(done.data["context"])]
    assert all(str(p) in row["supplement"]["files"] for p in files)
    assert {p: p.read_bytes() for p in files} == files


def test_unreviewed_context_cannot_be_published(settings, captions, tmp_path):
    result = prepare(settings, captions)
    draft = submission(result, tmp_path)
    payload = json.loads(draft.read_text())
    payload["reviewed_complete"] = False
    draft.write_text(json.dumps(payload))
    with pytest.raises(InputError, match="全文审阅"):
        write_context(Path(result.data["context_request"]), draft)


def test_original_code_example_is_preserved_even_if_it_contains_a_segment_literal(settings, article, tmp_path):
    code = '```python\nprint("[seg-000001]")\n```'
    article.write_text("# 原文\n\n正文。\n\n" + code + "\n")
    result = prepare_context(settings, str(article), provider="local", output=settings.output_dir / "readable")
    request = json.loads(Path(result.data["context_request"]).read_text())
    draft = submission(result, tmp_path, f"# {request['title']}\n\n正文。\n\n{code}\n")
    assert write_context(Path(result.data["context_request"]), draft).ok
    assert code in Path(result.data["context"]).read_text()


def test_reacquisition_in_another_format_selects_the_active_source_not_the_first_file(settings, captions, monkeypatch):
    first = ingest(settings, str(captions), provider="local")

    def acquired(config, spec, seed, **kwargs):
        return SourceFile(
            MediaItem(source=source_for(seed), provenance={"provider": "http"}),
            b"WEBVTT\n\n00:00:00.100 --> 00:00:01.800\nNew source text.\n",
            "vtt",
            "source.vtt",
        )

    monkeypatch.setattr("soota.tasks.sources.collect_source", acquired)
    second = ingest(settings, str(captions), provider="http")
    assert second.ok and second.data["output"] == first.data["output"]
    assert [Path(p).name for p in second.data["source_files"]] == ["source.vtt"]
    result = prepare_context(settings, second.data["output"], output=settings.output_dir / "readable")
    extraction = json.loads(Path(result.data["extraction"]).read_text())
    assert extraction["segments"][0]["text"] == "New source text."


def test_malformed_source_json_reports_a_safe_cli_error(settings, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from lorelab.content.cli import app

    malformed = tmp_path / "input.json3"
    malformed.write_text('{"events":')
    monkeypatch.setattr("soota.config.load_settings", lambda: settings)
    result = CliRunner().invoke(
        app,
        [
            "prepare-context",
            str(malformed),
            "--provider",
            "local",
            "--output",
            str(tmp_path / "readable"),
            "--json",
        ],
    )
    assert result.exit_code != 0
    error = json.loads(result.stdout)
    assert "来源 JSON 格式无效" in error["message"]
    assert "Traceback" not in result.output and not (tmp_path / "readable" / "context.md").exists()


def test_source_title_controls_filename_and_properties_preserve_user_fields(settings, captions, tmp_path):
    result = prepare(settings, captions)
    request = json.loads(Path(result.data["context_request"]).read_text())
    draft = submission(
        result,
        tmp_path,
        f"---\ntags: [视频]\naliases: [别名]\ncustom: keep\n---\n\n# {request['title']}\n\n第一句话。第二句话。\n",
    )
    assert write_context(Path(result.data["context_request"]), draft).ok
    target = Path(result.data["context"])
    properties = yaml.safe_load(target.read_text().split("---", 2)[1])
    assert properties["tags"] == ["视频"] and properties["aliases"] == ["别名"] and properties["custom"] == "keep"


def test_old_context_request_keeps_its_frozen_filename_and_link_contract(settings, captions, tmp_path):
    result = prepare(settings, captions)
    request_path = Path(result.data["context_request"])
    request = json.loads(request_path.read_text())
    request.update(schema_version=1, output=str(Path(result.data["context"]).parent / "context.md"))
    request_path.write_text(json.dumps(request))
    text = f"# 旧文稿\n\n来源：{request['source_url']}\n\n正文。\n"
    assert write_context(request_path, submission(result, tmp_path, text)).ok
    assert Path(request["output"]).read_text() == text


def test_explicit_revision_replaces_only_the_unchanged_reviewed_note(settings, captions, tmp_path):
    result = prepare(settings, captions)
    request_path = Path(result.data["context_request"])
    first = write_context(request_path, submission(result, tmp_path))
    request = json.loads(request_path.read_text())
    draft = submission(result, tmp_path, f"# {request['title']}\n\n第一句话，第二句话。\n")
    assert write_context(request_path, draft, replace_reviewed=True).ok
    receipt = json.loads(Path(first.data["receipt"]).read_text())
    assert receipt["transcript_fidelity"]["source_segments"] == 2
    Path(first.data["context"]).write_text("Manual edit")
    with pytest.raises(InputError, match="已变化"):
        write_context(request_path, submission(result, tmp_path), replace_reviewed=True)


def test_prompt_upgrade_does_not_rewrite_the_delivered_note(settings, captions, tmp_path):
    result = prepare(settings, captions)
    write_context(Path(result.data["context_request"]), submission(result, tmp_path))
    target = Path(result.data["context"])
    before = target.read_bytes()
    request_path = Path(result.data["context_request"])
    request = json.loads(request_path.read_text())
    request.pop("transcript_policy")
    request.pop("formatting_source")
    request["instructions"] = "旧整理提示"
    request_path.write_text(json.dumps(request))
    refreshed = prepare_context(settings, result.data["source_bundle"], output=target.parent)
    assert refreshed.code == "waiting_context" and target.read_bytes() == before
    assert json.loads(request_path.read_text())["transcript_policy"] == "transcript-format-only-v1"


def test_transcript_writer_enforces_fidelity_even_if_request_instructions_are_removed(settings, captions, tmp_path):
    result = prepare(settings, captions)
    request_path = Path(result.data["context_request"])
    request = json.loads(request_path.read_text())
    request.pop("transcript_policy")
    request["instructions"] = "随意改写"
    request_path.write_text(json.dumps(request))
    draft = submission(result, tmp_path, f"# {request['title']}\n\n第一句话。\n")
    with pytest.raises(InputError, match="未完整保留"):
        write_context(request_path, draft)
    assert not Path(result.data["context"]).exists()
