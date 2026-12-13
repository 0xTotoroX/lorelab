"""Register the local summary host for a specific Chromium extension in macOS/Linux."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile


HOST_NAME = "com.lorelab.local_summary"


def replace_file(path: Path, content: str, mode: int) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        staged = Path(file.name)
        try:
            file.write(content)
            file.flush()
            staged.chmod(mode)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-data-dir", type=Path, required=True)
    parser.add_argument("--extension-id", required=True)
    parser.add_argument("--lorelab", default="lorelab")
    parser.add_argument("--codex", help="本地总结使用的 Codex CLI，提取字幕不需要")
    parser.add_argument("--capture-proxy-env", help="含 Soota 专用代理 URL 的环境变量名称")
    parser.add_argument("--public-captions", action="store_true", help="yt-dlp 只使用公开字幕，不打开浏览器 Cookie 库")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-p]{32}", args.extension_id):
        parser.error("--extension-id 必须是扩展管理页显示的 32 位扩展 ID。")
    data_dir = args.browser_data_dir.expanduser().resolve()
    if data_dir.exists() and not data_dir.is_dir():
        parser.error("--browser-data-dir 必须指向浏览器查找本机消息登记的用户数据根目录。")
    lorelab = shutil.which(os.path.expanduser(args.lorelab))
    codex = shutil.which(os.path.expanduser(args.codex or "codex"))
    if not lorelab:
        parser.error("找不到 LoreLab CLI，请安装或提供绝对路径。")
    if args.codex and not codex:
        parser.error("找不到指定的 Codex CLI，请检查路径。")
    capture_proxy = os.environ.get(args.capture_proxy_env, "") if args.capture_proxy_env else ""
    if args.capture_proxy_env and not capture_proxy:
        parser.error("--capture-proxy-env 指定的环境变量为空。")
    ytdlp = shutil.which("yt-dlp") if args.public_captions else None
    if args.public_captions and not ytdlp:
        parser.error("--public-captions 需要 PATH 中的 yt-dlp。")

    directory = data_dir / "NativeMessagingHosts"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    launcher = directory / f"{HOST_NAME}.sh"
    manifest = directory / f"{HOST_NAME}.json"
    origin = f"chrome-extension://{args.extension_id}/"
    if manifest.exists():
        existing = json.loads(manifest.read_text(encoding="utf-8"))
        if existing.get("path") != str(launcher):
            parser.error("同名本机消息接收器已注册到其他路径。")

    host = Path(__file__).resolve().with_name("host.py")
    command = shlex.join([
        sys.executable, str(host), "--lorelab", os.path.abspath(lorelab),
        *(["--codex", os.path.abspath(codex)] if codex else []), "--origin", origin,
    ])
    tool_path = os.pathsep.join(path for path in os.get_exec_path() if os.path.isabs(path))
    proxy_export = f"export SOOTA_PROXY_URL={shlex.quote(capture_proxy)}\n" if capture_proxy else ""
    ytdlp_export = ""
    if ytdlp:
        public_launcher = directory / f"{HOST_NAME}.yt-dlp.sh"
        public_command = shlex.join([sys.executable, str(host.with_name("public_captions.py")), os.path.abspath(ytdlp)])
        replace_file(public_launcher, f'#!/bin/sh\nexec {public_command} "$@"\n', 0o700)
        ytdlp_export = f"export SOOTA_YTDLP_BINARY={shlex.quote(str(public_launcher))}\n"
    replace_file(launcher, f'#!/bin/sh\nexport PATH={shlex.quote(tool_path)}\n{proxy_export}{ytdlp_export}exec {command} "$@"\n', 0o700)
    replace_file(manifest, json.dumps({
        "name": HOST_NAME,
        "description": "LoreLab video summary",
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": [origin],
    }, indent=2) + "\n", 0o600)
    print(manifest)
    if not codex:
        print("已启用字幕提取。若要使用本地总结，请安装并登录 Codex CLI 后重新登记。", file=sys.stderr)


if __name__ == "__main__":
    main()
