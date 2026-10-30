"""真实原 JOB 的保全确认和明确恢复；只替换 Cubox 进程，不访问账号。"""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from lorelab.knowledge import collection as c
from lorelab.knowledge.cli import parser
from lorelab.knowledge.workflow_state import WorkflowError

from .support import card, write
from .test_collection import authorization, review_for, submit
from .test_collection import setup as setup  # noqa: PLC0414 - 显式导入 fixture。
from .test_collection_cleanup_batches import prepared, writes


def blocked(setup, monkeypatch, *, with_other=False):
    result, fake, target = prepared(setup, size=2)
    if with_other:
        fake.cards["3001"] = card("3001", url="https://x.com/other/status/3002")
    real = fake._run

    def drift(tool, args, receipt):
        value = real(tool, args, receipt)
        if args[0] == "delete" and "--dry-run" in args and "batch-0001" in str(receipt):
            fake.cards["9001"]["card"]["article_title"] = "合法变化，来源未知"
        return value

    monkeypatch.setattr(fake, "_run", drift)
    with pytest.raises(WorkflowError, match="人工元数据"):
        c.cleanup(result["job"], True)
    monkeypatch.setattr(fake, "_run", real)
    assert not writes(fake)
    return result, fake, target


def accept(result, proposal):
    value = deepcopy(proposal)
    value.update(reason="保留更新，继续原名单", human_authorization_ref="user:明确恢复原任务")
    path = Path(result["job"]) / "confirmation-input.json"
    write(path, value)
    return c.preservation(result["job"], path)


def test_readonly_proposal_then_explicit_confirmation_and_resume(setup, monkeypatch):
    result, fake, _ = blocked(setup, monkeypatch)
    job = Path(result["job"])
    frozen = {p: p.read_bytes() for p in job.rglob("*.json")}
    proposal = c.preservation(result["job"])
    assert all(p.read_bytes() == b for p, b in frozen.items())
    assert set(job.rglob("*.json")) == set(frozen)
    assert proposal["changes"][0]["id"] == "9001"
    assert not writes(fake)
    confirmed = accept(result, proposal)
    assert confirmed["dispatched"] is False and confirmed["resume_required"] is True
    assert c.status(result["job"])["status"] == "cleanup_blocked"
    for p, raw in frozen.items():
        if p.name != "job.json":
            assert p.read_bytes() == raw
    # 确认不是重试开关；普通重复调用仍只对账，不派发。
    c.cleanup(result["job"], True)
    assert not writes(fake)
    final = c.cleanup(result["job"], True, resume=True)
    assert final["status"] == "cleaned"
    assert writes(fake) == [["1001", "1002"]]
    assert fake.cards["9001"]["card"]["article_title"] == "合法变化，来源未知"


@pytest.mark.parametrize("change", ["target_title", "target_missing", "stale_after", "omitted", "binding", "no_authority"])
def test_confirmation_never_accepts_target_or_unreviewed_change(setup, monkeypatch, change):
    result, fake, _ = blocked(setup, monkeypatch)
    proposal = c.preservation(result["job"])
    if change == "target_title":
        fake.cards["1001"]["card"]["title"] = "人工目标修改"
    elif change == "target_missing":
        del fake.cards["1001"]
    elif change == "stale_after":
        fake.cards["9001"]["card"]["description"] = "确认之后的新变化"
    elif change == "omitted":
        proposal["changes"] = []
    elif change == "binding":
        proposal["intent_sha256"] = "0" * 64
    else:
        path = Path(result["job"]) / "no-authority.json"
        write(path, proposal)
        with pytest.raises(WorkflowError):
            c.preservation(result["job"], path)
        assert not writes(fake)
        return
    with pytest.raises(WorkflowError):
        accept(result, proposal)
    assert not writes(fake)


def test_new_drift_after_confirmation_still_blocks_resume(setup, monkeypatch):
    result, fake, _ = blocked(setup, monkeypatch)
    accept(result, c.preservation(result["job"]))
    fake.cards["9001"]["card"]["starred"] = True
    with pytest.raises(WorkflowError, match="保全问题"):
        c.cleanup(result["job"], True, resume=True)
    assert not writes(fake)


@pytest.mark.parametrize("missing", [["1001"], ["1001", "1002"]])
def test_after_confirmation_target_missing_without_dispatch_still_blocks(setup, monkeypatch, missing):
    result, fake, _ = blocked(setup, monkeypatch)
    accept(result, c.preservation(result["job"]))
    for key in missing:
        del fake.cards[key]
    with pytest.raises(WorkflowError, match="未派发.*目标"):
        c.cleanup(result["job"], True, resume=True)
    assert not writes(fake)
    state = c.status(result["job"])
    assert state["status"] == "cleanup_blocked" and state["cleanup"]["status"] != "verified"


