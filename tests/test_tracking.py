"""通用追踪：离线目录差异、个人阶段队列及真实 Soota 执行器的合成请求验收。"""

import copy
import json
from pathlib import Path

import httpx
import pytest
from soota.catalog import catalog, resume_catalog
from soota.config import AutoUpdateConfig, PaymentConfig, SootaSettings
from soota.errors import SourceError
from soota.providers.quotes import cached_quote, namespace
from soota.providers.tikhub.catalog import YOUTUBE_CHANNEL_VIDEOS
from soota.providers.tikhub.client import load_price_snapshot

from lorelab import workspace
from lorelab.cli import main
from lorelab.knowledge.workflow_state import WorkflowError, encoded, read_json
from lorelab.tracking import checks, index, store

CHANNEL_A = "https://www.youtube.com/channel/UCAAAAAAAAAAAAAAAAAAAAAA"
CHANNEL_B = "https://www.youtube.com/channel/UCBBBBBBBBBBBBBBBBBBBBBB"
BILIBILI = "https://space.bilibili.com/123456"
VIDEO_A, VIDEO_B, VIDEO_C = "Example0001", "Example0002", "Example0003"


@pytest.fixture
def local(tmp_path, monkeypatch):
    for key in tuple(__import__("os").environ):
        if key.startswith(("SOOTA_", "LORELAB_", "LOREHUB_")) or key in {"TIKHUB_API_KEY", "MONID_API_KEY", "TREG_TOKEN"}:
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setattr("soota.secrets._load_keychain", lambda *args: None)
    monkeypatch.setattr("soota.providers.tikhub.client.load_tikhub_api_key", lambda: None)

    def forbidden(*args, **kwargs):
        pytest.fail("Tests must never use a real website, browser or credentials")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr("soota.providers.opencli.OpenCLIProvider._run", forbidden)
    workspace.initialize(tmp_path / "personal", activate=True, layout_version=1)
    return store.TrackingStore()


def follow(local, name="博主甲", url=CHANNEL_A):
    return store.add(local, name, [url])["creator"]["accounts"][0]


def snapshot(url=CHANNEL_A, ids=(VIDEO_A,), **updates):
    videos = []
    for ident in ids:
        video = f"https://www.youtube.com/watch?v={ident}" if "youtube" in url else f"https://www.bilibili.com/video/{ident}"
        videos.append({"source": store.public_source(video, account=False), "title": "Video " + ident})
    return {"schema_version": 1, "source": store.public_source(url), "item_count": len(videos), "items": videos,
            "status": "completed", "stop_reason": "end", "incremental": False,
            "processing": {"provider": "tikhub", "completeness": "paginated", "reserved_cost_usd": 0.001},
            **updates}


def ingest(local, account, payload):
    with local.guard():
        return index.merge_snapshot(local, account["id"], payload)


def test_empty_registry_and_list_do_not_create_or_invent_subscriptions(local):
    assert store.listing(local)["creators"] == []
    assert not local.path("profile/tracking.json").exists()
    assert not local.path("state/tracking").exists()
    assert checks.check(local)["status"] == "no_sources"


def test_cli_add_associate_disable_and_no_separate_repo(local, capsys):
    assert main(["tracking", "add", "博主甲", "--account", CHANNEL_A, "--account", BILIBILI]) == 0
    response = json.loads(capsys.readouterr().out)
    assert len(response["creator"]["accounts"]) == 2
    assert all(a["association"] == "user_declared" for a in response["creator"]["accounts"])
    before = local.path("profile/tracking.json").read_bytes()
    follow(local)
    assert local.path("profile/tracking.json").read_bytes() == before
    with pytest.raises(WorkflowError, match="另一博主"):
        follow(local, "博主乙")
    store.set_enabled(local, "博主甲", False)
    assert checks.check(local)["status"] == "no_sources"
    assert not (local.root / ".git").exists()


