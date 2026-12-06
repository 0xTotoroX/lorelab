"""真实 JobStore 写入与只读观测投影的契约检查。"""
import json
from pathlib import Path

import pytest
from soota.storage.jobs import JobStore

from lorelab.monitor.records import RecordStore


def snapshot(root):
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


def test_missing_roots_are_not_created(tmp_path):
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    assert reader.list() == {"runs": [], "unreadable": 0, "readOnly": True}
    assert list(tmp_path.iterdir()) == []


def test_real_jobstore_updates_read_only_and_partial_steps(tmp_path):
    writer = JobStore(tmp_path / "soota/jobs")
    record = writer.create({"kind": "content-task", "status": "partial", "expanded": True, "items": [
        {"item_id": "one", "steps": {"content": {"status": "completed", "provider": "http", "artifacts": ["context.md"]}}},
        {"item_id": "two", "steps": {"content": {"status": "failed", "error": {
            "message": "请求失败 token=syntheticsecret123 https://example.com/?cookie=private", "hint": "检查原始记录"}}}},
    ]})
    record["items"][1]["errors"] = [record["items"][1]["steps"]["content"]["error"]]
    writer.save(record)
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    before = snapshot(tmp_path)
    index = reader.list()
    detail = reader.detail(index["runs"][0]["id"])
    assert detail["status"] == "attention"
    content = next(s for s in detail["steps"] if s["id"] == "content")
    assert content["statusLabel"] == "部分完成"
    assert content["counts"] == [{"label": "已完成", "count": 1}, {"label": "失败", "count": 1}]
    assert detail["events"][0]["status"] == "failed"
    assert len(detail["events"]) == 3  # 来源、成功步骤和失败步骤；重复错误只呈现一次。
    assert detail["historyAvailable"] is False
    assert not any("time" in event for event in detail["events"])
    serialized = json.dumps(detail, ensure_ascii=False)
    assert "syntheticsecret123" not in serialized and "?cookie=" not in serialized
    assert "analysis" not in [s["id"] for s in detail["steps"]]
    assert snapshot(tmp_path) == before
    record["status"] = "completed"
    record["items"][1]["steps"]["content"] = {"status": "completed"}
    writer.save(record)
    assert reader.detail(detail["id"])["status"] == "complete"


def test_legacy_job_does_not_invent_pipeline_or_read_outputs(tmp_path):
    writer = JobStore(tmp_path / "soota/jobs")
    writer.create({"status": "completed", "output": "/do/not/read", "source": {"url": "https://example.com/?secret=123"}})
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    result = reader.detail(reader.list()["runs"][0]["id"])
    assert [s["name"] for s in result["steps"]] == ["任务结果"]
    assert "secret" not in json.dumps(result)


def test_knowledge_state_is_read_without_lock_or_remote_validation(tmp_path):
    folder = tmp_path / "knowledge" / "study-one"
    folder.mkdir(parents=True)
    state = {"job": str(folder), "schema_version": 1, "kind": "study", "status": "waiting_review",
             "sealed": {"spec.json": "hash", "articles.json": "hash"}}
    (folder / "job.json").write_text(json.dumps(state))
    reader = RecordStore(tmp_path / "soota", [folder.parent])
    before = snapshot(tmp_path)
    result = reader.detail(reader.list()["runs"][0]["id"])
    assert result["statusLabel"] == "等待审阅"
    assert [s["name"] for s in result["steps"]] == ["准备任务", "选定文章", "当前状态"]
    assert snapshot(tmp_path) == before
    assert not (folder / ".lock").exists()


def test_corrupt_identity_and_symlink_are_not_read(tmp_path):
    jobs = tmp_path / "soota/jobs"
    jobs.mkdir(parents=True)
    (jobs / "20261101T000000-00000001.json").write_text('{"status":')
    (jobs / "20261101T000000-00000002.json").write_text('{"id":"wrong","status":"completed"}')
    secret = tmp_path / "private.json"
    secret.write_text('{"id":"20261101T000000-00000003","status":"completed"}')
    (jobs / "20261101T000000-00000003.json").symlink_to(secret)
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    assert reader.list() == {"runs": [], "unreadable": 3, "readOnly": True}
    with pytest.raises(KeyError):
        reader.detail("../../private.json")


