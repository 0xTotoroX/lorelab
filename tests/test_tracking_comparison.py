"""账号证据与成本小样：实执行器替身采集、持久绑定、预算及恢复边界。"""

import copy
from pathlib import Path

import httpx
import pytest
from soota.config import AutoUpdateConfig, SootaSettings, StorageConfig
from soota.errors import SourceError
from soota.models import CaptionAcquisition, CaptionPayload, CommandResult, MediaItem, RequestRecord
from soota.providers.ytdlp import YtDlpProvider
from soota.routing import recognize
from soota.storage.task_budget import TaskBudget
from soota.tasks.state import task_folder

from lorelab import workspace
from lorelab.knowledge.workflow_state import WorkflowError, read_json
from lorelab.tracking import comparison, identity, store

CHANNEL = "https://www.youtube.com/channel/UCAAAAAAAAAAAAAAAAAAAAAA"
BILI = "https://space.bilibili.com/123456"
YOUTUBE_VIDEO = "https://www.youtube.com/watch?v=Example0001"
BILI_VIDEO = "https://www.bilibili.com/video/BV1xx411c7mD"


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(tmp_path / "config.json"))
    workspace.initialize(tmp_path / "personal", activate=True, layout_version=1)
    settings = SootaSettings(config_dir=tmp_path / "config", data_dir=tmp_path / "data",
                             cache_dir=tmp_path / "cache", output_dir=tmp_path / "output",
                             auto_update=AutoUpdateConfig(enabled=False))
    monkeypatch.setattr(comparison, "load_settings", lambda: settings)
    monkeypatch.setattr(identity, "load_settings", lambda: settings)
    monkeypatch.setattr("soota.secrets._load_keychain", lambda *args: None)

    def forbidden(*args, **kwargs):
        pytest.fail("No live network, browser or model in tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr("soota.providers.opencli.OpenCLIProvider._run", forbidden)
    return store.TrackingStore(tmp_path / "personal")


def evidence(local, linked=True):
    creator = store.add(local, "创作者甲", [CHANNEL, BILI])["creator"]
    accounts = creator["accounts"]
    profiles = [{"account_id": a["id"], "aliases": [a["source"]["canonical_url"]],
                 "source": a["source"], "name": "创作者甲", "description": BILI if i == 0 and linked else ""}
                for i, a in enumerate(accounts)]
    videos = []
    for url in (YOUTUBE_VIDEO, BILI_VIDEO):
        item = MediaItem(source=recognize(url), title="样本第一期：技术的完整介绍", creator="创作者甲",
                         duration_seconds=10, published_at="2026-01-01T00:00:00Z",
                         extras={"channel_url": CHANNEL} if url == YOUTUBE_VIDEO else {"uploader_url": BILI})
        videos.append({"item": item.model_dump(mode="json"), "requests": []})
    return {"accounts": accounts, "profiles": profiles, "videos": videos, "errors": []}


def test_crosslink_anchor_and_same_name_not_reverse_mentions(local):
    snap = evidence(local)
    anchor = snap["accounts"][0]["id"]
    result = identity.evaluate(snap, anchor)
    assert result["status"] == "linked" and result["episode_candidates"][0]["metadata_match"]
    snap["profiles"][0]["description"] = ""
    assert identity.evaluate(snap, anchor)["status"] == "needs_review"
    snap["profiles"][1]["description"] = CHANNEL
    assert identity.evaluate(snap, anchor)["status"] == "needs_review"
    snap["profiles"][0]["description"] = BILI + "999"
    assert identity.evaluate(snap, anchor)["status"] == "needs_review"


def test_unrelated_video_description_cannot_prove_account(local):
    snap = evidence(local, linked=False)
    snap["videos"][0]["item"]["extras"] = {"channel_url": CHANNEL.replace("AAA", "BBB"), "description": BILI}
    result = identity.evaluate(snap, snap["accounts"][0]["id"])
    assert result["status"] == "needs_review" and not result["evidence"]
    assert len(result["samples"]) == 1


def test_owner_uses_appended_id_not_id_inside_display_name():
    item = MediaItem(source=recognize(BILI_VIDEO), creator="昵称(mid: 123456) (mid: 999999)")
    assert identity.owner(item) == "bilibili:user:999999"


def test_identity_report_hash_and_registry_binding(local, monkeypatch):
    snap = evidence(local)
    monkeypatch.setattr(identity, "_capture", lambda *args: snap)
    result = identity.verify(local, "创作者甲", samples=[YOUTUBE_VIDEO, BILI_VIDEO])
    assert identity.status(local, result["id"])["status"] == "linked"
    Path(result["snapshot"]).write_text("{}")
    with pytest.raises(WorkflowError, match="证据已改变"):
        identity.status(local, result["id"])


def install_fake_captions(monkeypatch, fail_bili=False):
    calls = []
    failed = [fail_bili]

    def inspect(self, source, **kwargs):
        calls.append(source.platform)
        return MediaItem(source=source, title="样本", duration_seconds=10, language="zh")

    def captions(self, item):
        if item.source.platform == "bilibili" and failed[0]:
            raise SourceError("synthetic access failure")
        return CaptionAcquisition(status="ready", source="official", language="zh",
                                  payload=CaptionPayload(format="json3", body={"events": [
                                      {"tStartMs": 0, "dDurationMs": 10000, "segs": [{"utf8": "完整的测试字幕。"}]}]}))

    monkeypatch.setattr(YtDlpProvider, "inspect", inspect)
    monkeypatch.setattr(YtDlpProvider, "get_captions", captions)
    monkeypatch.setattr(comparison, "preview", lambda *args, **kwargs: {"quoted_steps_usd": 0, "estimate_complete": True})
    return calls, failed


@pytest.mark.parametrize("version", [1, 2])
def test_tracking_private_jobs_ignore_global_storage_and_v2_separates_raw(local, tmp_path, monkeypatch, version):
    from soota.artifacts.bundle import artifact_path, load_bundle, verify_artifacts

    root = tmp_path / f"layout-{version}"
    workspace.initialize(root, layout_version=version)
    selected = store.TrackingStore(root)
    inherited = comparison.load_settings()
    inherited.storage = StorageConfig(control_dir=tmp_path / "other-control", jobs_dir=tmp_path / "other-jobs")
    install_fake_captions(monkeypatch)
    planned = comparison.create(selected, [YOUTUBE_VIDEO, BILI_VIDEO], providers=["yt-dlp"])
    result = comparison.resume(selected, planned["id"])
    assert result["status"] == "completed" and result["rows"][0]["quality"]["usable"]
    folder = Path(result["rows"][0]["result"]["items"][0]["bundle"])
    bundle = load_bundle(folder)
    assert verify_artifacts(folder, bundle) == []
    assert not (tmp_path / "other-control").exists() and not (tmp_path / "other-jobs").exists()
    if version == 2:
        assert bundle.schema_version == 3 and folder.is_relative_to(root / ".lorelab")
        assert artifact_path(folder, bundle, "transcript.md").is_relative_to(root / "资料")
        assert not list((root / "资料").rglob("manifest.json"))
        assert not list((root / "资料").rglob("context.md"))
    else:
        assert bundle.schema_version == 2 and folder.is_relative_to(root / "materials")


def test_real_executor_plan_run_failure_resume_and_artifact_drift(local, monkeypatch):
    calls, failed = install_fake_captions(monkeypatch, fail_bili=True)
    planned = comparison.create(local, [YOUTUBE_VIDEO, BILI_VIDEO], providers=["yt-dlp"])
    assert not calls and planned["status"] == "planned"
    result = comparison.resume(local, planned["id"])
    assert result["status"] == "partial"
    assert result["rows"][0]["quality"]["usable"] and not result["rows"][1]["quality"]["usable"]
    ids = [r["job_id"] for r in result["rows"]]
    assert result["actual_cost_usd"] == 0 and not result["selection_ready"]
    failed[0] = False
    result = comparison.resume(local, planned["id"])
    assert result["status"] == "completed" and [r["job_id"] for r in result["rows"]] == ids
    assert calls.count("youtube") == 1 and calls.count("bilibili") == 2
    assert all(r["quality"]["usable"] for r in result["rows"])
    assert len(result["rows"][1]["attempts"]) == 2
    Path(result["rows"][0]["quality"]["files"][0]).write_text("changed")
    checked = comparison.status(local, result["id"])
    assert checked["cheapest_usable_rows"] == ["2"]


def test_shared_budget_and_pre_dispatch_binding(local, monkeypatch):
    monkeypatch.setattr(comparison, "preview", lambda *args, **kwargs: {"quoted_steps_usd": .3})
    caps = []

    def execute(settings, spec, *, job):
        record = next(local.path("state/tracking/comparisons").glob("*.json"))
        assert any(row["job_id"] == job.id for row in read_json(record)["rows"])
        caps.append(spec.max_cost)
        TaskBudget(task_folder(settings, job.id), spec.max_cost).reserve(
            RequestRecord(endpoint="test:bill", billed=True, estimated_cost_usd=.3))
        return CommandResult(ok=True, status="success", code="ok", exit_code=0, message="test", data={"items": []})

    monkeypatch.setattr(comparison, "execute", execute)
    result = comparison.create(local, [YOUTUBE_VIDEO, BILI_VIDEO], providers=["tikhub"], max_cost=.5, execute_now=True)
    assert caps == [.5, .2] and result["reserved_cost_usd"] == .3
    assert result["actual_cost_usd"] is None and result["status"] == "partial"
    with pytest.raises(WorkflowError, match="不得降低"):
        comparison.resume(local, result["id"], max_cost=.1)


def test_tail_only_captions_cannot_win_cost_comparison(local, monkeypatch):
    install_fake_captions(monkeypatch)
    monkeypatch.setattr(YtDlpProvider, "get_captions", lambda self, item: CaptionAcquisition(
        status="ready", source="official", language="zh", payload=CaptionPayload(format="json3", body={"events": [
            {"tStartMs": 9000, "dDurationMs": 1000, "segs": [{"utf8": "只有结尾"}]}]})))
    result = comparison.create(local, [YOUTUBE_VIDEO, BILI_VIDEO], providers=["yt-dlp"], execute_now=True)
    assert result["execution_status"] == "completed" and result["status"] == "needs_review"
    assert not result["ok"] and not result["cheapest_usable_rows"]
    assert result["rows"][0]["quality"]["timeline_coverage_ratio"] == .1


def test_bilibili_auto_track_language_is_chinese_and_other_language_cannot_win(local, monkeypatch):
    install_fake_captions(monkeypatch)
    monkeypatch.setattr(YtDlpProvider, "get_captions", lambda self, item: CaptionAcquisition(
        status="ready", source="auto", language="ai-zh" if item.source.platform == "bilibili" else "en",
        payload=CaptionPayload(format="json3", body={"events": [
            {"tStartMs": 0, "dDurationMs": 10000, "segs": [{"utf8": "完整字幕"}]}]})))
    result = comparison.create(local, [YOUTUBE_VIDEO, BILI_VIDEO], providers=["yt-dlp"], execute_now=True)
    assert result["cheapest_usable_rows"] == ["2"]
    assert result["rows"][1]["quality"]["language"] == "ai-zh"


def test_billing_discrepancy_stops_other_paid_samples_and_resume(local, monkeypatch):
    comparison.load_settings().treg.enabled = True
    monkeypatch.setattr(comparison, "preview", lambda *args, **kwargs: {"quoted_steps_usd": .1})
    calls = []

    def execute(settings, spec, *, job):
        calls.append(job.id)
        budget = TaskBudget(task_folder(settings, job.id), spec.max_cost)
        budget.reserve(RequestRecord(endpoint="test:bill", billed=True, estimated_cost_usd=.1))
        budget.block("treg_actual_cost_exceeds_quote")
        return CommandResult(ok=False, status="partial", code="billing", exit_code=2, message="test", data={})

    monkeypatch.setattr(comparison, "execute", execute)
    result = comparison.create(local, [YOUTUBE_VIDEO, BILI_VIDEO], providers=["treg"], max_cost=.2, execute_now=True)
    assert len(calls) == 1 and result["rows"][1]["job_id"] is None
    assert result["billing_blocks"] == [{"row_id": "1", "reason": "treg_actual_cost_exceeds_quote"}]
    result = comparison.resume(local, result["id"], max_cost=1)
    assert len(calls) == 1 and result["rows"][1]["job_id"] is None


def test_comparison_rejects_catalog_and_wrong_identity_samples(local, monkeypatch):
    with pytest.raises(WorkflowError):
        comparison.create(local, [CHANNEL, BILI_VIDEO])
    snap = evidence(local)
    monkeypatch.setattr(identity, "_capture", lambda *args: snap)
    result = identity.verify(local, "创作者甲")
    with pytest.raises(WorkflowError, match="未在身份报告"):
        comparison.create(local, [YOUTUBE_VIDEO.replace("0001", "0002"), BILI_VIDEO], identity_id=result["id"])


def test_changed_account_list_invalidates_old_identity(local, monkeypatch):
    snap = evidence(local)
    monkeypatch.setattr(identity, "_capture", lambda *args: copy.deepcopy(snap))
    result = identity.verify(local, "创作者甲")
    store.add(local, "创作者甲", ["https://space.bilibili.com/987654"])
    with pytest.raises(WorkflowError, match="账号名单"):
        identity.load(local, result["id"])
