"""测试新版单来源阅读稿、按需单篇总结、同篇折叠区独立校验、两张汇总表、微信预览拦截及工作区迁移。"""

import json
from pathlib import Path

import pytest
from soota.artifacts.bundle import file_sha256, write_artifact, write_bundle
from soota.errors import InputError, SourceError
from soota.models import MediaItem, SourceRef

from lorelab import workspace
from lorelab.content.context import compute_body_sha256, prepare_context, verified_context, write_context
from lorelab.content.migrate import migrate_workspace, rollback_migration
from lorelab.content.summary import prepare_summary, rebuild_summary_index, write_summary
from lorelab.knowledge import bundles
from lorelab.knowledge.workflow_state import unseal
from lorelab.tracking import store as tracking_store


@pytest.fixture
def active_ws(tmp_path, monkeypatch):
    for name in (
        "LORELAB_WORKSPACE",
        "LORELAB_STATE_DIR",
        "SOOTA_KNOWLEDGE_STATE_DIR",
        "LOREHUB_STATE_DIR",
        "SOOTA_DATA_DIR",
        "XDG_STATE_HOME",
        "SOOTA_KNOWLEDGE_CONFIG_FILE",
        "SOOTA_CONFIG_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LORELAB_CONFIG_FILE", str(tmp_path / "global.json"))
    monkeypatch.setenv("SOOTA_CONFIG_DIR", str(tmp_path / "soota-config"))
    root = tmp_path / "LoreLab"
    workspace.initialize(root, activate=True)
    prompts = root / "配置/提示词"
    (prompts / "资料/总结").mkdir(parents=True, exist_ok=True)
    (prompts / "选用.md").write_text("# 提示词选用\n", encoding="utf-8")
    (prompts / "资料/来源取文.md").write_text("# 来源取文\n", encoding="utf-8")
    (prompts / "资料/阅读稿.md").write_text("# 单来源阅读稿\n允许顺句与去纯口头停顿。\n", encoding="utf-8")
    (prompts / "资料/总结/总结.md").write_text("# 单篇内容总结\n默认模板。\n", encoding="utf-8")
    (prompts / "资料/总结/总结（Gemini原版）.md").write_text("# Gemini 侧栏总结\n原版模板。\n", encoding="utf-8")
    tstore = tracking_store.TrackingStore(root)
    tracking_store.add(tstore, "王局拍案", ["https://www.youtube.com/@wangzhian"])
    tracking_store.add(tstore, "电丸科技 ak", ["https://www.youtube.com/@AkilaZhang"])
    return root


def _make_video_bundle(base_dir: Path, platform: str, vid: str, title: str, creator: str, segments: list[str]) -> Path:
    folder = base_dir / platform / vid
    item = MediaItem(
        source=SourceRef(
            platform=platform,
            kind="video",
            id=vid,
            url=f"https://example.com/{platform}/{vid}",
            canonical_url=f"https://example.com/{platform}/{vid}",
        ),
        title=title,
        creator=creator,
    )
    bundle = write_bundle(folder, item)
    bundle.metadata_from_item(item)
    bundle.metadata["source_file"] = "source.srt"
    srt_lines = []
    for i, seg in enumerate(segments, 1):
        srt_lines.append(f"{i}\n00:00:{i:02d},000 --> 00:00:{i+1:02d},000\n{seg}\n")
    write_artifact(
        folder,
        bundle,
        path="source.srt",
        kind="source",
        format="srt",
        content="\n".join(srt_lines),
        provider="local",
        attributes={"source_format": "srt"},
    )
    return folder


