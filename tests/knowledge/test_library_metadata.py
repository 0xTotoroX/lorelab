"""真实 v1/v2 工作区中的分类元数据、冻结身份、失败恢复与旧库兼容。"""

import json
from pathlib import Path

import pytest

from lorelab import workspace
from lorelab.knowledge import cli, library
from lorelab.knowledge import library_allocation as allocation
from lorelab.knowledge import library_evolution as evolution
from lorelab.knowledge import library_metadata as metadata
from lorelab.knowledge.workflow_state import WorkflowError, digest, read_json, write_json


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in ("LORELAB_WORKSPACE", "LORELAB_STATE_DIR", "SOOTA_KNOWLEDGE_STATE_DIR", "LOREHUB_STATE_DIR",
                 "SOOTA_DATA_DIR", "LORELAB_ROOT", "LORELAB_PREFIX", "LOREHUB_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("SOOTA_CONFIG_DIR", str(tmp_path / "soota-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def prepared(tmp_path, *, active=False, version=2):
    owner = tmp_path / "workspace"
    report = workspace.initialize(owner, activate=active, layout_version=version)
    root = Path(report["destination"])
    library.init(root)
    locations = metadata.resolve(root)
    (root / "旧目录").mkdir()
    (root / "旧目录/甲.md").write_bytes(b"# A\r\nHuman original\r\n")
    (root / "旧目录/乙.md").write_text("# 乙\n生活资料\n", encoding="utf-8")
    state_root = workspace.layout(owner)["library-evolution"] if active else tmp_path / "jobs"
    result = evolution.prepare(owner, report["subdir"], "名称简短", state_root=state_root)
    review = {"rationale": "文章分成工具和生活，保留原文。", "categories": [
        {"key": "new:tools", "name": "工具", "parent": None, "scope": "工具操作", "evidence": ["旧目录/甲.md"]},
        {"key": "new:life", "name": "生活", "parent": None, "scope": "日常生活", "evidence": ["旧目录/乙.md"]}],
        "assignments": [{"path": "旧目录/甲.md", "category": "new:tools", "reason": "工具操作"},
                        {"path": "旧目录/乙.md", "category": "new:life", "reason": "生活方法"}], "unassigned": []}
    job = result["job"]
    file = Path(job) / "review.json"
    write_json(file, review)
    return owner, root, locations, job, file


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("template", [False, True])
def test_v2_init_and_tools_share_config_without_creating_navigation(tmp_path, active, template):
    owner = tmp_path / "workspace"
    report = workspace.initialize(owner, activate=active)
    root = Path(report["knowledge"])
    source = Path(library.__file__).with_name("world_taxonomy.json") if template else None
    result = library.init(root, source)
    path = owner / "配置/知识/分类体系.json"
    assert result["taxonomy"] == str(path)
    assert list(root.iterdir()) == []
    assert not (owner / ".lorelab/state/library").exists()
    before = path.read_bytes(), path.stat().st_mtime_ns
    assert library.init(root, source)["created"] is False
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    taxonomy = read_json(path)
    taxonomy["title"] = "手动修改的分类"
    taxonomy["custom"] = {"keep": True}
    write_json(path, taxonomy)
    assert library.load(root) == taxonomy
    assert library.init(root)["created"] is False
    assert read_json(path) == taxonomy
    args = ["knowledge", "library", "tree", "--vault", str(owner), "--subdir", "知识"]
    assert cli.dispatch(cli.parser().parse_args(args))["taxonomy"] == taxonomy
    if active:
        assert cli.dispatch(cli.parser().parse_args(["knowledge", "library", "tree"]))["taxonomy"] == taxonomy
    assert not list(root.iterdir())


@pytest.mark.parametrize("active", [False, True])
def test_v2_lifecycle_keeps_knowledge_markdown_only(tmp_path, active):
    owner, root, locations, job, file = prepared(tmp_path, active=active)
    (owner / "配置/知识/用户配置.md").write_text("# 不是知识正文\n", encoding="utf-8")
    (owner / "资料/材料.md").write_text("# 不是已入库文章\n", encoding="utf-8")
    before = locations.taxonomy.read_bytes()
    originals = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*.md")}
    spec = read_json(Path(job) / "spec.json")
    assert spec["library_metadata"] == locations.identity()
    assert set(read_json(Path(job) / "before.json")) == {library.TAXONOMY_FILE}
    assert evolution.preview(job, file)["articles"] == 2
    assert evolution.apply(job, file)["status"] == "applied"
    assert locations.allocation == owner / ".lorelab/state/library/分类编号.json"
    ledger = locations.allocation.read_bytes()
    times = {p: p.stat().st_mtime_ns for p in [locations.taxonomy, locations.allocation]}
    assert evolution.apply(job)["status"] == "applied"
    assert all(p.stat().st_mtime_ns == stamp for p, stamp in times.items())
    assert library.catalog(root, category="K0001")["count"] == 1
    assert evolution.status(job)["controls_match"]
    assert evolution.rollback(job)["status"] == "rolled_back"
    assert evolution.rollback(job)["status"] == "rolled_back"
    assert locations.taxonomy.read_bytes() == before
    assert locations.allocation.read_bytes() == ledger
    assert all((p.read_bytes(), p.stat().st_mtime_ns) == data for p, data in originals.items())
    assert {p for p in root.rglob("*") if p.is_file()} == set(originals)
    next_job = evolution.prepare(owner, "知识", state_root=tmp_path / "jobs")["job"]
    evolution.apply(next_job, file)
    assert library.load(root)["categories"][0]["code"] == "K0003"


def test_v2_control_files_are_not_article_evidence(tmp_path):
    _owner, root, locations, job, file = prepared(tmp_path)
    review = read_json(file)
    review["categories"][0]["evidence"] = [str(locations.taxonomy)]
    write_json(file, review)
    before = locations.taxonomy.read_bytes()
    with pytest.raises(WorkflowError, match="依据"):
        evolution.apply(job, file)
    assert locations.taxonomy.read_bytes() == before
    assert not locations.allocation.exists()
    assert library.catalog(root)["count"] == 2


@pytest.mark.parametrize("active", [False, True])
def test_v1_lifecycle_preserves_legacy_files_and_navigation(tmp_path, active):
    owner, root, locations, job, file = prepared(tmp_path, active=active, version=1)
    assert locations == metadata.legacy(root)
    assert "library_metadata" not in read_json(Path(job) / "spec.json")
    before = evolution.controls(root)
    evolution.apply(job, file)
    assert (root / evolution.INDEX).is_file()
    assert (root / allocation.FILE).is_file()
    ledger = (root / allocation.FILE).read_bytes()
    evolution.rollback(job)
    assert evolution.controls(root) == before
    assert (root / allocation.FILE).read_bytes() == ledger
    assert not (owner / "配置").exists()
    assert not (owner / ".lorelab").exists()


def test_v2_selected_external_library_keeps_legacy_metadata(tmp_path):
    vault = tmp_path / "vault"
    root = vault / "_AI/知识"
    library.init(root, Path(library.__file__).with_name("world_taxonomy.json"))
    (root / evolution.INDEX).write_bytes(b"\xef\xbb\xbf# Existing index\r\n")
    taxonomy = library.load(root)
    write_json(root / allocation.FILE,
               {"schema_version": 1, "library_id": taxonomy["id"], "next_code": 17, "reservations": {"old": [1, 17]}})
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.iterdir()}
    owner = tmp_path / "workspace"
    workspace.initialize(owner, activate=True, vault=vault, subdir="_AI/知识")
    assert library.init(root)["created"] is False
    assert library.load(root) == taxonomy
    assert allocation.start(root, taxonomy) == 17
    assert evolution.controls(root)[evolution.INDEX] == "\ufeff# Existing index\r\n"
    assert metadata.resolve(root) == metadata.legacy(root)
    assert all((p.read_bytes(), p.stat().st_mtime_ns) == value for p, value in before.items())
    assert not (owner / "知识").exists()
    assert not (owner / "配置/知识/分类体系.json").exists()
    assert not (owner / ".lorelab/state/library").exists()


