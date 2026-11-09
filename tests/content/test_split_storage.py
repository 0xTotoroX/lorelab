"""v3 分离存储的语义接续、便携导出与冻结兼容。"""

import json
from pathlib import Path

import pytest
from soota.artifacts.bundle import artifact_path, load_bundle, verify_artifacts
from soota.config import StorageConfig
from soota.errors import InputError
from soota.storage.jobs import bind_job
from soota.storage.task_budget import TaskBudget
from soota.tasks.runner import resume as legacy_resume
from soota.tasks.state import task_folder

from lorelab.content import api
from lorelab.content.analysis import AnalysisSubmission, render_analysis
from lorelab.content.export import export_bundle


def split(settings, tmp_path):
    settings.storage = StorageConfig(
        control_dir=tmp_path / ".lorelab" / "packages", jobs_dir=tmp_path / ".lorelab" / "jobs"
    )
    return settings


def submission_for(folder, target):
    request = json.loads((folder / "analysis-request.json").read_text())
    submission = {key: request[key] for key in ("task_id", "item_id", "context_fingerprint")}
    submission["note_markdown"] = "# Note\n\nA supported note."
    target.write_text(json.dumps(submission))
    return target


def test_v3_waiting_analysis_and_absolute_resume_keep_raw_and_frozen_handoff(settings, article, tmp_path, monkeypatch):
    split(settings, tmp_path)
    first = api.ingest(settings, str(article), want="note", provider="local")
    assert first.code == "waiting_analysis", first.model_dump()
    folder = Path(first.data["output"])
    bundle = load_bundle(folder)
    raw = artifact_path(folder, bundle, "body.md")
    original = raw.read_bytes()
    frozen = (folder / "analysis-request.json").read_bytes()
    submission = submission_for(folder, tmp_path / "submit.json")
    record = settings.jobs_dir / (first.data["job_id"] + ".json")
    settings.storage = StorageConfig(control_dir=tmp_path / "other-control", jobs_dir=tmp_path / "other-jobs")
    settings.output_dir = tmp_path / "other-raw"
    monkeypatch.setattr("soota.tasks.runner.collect_text", lambda *a, **k: pytest.fail("reacquired source"))
    for resume in (api.resume, legacy_resume):
        result = resume(settings, str(record), analysis=submission)
        assert result.ok, result.model_dump()
        assert result.data["job_id"] == first.data["job_id"]
        assert result.data["items"][0]["item_id"] == first.data["items"][0]["item_id"]
        assert raw.read_bytes() == original
        assert (folder / "analysis-request.json").read_bytes() == frozen
    current = load_bundle(folder)
    assert verify_artifacts(folder, current) == []
    assert (folder / "analysis.json").exists() and (folder / "note.md").exists()
    assert {p.name for p in current.raw_root.iterdir()} == {"body.md"}
    assert not settings.jobs_dir.exists() and not settings.output_dir.exists()


def test_v3_render_dispatch_and_portable_export_preserve_all_artifact_bytes(settings, article, tmp_path):
    split(settings, tmp_path)
    first = api.ingest(settings, str(article), want="note", provider="local")
    folder = Path(first.data["output"])
    submission = submission_for(folder, tmp_path / "submit.json")
    assert api.render(settings, bundle=folder, analysis=submission).ok
    bundle = load_bundle(folder)
    original_manifest = (folder / "manifest.json").read_bytes()
    before = {a.path: artifact_path(folder, bundle, a.path).read_bytes() for a in bundle.artifacts}
    exported = export_bundle(folder, destination=tmp_path / "export")
    delivered = load_bundle(exported)
    assert delivered.schema_version == 3
    assert exported.name == ".lorelab"
    assert delivered.raw_root == exported.parent / "raw"
    assert verify_artifacts(exported, delivered) == []
    assert {a.path: artifact_path(exported, delivered, a.path).read_bytes() for a in delivered.artifacts} == before
    assert (folder / "manifest.json").read_bytes() == original_manifest
    assert export_bundle(folder, destination=tmp_path / "export") == exported
    (exported / "note.md").write_text("User edit")
    with pytest.raises(InputError, match="人工修改"):
        export_bundle(folder, destination=tmp_path / "export")
    assert (exported / "note.md").read_text() == "User edit"


def test_v3_rejects_changed_raw_even_when_context_still_matches(settings, article, tmp_path):
    split(settings, tmp_path)
    first = api.ingest(settings, str(article), want="note", provider="local")
    folder = Path(first.data["output"])
    bundle = load_bundle(folder)
    artifact_path(folder, bundle, "body.md").write_text("Changed after handoff")
    with pytest.raises(InputError, match="原始产物"):
        render_analysis(
            folder, AnalysisSubmission(context_fingerprint=bundle.context_fingerprint, note_markdown="Note")
        )
    assert not (folder / "analysis.json").exists()


def test_v2_frozen_analysis_request_is_not_upgraded_by_new_settings(settings, article, tmp_path):
    first = api.ingest(settings, str(article), want="note", provider="local")
    folder = Path(first.data["output"])
    original = (folder / "analysis-request.json").read_bytes()
    request_folder = task_folder(settings, first.data["job_id"])
    budget = TaskBudget(request_folder, None).snapshot()
    record = settings.jobs_dir / (first.data["job_id"] + ".json")
    submission = submission_for(folder, tmp_path / "submit.json")
    split(settings, tmp_path)
    done = api.resume(settings, str(record), analysis=submission)
    assert done.ok, done.model_dump()
    assert (folder / "analysis-request.json").read_bytes() == original
    assert load_bundle(folder).schema_version == 2
    bound, job_id = bind_job(settings, str(record))
    assert task_folder(bound, job_id) == request_folder
    assert TaskBudget(request_folder, None).snapshot() == budget
    assert not settings.storage.control_dir.exists()


def test_cli_scoped_control_output_overrides_library_without_mutating_settings(
    settings, article, tmp_path, monkeypatch
):
    from typer.testing import CliRunner

    from lorelab.content.cli import app

    split(settings, tmp_path)
    original_control = settings.storage.control_dir
    control = tmp_path / "batch" / "bundles"
    raw = tmp_path / "batch" / "raw"
    monkeypatch.setattr("soota.config.load_settings", lambda: settings)
    result = CliRunner().invoke(
        app,
        [
            "ingest",
            str(article),
            "--provider",
            "local",
            "--want",
            "note",
            "--max-cost",
            "0",
            "--output",
            str(raw),
            "--control-output",
            str(control),
            "--json",
        ],
    )
    assert result.exit_code == 2, result.output
    data = json.loads(result.stdout)["data"]
    folder = Path(data["items"][0]["bundle"])
    bundle = load_bundle(folder)
    assert folder.is_relative_to(control)
    assert bundle.raw_root.is_relative_to(raw)
    assert artifact_path(folder, bundle, "body.md").read_bytes() == article.read_bytes()
    assert verify_artifacts(folder, bundle) == []
    assert settings.storage.control_dir == original_control
    assert not original_control.exists()
