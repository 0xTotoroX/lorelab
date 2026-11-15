"""真实设置适配层：只用临时文件，不连接账号、不执行任务。"""
import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest
from soota.config import load_settings

from lorelab import settings as gui
from lorelab import workspace
from lorelab.monitor.records import RecordStore
from lorelab.monitor.server import handler
from lorelab.settings_fields import BY_KEY


@pytest.fixture
def store(tmp_path, monkeypatch):
    for key in tuple(__import__('os').environ):
        if key.startswith(('SOOTA_', 'LORELAB_', 'LOREHUB_')) or key == 'OPENCLI_PROFILE':
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('LORELAB_CONFIG_FILE', str(tmp_path / 'config/lorelab.json'))
    monkeypatch.setenv('SOOTA_CONFIG_DIR', str(tmp_path / 'config/soota'))
    monkeypatch.setenv('SOOTA_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('SOOTA_CACHE_DIR', str(tmp_path / 'cache'))
    workspace.initialize(tmp_path / 'personal', activate=True, layout_version=1)
    config = gui.runtime.config_path()
    value = json.loads(config.read_bytes())
    value.update(delete_verified=True, unknown={'secret': 'DO_NOT_RENDER'})
    config.write_text(json.dumps(value))
    soota = tmp_path / 'config/soota'
    soota.mkdir(parents=True)
    (soota / 'config.toml').write_text('# retain comment\n[soota]\ndefault_language = "zh"\n[private]\nkey = "SECRET_KEY"\n')
    (soota / 'providers.json').write_text(json.dumps({'unknown': {'keep': True}}))
    return gui.SettingsStore()


def values(snapshot):
    return {field['key']: field['value'] for field in snapshot['fields']}


def test_read_matches_current_contract_without_secrets_or_writes(store, tmp_path):
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.rglob('*') if p.is_file()}
    data = store.snapshot()
    assert len(data['fields']) == len(BY_KEY)
    assert values(data)['workspace'] == str(tmp_path / 'personal')
    assert values(data)['delete_verified'] is True
    assert 'SECRET_KEY' not in json.dumps(data) and 'DO_NOT_RENDER' not in json.dumps(data)
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before}
    assert not (tmp_path / 'personal/.git').exists()
    assert {p['key'] for p in data['locations']} >= {'source', 'workspace', 'destination', 'profile', 'state'}


def test_save_reloads_exact_configuration_preserves_unknown_and_toml_comments(store, tmp_path):
    data = store.snapshot()
    next_data = store.save(data['revision'], {
        'soota.default_language': 'en', 'soota.monid.timeout_seconds': 75,
        'soota.payment.mode': 'ask', 'subdir': 'articles', 'profile': '# My preferences\nUse concise titles.\n',
    })
    current = load_settings()
    assert current.default_language == 'en' and current.monid.timeout_seconds == 75
    assert current.payment.mode == 'ask'
    assert values(next_data)['subdir'] == 'articles'
    assert '# retain comment' in current.config_path.read_text()
    assert 'SECRET_KEY' in current.config_path.read_text()
    assert json.loads((current.config_dir / 'providers.json').read_bytes())['unknown'] == {'keep': True}
    config = json.loads(gui.runtime.config_path().read_bytes())
    assert config['unknown'] == {'secret': 'DO_NOT_RENDER'} and config['delete_verified'] is True
    assert (tmp_path / 'personal/profile/extraction.md').read_text().endswith('Use concise titles.\n')
    assert not (tmp_path / 'personal/articles').exists()
    assert next_data['revision'] != data['revision']


def test_stale_revision_rejected_and_new_external_values_kept(store):
    data = store.snapshot()
    path = gui.runtime.config_path()
    value = json.loads(path.read_bytes())
    value['new_external'] = 'keep'
    path.write_text(json.dumps(value))
    before = path.read_bytes()
    with pytest.raises(gui.SettingsError, match='其他地方修改') as error:
        store.save(data['revision'], {'subdir': 'changed'})
    assert error.value.status == 409 and path.read_bytes() == before