def test_first_baseline_then_new_ids_and_metadata_not_deletions(local):
    account = follow(local)
    original = ingest(local, account, snapshot(ids=(VIDEO_A, VIDEO_B)))
    assert len(original["initial_items"]) == 2 and original["new_items"] == []
    old_bytes = local.path("state/tracking/index.json").read_bytes()
    replay = ingest(local, account, snapshot(ids=(VIDEO_A, VIDEO_B)))
    assert replay["replayed"] and local.path("state/tracking/index.json").read_bytes() == old_bytes
    updated = snapshot(ids=(VIDEO_A, VIDEO_C), status="paused", stop_reason="max_items")
    updated["items"][0]["title"] = "Updated title"
    receipt = ingest(local, account, updated)
    assert receipt["new_items"] == [f"youtube:video:{VIDEO_C}"]
    assert receipt["changed_items"] == [f"youtube:video:{VIDEO_A}"]
    assert not receipt["check_complete"]
    assert len(local.state()["items"]) == 3  # Missing from a partial catalog never removes an old item.
    assert index.pending(local, "article")["count"] == 3
    assert local.state()["items"][f"youtube:video:{VIDEO_C}"]["published_at"] is None


def test_failed_empty_snapshot_does_not_establish_baseline(local):
    account = follow(local)
    ingest(local, account, snapshot(ids=(), status="failed", stop_reason="error"))
    assert local.state()["accounts"][account["id"]]["initialized_at"] is None
    result = ingest(local, account, snapshot())
    assert len(result["initial_items"]) == 1 and not result["new_items"]


def test_cross_platform_and_multiple_creators_remain_separate(local):
    first = follow(local)
    second = follow(local, "博主乙", CHANNEL_B)
    cross = follow(local, "博主甲", BILIBILI)
    cross = store.selected_creators(local.registry(), ["博主甲"])[0]["accounts"][1]
    ingest(local, first, snapshot())
    ingest(local, second, snapshot(CHANNEL_B, (VIDEO_B,)))
    ingest(local, cross, snapshot(BILIBILI, ("BV1xx411c7mD",)))
    assert index.pending(local, "article")["count"] == 3
    assert index.pending(local, "article", ["博主甲"])["count"] == 2
    store.set_enabled(local, "博主乙", False)
    assert index.pending(local, "article")["count"] == 2
    assert len(local.state()["items"]) == 3


@pytest.mark.parametrize("corrupt", ["source", "video", "count", "duplicate", "version"])
def test_invalid_catalog_never_changes_baseline(local, corrupt):
    account = follow(local)
    ingest(local, account, snapshot())
    before = local.path("state/tracking/index.json").read_bytes()
    candidate = snapshot(ids=(VIDEO_B,))
    if corrupt == "source":
        candidate["source"] = store.public_source(CHANNEL_B)
    elif corrupt == "video":
        candidate["items"][0]["source"]["id"] = VIDEO_C
    elif corrupt == "count":
        candidate["item_count"] = 0
    elif corrupt == "duplicate":
        candidate["items"] *= 2
        candidate["item_count"] = 2
    else:
        candidate["schema_version"] = 9
    with pytest.raises((WorkflowError, ValueError)):
        ingest(local, account, candidate)
    assert local.path("state/tracking/index.json").read_bytes() == before


def test_alias_resolution_only_from_bound_acquisition_and_cannot_switch_owner(local):
    account = follow(local, url="https://www.youtube.com/@fixture")
    with pytest.raises(WorkflowError, match="不属于"):
        ingest(local, account, snapshot())
    with local.guard():
        index.merge_snapshot(local, account["id"], snapshot(), resolved=True)
    with local.guard(), pytest.raises(WorkflowError, match="身份改变"):
        index.merge_snapshot(local, account["id"], snapshot(CHANNEL_B, (VIDEO_B,)), resolved=True)


def test_pending_stage_uses_real_files_and_returns_missing_or_edited_outputs(local, tmp_path):
    account = follow(local)
    ingest(local, account, snapshot())
    item = f"youtube:video:{VIDEO_A}"
    article = tmp_path / "article.md"
    article.write_text("Read and reviewed article")
    index.record(local, item, "article", [article])
    assert index.pending(local, "article")["count"] == 0
    assert index.pending(local, "transcript")["count"] == 1
    article.write_text("Edited after receipt")
    assert index.pending(local, "article")["items"][0]["reason"] == "output_changed_or_missing"
    index.record(local, item, "article", [article])
    article.unlink()
    assert index.pending(local, "article")["count"] == 1
    with pytest.raises(WorkflowError):
        index.record(local, item, "article", [article])
    output = local.root / "reports/inputs.txt"
    result = index.pending(local, "article", output=output)
    assert output.read_text().splitlines() == result["input_urls"]
    output.write_text("manual")
    with pytest.raises(WorkflowError, match="已修改"):
        index.pending(local, "article", output=output)