def test_discovery_checks_only_direct_parent_and_selected_workspace(tmp_path):
    owner = tmp_path / "workspace"
    workspace.initialize(owner)
    nested = owner / "知识/nested/知识"
    library.init(nested)
    assert metadata.resolve(nested) == metadata.legacy(nested)
    assert not (owner / "配置/知识/分类体系.json").exists()
    other = tmp_path / "other"
    workspace.initialize(other, activate=True)
    # 选择其他工作区不改变目标库自己的 v2 身份，仍只核对它的直接父级。
    root = owner / "知识"
    library.init(root)
    assert not (root / library.TAXONOMY_FILE).exists()
    assert (owner / "配置/知识/分类体系.json").is_file()


@pytest.mark.parametrize("point", ["before_taxonomy", "after_taxonomy"])
@pytest.mark.parametrize("recover", ["apply", "rollback"])
def test_interrupted_v2_transaction_recovers_and_keeps_reserved_ids(tmp_path, monkeypatch, point, recover):
    _owner, root, locations, job, file = prepared(tmp_path)
    before = locations.taxonomy.read_bytes()
    original = evolution._write

    def interrupted(parent, name, body):
        if point == "after_taxonomy":
            original(parent, name, body)
        raise OSError("simulated cross-directory interruption")

    monkeypatch.setattr(evolution, "_write", interrupted)
    with pytest.raises(OSError, match="interruption"):
        evolution.apply(job, file)
    ledger = locations.allocation.read_bytes()
    assert read_json(locations.allocation)["next_code"] == 3
    monkeypatch.setattr(evolution, "_write", original)
    result = getattr(evolution, recover)(job)
    assert result["status"] == ("applied" if recover == "apply" else "rolled_back")
    assert locations.allocation.read_bytes() == ledger
    if recover == "rollback":
        assert locations.taxonomy.read_bytes() == before
    else:
        assert library.load(root)["categories"][0]["code"] == "K0001"
    assert all(p.suffix == ".md" for p in root.rglob("*") if p.is_file())


