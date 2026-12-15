"""[INPUT]: 公开来源链接或显式指定的单张本地图片。
[OUTPUT]: 有界的预览图和可核对的出处信息，视频仅取静态封面。
[POS]: Soota 媒体采集层，不处理收藏库写入。
[PROTOCOL]: 调整采集范围或体积限制时同步媒体地图和测试。
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from soota.errors import SourceError
from soota.media.download import checked_url, http_response, response_chunks

MAX_IMAGE = 6 * 1024 * 1024
MAX_PAGE = 2 * 1024 * 1024


@dataclass(frozen=True)
class Preview:
    title: str
    image: bytes
    kind: str
    platform: str


def image_type(data: bytes) -> str:
    if len(data) > MAX_IMAGE or len(data) < 24:
        raise SourceError("预览图为空、不完整或超过 6 MiB。")
    if data.startswith(b"\xff\xd8\xff") and data.rstrip().endswith(b"\xff\xd9"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in data[-16:]:
        return "png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP" and int.from_bytes(data[4:8], "little") + 8 == len(data):
        return "webp"
    raise SourceError("需要 JPEG、PNG 或 WebP 预览图，未采集视频或占位页。")


def _public(request: httpx.Request) -> None:
    url = request.url
    host = url.host.rstrip(".").lower()
    if (
        url.scheme != "https"
        or url.port not in (443, None)
        or url.userinfo
        or "." not in host
        or host.endswith((".local", ".localhost", ".internal"))
    ):
        raise SourceError("预览仅访问公开 HTTPS 站点。")
    # 允许系统代理为域名返回基准测试网段的虚拟地址，不接受直接 IP 输入。
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise SourceError("不采集 IP 地址。")
    for entry in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(entry[4][0])
        if (not ip.is_global or ip.is_multicast) and ip not in ipaddress.ip_network("198.18.0.0/15"):
            raise SourceError("跳过非公网目标。")


def _read(url: str, *, image: bool = False) -> bytes:
    deadline = time.monotonic() + 18
    with httpx.Client(event_hooks={"request": [_public]}, trust_env=False) as client:
        with http_response(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"},
            timeout=18,
            client=client,
            anonymous=True,
        ) as (response, _):
            mime = response.headers.get("content-type", "").split(";")[0].lower()
            if not image and mime not in ("text/html", "application/json", "application/xhtml+xml"):
                raise SourceError("只接受页面或元数据，拒绝整段媒体。")
            if image and mime not in ("image/png", "image/jpeg", "image/webp"):
                raise SourceError("地址没有返回可用图片。")
            return b"".join(response_chunks(response, max_bytes=MAX_IMAGE if image else MAX_PAGE, deadline=deadline))


def _picture(title: str, url: str, kind: str, platform: str) -> Preview:
    if not isinstance(url, str) or not url:
        raise SourceError("没有可核实的图片，请单独提供画面。")
    data = _read(url, image=True)
    image_type(data)
    return Preview(title, data, kind, platform)


def video_id(url: str) -> str:
    p = urlsplit(url)
    if p.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
        key = (parse_qs(p.query).get("v") or [p.path.rstrip("/").split("/")[-1]])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
            return key
    return ""


def preview(url: str, cover: Path | None = None, *, ego: bool = False, slide: int = 1) -> Preview:
    p = urlsplit(checked_url(url))
    host = p.hostname or ""
    if cover:
        if not cover.is_file() or cover.stat().st_size > MAX_IMAGE:
            raise SourceError("指定画面不可用或过大。")
        data = cover.read_bytes()
        image_type(data)
        return Preview("", data, "选定画面", host)
    if ego and host in ("www.xiaohongshu.com", "xiaohongshu.com"):
        from .preview_ego import xhs_image

        title, src = xhs_image(url, slide)
        return _picture(title, src, f"图集 第{slide}张", "小红书")
    yt = video_id(url)
    if yt:
        # 固定只取公开封面；不调视频解析器或下载器。
        return _picture("YouTube · " + yt, f"https://i.ytimg.com/vi/{yt}/hqdefault.jpg", "视频封面", "YouTube")
    if host in {"www.bilibili.com", "bilibili.com", "m.bilibili.com"} and (m := re.match(r"/video/(BV\w+)", p.path)):
        doc = json.loads(_read("https://api.bilibili.com/x/web-interface/view?bvid=" + m[1]))
        info = doc.get("data") or {}
        if info.get("bvid") != m[1] or not info.get("pic"):
            raise SourceError("未取得对应 B 站视频封面。")
        return _picture(info.get("title", ""), info["pic"].replace("http://", "https://", 1), "视频封面", "B站")
    if host in {"x.com", "www.x.com", "twitter.com", "mobile.twitter.com", "www.twitter.com"} and (
        m := re.search(r"/status/(\d+)", p.path)
    ):
        doc = json.loads(_read(f"https://cdn.syndication.twimg.com/tweet-result?id={m[1]}&lang=en&token=public"))
        media = doc.get("mediaDetails") or []
        if str(doc.get("id_str")) != m[1] or not media:
            raise SourceError("未取得 X 原帖媒体。")
        first = media[0]
        kind = "视频封面" if first.get("type") != "photo" else f"图片 1/{len(media)}"
        return _picture(doc.get("text", ""), first.get("media_url_https"), kind, "X")
    soup = BeautifulSoup(_read(url), "html.parser")

    def meta(prop):
        el = soup.find("meta", property=prop)
        return str(el.get("content", "")).strip() if el else ""

    title = meta("og:title") or (soup.title.get_text(strip=True) if soup.title else "")
    src = meta("og:image:secure_url") or meta("og:image")
    xhs = host in {"xiaohongshu.com", "xhslink.com"} or host.endswith((".xiaohongshu.com", ".xhslink.com"))
    if not src or (xhs and (not meta("og:title") or "picasso-static" in src)):
        raise SourceError("页面没有作品预览图，请用 --cover 指定已核对的图片。")
    return _picture(title, urljoin(url, src), "网页分享图", "小红书" if xhs else host)