def test_workspace_oral_reading_routing_and_disambiguation(active_ws, settings, tmp_path):
    folder = _make_video_bundle(
        active_ws / ".lorelab/content",
        "youtube",
        "Vid001",
        "京东外卖逆袭分析",
        "王局拍案",
        ["呃这个京东外卖，京东外卖今天宣布给100名骑手交五险一金", "美团怎么接招呢，我们看3个关键数据"],
    )
    prep = prepare_context(settings, "youtube/Vid001")
    assert prep.code == "waiting_context"
    # 已追踪博主自动路由到 资料/王局拍案/<原标题>.md
    assert Path(prep.data["context"]) == active_ws / "资料/王局拍案/京东外卖逆袭分析.md"
    req = json.loads(Path(prep.data["context_request"]).read_text(encoding="utf-8"))
    assert req["transcript_policy"] == "transcript-reading-v1"
    assert "formatting_source" not in req

    # 允许顺句、去口头语“呃这个”及合并重复“京东外卖”，但若篡改或新增数字 999 则被辅助粗筛拦截
    bad_sub = tmp_path / "bad-reading.json"
    bad_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep.data["source_fingerprint"],
                "reviewed_complete": True,
                "context_markdown": "# 京东外卖逆袭分析\n\n京东外卖今天宣布给999名骑手交五险一金。美团怎么接招呢，我们看3个关键数据。\n",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.raises(InputError, match="新增数值"):
        write_context(Path(prep.data["context_request"]), bad_sub)

    good_sub = tmp_path / "good-reading.json"
    good_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep.data["source_fingerprint"],
                "reviewed_complete": True,
                "context_markdown": "---\n主题: 商业竞争\ntags: [外卖, 社保]\n---\n\n# 京东外卖逆袭分析\n\n京东外卖今天宣布给100名骑手交五险一金。美团怎么接招呢？我们看3个关键数据。\n",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    done = write_context(Path(prep.data["context_request"]), good_sub)
    assert done.ok
    note_path = Path(done.data["context"])
    assert note_path.is_file()
    # 回执归位到 .lorelab/content/youtube/Vid001/context-receipt.json
    assert Path(done.data["receipt"]) == folder / "context-receipt.json"
    rcpt = json.loads(Path(done.data["receipt"]).read_text(encoding="utf-8"))
    assert rcpt["context_relpath"] == "资料/王局拍案/京东外卖逆袭分析.md"
    assert rcpt["source_id"] == "youtube:video:Vid001"
    assert rcpt["transcript_fidelity"]["verification_role"] == "auxiliary_mechanical_screening_only"

    # 同名异源作品：正文标题保持完整原标题，文件名自动消歧
    _make_video_bundle(
        active_ws / ".lorelab/content",
        "youtube",
        "Vid002",
        "京东外卖逆袭分析",
        "王局拍案",
        ["这是另一期完全不同的节目，讨论2025年的新变化和5个案例"],
    )
    prep2 = prepare_context(settings, "youtube/Vid002")
    assert Path(prep2.data["context"]).name == "京东外卖逆袭分析（youtube-Vid002）.md"

    # 非追踪作者默认进 资料/单篇收藏/
    _make_video_bundle(
        active_ws / ".lorelab/content",
        "bilibili",
        "BV999",
        "独立路人甲的科普",
        "路人甲博主",
        ["今天讲讲1个非常冷门的物理现象，实验持续了10分钟"],
    )
    prep3 = prepare_context(settings, "bilibili/BV999")
    assert Path(prep3.data["context"]) == active_ws / "资料/单篇收藏/独立路人甲的科普.md"


def test_wechat_preview_share_card_is_rejected_from_bookshelf(active_ws, settings):
    folder = active_ws / ".lorelab/content/wechat_mp/Preview01"
    url = "https://mp.weixin.qq.com/s?__biz=TXpFeGFtcGxl&mid=10001&idx=1&sn=exampleSignature"
    item = MediaItem(
        source=SourceRef(platform="wechat_mp", kind="article", id="Preview01", url=url, canonical_url=url),
        title="仅分享卡片页",
    )
    bundle = write_bundle(folder, item)
    bundle.metadata["source_file"] = "source.html"
    share_html = """
    <html><head>
      <meta property="og:title" content="仅分享卡片页" />
      <meta property="og:description" content="这是一段分享简介摘要，没有正文。" />
    </head><body>
      <div class="share_content_page">分享卡片</div>
      <script>var biz = "TXpFeGFtcGxl"; var mid = "10001"; var idx = "1"; var sn = "exampleSignature";</script>
    </body></html>
    """
    write_artifact(
        folder,
        bundle,
        path="source.html",
        kind="source",
        format="wechat-html",
        content=share_html,
        provider="http",
        attributes={"source_format": "wechat-html"},
    )
    with pytest.raises(SourceError, match="scope=preview"):
        prepare_context(settings, "wechat_mp/Preview01")
    with pytest.raises(SourceError, match="scope=preview"):
        prepare_summary(settings, "wechat_mp/Preview01")


