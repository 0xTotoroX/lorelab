"""微信公众号目录、编号缺口、文件与远端删除证据的离线对账。"""

import copy
import json
from pathlib import Path

import pytest
from soota.content.wechat import parse_article
from soota.errors import RemoteDeleted
from soota.providers.wechat import album_page
from soota.routing import recognize
from soota.wechat import catalog_item
from test_tracking import local as local  # noqa: PLC0414 - re-export the isolated workspace fixture

from lorelab.cli import main
from lorelab.knowledge.workflow_state import WorkflowError
from lorelab.tracking import index, store

BIZ = "TXpFeGFtcGxl"
USER = "gh_example"
ALBUM = f"https://mp.weixin.qq.com/mp/appmsgalbum?__biz={BIZ}&album_id=9001"


def row(mid=10001, idx=1, pos=1, **kwargs):
    return {"url": f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid={mid}&idx={idx}&sn=example",
            "title": "示例文章", "msgid": str(mid), "itemidx": str(idx), "pos_num": pos,
            "create_time": 1767225600, **kwargs}


def account(local, *, biz=None, url=USER):
    accounts = store.add(local, "示例公众号", [url], wechat_biz=biz)["creator"]["accounts"]
    return next(item for item in accounts if item["source"]["id"] == recognize(url).id)


def snapshot(rows=None, *, source=USER, total=None):
    ref = recognize(source)
    if ref.kind == "album":
        payload = {"base_resp": {"ret": 0}, "getalbum_resp": {"article_list": rows or [],
                   "continue_flag": 0, "total_count": total if total is not None else len(rows or [])}}
        items = album_page(ref, payload).items
    else:
        items = [catalog_item(item, username=USER) for item in rows or []]
    return {"schema_version": 1, "source": ref.model_dump(mode="json"), "status": "completed",
            "items": [item.model_dump(mode="json") for item in items], "item_count": len(items),
            "total_items": total, "stop_reason": "end", "incremental": False,
            "processing": {"provider": "http" if ref.kind == "album" else "tikhub", "completeness": "paginated"}}


def merge(local, acc, payload):
    with local.guard():
        return index.merge_snapshot(local, acc["id"], payload)


def test_register_import_dedupe_wx_and_soota_by_article_identity(local, tmp_path, capsys):
    assert main(["tracking", "add", "示例公众号", "--account", USER]) == 0
    acc = json.loads(capsys.readouterr().out)["creator"]["accounts"][0]
    first = {**row(), "timestamp": 1767225600, "account_username": USER, "account": "示例公众号"}
    wx = [first, {**first, "url": first["url"] + "&scene=21"},
          {**first, "account_username": "gh_other"}]
    path = tmp_path / "wx.json"
    path.write_text(json.dumps(wx))
    result = index.import_catalog(local, acc["id"], path)
    assert len(result["initial_items"]) == 1 and result["ignored_other_accounts"] == 1
    assert not result["full_history"] and result["coverage_scope"] == "local"
    result = merge(local, acc, snapshot([row()]))
    assert result["new_items"] == [] and len(local.state()["items"]) == 1
    assert local.state()["accounts"][acc["id"]]["wechat_biz"] == BIZ
    result = merge(local, acc, snapshot([row()], source=ALBUM, total=1))
    assert result["check_complete"] and not result["full_history"]
    assert len(local.state()["items"]) == 1


def test_album_binding_requires_biz_and_never_replaces_account_identity(local):
    acc = account(local)
    payload = snapshot([row()], source=ALBUM, total=1)
    with pytest.raises(WorkflowError, match="wechat-biz"):
        merge(local, acc, payload)
    acc = account(local, biz=BIZ)
    result = merge(local, acc, payload)
    assert result["coverage_scope"] == "album" and not result["full_history"]
    saved = local.state()["accounts"][acc["id"]]
    assert saved["resolved_source"]["id"] == USER and not saved["baseline_complete"]
    with pytest.raises(WorkflowError, match="不能静默"):
        account(local, biz="T3RoZXI=")
    changed = copy.deepcopy(payload)
    changed["source"] = recognize(ALBUM.replace(BIZ, "T3RoZXI=")).model_dump(mode="json")
    with pytest.raises(WorkflowError, match="__biz"):
        merge(local, acc, changed)