@pytest.mark.parametrize('change', [
    {'delete_verified': False}, {'unknown.key': 'no'}, {'soota.monid.timeout_seconds': -1},
    {'soota.weir.free_only': False}, {'soota.payment.mode': 'invalid'}, {'soota.routing.disabled_providers': ['unknown']},
    {'soota.monid.timeout_seconds': 'oops'}, {'subdir': '../escape'}, {'vault': '/not/a/real/vault'},
    {'soota.output_dir': 'relative'}, {'soota.routing.priorities': []}, {'runbook': '/not/a/runbook'},
])
def test_invalid_changes_leave_all_files_untouched(store, tmp_path, change):
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    with pytest.raises(gui.SettingsError):
        store.save(store.snapshot()['revision'], change)
    assert before == {p: p.read_bytes() for p in before}


def test_check_is_real_validation_without_write(store):
    data = store.snapshot()
    assert store.save(data['revision'], {'subdir': 'future'}, check=True)['ok']
    assert store.snapshot()['revision'] == data['revision']


def test_baidu_browser_choice_saves_and_environment_can_override(store, monkeypatch):
    store.save(store.snapshot()['revision'], {'soota.baidu.browser': 'ego'})
    assert load_settings().baidu.browser == 'ego'
    monkeypatch.setenv('SOOTA_BAIDU_BROWSER', 'opencli')
    monkeypatch.setenv('SOOTA_BAIDU_EGO_SPACE_ID', '12')
    current = load_settings()
    assert current.baidu.browser == 'opencli' and current.baidu.ego_space_id == 12
    field = next(f for f in store.snapshot()['fields'] if f['key'] == 'soota.baidu.browser')
    assert field['locked'] and field['value'] == 'opencli'


def test_environment_locked_values_and_workspace_switch_resets_cleanup(store, tmp_path, monkeypatch):
    monkeypatch.setenv('SOOTA_OUTPUT_DIR', str(tmp_path / 'external'))
    data = store.snapshot()
    assert next(f for f in data['fields'] if f['key'] == 'soota.output_dir')['locked']
    with pytest.raises(gui.SettingsError):
        store.save(data['revision'], {'soota.output_dir': str(tmp_path / 'other')})
    new = tmp_path / 'other'
    workspace.initialize(new, layout_version=1)
    result = store.save(store.snapshot()['revision'], {'workspace': str(new), 'vault': str(new), 'subdir': 'knowledge'})
    assert values(result)['delete_verified'] is False
    assert values(result)['workspace'] == str(new)


def test_mubu_document_switch_drops_unrelated_parent(store):
    result = store.save(store.snapshot()['revision'], {'mubu_doc': 'one', 'mubu_parent': 'one-parent'})
    result = store.save(result['revision'], {'mubu_doc': 'two'})
    assert not values(result)['mubu_parent']


def test_profile_link_rejected(store, tmp_path):
    profile = tmp_path / 'personal/profile/extraction.md'
    source = tmp_path / 'outside.md'
    source.write_text('untouched')
    profile.unlink()
    profile.symlink_to(source)
    with pytest.raises((gui.SettingsError, gui.WorkflowError)):
        store.snapshot()
    assert source.read_text() == 'untouched'


def test_save_rolls_back_earlier_files_on_write_failure(store, monkeypatch):
    data = store.snapshot()
    before = gui.runtime.config_path().read_bytes()
    real_atomic = gui.atomic
    calls = 0
    def failing(path, content):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError('disk full')
        real_atomic(path, content)
    monkeypatch.setattr(gui, 'atomic', failing)
    with pytest.raises(OSError):
        store.save(data['revision'], {'subdir': 'new', 'soota.default_language': 'en'})
    assert gui.runtime.config_path().read_bytes() == before
    assert store.snapshot()['revision'] == data['revision']


