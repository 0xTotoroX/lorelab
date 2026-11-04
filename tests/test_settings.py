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
    workspace.initialize(tmp_path / 'personal', activate=True)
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


def test_environment_locked_values_and_workspace_switch_resets_cleanup(store, tmp_path, monkeypatch):
    monkeypatch.setenv('SOOTA_OUTPUT_DIR', str(tmp_path / 'external'))
    data = store.snapshot()
    assert next(f for f in data['fields'] if f['key'] == 'soota.output_dir')['locked']
    with pytest.raises(gui.SettingsError):
        store.save(data['revision'], {'soota.output_dir': str(tmp_path / 'other')})
    new = tmp_path / 'other'
    workspace.initialize(new)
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
    workspace.initialize(other)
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
