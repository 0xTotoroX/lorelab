"""本机只读 API 的真实 HTTP 验证。"""

import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest
from soota.storage.jobs import JobStore

from lorelab.cli import parser
from lorelab.monitor.records import RecordStore
from lorelab.monitor.server import handler


@pytest.fixture
def server(tmp_path):
    JobStore(tmp_path / "soota/jobs").create({"status": "completed"})
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<h1>LoreLab</h1>")
    instance = ThreadingHTTPServer(
        ("127.0.0.1", 0), handler(RecordStore(tmp_path / "soota", [tmp_path / "knowledge"]), web)
    )
    thread = Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()
    thread.join()


def request(server, path="/api/runs", method="GET", headers=None):
    conn = HTTPConnection("127.0.0.1", server.server_port)
    conn.request(method, path, headers=headers or {})
    response = conn.getresponse()
    result = response.status, dict(response.getheaders()), response.read()
    conn.close()
    return result


def test_same_origin_index_detail_static_and_headers(server):
    status, headers, body = request(server)
    index = json.loads(body)
    assert status == 200 and index["readOnly"]
    assert headers["Cache-Control"] == "no-store"
    assert "Access-Control-Allow-Origin" not in headers
    key = index["runs"][0]["id"]
    assert json.loads(request(server, f"/api/runs/{key}")[2])["status"] == "complete"
    assert request(server, "/")[2] == b"<h1>LoreLab</h1>"
    assert request(server, method="HEAD")[2] == b""


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_mutations_are_rejected(server, method):
    assert request(server, method=method)[0] == 405


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "attacker.example"},
        {"Origin": "https://attacker.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
    ],
)
def test_cross_origin_and_rebinding_are_rejected(server, headers):
    assert request(server, headers=headers)[0] == 403


def test_arbitrary_files_and_commands_are_not_routes(server):
    for path in ["/../private.json", "/%2e%2e/private.json", "/api/runs/../../private.json", "/api/run?command=whoami"]:
        assert request(server, path)[0] == 404


def test_local_node_catalog_same_origin_and_safe_failure(server, monkeypatch):
    from soota.errors import StorageError

    monkeypatch.setattr("soota.proxy_sources.catalog", lambda: {"source": "shadowrocket", "nodes": []})
    assert json.loads(request(server, "/api/settings/proxy-nodes")[2])["nodes"] == []
    assert request(server, "/api/settings/proxy-nodes", headers={"Origin": "https://other.test"})[0] == 403

    def broken():
        raise StorageError("synthetic private value")

    monkeypatch.setattr("soota.proxy_sources.catalog", broken)
    status, _, body = request(server, "/api/settings/proxy-nodes")
    assert status == 503 and b"synthetic private value" not in body


def test_cli_registers_read_only_entry_without_changing_paths():
    args = parser().parse_args(["monitor", "--port", "43177", "--knowledge-root", "/one", "--knowledge-root", "/two"])
    assert args.port == 43177
    assert [str(p) for p in args.knowledge_root] == ["/one", "/two"]
