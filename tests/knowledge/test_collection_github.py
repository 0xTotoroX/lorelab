"""真实文件和冻结状态贯通提取、项目卡交付及清理；仅替换外部服务边界。"""

import json
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest

from lorelab.cli import main
from lorelab.knowledge import collection as c
from lorelab.knowledge import collection_github as github
from lorelab.knowledge import repositories as repos
from lorelab.knowledge.workflow_state import WorkflowError

from .support import card, sha, write
from .test_collection import authorization, review_for, submit
from .test_collection import setup as collection_fixture  # noqa: F401


@pytest.fixture
def pipeline(collection_fixture, monkeypatch):  # noqa: F811 - imported pytest fixture
    start, fake, target, materials, source = collection_fixture
    Path(source["text_file"]).write_text(
        "完整的项目推荐：\nhttps://github.com/old-owner/old-name\n"
        "另一个旧址指向同一仓库：https://github.com/renamed/tool/blob/main/README.md\n"
        "以及 https://github.com/new-owner/new-tool 。\n"
    )
    image = materials / "image.txt"
    image.write_text("Synthetic media evidence")
    source["raw_files"].append({"path": str(image), "sha256": sha(image.read_bytes())})
    fake.folder_rows = [{"id": "50", "nested_name": "Projects", "name": "Projects"}]
    existing = fake.cards["9001"]["card"]
    existing.update(url="https://github.com/old-owner/old-name", title="My title", description="My own description",
                    read=True, starred=True, tags=[{"id": "1", "name": "my-tag"}], folder={"id": "30"})
    fake.archived.add("9001")
    identities = {
        "old-owner/old-name": (42, "renamed/tool"), "renamed/tool": (42, "renamed/tool"),
        "new-owner/new-tool": (55, "new-owner/new-tool"), "image-owner/image-tool": (63, "image-owner/image-tool"),
    }
    requests, writes = [], []

    def resolve(url):
        key = repos.repository_url(url).split("github.com/", 1)[1].casefold()
        requests.append(key)
        if key not in identities:
            raise repos.RepositoryError("GitHub HTTP 404", 404)
        identity, name = identities[key]
        return {"id": identity, "url": "https://github.com/" + name, "full_name": name,
                "description": "Official description", "archived": False}

    def save_card(item, folder, receipt):
        writes.append(item["repository"]["url"])
        fake.cards[str(9002 + len(writes) - 1)] = card(str(9002 + len(writes) - 1), url=writes[-1],
                                                     folder={"id": folder["id"]})
        write(receipt, {"returncode": 0})

    monkeypatch.setattr(repos, "resolve", resolve)
    monkeypatch.setattr(github, "save_card", save_card)
    return start(), fake, target, materials, source, identities, requests, writes


def planned(pipeline):
    result = pipeline[0]
    scanned = github.scan(result["job"])
    plan = github.plan(result["job"], Path(scanned["scan"]), "Projects")
    return result["job"], scanned, plan


def test_complete_extraction_delivery_and_authorized_cleanup(pipeline):
    result, fake, target, _materials, _source, _identities, requests, writes = pipeline
    baseline = deepcopy(fake.cards)
    scanned = github.scan(result["job"])
    assert len(scanned["candidates"]) == 3 and not requests and not fake.calls
    prepared = github.plan(result["job"], Path(scanned["scan"]), "Projects")
    assert prepared["creates"] == 1 and prepared["reuses"] == 1 and prepared["ok"]
    plan_file = Path(prepared["plan"])
    assert github.save(result["job"], plan_file)["execute"] is False
    assert not writes and fake.cards == baseline
    delivered = github.save(result["job"], plan_file, execute=True)
    assert delivered["ok"] and len(delivered["outputs_by_source"]["1001"]) == 2
    assert fake.cards["9001"] == baseline["9001"] and fake.cards["1001"] == baseline["1001"]
    assert c.status(result["job"])["pending_source_count"] == 1
    assert not fake.deletes
    assert github.save(result["job"], plan_file, execute=True)["ok"] and len(writes) == 1
    assert github.verify(result["job"], plan_file)["ok"]
    with pytest.raises(WorkflowError):
        c.cleanup(result["job"], True)
    submit(result, review_for(result, target, outputs=delivered["outputs_by_source"]["1001"]))
    assert c.verify(result["job"])["ok"]
    authorization(result)
    assert c.cleanup(result["job"])["cleanup_preview"]["eligible_ids"] == ["1001"]
    assert c.cleanup(result["job"], True)["status"] == "cleaned"
    assert "1001" not in fake.cards and {"9001", "9002"} <= fake.cards.keys()
    assert fake.cards["9001"] == baseline["9001"] and fake.deletes == 1
    assert github.verify(result["job"], plan_file)["ok"]