@pytest.mark.parametrize("trace", ["state_batch", "orphan_intent", "orphan_receipt", "legacy_execute", "legacy_diagnostic"])
def test_dispatched_or_orphan_batch_evidence_refuses_confirmation(setup, monkeypatch, trace):
    result, _, _ = blocked(setup, monkeypatch)
    job = Path(result["job"])
    if trace == "state_batch":
        state = json.loads((job / "job.json").read_text())
        state["cleanup"]["batches"] = [{"status": "uncertain"}]
        write(job / "job.json", state)
    elif trace.startswith("legacy"):
        name = "collection-cleanup-execute.json" + (".diagnostic.json" if trace == "legacy_diagnostic" else "")
        write(job / "receipts" / name, {})
    else:
        prefix = "cleanup-attempts/s" if trace == "orphan_intent" else "receipts/cleanup-attempts/s"
        name = "batch-0001-intent.json" if trace == "orphan_intent" else "batch-0001-execute.json"
        write(job / prefix / name, {})
    with pytest.raises(WorkflowError):
        c.preservation(result["job"])


def other_cleanup(result, setup):
    _, fake, target, material, source = setup
    item = {**source, "id": "3001", "status_id": "3002", "url": "https://x.com/other/status/3002"}
    manifest = material / "other-manifest.json"
    write(manifest, {"schema_version": 1, "destination": str(target), "sources": [item]})
    other = c.prepare(manifest, Path(result["job"]).parent)
    submit(other, review_for(other, target))
    authorization(other, ids=["3001"])
    cleaned = c.cleanup(other["job"], True)
    assert cleaned["status"] == "cleaned" and "3001" not in fake.cards
    return other


@pytest.mark.parametrize("damage", [None, "false_count", "still_present", "missing_proof", "arbitrary_path"])
def test_absence_requires_another_real_verified_cleanup(setup, monkeypatch, damage):
    result, fake, _ = blocked(setup, monkeypatch, with_other=True)
    other = other_cleanup(result, setup)
    proposal = c.preservation(result["job"])
    change = next(x for x in proposal["changes"] if x["id"] == "3001")
    change["other_job_id"] = Path(other["job"]).name
    other_state = c.status(other["job"])
    entry = other_state["cleanup"]["batches"][0]
    if damage == "false_count":
        write(Path(other["job"]) / entry["receipt"], {"count": 0, "dry_run": False})
    elif damage == "still_present":
        prefix = entry["receipt"].removesuffix("-execute.json")
        write(Path(other["job"]) / f"{prefix}-after-0.json", [{"id": "3001", "url": "https://x.com/other/status/3002"}])
    elif damage == "missing_proof":
        change["other_job_id"] = "c" * 32
    elif damage == "arbitrary_path":
        change["other_job_id"] = other["job"]
    count = len(writes(fake))
    if damage:
        with pytest.raises(WorkflowError):
            accept(result, proposal)
        assert len(writes(fake)) == count
    else:
        accept(result, proposal)
        final = c.cleanup(result["job"], True, resume=True)
        assert final["status"] == "cleaned"
        assert writes(fake) == [["3001"], ["1001", "1002"]]
        original = json.loads((Path(result["job"]) / "cleanup-baseline.json").read_text())
        assert "3001" in original


def test_preservation_cli_file_is_optional():
    args = parser().parse_args(["knowledge", "collection", "preservation", "existing-job"])
    assert args.collection_action == "preservation" and args.file is None


@pytest.mark.parametrize("change", [None, "replace_body", "bad_snapshot", "outside_snapshot"])
def test_frozen_delivery_only_accepts_proven_append(setup, monkeypatch, change):
    result, fake, target = blocked(setup, monkeypatch)
    article = target / "article.md"
    original = article.read_bytes()
    snapshot = setup[3] / "article-before.md"
    snapshot.write_bytes(original)
    article.write_bytes(original + b"\nAdditional independently reviewed contribution.\n")
    if change == "replace_body":
        article.write_text("Replaced original source coverage")
    elif change == "bad_snapshot":
        snapshot.write_text("Not the frozen original")
    elif change == "outside_snapshot":
        snapshot = target / "outside.md"
        snapshot.write_bytes(original)
    proposal = c.preservation(result["job"])
    assert len(proposal["article_updates"]) == 1
    proposal["article_updates"][0]["before_snapshot"] = str(snapshot)
    if change:
        with pytest.raises(WorkflowError):
            accept(result, proposal)
        assert not writes(fake)
    else:
        before_reviews = c.status(result["job"])["review_files"]
        old = {p: Path(p).read_bytes() for p in before_reviews.values()}
        accept(result, proposal)
        final = c.cleanup(result["job"], True, resume=True)
        assert final["status"] == "cleaned" and article.read_bytes().startswith(original)
        assert all(Path(p).read_bytes() == b for p, b in old.items())


def test_later_unconfirmed_append_still_blocks(setup, monkeypatch):
    result, fake, target = blocked(setup, monkeypatch)
    article = target / "article.md"
    snapshot = setup[3] / "article-before.md"
    snapshot.write_bytes(article.read_bytes())
    article.write_bytes(article.read_bytes() + b"\nKnown reviewed addition.\n")
    proposal = c.preservation(result["job"])
    proposal["article_updates"][0]["before_snapshot"] = str(snapshot)
    accept(result, proposal)
    article.write_bytes(article.read_bytes() + b"\nUnconfirmed later edit.\n")
    with pytest.raises(WorkflowError):
        c.cleanup(result["job"], True, resume=True)
    assert not writes(fake)
