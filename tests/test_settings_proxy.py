"""GUI 代理编辑与 CLI 共用私有配置；所有文件和认证均为临时合成数据。"""

import json
import os

import pytest
from pydantic import SecretStr
from soota.config import load_settings
from soota.proxy import ProxyConfig, ProxyNode, config_path, load_config, save_config

from lorelab import settings as gui
from lorelab import workspace


@pytest.fixture
def proxy_store(tmp_path, monkeypatch):
    for key in tuple(os.environ):
        if key.startswith(("SOOTA_", "LORELAB_", "LOREHUB_")):
            monkeypatch.delenv(key, raising=False)
    for name, path in [
        ("LORELAB_CONFIG_FILE", tmp_path / "global.json"),
        ("SOOTA_CONFIG_DIR", tmp_path / "config"),
        ("SOOTA_DATA_DIR", tmp_path / "state"),
        ("SOOTA_CACHE_DIR", tmp_path / "cache"),
    ]:
        monkeypatch.setenv(name, str(path))
    workspace.initialize(tmp_path / "personal", activate=True)
    settings = load_settings()
    save_config(
        settings,
        ProxyConfig(
            nodes=[ProxyNode(name="primary", url=SecretStr("http://sample:sample-pass@proxy.invalid:8080"))],
            selected={"default": "primary"},
            interval_seconds=3.5,
            cooldown_seconds=900,
            max_attempts=5,
        ),
    )
    return gui.SettingsStore(), settings


def proxy_value(data):
    return next(f["value"] for f in data["fields"] if f["key"] == "proxy")


def test_proxy_read_hides_authentication_and_has_no_writes(proxy_store):
    store, settings = proxy_store
    path = config_path(settings)
    before = path.read_bytes(), path.stat().st_mtime_ns
    data = store.snapshot()
    value = proxy_value(data)
    assert value["nodes"][0]["host"] == "proxy.invalid"
    assert value["nodes"][0]["authenticated"] is True
    assert "sample-pass" not in json.dumps(data) and "sample:" not in json.dumps(data)
    assert before == (path.read_bytes(), path.stat().st_mtime_ns)


def test_proxy_roundtrip_preserves_auth_and_hidden_policy(proxy_store):
    store, settings = proxy_store
    data = store.snapshot()
    value = proxy_value(data)
    value["auto_failover"] = True
    value["nodes"][0].update(name="renamed", host="other.invalid")
    value["selected"] = {"default": "renamed", "bilibili": "direct"}
    after = store.save(data["revision"], {"proxy": value, "soota.default_language": "en"})
    saved = load_config(settings)
    assert saved.nodes[0].url.get_secret_value() == "http://sample:sample-pass@other.invalid:8080"
    assert saved.interval_seconds == 3.5 and saved.cooldown_seconds == 900 and saved.max_attempts == 5
    assert saved.auto_failover and saved.selected["bilibili"] == "direct"
    assert load_settings().default_language == "en"
    assert "sample-pass" not in json.dumps(after)
    assert config_path(settings).stat().st_mode & 0o777 == 0o600


def test_add_update_clear_remove_credentials_and_nodes(proxy_store):
    store, settings = proxy_store
    data = store.snapshot()
    value = proxy_value(data)
    value["nodes"].append(
        {
            "name": "backup",
            "scheme": "socks5h",
            "host": "::1",
            "port": 1080,
            "enabled": True,
            "authenticated": False,
            "auth": {"username": "a@b", "password": "p:/#?"},
        }
    )
    value["selected"]["default"] = "backup"
    data = store.save(data["revision"], {"proxy": value})
    assert load_config(settings).nodes[1].url.get_secret_value() == "socks5h://a%40b:p%3A%2F%23%3F@[::1]:1080"
    value = proxy_value(data)
    value["nodes"][1]["clear_auth"] = True
    value["nodes"] = [value["nodes"][1]]
    data = store.save(data["revision"], {"proxy": value})
    assert load_config(settings).nodes[0].url.get_secret_value() == "socks5h://[::1]:1080"
    assert not proxy_value(data)["nodes"][0]["authenticated"]