def test_summary_chat_save_split_verification_knowledge_and_index(active_ws, settings, tmp_path):
    folder = _make_video_bundle(
        active_ws / ".lorelab/content",
        "youtube",
        "VidSum01",
        "微星Afterburner教程",
        "电丸科技 ak",
        ["第一步打开微星Afterburner设置监控项，勾选帧率120和温度65度", "第二步开启RTSS屏幕显示完成监控"],
    )

    # 1. 先测试尚未建立阅读稿时请求 --save：返回 waiting_context 并暂存总结
    prep_sum = prepare_summary(settings, "youtube/VidSum01", save=True)
    assert prep_sum.code == "waiting_summary"
    sum_req = Path(prep_sum.data["summary_request"])

    valid_summary = """# 微星Afterburner教程

本篇演示如何使用微星 Afterburner 与 RTSS 在游戏中开启硬件状态实时监控。

## 1. 勾选监控指标

在监控页面勾选帧率（120）与核心温度（65度）。

## 2. 启用屏幕叠加显示

配合 RTSS 开启在屏幕显示（OSD），进入画面看到读数即为完成。

## 金句

- 监控不是为了跑分焦虑，而是为了在掉帧瞬间定位瓶颈。

## 可复用知识

| 类别 | 适用情境 | 做法或判断依据 |
| --- | --- | --- |
| 排查方法 | 游戏偶发掉帧需要定位瓶颈 | 在 Afterburner 同时开启帧时间曲线与 GPU 温度叠加对比 |

## 专有名词

| 类别 | 名词与释义 |
| --- | --- |
| 工具 | **RTSS**：把采集到的硬件读数叠加到游戏画面的组件。 |
"""
    sum_sub_path = tmp_path / "sum-sub.json"
    sum_sub_path.write_text(
        json.dumps(
            {
                "source_fingerprint": prep_sum.data["source_fingerprint"],
                "reviewed_complete": True,
                "summary_markdown": valid_summary,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # 聊天模式（--chat / save=False）不写盘、不建索引
    chat_res = write_summary(sum_req, sum_sub_path, save=False)
    assert chat_res.ok and chat_res.data["delivery"] == "chat"
    assert not (active_ws / "配置/总结索引.md").exists()

    # 要求保存（save=True）但尚无阅读稿：返回 waiting_context 待写状态
    wait_ctx = write_summary(sum_req, sum_sub_path, save=True)
    assert wait_ctx.code == "waiting_context"
    assert Path(wait_ctx.data["pending_summary"]).is_file()

    # 紧接着完成阅读稿交付：write_context 自动把挂起的总结折叠写进阅读稿，并更新总结索引
    ctx_req = Path(wait_ctx.data["context_request"])
    ctx_sub = tmp_path / "ctx-sub.json"
    ctx_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep_sum.data["source_fingerprint"],
                "reviewed_complete": True,
                "context_markdown": "# 微星Afterburner教程\n\n第一步打开微星Afterburner设置监控项，勾选帧率120和温度65度。第二步开启RTSS屏幕显示完成监控。\n",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    ctx_done = write_context(ctx_req, ctx_sub)
    assert ctx_done.ok
    note_path = Path(ctx_done.data["context"])
    note_text = note_path.read_text(encoding="utf-8")
    assert "<!-- lorelab:summary:start" in note_text
    assert "> [!summary]- 单篇总结" in note_text
    assert "**RTSS**：把采集到的硬件读数叠加到游戏画面的组件。" in note_text
    index_file = active_ws / "配置/总结索引.md"
    assert index_file.is_file()
    index_text = index_file.read_text(encoding="utf-8")
    assert "## 可复用知识汇总" in index_text and "## 专有名词汇总" in index_text
    assert "**RTSS**：把采集到的硬件读数叠加到游戏画面的组件。" in index_text
    assert "微星Afterburner教程]]" in index_text

    # 2. 验证 Gemini 原版模板及时间戳规则
    prep_gem = prepare_summary(settings, "youtube/VidSum01", template="gemini", locate=True)
    gem_sub = tmp_path / "gem-sub.json"
    gem_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep_gem.data["source_fingerprint"],
                "reviewed_complete": True,
                "summary_markdown": (
                    "#1. 核心洞察\n1. 关键结论：Afterburner 配合 RTSS 可实现帧率监控 [00:00:01]。\n\n"
                    "#2. 结构化提纲\n- 监控项配置\n- OSD 显示\n\n"
                    "#3. 详细摘要\n打开设置勾选帧率 120 和温度 65 度 [00:00:01]，再开启 RTSS [00:00:02]。\n\n"
                    "#4. 术语词典\n- RTSS：叠加显示组件。\n"
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    gem_res = write_summary(Path(prep_gem.data["summary_request"]), gem_sub, save=False)
    assert gem_res.ok and gem_res.data["template"] == "gemini"

    # 3. 验证人工修改冲突保护与 --force-replace-summary 保留人工旧块
    tampered = note_text.replace("把采集到的硬件读数叠加到游戏画面的组件", "用户手工补充的RTSS说明")
    note_path.write_text(tampered, encoding="utf-8")
    # 即使总结区被人工修改，阅读正文未变，因此 verified_context 和 knowledge 仍能通过 body_sha256 正常读取！
    _, _, verified_note, _ = verified_context(folder / "context-receipt.json")
    assert verified_note == note_path

    # 知识层从带折叠总结区的阅读稿取材时，只冻结纯净阅读正文，不包含折叠总结区
    k_job, k_state = tmp_path / "k-job", {}
    bundles.collect(k_job, k_state, [note_path])
    k_row = unseal(k_job, k_state, "sources.json")[0]
    frozen_source_text = Path(k_row["source_path"]).read_text(encoding="utf-8")
    assert "第一步打开微星Afterburner设置监控项" in frozen_source_text
    assert "lorelab:summary:start" not in frozen_source_text
    assert "用户手工补充的RTSS说明" not in frozen_source_text

    # 未传 --force-replace-summary 时拒绝覆盖手改总结区
    with pytest.raises(InputError, match="人工修改"):
        write_summary(sum_req, sum_sub_path, save=True)

    # 显式传 --force-replace-summary 时，更新受管总结区，同时把人工修改过的旧块转为备份块保留在笔记中
    forced = write_summary(sum_req, sum_sub_path, save=True, force_replace_summary=True)
    assert forced.ok
    after_forced = note_path.read_text(encoding="utf-8")
    assert "> [!note]- 历史人工修订总结备份" in after_forced
    assert "用户手工补充的RTSS说明" in after_forced


def test_legacy_verbatim_bundle_migration_and_rollback(active_ws):
    # 构造与 OoZepwIzKXY 一致的旧 source-files 包、资料/youtube/<id>/<标题>.md 阅读稿及含 verbatim 的旧回执
    old_bundle_dir = active_ws / ".lorelab/state/content/source-files/youtube/OoZepwIzKXY"
    old_raw_dir = active_ws / "资料/youtube/OoZepwIzKXY"
    old_raw_dir.mkdir(parents=True, exist_ok=True)
    title = "【太阳能板是怎么发电的】继苹果后 电丸科技是全球第二家采用清洁能源的公司"
    item = MediaItem(
        source=SourceRef(
            platform="youtube",
            kind="video",
            id="OoZepwIzKXY",
            url="https://www.youtube.com/watch?v=OoZepwIzKXY",
            canonical_url="https://www.youtube.com/watch?v=OoZepwIzKXY",
        ),
        title=title,
        creator="电丸科技AK",
    )
    bundle = write_bundle(old_bundle_dir, item, raw_root=old_raw_dir)
    bundle.metadata_from_item(item)
    bundle.metadata["source_file"] = "source.json"
    write_artifact(
        old_bundle_dir,
        bundle,
        path="source.json",
        kind="source",
        format="opencli-youtube",
        content=json.dumps({"segments": [{"start": 0, "end": 2, "text": "大家好我是AK，今天看13瓦太阳能板"}]}),
        provider="opencli",
        attributes={"source_format": "opencli-youtube"},
    )
    old_note = old_raw_dir / f"{title}.md"
    old_note.write_text(f"---\ntitle: {title}\n---\n\n# {title}\n\n大家好我是AK，今天看13瓦太阳能板。\n", encoding="utf-8")
    old_ctx_state = active_ws / ".lorelab/state/contexts/3b0cfc9d9e0528fe25e89096"
    old_ctx_state.mkdir(parents=True, exist_ok=True)
    old_verbatim = old_ctx_state / "verbatim.md"
    old_verbatim.write_text(f"# {title}\n\n大家好我是AK，今天看13瓦太阳能板。\n", encoding="utf-8")
    old_receipt = old_ctx_state / "context-receipt.json"
    old_receipt.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "source_bundle": str(old_bundle_dir),
                "source_file": str(old_bundle_dir / "source.json"),
                "source_fingerprint": "legacy_fp",
                "context": str(old_note),
                "context_sha256": file_sha256(old_note),
                "reviewed_complete": True,
                "verbatim": str(old_verbatim),
                "verbatim_sha256": file_sha256(old_verbatim),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    old_receipt_bytes = old_receipt.read_bytes()

    # 再加一个仅含字幕原件（无已交付阅读稿）的包、一个带未登记 MD 的异常目录、以及一篇微信公众号剪藏
    _make_video_bundle(
        active_ws / ".lorelab/state/content",
        "bilibili",
        "BV124411L7L8",
        "微星Afterburner使用教程",
        "硬件茶谈",
        ["第一段字幕10", "第二段字幕20"],
    )
    _make_video_bundle(
        active_ws / ".lorelab/state/content",
        "youtube",
        "Unreg01",
        "未登记草稿视频",
        "路人甲",
        ["一段字幕100"],
    )
    unreg_raw = active_ws / "资料/youtube/Unreg01"
    unreg_raw.mkdir(parents=True, exist_ok=True)
    (unreg_raw / "手写未审阅草稿.md").write_text("# 草稿\n\n未经过审阅回执的内容。\n", encoding="utf-8")

    clip_dir = active_ws / "资料/微信公众号/80后菠萝博士 菠萝因子"
    clip_dir.mkdir(parents=True, exist_ok=True)
    clip_md = clip_dir / "减肥针还能抗癌？.md"
    clip_md.write_text(
        '---\ntitle: "减肥针还能抗癌？"\nurl: "https://mp.weixin.qq.com/s/fZbXAAqpA6BQu-cjvbIDuA"\n'
        'author: "80后菠萝博士 菠萝因子"\ncubox_id: "7501950207626577591"\n---\n\n# 减肥针还能抗癌？\n\n正文内容。\n',
        encoding="utf-8",
    )

    # 1. 先跑预演（execute=False）
    dry = migrate_workspace(active_ws, execute=False)
    assert dry.ok
    assert dry.data["counts"]["upgradable_with_context"] == 1
    assert dry.data["counts"]["source_only_register"] == 1
    assert dry.data["counts"]["wechat_clipped_to_register"] == 1
    assert dry.data["counts"]["conflicts_or_missing"] == 1
    assert dry.data["conflicts_or_missing"][0]["key"] == "youtube/Unreg01"
    assert "unregistered_markdown" in dry.data["conflicts_or_missing"][0]["reason"]
    assert not (active_ws / ".lorelab/content/youtube/OoZepwIzKXY").exists()
    assert not (active_ws / ".lorelab/content/youtube/Unreg01/context-receipt.json").exists()

    # 2. 执行迁移（execute=True）
    exec_res = migrate_workspace(active_ws, execute=True)
    assert exec_res.ok and exec_res.data["counts"]["actions_executed"] == 3
    new_bundle_dir = active_ws / ".lorelab/content/youtube/OoZepwIzKXY"
    new_note = active_ws / "资料/电丸科技 ak" / f"{title}.md"
    assert (new_bundle_dir / "manifest.json").is_file()
    assert (new_bundle_dir / "source.json").is_file()
    assert (new_bundle_dir / "context-receipt.json").is_file()
    assert new_note.is_file()
    # 旧回执字节必须原样保留，绝不被覆写
    assert old_receipt.read_bytes() == old_receipt_bytes
    # 仅含原件无阅读稿的包没有被伪造回执
    assert (active_ws / ".lorelab/content/bilibili/BV124411L7L8/manifest.json").is_file()
    assert not (active_ws / ".lorelab/content/bilibili/BV124411L7L8/context-receipt.json").exists()
    # 公众号剪藏已登记到 .lorelab/content/wechat_clip/，且未伪造审阅回执
    clip_bundles = list((active_ws / ".lorelab/content/wechat_clip").glob("*/manifest.json"))
    assert len(clip_bundles) == 1
    assert not (clip_bundles[0].parent / "context-receipt.json").exists()

    # 3. 第二次执行迁移：全部已处理条目均按迁移后目标与来源一致性识别为 already_migrated，0 重复动作
    second_res = migrate_workspace(active_ws, execute=True)
    assert second_res.ok
    assert second_res.data["counts"]["actions_executed"] == 0
    assert second_res.data["counts"]["already_migrated"] == 3

    # 删除旧 verbatim.md 后，新版回执与 verified_context 依然完全可用（已解除对 verbatim.md 的运行依赖）
    old_verbatim.unlink()
    v_folder, _, v_note, v_rcpt = verified_context(new_bundle_dir / "context-receipt.json")
    assert v_folder == new_bundle_dir and v_note == new_note
    assert "verbatim" not in v_rcpt

    # 4. 人工移动阅读稿后按 source_id 自动定位并修复回执
    moved_note = active_ws / "资料/单篇收藏" / f"{title}.md"
    moved_note.parent.mkdir(parents=True, exist_ok=True)
    new_note.rename(moved_note)
    _, _, repaired_note, _ = verified_context(new_bundle_dir / "context-receipt.json")
    assert repaired_note == moved_note
    repaired_note.rename(new_note)
    # 恢复回执的原始迁移字节以便测试后续回退指纹校验
    verified_context(new_bundle_dir / "context-receipt.json")

    # 5. 若迁移后用户手工修改了阅读稿，rollback 必须检测到指纹变化并拒绝回退删除，保护人工修改
    saved_note_bytes = new_note.read_bytes()
    new_note.write_text(new_note.read_text(encoding="utf-8") + "\n人工新增段落。\n", encoding="utf-8")
    with pytest.raises(InputError, match="已被人工修改"):
        rollback_migration(active_ws)
    assert new_note.is_file() and "人工新增段落" in new_note.read_text(encoding="utf-8")

    # 还原人工修改后，逆向回退成功恢复
    new_note.write_bytes(saved_note_bytes)
    rb = rollback_migration(active_ws)
    assert rb.ok and rb.data["removed_count"] >= 7
    assert old_note.is_file()
    assert old_receipt.read_bytes() == old_receipt_bytes
    assert clip_md.is_file()


def test_normal_ingest_into_workspace_content_and_mid_batch_crash_safety(active_ws, settings, tmp_path, monkeypatch):
    from soota.tasks.runner import resume

    # 1. 从普通 ingest 采集本地 MD 文件，直接落盘 .lorelab/content/local/<id>/，无 source-files/ 嵌套，且支持 resume
    local_md = tmp_path / "真實本地文章.md"
    local_md.write_text("# 真實本地文章\n\n第一段內容。\n\n第二段內容。\n", encoding="utf-8")
    prep = prepare_context(settings, str(local_md), provider="local")
    assert prep.code == "waiting_context"
    bundle_dir = Path(prep.data["source_bundle"])
    assert bundle_dir.parent == active_ws / ".lorelab/content/local"
    assert "source-files" not in bundle_dir.parts
    job_id = prep.data["source_job_id"]
    resumed = resume(settings, job_id)
    assert resumed.ok
    assert Path(resumed.data["output"]) == bundle_dir

    # 2. 微信剪藏若目标 source.md 已存在且字节不同，必须报冲突跳过，绝不跳过复制却签新 manifest
    clip_dir = active_ws / "资料/微信公众号/测试作者"
    clip_dir.mkdir(parents=True, exist_ok=True)
    clip_file = clip_dir / "冲突测试剪藏.md"
    clip_file.write_text(
        '---\ntitle: "冲突测试剪藏"\ncubox_id: "999888777"\n---\n\n# 冲突测试剪藏\n\n真实剪藏正文。\n',
        encoding="utf-8",
    )
    conflict_target = active_ws / ".lorelab/content/wechat_clip/cubox-999888777"
    conflict_target.mkdir(parents=True, exist_ok=True)
    (conflict_target / "source.md").write_text(" tampered different bytes ", encoding="utf-8")
    mig_conflict = migrate_workspace(active_ws, sample=["wechat_clip/cubox-999888777"], execute=True)
    assert mig_conflict.data["counts"]["conflicts_or_missing"] == 1
    assert mig_conflict.data["conflicts_or_missing"][0]["reason"] == "target_clip_source_md_hash_conflict"
    assert not (conflict_target / "manifest.json").exists()
    (conflict_target / "source.md").unlink()
    conflict_target.rmdir()

    # 3. 模拟批量迁移中途崩溃：第一项已写完，第二项抛出异常中断，验证 latest.json 已持久化第一项并可安全回退
    _make_video_bundle(
        active_ws / ".lorelab/state/content",
        "bilibili",
        "BVCrash1",
        "崩溃测试视频1",
        "硬件茶谈",
        ["测试字幕1"],
    )
    import shutil as _shutil

    orig_copy2 = _shutil.copy2
    calls = []

    def crash_on_second(src, dst, *a, **kw):
        calls.append(str(dst))
        if len(calls) >= 2:
            raise OSError("simulated mid-batch crash")
        return orig_copy2(src, dst, *a, **kw)

    monkeypatch.setattr(_shutil, "copy2", crash_on_second)
    with pytest.raises(OSError, match="simulated mid-batch crash"):
        migrate_workspace(
            active_ws,
            sample=["bilibili/BVCrash1", "wechat_clip/cubox-999888777"],
            execute=True,
        )
    monkeypatch.setattr(_shutil, "copy2", orig_copy2)
    latest_ledger = json.loads((active_ws / ".lorelab/state/migration/latest.json").read_text(encoding="utf-8"))
    assert len(latest_ledger["actions"]) >= 1
    # 若崩溃后用户在未完成的 status="writing" 目标路径手写了未知内容，rollback 同样必须校验 expected_after_sha256 并拒绝误删
    pending_target = active_ws / ".lorelab/content/wechat_clip/cubox-999888777/source.md"
    pending_target.parent.mkdir(parents=True, exist_ok=True)
    pending_target.write_text("user manual edit after crash", encoding="utf-8")
    with pytest.raises(InputError, match="已被人工修改"):
        rollback_migration(active_ws)
    pending_target.unlink()
    rb_crash = rollback_migration(active_ws)
    assert rb_crash.ok
    assert not (active_ws / ".lorelab/content/bilibili/BVCrash1").exists()

    # 4. 超长标题（>252 UTF-8 字节）在 _filename 及 migrate_workspace 下不抛错退出，正文保留完整原标题
    long_title = "超长标题测试_" + "甲乙丙丁戊己庚辛壬癸" * 10
    _make_video_bundle(
        active_ws / ".lorelab/state/content",
        "youtube",
        "LongTitle01",
        long_title,
        "王局拍案",
        ["测试超长标题字幕100"],
    )
    dry_long = migrate_workspace(active_ws, sample=["youtube/LongTitle01"], execute=False)
    assert dry_long.ok and dry_long.data["counts"]["source_only_register"] == 1
    prep_long = prepare_context(settings, "youtube/LongTitle01")
    assert len(Path(prep_long.data["context"]).name.encode("utf-8")) <= 252


def test_imported_year_month_wechat_note_lookup_review_and_in_place_summary(active_ws, settings, tmp_path):
    from lorelab.content.context import _source_descriptors, resolve_materials_dir, resolve_source_folder

    # 模拟批量导入的公众号年/月归档阅读稿与 migration-record.json（reviewed_complete=false，不伪造正式回执）
    ident = "abcdef0123456789abcd-2247483657-1"
    url = "https://mp.weixin.qq.com/s/TestImportedNote1"
    folder = active_ws / ".lorelab/content/wechat_mp" / ident
    title = "乳腺癌内分泌治疗新进展"
    raw_source = (
        f'---\ntitle: "{title}"\naccount: "SIBCS"\nfakeid: "MzA5MTMwOTQyMg=="\n'
        f'source: "{url}"\narticle_key: "2247483657-1"\n---\n\n# {title}\n\n第一段真实正文内容。\n'
    )
    item = MediaItem(
        source=SourceRef(platform="wechat_mp", kind="article", id=ident, url=url, canonical_url=url),
        title=title,
        creator="SIBCS",
    )
    bundle = write_bundle(folder, item)
    bundle.metadata_from_item(item)
    bundle.metadata["source_file"] = "source.md"
    write_artifact(
        folder,
        bundle,
        path="source.md",
        kind="source",
        format="md",
        content=raw_source,
        provider="local",
        attributes={"source_format": "md", "source_type": "wechat_resources_markdown"},
    )
    _, _, _, fp, _ = _source_descriptors(folder)

    assert resolve_materials_dir(active_ws, bundle) == active_ws / "资料/微信公众号/单篇收藏"

    ym_note = active_ws / "资料/微信公众号/SIBCS/2026/05" / f"{title}.md"
    ym_note.parent.mkdir(parents=True, exist_ok=True)
    ym_note_text = (
        f"---\ntitle: {title}\nauthor: SIBCS\nplatform: wechat_mp\nurl: {url}\n"
        f"source_id: wechat_mp:article:{ident}\ndate: '2026-05-12'\ncubox_id: '7501949999'\n---\n\n"
        f"# {title}\n\n第一段真实正文内容。\n"
    )
    ym_note.write_text(ym_note_text, encoding="utf-8")
    (folder / "migration-record.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "source_id": f"wechat_mp:article:{ident}",
                "source_bundle_relpath": f".lorelab/content/wechat_mp/{ident}",
                "source_fingerprint": fp,
                "note_relpath": f"资料/微信公众号/SIBCS/2026/05/{title}.md",
                "note_sha256": file_sha256(ym_note),
                "reviewed_complete": False,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # 1. 从年/月 Markdown 路径可回查原件包，但未显式审阅前 verified_context 仍拒绝视为正式回执
    assert resolve_source_folder(str(ym_note), active_ws) == folder.resolve()
    with pytest.raises(InputError, match="找不到该阅读稿对应的审阅回执"):
        verified_context(ym_note, root=active_ws)

    # 2. 从导入路径直接 prepare-summary --save，锁定年月路径而非作者根，且诚实标记 context_ready=False
    prep_sum = prepare_summary(settings, str(ym_note), save=True)
    assert prep_sum.code == "waiting_summary"
    assert Path(prep_sum.data["context_note"]) == ym_note
    assert prep_sum.data["context_ready"] is False

    sum_sub = tmp_path / "wechat-sum.json"
    sum_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": fp,
                "reviewed_complete": True,
                "summary_markdown": (
                    f"# {title}\n\n本篇概述乳腺癌内分泌治疗的最新临床研究进展。\n\n"
                    "## 主要结论\n\n第一段真实正文内容的核心发现。\n\n"
                    "## 专有名词\n\n| 类别 | 名词与释义 |\n| --- | --- |\n"
                    "| 医学概念 | **SIBCS**：上海国际乳腺癌论坛。 |\n"
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    wait_ctx = write_summary(Path(prep_sum.data["summary_request"]), sum_sub, save=True)
    assert wait_ctx.code == "waiting_context"
    assert Path(wait_ctx.data["context"]) == ym_note
    assert not (active_ws / "资料/微信公众号/SIBCS" / f"{title}.md").exists()

    # 3. 若导入稿在审阅前被用户人工修改，write_context 必须拒绝覆盖保护人工内容
    saved_imported = ym_note.read_bytes()
    ym_note.write_text(ym_note_text + "\n人工批注内容。\n", encoding="utf-8")
    ctx_sub = tmp_path / "wechat-ctx.json"
    ctx_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": fp,
                "reviewed_complete": True,
                "context_markdown": f"# {title}\n\n第一段真实正文内容。\n",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.raises(InputError, match="未覆盖人工内容"):
        write_context(Path(wait_ctx.data["context_request"]), ctx_sub)
    ym_note.write_bytes(saved_imported)

    # 4. 显式审阅通过后原位升格、签发真正 context-receipt.json、原位折叠总结，且不在作者根造副本
    done = write_context(Path(wait_ctx.data["context_request"]), ctx_sub)
    assert done.ok
    assert Path(done.data["context"]) == ym_note
    assert not (active_ws / "资料/微信公众号/SIBCS" / f"{title}.md").exists()
    assert (folder / "context-receipt.json").is_file()
    final_text = ym_note.read_text(encoding="utf-8")
    assert "cubox_id: '7501949999'" in final_text or 'cubox_id: "7501949999"' in final_text
    assert "<!-- lorelab:summary:start" in final_text
    assert "**SIBCS**：上海国际乳腺癌论坛。" in final_text
    # 第二次 rebuild_summary_index 命中 scan-cache 且结果完全一致
    idx1 = rebuild_summary_index(active_ws)
    assert idx1["glossary_count"] == 1
    assert (active_ws / ".lorelab/state/summaries/scan-cache.json").is_file()
    idx2 = rebuild_summary_index(active_ws)
    assert idx2["glossary_count"] == 1


def test_summary_index_uses_workspace_materials_path_and_backup_without_h1(active_ws, settings, tmp_path):
    bundle = _make_video_bundle(
        active_ws / ".lorelab/content",
        "youtube",
        "NoH1Vid01",
        "无H1回归测试",
        "测试作者",
        ["第一句完整正文内容。", "第二句补充细节说明。"],
    )
    prep_ctx = prepare_context(settings, str(bundle))
    ctx_req = Path(prep_ctx.data["context_request"])
    ctx_sub = tmp_path / "ctx-sub.json"
    ctx_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep_ctx.data["source_fingerprint"],
                "reviewed_complete": True,
                "reading_markdown": "# 无H1回归测试\n\n第一句完整正文内容。\n\n第二句补充细节说明。\n",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    done_ctx = write_context(ctx_req, ctx_sub)
    note_path = Path(done_ctx.data["context"])
    rcpt_path = Path(done_ctx.data["receipt"])

    # 先写入受管总结，再模拟人工修改了总结区并且正文被改写成无 H1 标题
    prep_sum = prepare_summary(settings, str(bundle))
    sum_req = Path(prep_sum.data["summary_request"])
    sum_sub = tmp_path / "sum-sub.json"
    sum_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep_sum.data["source_fingerprint"],
                "reviewed_complete": True,
                "summary_markdown": (
                    "# 无H1回归测试\n\n本篇概览说明了核心逻辑。\n\n"
                    "## 关键论点\n\n具体细节展开。\n\n"
                    "## 可复用知识\n\n| 类别 | 适用情境 | 做法或判断依据 |\n| --- | --- | --- |\n"
                    "| 排查方法 | 出现异常时 | 先查日志\\|配置 |\n"
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    write_summary(sum_req, sum_sub, save=True)

    # 人工编辑了受管总结块（触发 summary_sha256 不一致），并将正文改为无 H1 段落
    edited = note_path.read_text(encoding="utf-8").replace("本篇概览说明了核心逻辑。", "人工修订过的概览。")
    edited = edited.replace("# 无H1回归测试\n\n", "", 1)
    note_path.write_text(edited, encoding="utf-8")

    # 同步修改 receipt 的 body_sha256 以模拟只改了正文排版/无 H1 场景下的强替备份
    rcpt = json.loads(rcpt_path.read_text(encoding="utf-8"))
    rcpt["body_sha256"] = compute_body_sha256(edited)
    rcpt_path.write_text(json.dumps(rcpt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    write_summary(sum_req, sum_sub, save=True, force_replace_summary=True)
    final_note = note_path.read_text(encoding="utf-8")
    assert "> [!note]- 历史人工修订总结备份" in final_note
    assert "人工修订过的概览。" in final_note

    # 总结索引中的 Dataview 路径使用当前工作区资料目录相对路径，不含个人硬编码路径
    index_text = (active_ws / "配置/总结索引.md").read_text(encoding="utf-8")
    assert r"先查日志\|配置" in index_text
    assert 'dv.pages("\\"资料\\"")' in index_text


@pytest.mark.parametrize("pending", [True, False])
def test_template_override_is_reusable_after_save(active_ws, settings, tmp_path, pending):
    bundle = _make_video_bundle(
        active_ws / ".lorelab/content",
        "youtube",
        "TplOvr01",
        "模板覆盖测试",
        "作者A",
        ["测试字幕第一句。", "测试字幕第二句。"],
    )
    prep_ctx = prepare_context(settings, str(bundle))
    ctx_sub = tmp_path / "ctx.json"
    ctx_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep_ctx.data["source_fingerprint"],
                "reviewed_complete": True,
                "reading_markdown": "# 模板覆盖测试\n\n测试字幕第一句。\n\n测试字幕第二句。\n",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    if not pending:
        write_context(Path(prep_ctx.data["context_request"]), ctx_sub)

    prep_sum = prepare_summary(settings, str(bundle), template="default")
    if not pending:
        note = Path(prep_sum.data["context_note"])
        moved = note.rename(note.with_name("新文件名.md"))
    sum_sub = tmp_path / "sum-gemini.json"
    sum_sub.write_text(
        json.dumps(
            {
                "source_fingerprint": prep_sum.data["source_fingerprint"],
                "reviewed_complete": True,
                "template": "gemini",
                "summary_markdown": (
                    "#1. 核心洞察\n关键结论。\n\n"
                    "#2. 结构化提纲\n- 一级\n\n"
                    "#3. 详细摘要\n【阶段一】展开事实。\n\n"
                    "#4. 术语词典\n暂无。\n"
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    res = write_summary(Path(prep_sum.data["summary_request"]), sum_sub, save=True)
    if pending:
        assert res.code == "waiting_context"
        pending_file = Path(res.data["pending_summary"])
        stale = pending_file.parent.parent / "older-request" / pending_file.name
        stale.parent.mkdir()
        data = json.loads(pending_file.read_bytes())
        data["source_fingerprint"] = "0" * 64
        stale.write_text(json.dumps(data))
        write_context(Path(res.data["context_request"]), ctx_sub)
        assert stale.is_file() and not pending_file.exists()
    else:
        assert res.ok and Path(res.data["context"]) == moved
    reused = prepare_summary(settings, str(bundle), template="gemini")
    assert "【阶段一】展开事实" in reused.data["reusable_summary"]


def test_note_lookup_rejects_traversal(active_ws):
    from lorelab.content.context import _find_receipt_for_note

    outside = active_ws / ".lorelab/outside"
    outside.mkdir()
    (outside / "context-receipt.json").write_text("{}")
    note = active_ws / "资料/副本.md"
    note.write_text("---\nsource_id: '..:video:outside'\n---\n\n# 副本\n", encoding="utf-8")
    assert _find_receipt_for_note(note, active_ws) is None


def test_moved_note_repairs_receipt_only_after_verification(active_ws, settings, tmp_path):
    folder = _make_video_bundle(
        active_ws / ".lorelab/content", "youtube", "Move01", "移动测试", "作者", ["核验阅读稿正文内容。"]
    )
    prep = prepare_context(settings, str(folder))
    sub = tmp_path / "reading.json"
    sub.write_text(json.dumps({
        "source_fingerprint": prep.data["source_fingerprint"],
        "reviewed_complete": True,
        "reading_markdown": "# 移动测试\n\n核验阅读稿正文内容。\n",
    }))
    result = write_context(Path(prep.data["context_request"]), sub)
    receipt = Path(result.data["receipt"])
    note = Path(result.data["context"])
    moved = note.rename(active_ws / "资料/改名.md")
    original = moved.read_bytes()
    data = json.loads(receipt.read_text(encoding="utf-8"))
    data["source_bundle_relpath"] = ".."
    receipt.write_text(json.dumps(data))
    before = receipt.read_bytes()
    moved.write_bytes(original + b"edited")
    with pytest.raises(InputError, match="已变化"):
        verified_context(receipt, root=active_ws)
    assert receipt.read_bytes() == before
    moved.write_bytes(original)
    assert verified_context(receipt, root=active_ws, repair=False)[2] == moved
    assert receipt.read_bytes() == before
    source, _, verified_note, _ = verified_context(moved, root=active_ws)
    assert source == folder and verified_note == moved
    assert json.loads(receipt.read_bytes())["context_relpath"] == str(moved.relative_to(active_ws))
