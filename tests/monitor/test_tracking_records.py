"""追踪观测只投影已登记回执，不回读原件、不改变状态。"""

import json

from lorelab.monitor.records import RecordStore


def test_tracking_jobs_and_receipts_are_visible_without_file_reads(tmp_path):
    root = tmp_path / "tracking"
    (root / "checks").mkdir(parents=True)
    key = "a" * 32
    check = root / "checks" / f"{key}.json"
    check.write_text(json.dumps({"version": 1, "id": key, "status": "partial", "updated_at": "2026-01-01T00:00:00Z",
                                 "accounts": [{"creator": "Example", "status": "failed", "error": {"message": "failed"}}]}))
    index = root / "index.json"
    index.write_text(json.dumps({"version": 1, "accounts": {}, "snapshots": {}, "items": {
        "one": {"title": "Stored source", "outputs": {"text": {"status": "stored", "recorded_at": "2025-01-01T00:00:00Z",
                  "files": [{"path": "/never/read/original.md"}]}}},
        "two": {"title": "Missing source", "outputs": {"text": {"status": "remote_deleted"}}},
    }}))
    reader = RecordStore(tmp_path / "soota", [], [root])
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (index, check)}
    runs = reader.list()["runs"]
    assert len(runs) == 2 and {r["kind"] for r in runs} == {"tracking"}
    receipt = next(r for r in runs if r["recordId"] == "index")
    assert receipt["statusLabel"] == "已登记" and receipt["itemCount"] == 2
    assert receipt["updatedAt"] == "2025-01-01T00:00:00Z"
    detail = reader.detail(receipt["id"])
    assert detail["connections"] == []
    assert detail["steps"][0]["status"] == "attention"
    assert detail["eventCount"] == 2
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (index, check)}
    assert not list(root.glob("**/.lock"))


def test_corrupt_or_linked_tracking_control_is_not_loaded(tmp_path):
    root = tmp_path / "tracking"
    root.mkdir()
    (root / "index.json").write_text('{"version": 1, "items": []}')
    reader = RecordStore(tmp_path / "soota", [], [root])
    assert reader.list() == {"runs": [], "unreadable": 1, "readOnly": True}
    (root / "index.json").unlink()
    (root / "index.json").symlink_to(tmp_path / "missing")
    assert reader.list()["unreadable"] == 1