@pytest.mark.parametrize("case", ["port", "duplicate", "disabled", "missing", "credentials", "host", "original"])
def test_invalid_proxy_edit_preserves_existing_files(proxy_store, case):
    store, settings = proxy_store
    data = store.snapshot()
    value = proxy_value(data)
    node = value["nodes"][0]
    if case == "port":
        node["port"] = True
    elif case == "duplicate":
        value["nodes"].append(dict(node))
    elif case == "disabled":
        node["enabled"] = False
    elif case == "missing":
        value["nodes"] = []
    elif case == "credentials":
        node["auth"] = {"username": ["invalid"], "password": "private"}
    elif case == "host":
        node["host"] = "secret@other.invalid"
    elif case == "original":
        node["original_name"] = []
    before = config_path(settings).read_bytes()
    with pytest.raises(gui.SettingsError):
        store.save(data["revision"], {"proxy": value})
    assert config_path(settings).read_bytes() == before
    assert not (settings.data_dir / "proxy/config.lock").exists()


def test_cli_change_invalidates_gui_revision(proxy_store):
    store, settings = proxy_store
    data = store.snapshot()
    saved = load_config(settings)
    saved.auto_failover = True
    save_config(settings, saved)
    with pytest.raises(gui.SettingsError) as error:
        store.save(data["revision"], {"proxy": proxy_value(data)})
    assert error.value.status == 409 and load_config(settings).auto_failover


def test_environment_override_locks_proxy_without_revealing_url(proxy_store, monkeypatch):
    store, settings = proxy_store
    monkeypatch.setenv("SOOTA_PROXY_URL", "http://private-user:private-pass@override.invalid:1080")
    data = store.snapshot()
    field = next(f for f in data["fields"] if f["key"] == "proxy")
    assert "SOOTA_PROXY_URL" in field["locked"]
    assert "private-pass" not in json.dumps(data) and "override.invalid" not in json.dumps(data)
    before = config_path(settings).read_bytes()
    with pytest.raises(gui.SettingsError):
        store.save(data["revision"], {"proxy": field["value"]})
    assert config_path(settings).read_bytes() == before


def test_failed_proxy_write_rolls_back_other_settings(proxy_store, monkeypatch):
    store, settings = proxy_store
    data = store.snapshot()
    value = proxy_value(data)
    value["auto_failover"] = True
    before = config_path(settings).read_bytes()
    original = gui.atomic

    def fail(path, content):
        if path == config_path(settings):
            raise OSError("synthetic write failure")
        return original(path, content)

    monkeypatch.setattr(gui, "atomic", fail)
    with pytest.raises(OSError):
        store.save(data["revision"], {"soota.default_language": "en", "proxy": value})
    assert load_settings().default_language == "zh"
    assert config_path(settings).read_bytes() == before


def test_import_source_reference_roundtrip_and_shared_proxy_preserved(proxy_store, monkeypatch):
    import uuid

    from lorelab import settings_proxy

    identity = str(uuid.UUID(int=42))
    monkeypatch.setattr(
        "soota.proxy_sources.catalog",
        lambda: {"nodes": [{"id": identity, "label": "Synthetic independent", "supported": True}]},
    )
    store, settings = proxy_store
    data = store.snapshot()
    value = proxy_value(data)
    value["nodes"].append(
        {
            "name": "sr-" + identity,
            "source": "shadowrocket",
            "source_id": identity,
            "label": "untrusted draft label",
            "enabled": True,
        }
    )
    value["selected"]["default"] = "sr-" + identity
    value["auto_failover"] = True
    after = store.save(data["revision"], {"proxy": value})
    saved = load_config(settings)
    assert saved.nodes[0].url.get_secret_value().startswith("http://sample:")
    assert saved.nodes[1].url is None and saved.nodes[1].label == "Synthetic independent"
    shown = proxy_value(after)["nodes"][1]
    assert "host" not in shown and "url" not in shown and "auth" not in shown
    # Existing references remain editable if the source app is temporarily unavailable.
    monkeypatch.setattr("soota.proxy_sources.catalog", lambda: (_ for _ in ()).throw(RuntimeError("unavailable")))
    raw = config_path(settings).read_bytes()
    assert settings_proxy.snapshot(settings_proxy.prepare(raw, proxy_value(after))) == proxy_value(after)