def test_album_pos_and_broadcast_idx_continuity_are_scoped(local):
    acc = account(local, biz=BIZ)
    result = merge(local, acc, snapshot([row(), row(idx=3, pos=3)], source=ALBUM, total=4))
    audit = result["continuity"]
    assert audit["album"]["missing_pos_num"] == [2, 4]
    assert audit["broadcast_gaps"][0]["missing_idx"] == [2]
    assert not result["check_complete"] and not audit["broadcast_tail_known"]
    # 合集只收某次群发的第 3 篇，合集位置连续仍可算该合集目录完整。
    result = merge(local, acc, snapshot([row(idx=3)], source=ALBUM, total=1))
    assert result["check_complete"] and result["continuity"]["broadcast_gaps"]
    result = merge(local, acc, snapshot([row(idx=3)]))
    assert not result["check_complete"] and not result["full_history"]


def test_two_albums_share_one_article_and_receipt(local):
    acc = account(local, url=ALBUM)
    second = account(local, url=ALBUM.replace("9001", "9002"))
    merge(local, acc, snapshot([row()], source=ALBUM, total=1))
    merge(local, second, snapshot([row()], source=second["source"]["canonical_url"], total=1))
    assert len(local.state()["items"]) == 1
    item = next(iter(local.state()["items"].values()))
    assert set(item["account_ids"]) == {acc["id"], second["id"]}


def test_stored_deleted_failed_accounting_and_changed_file(local, tmp_path):
    acc = account(local)
    merge(local, acc, snapshot([row(), row(10002), row(10003)]))
    ids = list(local.state()["items"])
    text = tmp_path / "body.md"
    text.write_text("真实原文")
    index.record(local, ids[0], "text", [text])
    try:
        parse_article("<h2>该内容已被发布者删除</h2>", row(10002)["url"])
    except RemoteDeleted as exc:
        error = exc.to_dict()
    evidence = tmp_path / "deleted.json"
    evidence.write_text(json.dumps({"data": {"items": [{"errors": [error]}]}}))
    receipt = index.record(local, ids[1], "text", [], status="remote_deleted", evidence=evidence)
    assert receipt["receipt"]["status"] == "remote_deleted"
    index.record(local, ids[2], "text", [], status="failed", reason="verification_required")
    pending = index.pending(local, "text")
    totals = pending["reconciliation"]
    assert (totals["expected_count"], totals["stored_valid_count"], totals["remote_deleted_count"],
            totals["failed_count"]) == (3, 1, 1, 1)
    assert pending["items"][0]["reason"] == "verification_required" and not totals["balanced"]
    second = tmp_path / "second.md"
    second.write_text("补齐原文")
    totals = index.record(local, ids[2], "text", [second])["reconciliation"]
    assert totals["balanced"] and totals["complete"] and totals["failed_count"] == 0
    assert totals["expected_count"] == totals["stored_valid_count"] + totals["remote_deleted_count"]
    # 原外部证据改变不损坏已冻结回执；已存文件改变必须回到待补。
    evidence.write_text("changed")
    assert index.pending(local, "text")["count"] == 0
    text.write_text("changed")
    assert index.pending(local, "text")["count"] == 1
    Path(receipt["receipt"]["evidence"]["path"]).write_text("changed")
    assert index.pending(local, "text")["count"] == 2


@pytest.mark.parametrize("kind", ["verification", "wrong_article", "missing_proof"])
def test_false_deletion_never_closes_queue(local, tmp_path, kind):
    acc = account(local)
    merge(local, acc, snapshot([row()]))
    item_id = next(iter(local.state()["items"]))
    try:
        parse_article("<h2>该内容已被发布者删除</h2>", row(10002 if kind == "wrong_article" else 10001)["url"])
    except RemoteDeleted as exc:
        error = exc.to_dict()
    if kind == "verification":
        error["code"] = "verification_required"
    if kind == "missing_proof":
        error["details"].pop("response_sha256")
    path = tmp_path / "error.json"
    path.write_text(json.dumps(error))
    with pytest.raises(ValueError, match="remote_deleted"):
        index.record(local, item_id, "text", [], status="remote_deleted", evidence=path)
    assert index.pending(local, "text")["count"] == 1


def test_fully_stored_local_snapshot_is_balanced_but_history_unknown(local, tmp_path):
    acc = account(local)
    merge(local, acc, [{**row(), "account_username": USER, "timestamp": 1767225600}])
    path = tmp_path / "body.md"
    path.write_text("正文")
    result = index.record(local, next(iter(local.state()["items"])), "text", [path])["reconciliation"]
    assert result["balanced"] and not result["complete"]