def test_media_candidates_require_same_source_frozen_evidence(pipeline):
    result, _fake, _target, materials, source, *_ = pipeline
    extra = materials / "extra.json"
    proof = source["raw_files"][-1]
    value = {"schema_version": 1, "candidates": [{"source_id": "1001", "url": "https://github.com/image-owner/image-tool",
             "evidence_path": proof["path"], "evidence_sha256": proof["sha256"], "reason": "Agent 实读图中地址"}]}
    write(extra, value)
    scanned = github.scan(result["job"], extra)
    assert len(scanned["candidates"]) == 4
    assert scanned["candidates"][-1]["evidence"][0]["kind"] == "agent"
    value["candidates"][0]["evidence_sha256"] = "0" * 64
    write(extra, value)
    with pytest.raises(WorkflowError, match="冻结"):
        github.scan(result["job"], extra)


def test_uncertain_save_cannot_be_repeated_even_after_replanning(pipeline, monkeypatch):
    result, fake, _target, _materials, _source, _identities, _requests, writes = pipeline
    job, scanned, prepared = planned(pipeline)

    def uncertain(item, folder, receipt):
        writes.append(item["repository"]["url"])
        write(receipt, {"returncode": None, "uncertain": True})

    monkeypatch.setattr(github, "save_card", uncertain)
    with pytest.raises(WorkflowError, match="尚未回读"):
        github.save(job, Path(prepared["plan"]), execute=True)
    newer = github.plan(job, Path(scanned["scan"]), "Projects")
    with pytest.raises(WorkflowError, match="已有保存意图"):
        github.save(job, Path(newer["plan"]), execute=True)
    assert len(writes) == 1 and not github.verify(job, Path(newer["plan"]))["ok"]
    fake.cards["9002"] = card("9002", url="https://github.com/new-owner/new-tool", folder={"id": "50"})
    assert github.verify(job, Path(newer["plan"]))["ok"]
    assert github.save(job, Path(newer["plan"]), execute=True)["ok"] and len(writes) == 1
    assert not fake.deletes and c.status(result["job"])["pending_source_count"] == 1


def test_preserves_changes_made_after_plan(pipeline):
    job, _scanned, prepared = planned(pipeline)
    pipeline[1].cards["9001"]["card"]["description"] = "Later human edit"
    with pytest.raises(WorkflowError, match="既有收藏发生变化"):
        github.save(job, Path(prepared["plan"]), execute=True)
    assert not pipeline[-1]


def test_reassigned_repository_address_blocks_save(pipeline):
    job, _scanned, prepared = planned(pipeline)
    pipeline[5]["renamed/tool"] = (777, "renamed/tool")
    with pytest.raises(WorkflowError, match="不同身份"):
        github.save(job, Path(prepared["plan"]), execute=True)
    assert not pipeline[-1]


def test_missing_target_folder_does_not_create_replacement(pipeline):
    job, _scanned, prepared = planned(pipeline)
    pipeline[1].folder_rows = []
    with pytest.raises(WorkflowError, match="文件夹已改名或移除"):
        github.save(job, Path(prepared["plan"]), execute=True)
    assert not pipeline[-1]


def test_concurrently_added_project_is_reused_in_its_existing_folder(pipeline):
    job, _scanned, prepared = planned(pipeline)
    pipeline[1].cards["9500"] = card("9500", url="https://github.com/new-owner/new-tool", folder={"id": "70"})
    before = deepcopy(pipeline[1].cards["9500"])
    assert github.save(job, Path(prepared["plan"]), execute=True)["ok"]
    assert pipeline[1].cards["9500"] == before and not pipeline[-1]


def test_stale_identity_cache_cannot_create_duplicate_after_repository_transfer(pipeline):
    job, scanned, _prepared = planned(pipeline)
    # 原先与新项目无关的旧收藏地址，现在指向新项目；计划缓存仍保存旧身份。
    pipeline[1].cards["9500"] = card("9500", url="https://github.com/other/alias", folder={"id": "70"})
    pipeline[5]["other/alias"] = (88, "other/alias")
    newer = github.plan(job, Path(scanned["scan"]), "Projects")
    pipeline[5]["other/alias"] = (55, "new-owner/new-tool")
    assert github.save(job, Path(newer["plan"]), execute=True)["ok"]
    assert not pipeline[-1] and pipeline[1].cards["9500"]["card"]["folder"] == {"id": "70"}