def test_open_only_registered_locations_no_arbitrary_commands(store, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(gui.subprocess, 'Popen', lambda argv, **kwargs: calls.append(argv))
    assert store.open_location('workspace')['ok']
    assert calls[0][-1] == str(tmp_path / 'personal')
    with pytest.raises(gui.SettingsError):
        store.open_location('/etc/passwd; whoami')
    assert len(calls) == 1


def test_http_settings_token_origin_revision_and_run_write_boundaries(store, tmp_path):
    web = tmp_path / 'web'
    web.mkdir()
    instance = ThreadingHTTPServer(('127.0.0.1', 0), handler(RecordStore(tmp_path / 'data', []), web, store))
    thread = Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    def request(method, path='/api/settings', data=None, headers=None):
        conn = HTTPConnection('127.0.0.1', instance.server_port)
        conn.request(method, path, body=json.dumps(data).encode() if data is not None else None, headers=headers or {})
        response = conn.getresponse()
        result = response.status, json.loads(response.read())
        conn.close()
        return result
    try:
        status, snapshot = request('GET')
        assert status == 200
        body = {'revision': snapshot['revision'], 'changes': {'subdir': 'http-saved'}}
        headers = {'Content-Type': 'application/json', 'X-LoreLab-Token': snapshot['token']}
        assert request('PATCH', data=body)[0] == 403
        assert request('PATCH', data=body, headers={**headers, 'Origin': 'http://attacker.example'})[0] == 403
        assert request('POST', '/api/runs', body, headers)[0] == 405
        assert request('POST', '/api/settings/check', body, headers)[0] == 200
        assert values(store.snapshot())['subdir'] == 'knowledge'
        assert request('PATCH', data=body, headers=headers)[0] == 200
        assert values(store.snapshot())['subdir'] == 'http-saved'
        assert request('PATCH', data=body, headers=headers)[0] == 409
        assert request('POST', '/api/settings/open', {'key': '/etc/passwd'}, headers)[0] == 400
    finally:
        instance.shutdown()
        instance.server_close()
        thread.join()


def test_monitor_default_roots_follow_workspace_changes(store, tmp_path, monkeypatch):
    monkeypatch.delenv('SOOTA_DATA_DIR')
    reader = RecordStore(tmp_path / 'data')
    assert tmp_path / 'personal/state/jobs' in reader.knowledge_roots
    assert tmp_path / 'personal/state/studies' in reader.knowledge_roots
    other = tmp_path / 'other'
    workspace.initialize(other, layout_version=1)
    store.save(store.snapshot()['revision'], {'workspace': str(other), 'vault': str(other), 'subdir': 'knowledge'})
    assert other / 'state/jobs' in reader.knowledge_roots
    assert RecordStore(tmp_path / 'data', []).knowledge_roots == []


def test_clear_optional_override_does_not_restore_toml_default(store):
    path = load_settings().config_path
    path.write_text(path.read_text() + '\n[tikhub.billing]\nmin_balance_usd = 10\n')
    assert values(store.snapshot())['soota.payment.min_balance_usd'] == 10
    result = store.save(store.snapshot()['revision'], {'soota.payment.min_balance_usd': None})
    assert values(result)['soota.payment.min_balance_usd'] is None
    assert load_settings().payment.min_balance_usd is None


@pytest.fixture
def v2_store(store, tmp_path):
    import tomlkit

    root = tmp_path / 'LoreLab'
    workspace.initialize(root, activate=True)
    layout = workspace.layout(root)
    layout['config_file'].write_text(json.dumps({'unknown_local': {'secret': 'LOCAL_SECRET'}}))
    base = load_settings().config_path
    document = tomlkit.parse(base.read_text())
    preferences = layout['preferences']
    document['soota']['preferences_file'] = str(preferences)
    base.write_text(tomlkit.dumps(document))
    preferences.write_text('# local comment\n[soota]\ndefault_language = "ja" # language note\n[private]\nkeep = "LOCAL_TOML_SECRET"\n')
    return store


def test_v2_snapshot_uses_layout_and_only_actual_external_knowledge(v2_store, tmp_path):
    root = tmp_path / 'LoreLab'
    external = tmp_path / 'existing-knowledge'
    external.mkdir()
    (external / 'notes').mkdir()
    layout = workspace.layout(root)
    data = json.loads(layout['config_file'].read_bytes())
    data.update(vault=str(external), subdir='notes')
    layout['config_file'].write_text(json.dumps(data))
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = v2_store.snapshot()
    locations = {row['key']: row for row in result['locations']}
    assert locations['destination']['path'] == str(external / 'notes')
    assert locations['materials']['path'] == str(layout['materials'])
    assert locations['config']['path'] == str(layout['config'])
    assert locations['profile']['path'] == str(layout['profile'])
    assert locations['state']['path'] == str(layout['state'])
    assert not any(row['path'] == str(root / '知识') for row in result['locations'])
    assert not {'knowledge', 'index', 'taxonomy'} & locations.keys()
    assert values(result)['delete_verified'] is False
    assert values(result)['soota.default_language'] == 'ja'
    assert 'LOCAL_SECRET' not in json.dumps(result) and 'LOCAL_TOML_SECRET' not in json.dumps(result)
    assert before == {p: p.read_bytes() for p in before}


def test_v2_explicit_overrides_roundtrip_without_cloning_global(v2_store, tmp_path):
    layout = workspace.layout(tmp_path / 'LoreLab')
    global_path = gui.runtime.global_config_path()
    base = load_settings().config_path
    global_before, base_before = global_path.read_bytes(), base.read_bytes()
    snapshot = v2_store.snapshot()
    sources = {f['key']: f['source'] for f in snapshot['fields']}
    preferences = load_settings().preferences_file
    assert sources['workspace'] == str(global_path)
    assert sources['subdir'] == str(layout['config_file'])
    assert sources['soota.default_language'] == str(preferences)
    result = v2_store.save(snapshot['revision'], {
        'subdir': '新的知识', 'profile': '# 我的要求\n保留原文条件。\n', 'soota.default_language': 'en',
        'soota.content_selection.prefer_youtube': True,
        'soota.monid.enabled': True, 'soota.payment.mode': 'auto',
    })
    local = json.loads(layout['config_file'].read_bytes())
    assert local == {'unknown_local': {'secret': 'LOCAL_SECRET'}, 'subdir': '新的知识'}
    assert global_path.read_bytes() == global_before and base.read_bytes() == base_before
    assert (layout['profile'] / 'extraction.md').read_text().endswith('保留原文条件。\n')
    assert '# local comment' in preferences.read_text() and '# language note' in preferences.read_text()
    assert 'LOCAL_TOML_SECRET' in preferences.read_text()
    assert 'SECRET_KEY' in base.read_text() and 'SECRET_KEY' not in preferences.read_text()
    actual = load_settings()
    assert actual.default_language == 'en' and actual.content_selection.prefer_youtube
    assert actual.monid.enabled and actual.payment.mode == 'auto'
    assert values(result)['subdir'] == '新的知识'
    assert json.loads((actual.config_dir / 'providers.json').read_bytes())['unknown'] == {'keep': True}
    assert not (tmp_path / 'LoreLab/新的知识').exists()


@pytest.mark.parametrize('changed', ['global', 'local', 'preferences', 'soota-global', 'manifest'])
def test_v2_revision_guards_each_config_layer(v2_store, tmp_path, changed):
    layout = workspace.layout(tmp_path / 'LoreLab')
    settings = load_settings()
    path = {'global': gui.runtime.global_config_path(), 'local': layout['config_file'],
            'preferences': settings.preferences_file, 'soota-global': settings.config_path,
            'manifest': layout['manifest']}[changed]
    snapshot = v2_store.snapshot()
    if changed in {'preferences', 'soota-global'}:
        path.write_text(path.read_text() + '\n# external edit\n')
    else:
        value = json.loads(path.read_bytes())
        value['external'] = 'preserve'
        path.write_text(json.dumps(value))
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    with pytest.raises(gui.SettingsError) as error:
        v2_store.save(snapshot['revision'], {'mubu_doc': 'new-document'})
    assert error.value.status == 409
    assert before == {p: p.read_bytes() for p in before}
    fresh = v2_store.snapshot()
    assert fresh['revision'] != snapshot['revision']
    v2_store.save(fresh['revision'], {'mubu_doc': 'new-document'})
    assert path.read_bytes() == before[path] or changed == 'local'
    if changed == 'local':
        assert json.loads(path.read_bytes())['external'] == 'preserve'


@pytest.mark.parametrize('version', [1, 2])
def test_workspace_switch_writes_selector_and_target_only(v2_store, tmp_path, version):
    original = gui.runtime.config_path()
    original_before = original.read_bytes()
    target = tmp_path / 'other-library'
    workspace.initialize(target, layout_version=version)
    target_file = workspace.layout(target)['config_file']
    if version == 2:
        target_file.write_text(json.dumps({'subdir': 'chosen', 'target_unknown': 7, 'delete_verified': True}))
    global_path = gui.runtime.global_config_path()
    global_before = json.loads(global_path.read_bytes())
    result = v2_store.save(v2_store.snapshot()['revision'], {'workspace': str(target)})
    assert values(result)['workspace'] == str(target)
    assert values(result)['subdir'] == ('chosen' if version == 2 else 'knowledge')
    assert values(result)['delete_verified'] is False
    assert original.read_bytes() == original_before
    assert json.loads(global_path.read_bytes())['workspace'] == str(target)
    assert json.loads(global_path.read_bytes())['unknown'] == global_before['unknown']
    if version == 2:
        assert json.loads(target_file.read_bytes()) == {'subdir': 'chosen', 'target_unknown': 7, 'delete_verified': False}
        assert {**json.loads(global_path.read_bytes()), 'workspace': global_before['workspace']} == global_before
    else:
        assert not target_file.exists()
        assert gui.runtime.config_path() == global_path
    assert result['revision'] == v2_store.snapshot()['revision']


def test_v1_to_v2_switch_and_edit_use_new_local_file(store, tmp_path):
    target = tmp_path / 'v2'
    workspace.initialize(target)
    before = gui.runtime.read_global_config()
    result = store.save(store.snapshot()['revision'], {'workspace': str(target), 'subdir': 'articles', 'mubu_doc': 'doc-v2'})
    assert values(result)['subdir'] == 'articles' and values(result)['mubu_doc'] == 'doc-v2'
    assert {**gui.runtime.read_global_config(), 'workspace': before['workspace']} == before
    assert gui.runtime.read_config_overrides() == {'delete_verified': False, 'subdir': 'articles', 'mubu_doc': 'doc-v2', 'mubu_parent': ''}


def test_v2_document_change_masks_inherited_parent(v2_store):
    global_path = gui.runtime.global_config_path()
    global_value = json.loads(global_path.read_bytes())
    global_value.update(mubu_doc='global-doc', mubu_parent='global-parent')
    global_path.write_text(json.dumps(global_value))
    result = v2_store.save(v2_store.snapshot()['revision'], {'mubu_doc': 'local-doc'})
    assert values(result)['mubu_parent'] == ''
    assert gui.runtime.read_config()['mubu_parent'] == ''
    assert json.loads(global_path.read_bytes())['mubu_parent'] == 'global-parent'


def test_v2_missing_preferences_file_only_saves_explicit_values(v2_store):
    import tomllib

    preferences = load_settings().preferences_file
    preferences.unlink()
    result = v2_store.save(v2_store.snapshot()['revision'], {'soota.default_language': 'en'})
    assert values(result)['soota.default_language'] == 'en'
    assert tomllib.loads(preferences.read_text()) == {'soota': {'default_language': 'en'}}


def test_untouched_dependency_conflict_rolls_back_local_write(v2_store, monkeypatch):
    snapshot = v2_store.snapshot()
    local_path = gui.runtime.config_path()
    global_path = gui.runtime.global_config_path()
    local_before = local_path.read_bytes()
    real_atomic = gui.atomic
    def external_edit(path, data):
        real_atomic(path, data)
        if path == local_path:
            value = json.loads(global_path.read_bytes())
            value['concurrent'] = 'preserve'
            global_path.write_text(json.dumps(value))
    monkeypatch.setattr(gui, 'atomic', external_edit)
    with pytest.raises(gui.SettingsError) as error:
        v2_store.save(snapshot['revision'], {'subdir': 'edited', 'soota.default_language': 'en'})
    assert error.value.status == 409
    assert local_path.read_bytes() == local_before
    assert json.loads(global_path.read_bytes())['concurrent'] == 'preserve'
    assert load_settings().default_language == 'ja'


def test_v2_materials_remain_workspace_path_when_capture_output_is_overridden(v2_store, tmp_path, monkeypatch):
    override = tmp_path / 'external-capture'
    monkeypatch.setenv('SOOTA_OUTPUT_DIR', str(override))
    result = v2_store.snapshot()
    locations = {row['key']: row for row in result['locations']}
    assert locations['materials']['path'] == str(workspace.layout(tmp_path / 'LoreLab')['materials'])
    assert locations['soota-output']['path'] == str(override)
    field = next(row for row in result['fields'] if row['key'] == 'soota.output_dir')
    assert field['value'] == str(override) and field['locked']


def test_revision_detects_global_workspace_selection_change(v2_store, tmp_path):
    snapshot = v2_store.snapshot()
    original = gui.runtime.config_path()
    original_bytes = original.read_bytes()
    target = tmp_path / 'externally-selected'
    workspace.initialize(target, activate=True)
    before = gui.runtime.config_path().read_bytes()
    with pytest.raises(gui.SettingsError) as error:
        v2_store.save(snapshot['revision'], {'subdir': 'wrong-library'})
    assert error.value.status == 409
    assert original.read_bytes() == original_bytes
    assert gui.runtime.config_path().read_bytes() == before
    assert values(v2_store.snapshot())['workspace'] == str(target)


def test_v2_missing_local_delivery_file_can_be_recreated(v2_store):
    path = gui.runtime.config_path()
    path.unlink()
    snapshot = v2_store.snapshot()
    assert values(snapshot)['delete_verified'] is False
    result = v2_store.save(snapshot['revision'], {'mubu_doc': 'new-document'})
    assert values(result)['mubu_doc'] == 'new-document'
    assert json.loads(path.read_bytes()) == {'mubu_doc': 'new-document', 'mubu_parent': ''}


@pytest.mark.parametrize('version', [1, 2])
def test_gui_switch_keeps_independent_soota_in_the_selected_workspace(v2_store, tmp_path, version):
    import tomllib

    original_preferences = load_settings().preferences_file
    original_bytes = original_preferences.read_bytes()
    base = load_settings().config_path
    target = tmp_path / 'selected-for-collection'
    workspace.initialize(target, layout_version=version)
    data = v2_store.snapshot()
    result = v2_store.save(data['revision'], {'workspace': str(target), 'soota.default_language': 'fr'})
    actual = load_settings()
    assert values(result)['soota.default_language'] == actual.default_language == 'fr'
    assert original_preferences.read_bytes() == original_bytes
    if version == 2:
        layout = workspace.layout(target)
        assert actual.preferences_file == layout['preferences']
        assert actual.output_dir == layout['materials']
        assert actual.storage.control_dir == target / '.lorelab/state/content'
        assert actual.jobs_dir == target / '.lorelab/state/soota/jobs'
    else:
        assert actual.preferences_file is None
        assert 'preferences_file' not in tomllib.loads(base.read_text()).get('soota', {})
    assert '# retain comment' in base.read_text() and 'SECRET_KEY' in base.read_text()


def test_workspace_switch_pointer_and_local_updates_rollback_together(v2_store, tmp_path, monkeypatch):
    target = tmp_path / 'rollback-target'
    workspace.initialize(target)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    global_path = gui.runtime.global_config_path()
    real_atomic = gui.atomic
    def fail_selector(path, data):
        if path == global_path:
            raise OSError('selector write failed')
        real_atomic(path, data)
    monkeypatch.setattr(gui, 'atomic', fail_selector)
    with pytest.raises(OSError):
        v2_store.save(v2_store.snapshot()['revision'], {'workspace': str(target), 'soota.default_language': 'fr'})
    assert before == {p: p.read_bytes() for p in before}
    assert load_settings().preferences_file == workspace.layout(tmp_path / 'LoreLab')['preferences']


def test_switch_rejects_conflicting_preferences_environment(v2_store, tmp_path, monkeypatch):
    monkeypatch.setenv('SOOTA_PREFERENCES_FILE', str(load_settings().preferences_file))
    target = tmp_path / 'env-target'
    workspace.initialize(target)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    with pytest.raises(gui.SettingsError, match='SOOTA_PREFERENCES_FILE'):
        v2_store.save(v2_store.snapshot()['revision'], {'workspace': str(target)})
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize('check', [False, True])
def test_switch_preview_validates_destination_preferences_before_any_write(v2_store, tmp_path, check):
    target = tmp_path / 'invalid-capture-settings'
    workspace.initialize(target)
    preferences = workspace.layout(target)['preferences']
    preferences.write_text(preferences.read_text() + '\n[monid]\ntimeout_seconds = -9\n')
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    with pytest.raises(gui.SettingsError, match='采集设置校验未通过'):
        v2_store.save(v2_store.snapshot()['revision'], {'workspace': str(target)}, check=check)
    assert before == {p: p.read_bytes() for p in before}


def test_readonly_settings_preview_uses_candidate_layers_without_mutating_inputs(v2_store, tmp_path, monkeypatch):
    import copy
    import os

    import tomlkit

    target = tmp_path / 'preview-target'
    workspace.initialize(target)
    layout = workspace.layout(target)
    config = tomlkit.parse(load_settings().config_path.read_text())
    config['soota']['preferences_file'] = str(layout['preferences'])
    preferences = tomlkit.parse(layout['preferences'].read_text())
    preferences['soota']['default_language'] = 'de'
    preferences['content_selection'] = {'prefer_youtube': False}
    providers = {'weir': {'enabled': True, 'task_credits': 9}, 'private': {'keep': True}}
    payment = {'mode': 'auto', 'default_provider': 'tikhub'}
    documents = {'config_document': config, 'preferences_document': preferences,
                 'providers_document': providers, 'payment_document': payment}
    originals = copy.deepcopy(documents)
    monkeypatch.setenv('SOOTA_OUTPUT_DIR', str(tmp_path / 'env-output'))
    monkeypatch.setenv('SOOTA_PREFER_YOUTUBE', 'true')
    environment = dict(os.environ)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    preview = load_settings(**documents)
    assert preview.preferences_file == layout['preferences']
    assert preview.output_dir == tmp_path / 'env-output' and preview.content_selection.prefer_youtube
    assert preview.jobs_dir == target / '.lorelab/state/soota/jobs'
    assert preview.default_language == 'de' and preview.weir.task_credits == 9
    assert preview.payment.mode == 'auto'
    assert load_settings().default_language == 'ja'
    assert documents == originals and dict(os.environ) == environment
    assert before == {p: p.read_bytes() for p in before}
    assert not preview.jobs_dir.exists()
    # 空候选文档不应被当成“未传入”而重新读取旧指针和策略。
    empty = load_settings(config_document={}, providers_document={}, payment_document={})
    assert empty.preferences_file is None and empty.default_language == 'zh'


def test_save_updates_effective_provider_override_in_preferences(v2_store):
    preferences = load_settings().preferences_file
    preferences.write_text(preferences.read_text() + '\n[monid]\nenabled = false # keep source note\n[routing]\ndefault_provider = "opencli"\n')
    providers = load_settings().config_dir / 'providers.json'
    before = providers.read_bytes()
    snapshot = v2_store.snapshot()
    fields = {field['key']: field for field in snapshot['fields']}
    assert fields['soota.monid.enabled']['source'] == str(preferences)
    assert fields['soota.routing.default_provider']['source'] == str(preferences)
    result = v2_store.save(snapshot['revision'], {'soota.monid.enabled': True, 'soota.routing.default_provider': 'auto'})
    assert values(result)['soota.monid.enabled'] is True
    assert values(result)['soota.routing.default_provider'] == 'auto'
    assert providers.read_bytes() == before
    assert '# keep source note' in preferences.read_text()


def test_preview_can_fix_target_preference_in_same_workspace_switch(v2_store, tmp_path):
    target = tmp_path / 'fix-target'
    workspace.initialize(target)
    preferences = workspace.layout(target)['preferences']
    preferences.write_text(preferences.read_text() + '\n[monid]\ntimeout_seconds = -9\n')
    snapshot = v2_store.snapshot()
    changes = {'workspace': str(target), 'soota.monid.timeout_seconds': 50}
    assert v2_store.save(snapshot['revision'], changes, check=True)['ok']
    assert load_settings().preferences_file != preferences
    result = v2_store.save(snapshot['revision'], changes)
    assert values(result)['soota.monid.timeout_seconds'] == 50
    assert load_settings().monid.timeout_seconds == 50


def test_activating_and_leaving_v2_preserves_legacy_flat_toml_values(store, tmp_path):
    base = load_settings().config_path
    base.write_text('# legacy flat\ndefault_language = "fr"\noutput_dir = "' + str(tmp_path / 'legacy-output') + '"\n[private]\nkey = "keep"\n')
    target = tmp_path / 'flat-v2'
    workspace.initialize(target)
    result = store.save(store.snapshot()['revision'], {'workspace': str(target)})
    assert values(result)['soota.default_language'] == 'fr'
    assert load_settings().default_language == 'fr'
    assert load_settings().output_dir == workspace.layout(target)['materials']
    store.save(result['revision'], {'workspace': str(tmp_path / 'personal')})
    assert load_settings().default_language == 'fr'
    assert load_settings().output_dir == tmp_path / 'legacy-output'
    assert '# legacy flat' in base.read_text() and 'key = "keep"' in base.read_text()
