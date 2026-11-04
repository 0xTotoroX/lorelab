"""[INPUT]: 只读 RecordStore 与已构建的前端目录。
[OUTPUT]: 仅绑定 127.0.0.1 的 GET API 和静态界面，不提供写入或脚本执行接口。
[POS]: 本地观测 HTTP 入口；开发时可经 Vite 同源代理。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .records import RecordStore


def handler(store: RecordStore, web_root: Path):
    root = web_root.resolve()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # 不把任务路径、查询参数或个人执行信息写入 HTTP 日志。
            pass

        def reply(self, status, body, content_type="application/json; charset=utf-8", *, head=False):
            raw = json.dumps(body, ensure_ascii=False).encode() if isinstance(body, dict) else body
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            if not head:
                self.wfile.write(raw)

        def allowed(self):
            host = self.headers.get("Host", "")
            try:
                hostname = urlsplit("http://" + host).hostname
            except ValueError:
                return False
            return (hostname in {"127.0.0.1", "localhost"}
                    and self.headers.get("Sec-Fetch-Site") != "cross-site"
                    and self.headers.get("Origin", "http://" + host) == "http://" + host)

        def do_GET(self):
            self.read()

        def do_HEAD(self):
            self.read(head=True)

        def read(self, *, head=False):
            if not self.allowed():
                self.reply(403, {"error": "仅允许本机同源访问。"}, head=head)
                return
            url = urlsplit(self.path)
            path = unquote(url.path)
            try:
                if path == "/api/runs":
                    self.reply(200, store.list(), head=head)
                elif path.startswith("/api/runs/"):
                    key = path.removeprefix("/api/runs/")
                    if len(key) != 24 or any(c not in "0123456789abcdef" for c in key):
                        raise KeyError(key)
                    self.reply(200, store.detail(key), head=head)
                elif path.startswith("/api/"):
                    raise KeyError(path)
                else:
                    file = (root / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
                    if not file.is_relative_to(root) or not file.is_file():
                        raise KeyError(path)
                    self.reply(200, file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream", head=head)
            except KeyError:
                self.reply(404, {"error": "记录或页面不存在。"}, head=head)
            except (OSError, ValueError, TypeError):
                self.reply(503, {"error": "暂时无法读取运行记录，请刷新。"}, head=head)

        def reject(self):
            self.reply(405, {"error": "运行观测只支持读取。"})

        do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = reject

    return Handler


def serve(*, port: int, web_root: Path, soota_data: Path | None, knowledge_roots: list[Path] | None):
    store = RecordStore(soota_data, knowledge_roots)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler(store, web_root))
    print(f"LoreLab 只读观测：http://127.0.0.1:{server.server_port}/?page=diagnostics&view=runs", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return {"ok": True}
