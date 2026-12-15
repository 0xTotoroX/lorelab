import json
import sqlite3
from pathlib import Path

import pytest
from soota.errors import SourceError
from soota.media import preview as media

from lorelab.cli import parser
from lorelab.eagle import cli, library, sources

FOLDER = {"id": "a", "name": "Art", "nested_name": "Ideas/Art"}
URL = "https://example.org/art"
JPEG = b"\xff\xd8\xff" + b"a" * 24 + b"\xff\xd9"


def parse(*args):
    return parser().parse_args(["eagle", "--to", "Ideas/Art", *args])


def test_no_cross_folder_or_bulk_overrides(monkeypatch):
    with pytest.raises(ValueError):
        sources.select([FOLDER, {**FOLDER, "id": "b"}], "Art")
    with pytest.raises(ValueError):
        cli.inputs(parse("--cubox-folder", "Art", "--cover", "image.jpg"))
    with pytest.raises(ValueError):
        cli.inputs(parse(URL, "--limit", "0"))
    with pytest.raises(ValueError):
        cli.inputs(parse(URL, "--slide", "2"))
    calls = []

    def run(tool, args):
        calls.append((tool, args))
        if args == ["folder", "list"]:
            return [FOLDER]
        return [{"id": "23", "url": URL, "folder": {"id": "b"}}]

    monkeypatch.setattr(sources.runtime, "run_json", run)
    with pytest.raises(ValueError):
        sources.cloud("Art", 2, None)
    assert calls[-1] == ("cubox", ["card", "list", "--folder", "a", "--limit", "2"])


def test_cloud_card(monkeypatch):
    card = {"id": "29", "url": URL, "folder": {"id": "a"}}

    def run(tool, args):
        assert tool == "cubox"
        if args == ["folder", "list"]:
            return [FOLDER]
        assert args == ["card", "batch", "--id", "29"]
        return {"items": [{"id": "29", "status": "ok", "card": card}]}

    monkeypatch.setattr(sources.runtime, "run_json", run)
    assert cli.inputs(parse("--cubox-folder", "Art", "--card-id", "29"))[2] == [sources.Source(URL, "", "29")]


