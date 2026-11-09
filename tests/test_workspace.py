"""工作区的离线初始化、配置保全与新旧任务路径边界；只使用临时目录。"""

import argparse
import json
from pathlib import Path

import pytest

from lorelab import workspace as ws
from lorelab.knowledge import collection, library, library_evolution, study, workflow
from lorelab.knowledge.workflow_state import WorkflowError, default_root, digest, validate_state_root
from tests.knowledge.support import FakeCLI, card, write


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in (
        "LORELAB_WORKSPACE", "LORELAB_STATE_DIR", "SOOTA_KNOWLEDGE_STATE_DIR", "LOREHUB_STATE_DIR",
        "SOOTA_DATA_DIR", "XDG_STATE_HOME", "SOOTA_KNOWLEDGE_CONFIG_FILE", "SOOTA_CONFIG_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    def forbidden(*args, **kwargs):
        pytest.fail("workspace must not invoke a service or real account")

    monkeypatch.setattr(workflow, "run_json", forbidden)
    monkeypatch.setattr(study, "run_json", forbidden)
    monkeypatch.setattr(collection.runtime, "run_json", forbidden)
    return tmp_path / "config.json"


def cli(*args):
    parser = argparse.ArgumentParser()
    ws.register(parser.add_subparsers(dest="command", required=True))
    values = list(map(str, args))
    if values[0] == "init":
        values += ["--layout-version", "1"]
    return ws.dispatch(parser.parse_args(["workspace", *values]))


def test_product_cli_initializes_and_uses_selected_workspace(tmp_path, capsys):
    from lorelab.cli import main

    root = tmp_path / "personal"
    assert main(["workspace", "init", str(root), "--activate", "--layout-version", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["activated"]
    assert main(["workspace", "show"]) == 0
    assert json.loads(capsys.readouterr().out)["destination"] == str(root / "knowledge")
    assert main(["knowledge", "library", "init"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert (root / "knowledge/分类体系.json").is_file()


def test_environment_workspace_destination_does_not_inherit_delete_authority(tmp_path, isolated, monkeypatch):
    old = tmp_path / "old"
    new = tmp_path / "new"
    cli("init", old, "--activate")
    config = json.loads(isolated.read_bytes())
    config["delete_verified"] = True
    write(isolated, config)
    cli("init", new)
    monkeypatch.setenv("LORELAB_WORKSPACE", str(new))
    selected = ws.task_config()
    assert selected["vault"] == str(new) and selected["subdir"] == "knowledge"
    assert selected["delete_verified"] is False
    assert ws.show()["destination"] == str(Path(selected["vault"]) / selected["subdir"])
    assert json.loads(isolated.read_bytes()) == config


def test_managed_source_is_protected_separately_from_python_package(tmp_path, monkeypatch):
    source = tmp_path / "installed-source"
    source.mkdir()
    monkeypatch.setattr(ws.runtime, "root", lambda: source)
    with pytest.raises(WorkflowError, match="源码必须分离"):
        ws.initialize(source / "personal")
    assert not (source / "personal").exists()
    elsewhere = tmp_path / "personal"
    with pytest.raises(WorkflowError, match="源码必须分离"):
        ws.initialize(elsewhere, vault=source, subdir="notes")
    assert not elsewhere.exists()


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


def test_init_show_templates_and_no_runbook_reads(tmp_path, isolated, monkeypatch):
    original = Path.read_bytes

    def only_json(path):
        assert path.suffix == ".json", "init/show must not read natural language or a runbook"
        return original(path)

    def no_text(*args, **kwargs):
        pytest.fail("no config exists; init/show must not read text rules")

    root = tmp_path / "workspace"
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", only_json)
        patch.setattr(Path, "read_text", no_text)
        created = cli("init", root)
        shown = cli("show", root)
    assert created["created"] and not created["activated"]
    assert shown["workspace"] == str(root)
    assert shown["destination"] == str(root / "knowledge")
    assert not isolated.exists() and not (root / ".git").exists()
    assert json.loads((root / "workspace.json").read_bytes()) == {
        "version": 1, "destination": {"vault": ".", "subdir": "knowledge"},
    }
    for name in ws.DIRECTORIES:
        assert (root / name).is_dir()
    for name in ("materials", "knowledge", "state", "reports"):
        assert f"/{name}/" in (root / ".gitignore").read_text()
    assert "/profile/" in (root / ".gitignore").read_text()
    assert (root / "profile/workflows").is_dir()
    assert not (root / "profile/tracking.json").exists()
    assert all("/Users/" not in (root / p).read_text() for p in ws.TEMPLATES)


def test_idempotent_preserves_all_human_edits_and_unknown_metadata(tmp_path):
    root = tmp_path / "workspace"
    cli("init", root)
    for name in ws.TEMPLATES:
        (root / name).write_text("Human edited file.\n")
    manifest = json.loads((root / "workspace.json").read_bytes())
    manifest["personal"] = {"topic": "my own rule"}
    write(root / "workspace.json", manifest)
    (root / "materials/source.txt").write_text("original content")
    (root / "profile/.git").mkdir()
    before = snapshot(root)
    assert not cli("init", root)["created"]
    assert snapshot(root) == before


def test_older_workspace_without_workflows_stays_valid_and_untouched(tmp_path):
    root = tmp_path / "workspace"
    cli("init", root)
    (root / "profile/workflows").rmdir()
    before = snapshot(root)
    assert cli("show", root)["workflows"] == str(root / "profile/workflows")
    assert not cli("init", root)["created"]
    assert snapshot(root) == before and not (root / "profile/workflows").exists()


@pytest.mark.parametrize("kind", ["occupied", "file", "version", "wrong-dir", "wrong-file", "incomplete"])
def test_conflicts_preflight_without_partial_writes(tmp_path, isolated, kind):
    root = tmp_path / "workspace"
    if kind == "file":
        root.write_text("user file")
    elif kind == "occupied":
        root.mkdir()
        (root / "my-note.md").write_text("untouched")
    else:
        cli("init", root)
        if kind == "version":
            write(root / "workspace.json", {"version": 2})
        elif kind == "wrong-dir":
            (root / "reports").rmdir()
            (root / "reports").write_text("not a directory")
        elif kind == "wrong-file":
            (root / "profile/extraction.md").unlink()
            (root / "profile/extraction.md").mkdir()
        else:
            (root / "profile/extraction.md").unlink()
    write(isolated, {"unknown": "keep"})
    before = snapshot(tmp_path)
    with pytest.raises(WorkflowError):
        cli("init", root, "--activate")
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("name", [".", "workspace.json", "profile", "profile/extraction.md", "state/jobs",
                                 "materials/nested-link", "state/jobs/nested-link", "reports/dangling"])
def test_rejects_workspace_symlinks_without_writes(tmp_path, isolated, name):
    root = tmp_path / "workspace"
    cli("init", root)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.txt").write_text("do not touch")
    if name == ".":
        link = tmp_path / "alias"
        link.symlink_to(root, target_is_directory=True)
        root = link
    else:
        link = root / name
        if link.is_dir():
            # profile has required children; move it out instead of deleting user files.
            link.rename(outside / "moved")
        elif link.is_file():
            link.rename(outside / "moved-file")
        link.symlink_to(outside / "missing" if name == "reports/dangling" else outside)
    before = snapshot(tmp_path)
    with pytest.raises(WorkflowError, match="链接|工作区"):
        cli("init", root, "--activate")
    assert snapshot(tmp_path) == before and not isolated.exists()


def test_external_runbook_symlink_is_outside_scope(tmp_path):
    root = tmp_path / "workspace"
    cli("init", root)
    (tmp_path / "runbook.md").symlink_to(root / "profile/extraction.md")
    assert not cli("init", root)["created"]
    assert cli("show", root)["profile"] == str(root / "profile")


def test_unreadable_subtree_stops_preflight_before_activation(tmp_path, isolated, monkeypatch):
    root = tmp_path / "workspace"
    cli("init", root)

    def unreadable(*args, onerror, **kwargs):
        onerror(PermissionError("unreadable material directory"))
        return iter(())

    monkeypatch.setattr(ws.os, "walk", unreadable)
    with pytest.raises(PermissionError, match="unreadable"):
        cli("init", root, "--activate")
    assert not isolated.exists()


@pytest.mark.parametrize("existing_delete", [None, False, True])
def test_activation_merges_config_without_expanding_cleanup(tmp_path, isolated, existing_delete):
    vault = tmp_path / "vault"
    vault.mkdir()
    config = {"vault": str(vault), "subdir": "_AI/知识", "mubu_doc": "synthetic",
              "cleanup_after": "outline", "unknown": {"future": [1, 2]}}
    if existing_delete is not None:
        config["delete_verified"] = existing_delete
    write(isolated, config)
    root = tmp_path / "workspace"
    result = cli("init", root, "--activate")
    saved = json.loads(isolated.read_bytes())
    assert saved == {**config, "workspace": str(root), "delete_verified": existing_delete or False}
    assert result["destination"] == str(vault / "_AI/知识")
    assert cli("show")["destination"] == result["destination"]
    before = snapshot(tmp_path)
    cli("init", root, "--activate")
    assert snapshot(tmp_path) == before


def test_activation_defaults_and_explicit_destination_overrides(tmp_path, isolated):
    root = tmp_path / "workspace"
    cli("init", root, "--activate")
    assert json.loads(isolated.read_bytes()) == {
        "workspace": str(root), "vault": str(root), "subdir": "knowledge", "delete_verified": False,
    }
    vault = tmp_path / "vault"
    vault.mkdir()
    manifest_before = (root / "workspace.json").read_bytes()
    cli("init", root, "--activate", "--vault", vault)
    assert json.loads(isolated.read_bytes())["subdir"] == "knowledge"
    cli("init", root, "--activate", "--subdir", "_AI/知识")
    assert cli("show")["destination"] == str(vault / "_AI/知识")
    assert (root / "workspace.json").read_bytes() == manifest_before


def test_inactive_destination_is_persisted_without_config_writes(tmp_path, isolated):
    vault = tmp_path / "vault"
    vault.mkdir()
    write(isolated, {"unknown": {"do": "not overwrite"}})
    before = isolated.read_bytes()
    root = tmp_path / "workspace"
    cli("init", root, "--vault", vault, "--subdir", "_AI/知识")
    assert isolated.read_bytes() == before
    assert cli("show", root)["destination"] == str(vault / "_AI/知识")
    with pytest.raises(WorkflowError, match="目的地不同"):
        cli("init", root, "--subdir", "other")


@pytest.mark.parametrize("problem", ["json", "array", "symlink", "directory", "target-file", "target-overlap"])
def test_activation_preflights_config_and_destination_before_creating_root(tmp_path, isolated, problem):
    root = tmp_path / "workspace"
    if problem == "json":
        isolated.write_text("invalid JSON")
    elif problem == "array":
        write(isolated, [])
    elif problem == "symlink":
        outside = tmp_path / "outside.json"
        write(outside, {})
        isolated.symlink_to(outside)
    elif problem == "directory":
        isolated.mkdir()
    else:
        vault = tmp_path / "vault"
        vault.mkdir()
        if problem == "target-file":
            (vault / "knowledge").write_text("human file")
            write(isolated, {"vault": str(vault), "subdir": "knowledge"})
        else:
            write(isolated, {"vault": str(root), "subdir": "state"})
    before = snapshot(tmp_path)
    with pytest.raises((RuntimeError, ValueError)):
        cli("init", root, "--activate")
    assert not root.exists() and snapshot(tmp_path) == before


@pytest.mark.parametrize("subdir", ["workspace.json", "AGENTS.md", ".gitignore", "workspace.json/notes",
                                  "WORKSPACE.JSON", "Profile", "MATERIALS", "State"])
def test_new_destination_cannot_collide_with_planned_workspace_files(tmp_path, subdir):
    root = tmp_path / "workspace"
    with pytest.raises(WorkflowError, match="分离"):
        cli("init", root, "--subdir", subdir)
    assert not root.exists()


def test_config_parent_alias_cannot_write_inside_workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    cli("init", root)
    alias = tmp_path / "config-alias"
    alias.symlink_to(root / "profile", target_is_directory=True)
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(alias / "config.json"))
    before = snapshot(root)
    with pytest.raises(WorkflowError, match="分离"):
        cli("init", root, "--activate")
    assert snapshot(root) == before


def test_dangling_config_parent_is_rejected_before_workspace_creation(tmp_path, monkeypatch):
    alias = tmp_path / "config-alias"
    alias.symlink_to(tmp_path / "missing", target_is_directory=True)
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(alias / "config.json"))
    root = tmp_path / "workspace"
    with pytest.raises(WorkflowError, match="父目录"):
        cli("init", root, "--activate")
    assert not root.exists() and not (tmp_path / "missing").exists()


def test_workspace_selection_priority(tmp_path, monkeypatch):
    configured, environment, explicit = [tmp_path / name for name in ("configured", "environment", "explicit")]
    cli("init", configured, "--activate")
    cli("init", environment)
    cli("init", explicit)
    assert ws.resolve_workspace() == configured
    monkeypatch.setenv("LORELAB_WORKSPACE", str(environment))
    assert ws.resolve_workspace() == environment
    assert cli("show", explicit)["workspace"] == str(explicit)
    monkeypatch.setenv("LORELAB_WORKSPACE", str(tmp_path / "missing"))
    assert cli("show", explicit)["workspace"] == str(explicit)
    with pytest.raises(WorkflowError):
        ws.resolve_workspace()


def test_default_roots_keep_every_existing_environment_priority(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    cli("init", root, "--activate")
    assert default_root() == root / "state/jobs"
    assert default_root("studies") == root / "state/studies"
    # 从低到高设置，最终同时存在时仍选择旧优先级的第一个变量。
    for env, suffix in [("XDG_STATE_HOME", "lorelab/jobs"), ("SOOTA_DATA_DIR", "knowledge/jobs"),
                        ("LOREHUB_STATE_DIR", ""), ("SOOTA_KNOWLEDGE_STATE_DIR", ""), ("LORELAB_STATE_DIR", "")]:
        value = tmp_path / env.lower()
        monkeypatch.setenv(env, str(value))
        assert default_root() == value / suffix
        assert default_root("studies") == value / suffix


def test_without_workspace_old_default_and_checks_stay_intact(tmp_path):
    assert default_root() == Path.home() / ".local/state/lorelab/jobs"
    vault = tmp_path / "vault"
    vault.mkdir()
    for state in (vault, vault / "state", tmp_path):
        with pytest.raises(WorkflowError, match="分离"):
            validate_state_root(state, vault, vault / "knowledge")
    assert validate_state_root(tmp_path / "jobs", vault, vault / "knowledge") == tmp_path / "jobs"


def nested_workspace(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    root = vault / "_AI/资料/workspace"
    cli("init", root, "--activate", "--vault", vault, "--subdir", "_AI/知识")
    target = vault / "_AI/知识"
    target.mkdir()
    return root, vault, target


def test_article_study_evolution_and_collection_use_workspace_state(tmp_path, monkeypatch):
    root, vault, target = nested_workspace(tmp_path)
    fake = FakeCLI([card("1001")])
    monkeypatch.setattr(workflow, "run_json", fake)
    ids = root / "materials/ids.txt"
    ids.write_text("1001")
    prepared = workflow.prepare(ids, vault, "_AI/知识")
    assert Path(prepared["job"]).parent == root / "state/jobs"
    assert workflow.status(prepared["job"])["status"] == "waiting_review"

    article = target / "article.md"
    article.write_text("# A real article\n\nThe exact evidence.\n")
    studied = study.prepare([article], vault, "synthetic-doc")
    assert Path(studied["job"]).parent == root / "state/studies"
    assert study.status(studied["job"])["status"] == "waiting_review"
    library.init(target)
    evolved = library_evolution.prepare(vault, "_AI/知识")
    assert Path(evolved["job"]).parent == root / "state/library-evolution"

    raw = root / "materials/body.txt"
    raw.write_text("Full captured text")
    manifest = root / "materials/collection.json"
    write(manifest, {"schema_version": 1, "destination": str(target), "sources": [{
        "id": "1001", "status_id": "2001", "url": "https://x.com/example/status/2001",
        "availability": "collected", "text_file": str(raw),
        "raw_files": [{"path": str(raw), "sha256": digest(raw.read_bytes())}],
    }]})
    collected = collection.prepare(manifest)
    assert Path(collected["job"]).parent == root / "state/collections"
    assert fake.deletes == fake.imports == 0


def test_default_workspace_destination_runs_knowledge_study_and_library_prepare(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    cli("init", root, "--activate")
    settings = json.loads(ws.runtime.config_path().read_bytes())
    fake = FakeCLI([card("1001")])
    monkeypatch.setattr(workflow, "run_json", fake)
    ids = root / "materials/ids.txt"
    ids.write_text("1001")
    prepared = workflow.prepare(ids, Path(settings["vault"]), settings["subdir"])
    assert Path(prepared["job"]).parent == root / "state/jobs"
    assert workflow.status(prepared["job"])["status"] == "waiting_review"
    article = root / "knowledge/article.md"
    article.write_text("# Delivered article\nActual text and evidence.\n")
    learned = study.prepare([article], Path(settings["vault"]), "synthetic-doc")
    assert Path(learned["job"]).parent == root / "state/studies"
    assert study.status(learned["job"])["status"] == "waiting_review"
    library.init(root / "knowledge")
    evolved = library_evolution.prepare(Path(settings["vault"]), settings["subdir"])
    assert Path(evolved["job"]).parent == root / "state/library-evolution"
    assert library_evolution.status(evolved["job"])["status"] == "waiting_review"
    assert fake.deletes == fake.imports == 0


@pytest.mark.parametrize("state_kind,target_kind", [
    ("jobs", "state"), ("jobs", "jobs"), ("jobs", "jobs/notes"), ("jobs", "workspace"),
    ("jobs", "materials"), ("jobs", "profile"), ("jobs", "reports"),
    ("materials", "knowledge"), ("foreign", "knowledge"), ("alias", "knowledge"),
])
def test_vault_exception_is_narrow_and_precedes_task_writes(tmp_path, state_kind, target_kind):
    root, vault, target = nested_workspace(tmp_path)
    states = {"jobs": root / "state/jobs", "materials": root / "materials",
              "foreign": vault / "other-state", "alias": root / "state/alias"}
    targets = {"state": root / "state", "jobs": root / "state/jobs", "jobs/notes": root / "state/jobs/notes",
               "materials": root / "materials", "profile": root / "profile", "reports": root / "reports",
               "workspace": root, "knowledge": target}
    if state_kind == "alias":
        states["alias"].symlink_to(states["jobs"], target_is_directory=True)
    ids = root / "materials/ids.txt"
    ids.write_text("1001")
    before = snapshot(root)
    with pytest.raises(WorkflowError):
        workflow.prepare(ids, vault, targets[target_kind].relative_to(vault).as_posix(),
                         state_root=states[state_kind])
    assert snapshot(root) == before


def test_workspace_inside_source_and_internal_destination_symlink_rejected(tmp_path, monkeypatch):
    fake_source = tmp_path / "source"
    monkeypatch.setattr(ws, "__file__", str(fake_source / "src/lorelab/workspace.py"))
    with pytest.raises(WorkflowError, match="分离"):
        cli("init", fake_source / "personal")
    assert not fake_source.exists()
    root = tmp_path / "workspace"
    cli("init", root)
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "knowledge/alias").symlink_to(outside, target_is_directory=True)
    write(root / "workspace.json", {"version": 1, "destination": {
        "vault": str(root / "knowledge/alias"), "subdir": "notes",
    }})
    with pytest.raises(WorkflowError, match="链接"):
        cli("show", root)


def test_study_rejects_materials_and_freezes_destination_across_workspace_switch(tmp_path):
    root, vault, target = nested_workspace(tmp_path)
    material = root / "materials/original.md"
    material.write_text("# Not a delivered article\nRaw content.\n")
    with pytest.raises(WorkflowError, match="实际文章目的地"):
        study.prepare([material], vault, "synthetic")
    assert not list((root / "state/studies").iterdir())
    article = target / "article.md"
    article.write_text("# Delivered article\nEvidence.\n")
    prepared = study.prepare([article], vault, "synthetic")
    job = Path(prepared["job"])
    frozen = {name: (job / name).read_bytes() for name in ("job.json", "spec.json", "articles.json")}
    cli("init", tmp_path / "other", "--activate")
    assert study.status(str(job))["status"] == "waiting_review"
    assert {name: (job / name).read_bytes() for name in frozen} == frozen


def test_old_jobs_are_not_moved_or_resealed_by_activation(tmp_path, monkeypatch):
    vault = tmp_path / "vault"
    vault.mkdir()
    article = vault / "old.md"
    article.write_text("# Old article\nOriginal.\n")
    old = study.prepare([article], vault, "synthetic", state_root=tmp_path / "old-jobs")
    job = Path(old["job"])
    before = snapshot(job)
    fake = FakeCLI([card("1001")])
    monkeypatch.setattr(workflow, "run_json", fake)
    ids = tmp_path / "ids.txt"
    ids.write_text("1001")
    batch = workflow.prepare(ids, vault, "knowledge", state_root=tmp_path / "old-batches")
    batch_before = snapshot(Path(batch["job"]))
    root = tmp_path / "workspace"
    cli("init", root, "--activate")
    assert default_root() == root / "state/jobs"
    assert study.status(str(job))["status"] == "waiting_review"
    assert workflow.status(batch["job"])["status"] == "waiting_review"
    assert snapshot(job) == before and snapshot(Path(batch["job"])) == batch_before
    assert not list((root / "state/jobs").iterdir())
