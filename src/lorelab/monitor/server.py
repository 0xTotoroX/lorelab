"""[INPUT]: 只读 RecordStore 与已构建的前端目录。
[OUTPUT]: 仅绑定 127.0.0.1 的只读运行 API、配置接口与静态界面，不执行任务。
[POS]: 本地观测 HTTP 入口；开发时可经 Vite 同源代理。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import json
import mimetypes
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from soota.errors import InputError, SootaError

from ..knowledge.workflow_state import WorkflowError
from ..runtime import ToolError
from ..settings import LIMIT, SettingsError, SettingsStore
from .records import RecordStore


def handler(store: RecordStore, web_root: Path, settings: SettingsStore | None = None):
    root = web_root.resolve()
    settings = settings or SettingsStore()
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # 不把任务路径、查询参数或个人执行信息写入 HTTP 日志。
            pass

        def reply(self, status, body, content_type="application/json; charset=utf-8", *, head=False):
            raw = json.dumps(body, ensure_ascii=False).encode() if isinstance(body, dict) else body
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.end_headers()
                if not head:
                    self.wfile.write(raw)
            except ConnectionError:
                # 切页或 React 清理会取消请求；无需向已关闭连接再次发送错误。
                self.close_connection = True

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
                if path == "/api/settings":
                    self.reply(200, {**settings.snapshot(), "token": token}, head=head)
                elif path == "/api/settings/proxy-nodes":
                    from soota.proxy_sources import catalog

                    try:
                        self.reply(200, catalog(), head=head)
                    except SootaError:
                        self.reply(503, {"error": "无法读取本机代理节点，请确认 Shadowrocket 已配置节点并允许读取。"}, head=head)
                elif path == "/api/runs":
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
            except SettingsError as exc:
                self.reply(exc.status, {"error": str(exc)}, head=head)
            except (OSError, ValueError, TypeError, WorkflowError, ToolError, InputError):
                self.reply(503, {"error": "无法读取本机配置或记录，请检查配置文件后重新读取。"}, head=head)

        def write_settings(self):
            path = urlsplit(self.path).path
            if path not in {"/api/settings", "/api/settings/check", "/api/settings/open"}:
                self.reject()
                return
            if not self.allowed() or self.headers.get("X-LoreLab-Token") != token:
                self.reply(403, {"error": "本机配置会话已失效，请重新读取。"})
                return
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                self.reply(415, {"error": "设置须使用 JSON 格式。"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= LIMIT:
                    raise SettingsError("配置内容为空或过大。")
                self.connection.settimeout(10)
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise SettingsError("配置请求格式无效。")
                if path == "/api/settings/open" and self.command == "POST":
                    result = settings.open_location(body.get("key"))
                elif path == "/api/settings/check" and self.command == "POST":
                    result = settings.save(body.get("revision"), body.get("changes"), check=True)
                elif path == "/api/settings" and self.command == "PATCH":
                    result = {**settings.save(body.get("revision"), body.get("changes")), "token": token}
                else:
                    self.reject()
                    return
                self.reply(200, result)
            except SettingsError as exc:
                self.reply(exc.status, {"error": str(exc)})
            except (OSError, ValueError, TypeError, WorkflowError, ToolError, InputError):
                self.reply(400, {"error": "无法保存设置，请检查配置文件和目录后重试；草稿仍保留。"})

        def reject(self):
            self.reply(405, {"error": "运行观测只支持读取。"})

        do_POST = do_PATCH = write_settings
        do_PUT = do_DELETE = do_OPTIONS = reject

    return Handler


def serve(*, port: int, web_root: Path, soota_data: Path | None, knowledge_roots: list[Path] | None):
    store = RecordStore(soota_data, knowledge_roots)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler(store, web_root))
    print(f"LoreLab 配置与运行管理：http://127.0.0.1:{server.server_port}/", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return {"ok": True}