def test_local_read_only(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    p = tmp_path / "Library/Group Containers/group.com.guaiqi.cubox/Cubox.sqlite"
    p.parent.mkdir(parents=True)
    db = sqlite3.connect(p)
    db.executescript("""CREATE TABLE ZGROUP(Z_PK,ZNAME,ZPARENTID,ZIDSTR);
    INSERT INTO ZGROUP VALUES (1,'Art','2','1'),(2,'Ideas','','2'),(3,'More','1','3');
    CREATE TABLE ZBOOKMARK(ZGROUP,ZGROUPID,ZURL,ZTITLE,ZIDSTR);
    INSERT INTO ZBOOKMARK VALUES(1,'1','https://example.org/art','A','9'),(3,'3','https://example.org/other','B','10');""")
    db.close()
    before = p.read_bytes()
    assert sources.local("Ideas/Art", 5, None)[1] == [sources.Source(URL, "A", "9")]
    assert sources.local("Art", 5, "10")[1] == []
    assert p.read_bytes() == before


def test_key():
    assert sources.key("https://x.com/name/status/123?s=20") == sources.key(
        "https://twitter.com/name/status/123/photo/2"
    )
    assert sources.key("https://www.xiaohongshu.com/explore/id?xsec_token=temp") == sources.key(
        "https://www.xiaohongshu.com/user/profile/user/id"
    )
    assert sources.key("https://www.youtube.com/watch?v=12345678901&t=12") == sources.key(
        "https://youtu.be/12345678901"
    )
    assert sources.key(URL) != sources.key(URL + "?p=2")
    with pytest.raises(ValueError):
        sources.key("file:///tmp/test")


def test_readonly_no_repeat_or_token(monkeypatch):
    monkeypatch.setattr(library, "index", dict)
    monkeypatch.setattr(
        media, "_read", lambda u, **kw: JPEG if kw.get("image") else b'<meta property="og:image" content="/i.jpg">'
    )
    row = sources.Source(URL + "?xsec_token=SECRET", "Hello")
    result = cli.process(parse(URL), [row, row], None, FOLDER)
    assert [t["status"] for t in result] == ["ready", "duplicate-input"]
    assert "SECRET" not in json.dumps(result)
    monkeypatch.setattr(library, "index", lambda: {sources.key(row.url): [{"id": "i", "folders": ["a"]}]})
    monkeypatch.setattr(media, "preview", lambda *a, **k: pytest.fail("duplicate fetched"))
    assert cli.process(parse(URL, "--apply"), [row], None, FOLDER)[0]["status"] == "existing"


def test_uncertain_stops_processing(monkeypatch):
    monkeypatch.setattr(library, "index", dict)
    monkeypatch.setattr(media, "preview", lambda *a, **k: media.Preview("Web", JPEG, "网页分享图", "example.org"))

    def fail(*a):
        raise RuntimeError("timeout")

    monkeypatch.setattr(library, "deliver", fail)
    rows = [sources.Source(URL), sources.Source(URL + "/2")]
    result = cli.process(parse(URL, "--apply"), rows, None, FOLDER)
    assert len(result) == 1 and result[0]["status"] == "unconfirmed"


def test_verify_bookmark_without_response_id(monkeypatch, tmp_path):
    src = sources.Source(URL)
    asset = media.Preview("Video", JPEG, "视频封面", "YouTube")
    row = {"id": "q", "url": URL, "folders": ["a"], "ext": "url", "name": "Video", "annotation": "", "tags": ["A"]}
    monkeypatch.setattr(library, "library", lambda: tmp_path)
    monkeypatch.setattr(library, "destination", lambda name: FOLDER)
    snapshots = iter([{}, {sources.key(URL): [row]}])
    monkeypatch.setattr(library, "index", lambda: next(snapshots))
    monkeypatch.setattr(library.time, "sleep", lambda delay: None)
    thumb = tmp_path / "images/q.info/t.png"
    thumb.parent.mkdir(parents=True)
    thumb.write_bytes(JPEG)

    calls = []

    def api(endpoint, **opts):
        calls.append(endpoint)
        if endpoint in ("item/info", "item/thumbnail") and calls.count(endpoint) == 1:
            raise RuntimeError("not indexed")
        if endpoint == "item/addBookmark":
            assert opts["data"]["base64"].startswith("data:image/jpeg;base64,")
            return None
        if endpoint == "item/update":
            assert opts["data"] == {"id": "q", "annotation": "clip"}
            row["annotation"] = "clip"
            return None
        if endpoint == "item/thumbnail":
            return str(thumb)
        assert endpoint == "item/info"
        return row

    monkeypatch.setattr(library, "api", api)
    assert library.deliver(tmp_path, FOLDER, src, asset, "Video", ["A"], "clip") == row
    assert calls.count("item/update") == 1
    assert calls.count("item/addBookmark") == 1 and calls.count("item/thumbnail") == 2
    with pytest.raises(RuntimeError):
        library.deliver(tmp_path / "other", FOLDER, src, asset, "Video", ["A"], "clip")


def test_no_entire_video(monkeypatch):
    calls = []

    def read(url, **kw):
        calls.append(url)
        if kw.get("image"):
            return JPEG
        return json.dumps(
            {
                "id_str": "123",
                "text": "demo",
                "mediaDetails": [
                    {
                        "type": "video",
                        "media_url_https": "https://pbs.twimg.com/thumb.jpg",
                        "video_info": {"variants": [{"url": "https://example.org/full.mp4"}]},
                    }
                ],
            }
        ).encode()

    monkeypatch.setattr(media, "_read", read)
    assert media.preview("https://youtu.be/12345678901").kind == "视频封面"
    assert media.preview("https://x.com/user/status/123").kind == "视频封面"
    assert len(calls) == 3 and all(".mp4" not in url for url in calls)


def test_reject_generic_cover_and_private_network(monkeypatch):
    import httpx

    monkeypatch.setattr(
        media,
        "_read",
        lambda *a, **kw: b'<meta property="og:image" content="https://picasso-static.xiaohongshu.com/default.jpg">',
    )
    with pytest.raises(SourceError):
        media.preview("https://www.xiaohongshu.com/explore/test")
    with pytest.raises(SourceError):
        media.image_type(b"bad")
    for u in ("https://127.0.0.1/api", "https://localhost/", "http://example.org", "https://host.internal"):
        with pytest.raises(SourceError):
            media._public(httpx.Request("GET", u))