def test_changed_source_or_tampered_plan_never_writes(pipeline):
    job, _scanned, prepared = planned(pipeline)
    Path(prepared["plan"]).write_text("{}")
    with pytest.raises(WorkflowError, match="已修改"):
        github.save(job, Path(prepared["plan"]), execute=True)
    assert not pipeline[-1]


def test_unresolved_existing_identity_blocks_only_new_creation(pipeline):
    pipeline[1].cards["9500"] = card("9500", url="https://github.com/missing/old-repo")
    job, _scanned, prepared = planned(pipeline)
    assert not prepared["ok"] and prepared["reuses"] == 1 and prepared["creates"] == 0
    assert prepared["unresolved_existing"][0]["cubox_id"] == "9500"
    delivered = github.save(job, Path(prepared["plan"]), execute=True)
    assert not delivered["ok"] and len(delivered["outputs_by_source"]["1001"]) == 1
    assert not pipeline[-1]


def test_candidate_only_incomplete_review_cannot_be_cleaned(pipeline):
    result, _fake, target, *_ = pipeline
    job, _scanned, prepared = planned(pipeline)
    delivered = github.save(job, Path(prepared["plan"]), execute=True)
    review = review_for(result, target, decision="retain", outputs=delivered["outputs_by_source"]["1001"])
    review["sources"][0]["gaps"] = ["仓库已保存，但原帖另附的提示词还没读完"]
    submit(result, review)
    with pytest.raises(WorkflowError):
        authorization(result)
    assert not pipeline[1].deletes


@pytest.mark.parametrize("failure", ["wrong-folder", "metadata-change"])
def test_replan_cannot_clear_unresolved_delivery_failure(pipeline, monkeypatch, failure):
    job, scanned, prepared = planned(pipeline)
    fake, writes = pipeline[1], pipeline[-1]

    def failed_delivery(item, folder, receipt):
        writes.append(item["repository"]["url"])
        fake.cards["9002"] = card("9002", url=writes[-1],
                                 folder={"id": "99" if failure == "wrong-folder" else folder["id"]})
        if failure == "metadata-change":
            fake.cards["9001"]["card"]["title"] = "Unexpected change during save"
        write(receipt, {"returncode": 0})

    monkeypatch.setattr(github, "save_card", failed_delivery)
    error = "文件夹尚未核对" if failure == "wrong-folder" else "既有收藏发生变化"
    with pytest.raises(WorkflowError, match=error):
        github.save(job, Path(prepared["plan"]), execute=True)
    newer = github.plan(job, Path(scanned["scan"]), "Projects")
    for operation in (lambda: github.save(job, Path(newer["plan"]), execute=True),
                      lambda: github.verify(job, Path(newer["plan"]))):
        with pytest.raises(WorkflowError, match=error):
            operation()
    assert len(writes) == 1 and not fake.deletes


def test_each_save_is_fully_verified_before_next_dispatch(pipeline, monkeypatch):
    result, fake, _target, materials, source, *_ = pipeline
    proof = source["raw_files"][-1]
    extra = materials / "extra.json"
    write(extra, {"schema_version": 1, "candidates": [{"source_id": "1001",
          "url": "https://github.com/image-owner/image-tool", "evidence_path": proof["path"],
          "evidence_sha256": proof["sha256"], "reason": "Explicit image evidence"}]})
    scan = github.scan(result["job"], extra)
    plan = github.plan(result["job"], Path(scan["scan"]), "Projects")
    writes = pipeline[-1]

    def wrong_folder(item, folder, receipt):
        writes.append(item["repository"]["url"])
        fake.cards[str(9001 + len(writes))] = card(str(9001 + len(writes)), url=writes[-1], folder={"id": "99"})
        write(receipt, {"returncode": 0})

    monkeypatch.setattr(github, "save_card", wrong_folder)
    with pytest.raises(WorkflowError, match="文件夹尚未核对"):
        github.save(result["job"], Path(plan["plan"]), execute=True)
    assert len(writes) == 1 and not fake.deletes


