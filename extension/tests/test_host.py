"""Exercise the native message boundary without network or model calls."""

import io
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "native"))
import host
sys.path.pop(0)

URL = "https://www.bilibili.com/video/BV1C3tAegE3u?p=2"
SOURCE_ID = "bilibili:video:BV1C3tAegE3u-p2"
CONNECTED = {"ok": True, "data": {"extension_connected": True}}
PUBLIC_LOGIN = {"code": "auth_budget", "message": "B 站字幕需要登录；请检查 yt-dlp 使用的浏览器 Cookie。"}


def read(payload):
    raw = json.dumps(payload).encode()
    with patch.object(sys, "stdin") as stream:
        stream.buffer = io.BytesIO(host.FRAME.pack(len(raw)) + raw)
        return host.read_request()


class NativeHostTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.request = self.cwd / "request.json"
        self.extraction = self.cwd / "extraction.json"
        self.fixture()
        self.cli = self.mock("lorelab_json")
        self.ready = {"code": "waiting_summary", "data": {
            "summary_request": str(self.request), "extraction": str(self.extraction)}}
        self.cli.side_effect = [
            self.ready,
            {"ok": True, "data": {"summary_markdown": "本地结果"}},
        ]
        self.codex = self.mock("summarize_with_codex")
        self.codex.return_value = {"reviewed_complete": True, "summary_markdown": "本地结果"}
        self.emit = self.mock("emit")

    def mock(self, name):
        obj = patch.object(host, name)
        self.addCleanup(obj.stop)
        return obj.start()

    def fixture(self, identity=SOURCE_ID):
        self.request.write_text(json.dumps({
            "source_id": identity, "title": "第二讲", "source_fingerprint": "abc",
        }), encoding="utf-8")
        self.extraction.write_text(json.dumps({
            "kind": "transcript", "segments": [{"text": "开头"}, {"text": "结尾"}],
        }), encoding="utf-8")

    def run_host(self, captions_only=True):
        host.run_summary("lorelab", "codex", URL, SOURCE_ID, self.cwd, captions_only=captions_only)

    def test_request_checks_part_and_action(self):
        self.assertEqual(read({"url": URL, "action": "captions"}), (URL, SOURCE_ID, True))
        self.assertEqual(read({"url": URL}), (URL, SOURCE_ID, False))
        for invalid in ({"url": URL + "&p=3"}, {"url": URL, "action": "other"},
                        {"url": "https://example.org/", "action": "captions", "text": "正文", "title": "标题"}):
            with self.assertRaises(host.SummaryError):
                read(invalid)

    def test_only_extracts_the_requested_part(self):
        self.run_host()
        self.cli.assert_called_once()
        args = self.cli.call_args.args[0]
        self.assertEqual(args[3:], [URL, "--provider", "opencli", "--source-id", SOURCE_ID, "--max-cost", "0", "--json"])
        self.codex.assert_not_called()
        self.emit.assert_called_with("captions", url=URL, title="第二讲", text="开头\n结尾")

    def test_public_login_failure_recovers_first_part_once_using_browser(self):
        url = URL.split("?")[0]
        identity = SOURCE_ID.removesuffix("-p2")
        self.fixture(identity)
        self.cli.side_effect = [
            {"code": "blocked", "data": {"items": [{"errors": [PUBLIC_LOGIN]}]}}, CONNECTED, self.ready,
        ]
        host.run_summary("lorelab", "codex", url, identity, self.cwd, captions_only=True)
        calls = [call.args[0] for call in self.cli.call_args_list]
        self.assertEqual(calls[0][3:], [url, "--max-cost", "0", "--json"])
        self.assertEqual(calls[1], ["lorelab", "tool", "soota", "--", "runtime", "connect", "--json"])
        self.assertEqual(calls[2][3:], [url, "--provider", "opencli", "--source-id", identity,
                                        "--max-cost", "0", "--json"])
        self.emit.assert_called_with("captions", url=url, title="第二讲", text="开头\n结尾")
        self.codex.assert_not_called()

    def test_disconnected_bridge_retries_same_part_but_never_replays_model(self):
        error = {"code": "provider_unavailable", "message": "OpenCLI Browser Bridge 扩展未连接。"}
        self.cli.side_effect = [error, CONNECTED, self.ready, {"ok": True, "data": {"summary_markdown": "结果"}}]
        self.run_host(captions_only=False)
        self.assertEqual(self.cli.call_args_list[0], self.cli.call_args_list[2])
        self.codex.assert_called_once()
        self.assertIn("write-summary", self.cli.call_args.args[0])

    def test_stops_on_unavailable_bridge_or_failed_retry(self):
        for results in ([PUBLIC_LOGIN, {"ok": True, "data": {"extension_connected": False}}],
                        [PUBLIC_LOGIN, CONNECTED, PUBLIC_LOGIN]):
            with self.subTest(attempts=len(results)):
                self.cli.reset_mock()
                self.cli.side_effect = results
                with self.assertRaisesRegex(host.SummaryError, "连接") as caught:
                    self.run_host()
                self.assertNotIn("Cookie", str(caught.exception))
                self.assertEqual(self.cli.call_count, len(results))
                self.codex.assert_not_called()

    def test_no_reconnect_for_missing_track_or_actual_account_error(self):
        for failure, hint in [
            ({"message": "已确认没有可采集的字幕轨道；未下载音频或自动转写。"}, "当前分 P 没有可用字幕"),
            ({"message": "OpenCLI 需要有效的网站登录状态。", "details": {"reason": "login_required"}}, "登录 B 站"),
        ]:
            with self.subTest(hint=hint):
                self.cli.reset_mock()
                self.cli.side_effect = [failure]
                with self.assertRaisesRegex(host.SummaryError, hint):
                    self.run_host()
                self.cli.assert_called_once()
                self.codex.assert_not_called()

    def test_youtube_never_tries_bilibili_recovery(self):
        self.cli.side_effect = [{"message": "yt-dlp 需要登录"}]
        with self.assertRaises(host.SummaryError):
            host.run_summary("lorelab", "codex", "https://www.youtube.com/watch?v=abcDEF12345",
                             "youtube:video:abcDEF12345", self.cwd)
        self.cli.assert_called_once()

    def test_rejects_other_part(self):
        self.fixture(SOURCE_ID.replace("-p2", "-p3"))
        with self.assertRaisesRegex(host.SummaryError, "视频不一致"):
            self.run_host()
        self.codex.assert_not_called()
        self.emit.assert_called_once_with("collecting")

    def test_rejects_empty_and_oversize_transcripts(self):
        for content in (" ", "测" * 66667):
            with self.assertRaises(host.SummaryError):
                host.source_text({"kind": "transcript", "segments": [{"text": content}]})

    def test_explicit_local_summary_keeps_validation(self):
        self.run_host(captions_only=False)
        self.codex.assert_called_once()
        self.assertIn("write-summary", self.cli.call_args.args[0])
        self.assertEqual([call.args[0] for call in self.emit.call_args_list],
                         ["collecting", "summarizing", "validating", "complete"])
        self.emit.assert_called_with("complete", title="第二讲", markdown="本地结果")

    @unittest.skipUnless(os.name == "posix", "Native launcher uses sh")
    def test_caption_only_install_and_framed_roundtrip(self):
        fake = self.cwd / "lorelab"
        prepared = {"code": "waiting_summary", "data": {
            "summary_request": str(self.request), "extraction": str(self.extraction)}}
        fake.write_text("#!/bin/sh\nprintf '%s\\n' '" + json.dumps(prepared) + "'\n", encoding="utf-8")
        fake.chmod(0o700)
        identifier = "a" * 32
        registration = subprocess.run(
            [sys.executable, "-B", str(Path(host.__file__).with_name("install.py")),
             "--browser-data-dir", str(self.cwd), "--extension-id", identifier],
            env={**os.environ, "PATH": str(self.cwd)}, check=True, capture_output=True, text=True)
        manifest = json.loads(Path(registration.stdout.strip()).read_text(encoding="utf-8"))
        origin = f"chrome-extension://{identifier}/"
        self.assertEqual(manifest["allowed_origins"], [origin])

        def send(payload):
            raw = json.dumps(payload).encode()
            response = subprocess.run([manifest["path"], origin], input=host.FRAME.pack(len(raw)) + raw,
                                      check=True, capture_output=True, timeout=10)
            stream = io.BytesIO(response.stdout)
            events = []
            while header := stream.read(host.FRAME.size):
                size, = host.FRAME.unpack(header)
                events.append(json.loads(stream.read(size)))
            return events

        self.assertEqual(send({"url": URL, "action": "captions"}), [
            {"phase": "collecting"}, {"phase": "captions", "text": "开头\n结尾", "title": "第二讲", "url": URL}])
        error, = send({"url": URL})
        self.assertEqual(error["phase"], "error")
        self.assertIn("Codex CLI", error["message"])
