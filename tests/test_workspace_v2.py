"""阅读目录和内部状态的真实文件隔离，以及旧工作区并存。"""

import json

import pytest

from lorelab import runtime, workspace
from lorelab.knowledge.workflow_state import WorkflowError, default_root, validate_state_root
from lorelab.tracking.store import TrackingStore, add


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in ("LORELAB_WORKSPACE", "LORELAB_STATE_DIR", "SOOTA_KNOWLEDGE_STATE_DIR", "LOREHUB_STATE_DIR",
                 "SOOTA_DATA_DIR", "XDG_STATE_HOME", "SOOTA_KNOWLEDGE_CONFIG_FILE", "SOOTA_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(tmp_path / "global.json"))
    monkeypatch.setenv("SOOTA_CONFIG_DIR", str(tmp_path / "soota-config"))


def test_default_layout_and_effective_config_are_shared(tmp_path):
    root = tmp_path / "LoreLab"
    result = workspace.initialize(root, activate=True)
    assert result["version"] == 2
    assert result["destination"] == str(root / "知识")
    assert {p.name for p in root.iterdir()} == {"知识", "资料", "配置", ".lorelab", ".gitignore"}
    assert default_root() == root / ".lorelab/state/jobs"
    assert runtime.read_config()["subdir"] == "知识"
    assert json.loads(runtime.global_config_path().read_bytes()) == {"workspace": str(root)}
    assert runtime.config_path() == root / "配置/交付设置.json"
    assert json.loads(runtime.config_path().read_bytes()) == {}
    assert validate_state_root(default_root(), root, root / "知识") == default_root()
    with pytest.raises(WorkflowError):
        validate_state_root(root / "资料/jobs", root, root / "知识")
    assert not workspace.initialize(root)["created"]


def test_external_knowledge_uses_actual_destination_without_empty_shell(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    root = vault / "LoreLab"
    workspace.initialize(root, activate=True, vault=vault, subdir="existing")
    assert workspace.show()["destination"] == str(vault / "existing")
    assert not (root / "知识").exists()
    assert not (vault / "existing").exists()


def test_existing_grouped_v2_stays_at_original_paths_and_bytes(tmp_path):
    root = tmp_path / "existing"
    workspace.initialize(root)
    # Reconstruct the shipped v2 layout from before flat configuration was added.
    for old, new in (
        ("配置/交付设置.json", "配置/知识/交付设置.json"),
        ("配置/采集偏好.toml", "配置/资料/采集偏好.toml"),
        ("配置/个人要求", "配置/知识/个人要求"),
        (".lorelab/规则/个人要求.md", "配置/知识/个人要求/AGENTS.md"),
    ):
        target = root / new
        target.parent.mkdir(parents=True, exist_ok=True)
        (root / old).rename(target)
    preferences = root / "配置/资料/采集偏好.toml"
    preferences.write_text(preferences.read_text().replace('"../', '"../../'))
    manifest = root / ".lorelab/workspace.json"
    value = json.loads(manifest.read_text())
    del value["config_layout"]
    value["future"] = {"preserve": True}
    manifest.write_text(json.dumps(value))
    before = {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
    result = workspace.initialize(root, activate=True)
    assert result["profile"] == str(root / "配置/知识/个人要求")
    assert result["preferences"] == str(preferences)
    assert result["agent_rules"] == str(root / "配置/知识/个人要求/AGENTS.md")
    assert runtime.config_path() == root / "配置/知识/交付设置.json"
    after = {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
    assert after == before


@pytest.mark.parametrize("value", ["unknown", "", []])
def test_invalid_config_layout_does_not_fall_back(tmp_path, value):
    root = tmp_path / "invalid"
    workspace.initialize(root)
    manifest = root / ".lorelab/workspace.json"
    data = json.loads(manifest.read_text())
    data["config_layout"] = value
    manifest.write_text(json.dumps(data))
    with pytest.raises(WorkflowError, match="配置目录布局无效"):
        workspace.show(root)


def test_local_overrides_preserve_global_and_do_not_inherit_cleanup(tmp_path):
    global_file = runtime.global_config_path()
    global_file.write_text(json.dumps({"unknown": {"future": 1}, "mubu_doc": "inherited", "delete_verified": True}))
    root = tmp_path / "LoreLab"
    workspace.initialize(root, activate=True)
    before = global_file.read_bytes()
    runtime.config_path().write_text(json.dumps({"mubu_doc": "local", "unknown_local": 2}))
    config = workspace.task_config()
    assert config["mubu_doc"] == "local" and config["unknown"] == {"future": 1}
    assert config["delete_verified"] is False
    assert global_file.read_bytes() == before
    assert runtime.read_config_overrides() == {"mubu_doc": "local", "unknown_local": 2}


def test_explicit_destination_update_is_local_and_manifest_stays_frozen(tmp_path):
    root = tmp_path / "LoreLab"
    workspace.initialize(root, activate=True)
    manifest = (root / ".lorelab/workspace.json").read_bytes()
    global_config = runtime.global_config_path().read_bytes()
    vault = tmp_path / "vault"
    vault.mkdir()
    result = workspace.initialize(root, activate=True, vault=vault, subdir="notes")
    assert result["destination"] == workspace.show()["destination"] == str(vault / "notes")
    assert runtime.global_config_path().read_bytes() == global_config
    assert (root / ".lorelab/workspace.json").read_bytes() == manifest


def test_tracking_registry_and_control_evidence_are_not_raw_materials(tmp_path):
    root = tmp_path / "LoreLab"
    workspace.initialize(root, activate=True)
    store = TrackingStore()
    add(store, "Example", ["https://www.youtube.com/@example"])
    assert (root / "配置/关注名单.json").is_file()
    assert store.path("state/tracking/index.json") == root / ".lorelab/state/tracking/index.json"
    assert store.path("materials/tracking/identity/test.json").is_relative_to(root / ".lorelab")
    assert list((root / "资料").iterdir()) == []


def test_v1_and_v2_switch_do_not_rewrite_old_files(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    workspace.initialize(old, activate=True, layout_version=1)
    before = {str(p): p.read_bytes() for p in old.rglob("*") if p.is_file()}
    workspace.initialize(new, activate=True)
    assert workspace.show(old)["version"] == 1
    assert workspace.show()["version"] == 2
    assert before == {str(p): p.read_bytes() for p in old.rglob("*") if p.is_file()}


@pytest.mark.parametrize("part", ["配置", ".lorelab", "资料", "配置/交付设置.json"])
def test_new_layout_rejects_links_and_conflicting_targets(tmp_path, part):
    root = tmp_path / "LoreLab"
    workspace.initialize(root)
    original = root / part
    moved = tmp_path / "moved"
    original.rename(moved)
    original.symlink_to(moved, target_is_directory=moved.is_dir())
    with pytest.raises(WorkflowError, match="链接"):
        workspace.show(root)


def test_explicit_show_uses_that_librarys_override(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    workspace.initialize(first, activate=True)
    runtime.config_path().write_text(json.dumps({"subdir": "custom-notes"}))
    workspace.initialize(second, activate=True)
    assert workspace.show(first)["destination"] == str(first / "custom-notes")
    assert workspace.show()["destination"] == str(second / "知识")


def test_activation_selects_collection_preferences_and_rollback_preserves_config(tmp_path, monkeypatch):
    import tomllib

    from soota.config import default_dirs

    root = tmp_path / "LoreLab"
    workspace.initialize(root, activate=True)
    collection_config = default_dirs()[0] / "config.toml"
    assert tomllib.loads(collection_config.read_text())["soota"]["preferences_file"] == str(root / "配置/采集偏好.toml")
    global_before = runtime.global_config_path().read_bytes()
    collection_before = collection_config.read_bytes()
    second = tmp_path / "Second"
    workspace.initialize(second)
    original = workspace.atomic

    def fail_selector(path, data):
        if path == runtime.global_config_path():
            raise OSError("selector write failed")
        return original(path, data)

    monkeypatch.setattr(workspace, "atomic", fail_selector)
    with pytest.raises(OSError, match="selector"):
        workspace.initialize(second, activate=True)
    assert runtime.global_config_path().read_bytes() == global_before
    assert collection_config.read_bytes() == collection_before