def test_existing_deep_link_blocks_duplicate_without_changing_card(pipeline):
    fake = pipeline[1]
    fake.cards["9500"] = card("9500", url="https://github.com/new-owner/new-tool/blob/main/README.md")
    before = deepcopy(fake.cards)
    job, _scanned, plan = planned(pipeline)
    assert not plan["ok"] and plan["creates"] == 0
    assert plan["blocked"][0]["url"] == "https://github.com/new-owner/new-tool"
    assert not github.save(job, Path(plan["plan"]), execute=True)["ok"]
    assert not pipeline[-1] and fake.cards == before


def test_repository_identity_is_rechecked_at_cleanup_after_authorization(pipeline):
    result, fake, target, *_ = pipeline
    job, _scanned, plan = planned(pipeline)
    delivered = github.save(job, Path(plan["plan"]), execute=True)
    outputs = delivered["outputs_by_source"]["1001"]
    assert all(item["repository_id"] and item["github_verification"] for item in outputs)
    submit(result, review_for(result, target, outputs=outputs))
    authorization(result)
    pipeline[5]["old-owner/old-name"] = (777, "old-owner/old-name")
    with pytest.raises(WorkflowError, match="仓库身份已变化"):
        c.cleanup(job, True)
    assert not fake.deletes and "1001" in fake.cards


def test_new_repository_output_cannot_drop_identity_binding(pipeline):
    result, fake, target, *_ = pipeline
    job, _scanned, plan = planned(pipeline)
    delivered = github.save(job, Path(plan["plan"]), execute=True)
    outputs = [{k: v for k, v in item.items() if k in {"kind", "url", "cubox_id"}}
               for item in delivered["outputs_by_source"]["1001"]]
    with pytest.raises(WorkflowError, match="不能降级"):
        submit(result, review_for(result, target, outputs=outputs))
    assert not fake.deletes


def test_cli_scan_is_offline_and_plan_is_not_a_delete_authorization(pipeline, capsys):
    assert main(["knowledge", "collection", "github", "scan", pipeline[0]["job"]]) == 0
    assert json.loads(capsys.readouterr().out)["semantic_review_required"]
    assert not pipeline[-2] and not pipeline[1].calls


def test_rate_limit_stops_without_retry(pipeline, monkeypatch):
    calls = []

    def limited(url):
        calls.append(url)
        raise repos.RepositoryError("GitHub HTTP 429", 429)

    monkeypatch.setattr(repos, "resolve", limited)
    with pytest.raises(repos.RepositoryError):
        planned(pipeline)
    assert len(calls) == 1 and not pipeline[-1]


@pytest.mark.parametrize("text", [
    "https://github.com.evil.test/owner/repo", "https://evil.test/github.com/owner/repo",
    "https://github.com/topics/python", "https://someone@github.com/owner/repo", "Just a project name",
    "https://github.com/acme/tool%2Dnext", "https://github.com/acme/tool+next",
    "https://github.com/acme/tool%2Fnext",
])
def test_candidate_parser_does_not_guess_or_accept_other_hosts(text):
    assert repos.candidates(text) == []


def test_candidates_keep_exact_evidence_and_normalize_repository_roots():
    values = repos.candidates("See <https://github.com/Owner/Repo.git>\n[docs](https://github.com/Owner/Repo/tree/main).")
    assert len(values) == 2 and all(v["url"] == "https://github.com/Owner/Repo" for v in values)
    assert values[1]["line"] == 2 and values[1]["literal"].endswith("/tree/main")


def test_api_checks_metadata_and_does_not_persist_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-test-token")
    captured = []

    class Opener:
        def open(self, request, timeout):
            captured.append(request)
            assert timeout == 20
            return BytesIO(json.dumps({"id": 42, "private": False, "html_url": "https://github.com/renamed/tool",
                                       "full_name": "renamed/tool", "description": None}).encode())

    monkeypatch.setattr(repos, "build_opener", lambda *_: Opener())
    value = repos.resolve("https://github.com/old-owner/old-name")
    assert value["id"] == 42 and "synthetic-test-token" not in json.dumps(value)
    assert captured[0].get_header("Authorization") == "Bearer synthetic-test-token"
    with pytest.raises(WorkflowError, match="重定向"):
        repos.GitHubRedirects().redirect_request(captured[0], None, 301, "", {}, "https://evil.test/repos/x/y")


def test_api_404_is_not_reported_as_a_verified_repository(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(repos, "build_opener", lambda *_: Opener())
    with pytest.raises(repos.RepositoryError) as error:
        repos.resolve("https://github.com/example/missing")
    assert error.value.status == 404