def test_large_batch_retains_error_records_and_reports_limit(tmp_path):
    writer = JobStore(tmp_path / "soota/jobs")
    items = [{"item_id": f"item-{i}", "steps": {"media": {"status": "completed"}}} for i in range(600)]
    items.append({"item_id": "failed-last", "steps": {"media": {"status": "failed", "error": {"message": "真实错误"}}}})
    writer.create({"status": "partial", "items": items})
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    result = reader.detail(reader.list()["runs"][0]["id"])
    assert len(result["events"]) == 500 and result["eventCount"] == 601
    assert result["events"][0]["message"] == "真实错误"


def test_running_is_a_saved_state_not_a_process_liveness_claim(tmp_path):
    JobStore(tmp_path / "soota/jobs").create({"status": "running"})
    run = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"]).list()["runs"][0]
    assert run["rawStatus"] == "running"
    assert run["statusLabel"] == "运行中（记录）"


def test_connections_preserve_input_boundaries_and_analysis_export_branch(tmp_path):
    writer = JobStore(tmp_path / "soota/jobs")
    writer.create({"kind": "content-task", "status": "waiting_analysis", "expanded": True, "items": [
        {"steps": {"images": {"status": "completed"}, "media": {"status": "completed"}}},
        {"steps": {"analysis": {"status": "waiting_analysis"}, "export": {"status": "completed"},
                   "content": {"status": "completed"}, "analysis-request": {"status": "completed"},
                   "custom": {"status": "completed"}}},
    ]})
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    before = snapshot(tmp_path)
    result = reader.detail(reader.list()["runs"][0]["id"])
    assert {(edge["from"], edge["to"]) for edge in result["connections"]} == {
        ("inputs", "media"), ("media", "images"), ("inputs", "content"),
        ("content", "analysis-request"), ("analysis-request", "analysis"), ("analysis-request", "export"),
    }
    assert [step["id"] for step in result["steps"]] == [
        "inputs", "media", "content", "images", "analysis-request", "analysis", "export", "custom",
    ]
    assert snapshot(tmp_path) == before


def test_artifact_names_are_bounded_without_opening_recorded_paths(tmp_path):
    writer = JobStore(tmp_path / "soota/jobs")
    writer.create({"kind": "content-task", "status": "completed", "items": [
        {"steps": {"content": {"status": "completed", "artifacts": [
            "/do/not/read/context.md", "C:\\private\\context.md", {"path": "/invalid"},
            *[f"/private/file-{index:02}.md" for index in range(25)],
        ]}}},
    ]})
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    before = snapshot(tmp_path)
    result = reader.detail(reader.list()["runs"][0]["id"])
    step = result["steps"][0]
    assert step["artifacts"][0] == "context.md"
    assert len(step["artifacts"]) == 20 and step["artifactCount"] == 26
    assert not any("/" in name or "\\" in name for name in step["artifacts"])
    assert snapshot(tmp_path) == before


def test_unrecorded_flow_and_unknown_steps_do_not_gain_connections(tmp_path):
    writer = JobStore(tmp_path / "soota/jobs")
    writer.create({"status": "completed", "expanded": False, "items": [
        {"steps": {"custom": {"status": "completed"}}},
        {"steps": {"media": {"status": "completed"}}},
        {"steps": {"content": {"status": "completed"}}},
    ]})
    reader = RecordStore(tmp_path / "soota", [tmp_path / "knowledge"])
    result = reader.detail(reader.list()["runs"][0]["id"])
    assert result["connections"] == []


def test_invalid_workspace_does_not_break_tracking_roots(tmp_path, monkeypatch):
    for name in (
        "LORELAB_STATE_DIR", "SOOTA_KNOWLEDGE_STATE_DIR", "LOREHUB_STATE_DIR", "SOOTA_DATA_DIR", "XDG_STATE_HOME"
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("LORELAB_WORKSPACE", str(tmp_path / "missing-workspace"))
    reader = RecordStore(tmp_path / "soota")
    assert reader.tracking_roots == []
    assert reader.list() == {"runs": [], "unreadable": 0, "readOnly": True}