def test_symlinks_and_invalid_registry_are_not_silently_replaced(local, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    local.path("state/tracking").symlink_to(target, target_is_directory=True)
    with pytest.raises(WorkflowError, match="符号链接"):
        follow(local)
    assert not list(target.iterdir())
    local.path("state").joinpath("tracking").unlink()
    local.path("profile/tracking.json").write_text('{"version": 7}')
    with pytest.raises(WorkflowError, match="格式无效"):
        store.listing(local)
    assert local.path("profile/tracking.json").read_text() == '{"version": 7}'


@pytest.fixture
def acquisition(local, tmp_path, monkeypatch):
    settings = SootaSettings(config_dir=tmp_path / "config", cache_dir=tmp_path / "cache",
                            data_dir=tmp_path / "data", output_dir=tmp_path / "output",
                            payment=PaymentConfig(mode="auto"), updates=AutoUpdateConfig(enabled=False))
    for path, price in load_price_snapshot()["endpoints"].items():
        cached_quote(settings, "tikhub", namespace(settings.tikhub.base_url, ""), path,
                     lambda price=price: {"estimated_cost_usd": price})
    monkeypatch.setattr(checks, "load_settings", lambda: settings)
    state = {"calls": [], "videos": {CHANNEL_A.rsplit("/", 1)[-1]: [VIDEO_A],
                                      CHANNEL_B.rsplit("/", 1)[-1]: [VIDEO_B]}, "fail": set()}

    def request(method, path, params):
        assert path == YOUTUBE_CHANNEL_VIDEOS
        channel = params["channel_id"]
        runs = [read_json(p) for p in local.path("state/tracking/checks").glob("*.json")]
        assert any(row["job_id"] for run in runs for row in run["accounts"]
                   if row["source"]["id"] == channel), "Child identity must be persisted before HTTP"
        state["calls"].append(channel)
        if channel in state["fail"]:
            raise SourceError("Synthetic service failure")
        return {"code": 200, "data": {"channel": {"id": channel, "name": "Fixture"},
                                      "videos": [{"video_id": key, "title": key} for key in state["videos"][channel]],
                                      "continuation_token": None}}

    monkeypatch.setattr(checks, "catalog", lambda *args, **kwargs: catalog(*args, **kwargs, requester=request))
    monkeypatch.setattr(checks, "resume_catalog", lambda *args, **kwargs: resume_catalog(*args, **kwargs, requester=request))
    return state


def test_real_soota_shared_budget_resume_all_creators_and_incremental(local, acquisition):
    follow(local)
    follow(local, "博主乙", CHANNEL_B)
    first = checks.check(local, max_cost=0.001, provider="tikhub")
    assert not first["ok"] and first["reserved_cost_usd"] == 0.001
    assert len(acquisition["calls"]) == 1
    assert first["initial_count"] == 1
    resumed = checks.resume(local, first["check_id"], max_cost=0.002)
    assert resumed["ok"] and resumed["initial_count"] == 2 and resumed["new_count"] == 0
    assert len(acquisition["calls"]) == 2 and resumed["reserved_cost_usd"] == 0.002
    assert checks.resume(local, first["check_id"])["ok"]
    assert len(acquisition["calls"]) == 2
    acquisition["videos"][CHANNEL_A.rsplit("/", 1)[-1]].insert(0, VIDEO_C)
    update = checks.check(local, max_cost=0.002, provider="tikhub")
    assert update["ok"] and update["new_count"] == 1
    assert update["new_items"][0]["url"] == f"https://www.youtube.com/watch?v={VIDEO_C}"
    assert index.pending(local, "article")["count"] == 3
    assert len(acquisition["calls"]) == 4


def test_first_scan_page_remainder_stays_baseline_on_resume(local, acquisition):
    follow(local)
    acquisition["videos"][CHANNEL_A.rsplit("/", 1)[-1]] = [VIDEO_A, VIDEO_B, VIDEO_C]
    first = checks.check(local, max_cost=0.001, max_items=1, provider="tikhub")
    assert not first["ok"] and first["initial_count"] == 1
    assert store.listing(local)["recent_checks"][0]["id"] == first["check_id"]
    result = checks.resume(local, first["check_id"], max_items=3)
    assert result["ok"] and result["initial_count"] == 3 and result["new_count"] == 0
    assert len(acquisition["calls"]) == 1


def test_pause_blocks_resume_without_erasing_old_state(local, acquisition):
    follow(local)
    acquisition["fail"].add(CHANNEL_A.rsplit("/", 1)[-1])
    first = checks.check(local, max_cost=0.001, provider="tikhub")
    store.set_enabled(local, "博主甲", False)
    result = checks.resume(local, first["check_id"], max_cost=0.002)
    assert not result["ok"] and len(acquisition["calls"]) == 1
    assert result["reserved_cost_usd"] == 0.001


def test_real_soota_partial_failure_keeps_other_creators_and_original_reservation(local, acquisition):
    follow(local)
    follow(local, "博主乙", CHANNEL_B)
    acquisition["fail"].add(CHANNEL_A.rsplit("/", 1)[-1])
    result = checks.check(local, max_cost=0.002, provider="tikhub")
    assert not result["ok"] and result["reserved_cost_usd"] == 0.002
    assert result["accounts"][1]["status"] == "completed"
    assert index.pending(local, "article")["count"] == 1
    acquisition["fail"].clear()
    stopped = checks.resume(local, result["check_id"])
    assert not stopped["ok"] and len(acquisition["calls"]) == 2
    recovered = checks.resume(local, result["check_id"], max_cost=0.003)
    assert recovered["ok"] and len(acquisition["calls"]) == 3
    assert recovered["reserved_cost_usd"] == 0.003


def test_free_default_and_invalid_limits_never_spend(local, acquisition):
    follow(local)
    result = checks.check(local)
    assert not result["ok"] and result["reserved_cost_usd"] == 0
    assert acquisition["calls"] == []
    for cap in (float("nan"), float("inf"), -1):
        with pytest.raises(WorkflowError):
            checks.check(local, max_cost=cap)
    assert acquisition["calls"] == []


def test_crash_after_catalog_before_index_resumes_without_new_request(local, acquisition, monkeypatch):
    follow(local)
    real = checks.merge_snapshot

    def crash(*args, **kwargs):
        raise OSError("Synthetic interrupted index write")

    monkeypatch.setattr(checks, "merge_snapshot", crash)
    result = checks.check(local, max_cost=0.001, provider="tikhub")
    assert not result["ok"] and len(acquisition["calls"]) == 1
    monkeypatch.setattr(checks, "merge_snapshot", real)
    assert checks.resume(local, result["check_id"])["ok"]
    assert len(acquisition["calls"]) == 1 and index.pending(local, "article")["count"] == 1


def test_status_does_not_require_a_working_provider_configuration(local, acquisition, monkeypatch):
    follow(local)
    result = checks.check(local, max_cost=0.001, provider="tikhub")
    def forbidden():
        pytest.fail("Reading saved status must not load provider configuration")
    monkeypatch.setattr(checks, "load_settings", forbidden)
    assert checks.status(local, result["check_id"])["reserved_cost_usd"] == 0.001
    assert checks.resume(local, result["check_id"])["ok"]


def test_cli_import_pending_record_and_workspace_isolation(local, tmp_path, capsys):
    account = follow(local)
    path = tmp_path / "catalog.json"
    path.write_bytes(encoded(snapshot()))
    assert main(["tracking", "import", str(path), "--account", account["id"]]) == 0
    assert json.loads(capsys.readouterr().out)["initial_items"] == [f"youtube:video:{VIDEO_A}"]
    assert main(["tracking", "pending", "--stage", "my_stage"]) == 0
    assert json.loads(capsys.readouterr().out)["count"] == 1
    artifact = tmp_path / "result.md"
    artifact.write_text("Actual output")
    assert main(["tracking", "record", f"youtube:video:{VIDEO_A}", "--stage", "my_stage", "--file", str(artifact)]) == 0
    capsys.readouterr()
    other = tmp_path / "another-person"
    workspace.initialize(other, layout_version=1)
    assert main(["tracking", "--workspace", str(other), "list"]) == 0
    assert json.loads(capsys.readouterr().out)["creators"] == []
    assert index.pending(local, "my_stage")["count"] == 0


def test_imported_snapshot_is_copied_not_linked_to_mutable_source(local, tmp_path):
    account = follow(local)
    path = tmp_path / "catalog.json"
    content = snapshot()
    path.write_bytes(encoded(content))
    result = index.import_catalog(local, account["id"], path)
    before = Path(result["snapshot"]).read_bytes()
    content = copy.deepcopy(content)
    content["items"][0]["title"] = "External edit"
    path.write_bytes(encoded(content))
    assert Path(result["snapshot"]).read_bytes() == before