@pytest.mark.parametrize("persisted", [False, True])
def test_allocation_write_failure_rolls_back_without_changing_taxonomy(tmp_path, monkeypatch, persisted):
    _owner, _root, locations, job, file = prepared(tmp_path)
    before = locations.taxonomy.read_bytes()
    original = allocation.write_json

    def interrupted(path, value):
        if persisted:
            original(path, value)
        raise OSError("allocation write interrupted")

    monkeypatch.setattr(allocation, "write_json", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        evolution.apply(job, file)
    assert locations.taxonomy.read_bytes() == before
    ledger = locations.allocation.read_bytes() if persisted else None
    assert evolution.rollback(job)["status"] == "rolled_back"
    assert locations.taxonomy.read_bytes() == before
    assert (locations.allocation.read_bytes() if locations.allocation.exists() else None) == ledger


def test_v2_rollback_restores_exact_bytes_and_recovers_interruption(tmp_path, monkeypatch):
    owner, root, locations, _old, file = prepared(tmp_path)
    taxonomy = library.load(root)
    raw = b"\xef\xbb\xbf" + (json.dumps(taxonomy, ensure_ascii=False, indent=3) + "\r\n").encode("utf-8")
    locations.taxonomy.write_bytes(raw)
    job = evolution.prepare(owner, "知识", state_root=tmp_path / "jobs")["job"]
    evolution.apply(job, file)
    ledger = locations.allocation.read_bytes()
    original = evolution._write

    def interrupted(parent, name, body):
        original(parent, name, body)
        raise OSError("rollback interrupted")

    monkeypatch.setattr(evolution, "_write", interrupted)
    with pytest.raises(OSError):
        evolution.rollback(job)
    assert locations.taxonomy.read_bytes() == raw
    stamp = locations.taxonomy.stat().st_mtime_ns
    monkeypatch.setattr(evolution, "_write", original)
    assert evolution.rollback(job)["status"] == "rolled_back"
    assert locations.taxonomy.stat().st_mtime_ns == stamp
    assert locations.allocation.read_bytes() == ledger


@pytest.mark.parametrize("when", ["apply", "rollback"])
@pytest.mark.parametrize("change", ["taxonomy", "manifest", "article", "allocation_identity"])
def test_v2_protects_changes_and_frozen_identity(tmp_path, when, change):
    owner, root, locations, job, file = prepared(tmp_path)
    if when == "rollback":
        evolution.apply(job, file)
    if change == "taxonomy":
        value = library.load(root)
        value["title"] = "Human change"
        write_json(locations.taxonomy, value)
    elif change == "manifest":
        path = workspace.layout(owner)["manifest"]
        write_json(path, {**read_json(path), "human": True})
    elif change == "article":
        (root / "旧目录/甲.md").write_text("# Human change\n")
    else:
        write_json(locations.allocation, {"schema_version": 1, "library_id": "other",
                                         "next_code": 3, "reservations": {}})
    before = {p: p.read_bytes() for p in owner.rglob("*") if p.is_file()}
    with pytest.raises(WorkflowError):
        if when == "apply":
            evolution.apply(job, file)
        else:
            evolution.rollback(job)
    assert all(p.read_bytes() == value for p, value in before.items())


@pytest.mark.parametrize("when", ["apply", "rollback"])
@pytest.mark.parametrize("change", ["delete", "forget_reservation"])
def test_v2_missing_allocations_block_replay_and_rollback(tmp_path, when, change):
    _owner, _root, locations, job, file = prepared(tmp_path)
    evolution.apply(job, file)
    taxonomy = locations.taxonomy.read_bytes()
    if change == "delete":
        locations.allocation.unlink()
    else:
        ledger = read_json(locations.allocation)
        ledger["reservations"] = {}
        write_json(locations.allocation, ledger)
    with pytest.raises(WorkflowError, match="预留已改变或丢失"):
        getattr(evolution, when)(job)
    assert locations.taxonomy.read_bytes() == taxonomy


def test_v2_evolution_preserves_config_extensions_and_human_navigation(tmp_path):
    owner, root, locations, _old, file = prepared(tmp_path)
    taxonomy = read_json(locations.taxonomy)
    taxonomy["custom"] = {"human": "keep"}
    write_json(locations.taxonomy, taxonomy)
    index = root / evolution.INDEX
    index.write_bytes(b"\xef\xbb\xbf# Human navigation\r\n")
    original_index = index.read_bytes(), index.stat().st_mtime_ns
    job = evolution.prepare(owner, "知识", state_root=tmp_path / "jobs")["job"]
    evolution.apply(job, file)
    taxonomy = read_json(locations.taxonomy)
    assert taxonomy["custom"] == {"human": "keep"}
    taxonomy["categories"][0]["custom"] = ["human field"]
    write_json(locations.taxonomy, taxonomy)
    next_job = evolution.prepare(owner, "知识", state_root=tmp_path / "jobs")
    review_file = Path(next_job["review_template"])
    review = read_json(review_file)
    review["rationale"] = "只改显示名称，保留个人扩展字段。"
    review["categories"][0]["name"] = "工具箱"
    write_json(review_file, review)
    evolution.apply(next_job["job"], review_file)
    updated = library.load(root)
    assert updated["custom"] == {"human": "keep"}
    assert updated["categories"][0]["custom"] == ["human field"]
    evolution.rollback(next_job["job"])
    assert library.load(root) == taxonomy
    assert (index.read_bytes(), index.stat().st_mtime_ns) == original_index


@pytest.mark.parametrize("relative", ["配置", "配置/知识/分类体系.json", ".lorelab/state/library",
                                    ".lorelab/workspace.json"])
def test_v2_rejects_control_symlinks_without_writing_outside(tmp_path, relative):
    owner, _root, _locations, job, file = prepared(tmp_path)
    path = owner / relative
    outside = tmp_path / "outside"
    if path.is_dir() or not path.exists():
        outside.mkdir()
        if path.exists():
            path.rename(owner / "saved-config")
        path.symlink_to(outside, target_is_directory=True)
    else:
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
    before = outside.read_bytes() if outside.is_file() else list(outside.iterdir())
    with pytest.raises(WorkflowError, match="符号链接"):
        evolution.apply(job, file)
    assert (outside.read_bytes() if outside.is_file() else list(outside.iterdir())) == before


def test_switching_selected_workspace_does_not_redirect_frozen_v2_job(tmp_path):
    _owner, root, locations, job, file = prepared(tmp_path, active=True)
    other = tmp_path / "other"
    workspace.initialize(other, activate=True)
    library.init(other / "知识")
    other_taxonomy = (other / "配置/知识/分类体系.json").read_bytes()
    assert evolution.apply(job, file)["status"] == "applied"
    assert library.load(root, locations=locations)["categories"][0]["code"] == "K0001"
    frozen = library.load(root)
    body = "# 新文章\n内容\n"
    note = {"title": "新文章", "category": "K0001", "relative_path": "工具/新文章.md",
            "markdown": body, "body_sha256": digest(body.encode())}
    library.check_notes({"vault": str(root.parent), "subdir": root.name, "destination": str(root),
                         "library": frozen}, [note])
    assert evolution.status(job)["controls_match"]
    assert evolution.rollback(job)["status"] == "rolled_back"
    assert (other / "配置/知识/分类体系.json").read_bytes() == other_taxonomy
    assert not (root / library.TAXONOMY_FILE).exists()


def test_legacy_job_keeps_old_control_paths_when_parent_gets_v2_manifest(tmp_path):
    owner = tmp_path / "legacy"
    root = owner / "知识"
    library.init(root)
    job = evolution.prepare(owner, "知识", "建立类别", state_root=tmp_path / "jobs")["job"]
    review = {"rationale": "依据反馈新增类别", "categories": [
        {"key": "new:tools", "name": "工具", "parent": None, "scope": "工具", "evidence": ["@feedback"]}],
        "assignments": [], "unassigned": []}
    file = Path(job) / "review.json"
    write_json(file, review)
    write_json(owner / ".lorelab/workspace.json", {"version": 2, "destination": {"vault": ".", "subdir": "知识"}})
    library.init(root)
    new_taxonomy = owner / "配置/知识/分类体系.json"
    before = new_taxonomy.read_bytes()
    evolution.apply(job, file)
    assert (root / evolution.INDEX).is_file()
    assert (root / allocation.FILE).is_file()
    assert read_json(root / library.TAXONOMY_FILE)["next_code"] == 2
    assert evolution.status(job)["controls_match"]
    evolution.rollback(job)
    assert new_taxonomy.read_bytes() == before
    assert not (owner / ".lorelab/state/library").exists()
