"""[INPUT]: 跟踪对象、已选工作区及明确的目录/文件操作参数。
[OUTPUT]: tracking 注册和 JSON 分发；不运行个人 Markdown 工作流。
[POS]: 通用追踪 CLI，阶段名由调用者指定，无文章或定时执行默认值。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from pathlib import Path

from . import checks, comparison, identity, index, store


def register(subparsers):
    command = subparsers.add_parser("tracking", help="管理关注账号、比对内容目录和查看待处理项")
    command.add_argument("--workspace", type=Path, help="个人目录；省略使用已选工作区")
    actions = command.add_subparsers(dest="tracking_action", required=True)
    add = actions.add_parser("add", help="登记博主及明确关联的公开账号，不访问网站")
    add.add_argument("name")
    add.add_argument("--account", action="append", required=True)
    add.add_argument("--wechat-biz", help="明确登记此公众号的 __biz，用于导入公开合集")
    actions.add_parser("list", help="查看关注名单、账号 ID 与最后检查情况")
    for name in ("enable", "disable"):
        action = actions.add_parser(name, help="启用或暂停；保留已有材料与进度")
        action.add_argument("name")
    check = actions.add_parser("check", help="检查所有启用账号；只更新目录，共享总预算")
    check.add_argument("--creator", action="append", help="只检查指定博主，可重复")
    check.add_argument("--max-cost", type=float, default=0, help="全部账号共享的美元总上限，默认 0")
    check.add_argument("--max-items", type=int, default=100, help="每账号的累计条数上限")
    check.add_argument("--max-pages", type=int, default=10, help="每账号的累计页数上限")
    check.add_argument("--full", action="store_true", help="全目录核对；默认有基线后增量检查")
    check.add_argument("--provider", choices=("auto", "http", "tikhub", "monid", "treg", "yt-dlp"))
    check.add_argument("--dry-run", action="store_true", help="离线预估，不访问网站")
    resume = actions.add_parser("resume", help="恢复同一检查，不重置预留或重抓完成账号")
    resume.add_argument("check_id")
    for name, kind in (("max-cost", float), ("max-items", int), ("max-pages", int)):
        resume.add_argument("--" + name, type=kind)
    status = actions.add_parser("status", help="只读查看一次检查与累计预算")
    status.add_argument("check_id")
    imported = actions.add_parser("import", help="离线导入 Soota catalog.json 或 wx biz-articles JSON 并比较差异")
    imported.add_argument("path", type=Path)
    imported.add_argument("--account", required=True, help="tracking list 中的账号 ID 或规范主页")
    pending = actions.add_parser("pending", help="核对指定阶段的有效文件、确认删除和待补项")
    pending.add_argument("--stage", required=True, help="调用者自己的阶段名，例如 transcript、text、article")
    pending.add_argument("--creator", action="append")
    pending.add_argument("--output", type=Path, help="可选：导出给 Soota --inputs-file 的 URL 清单，不覆盖旧文件")
    record = actions.add_parser("record", help="登记实际产物并回读 hash，不代替语义审阅")
    record.add_argument("item_id")
    record.add_argument("--stage", required=True)
    record.add_argument("--file", type=Path, action="append", default=[])
    record.add_argument("--status", choices=("stored", "remote_deleted", "failed"), default="stored")
    record.add_argument("--evidence", type=Path, help="确认删除的 Soota 错误或任务 JSON")
    record.add_argument("--reason", default="", help="失败原因或回执说明")
    verify = actions.add_parser("verify-accounts", help="小量读取公开资料，核对跨平台账号关联")
    verify.add_argument("name")
    verify.add_argument("--anchor", help="可信起点的账号 ID 或规范主页；默认首个登记账号")
    verify.add_argument("--sample", action="append", help="辅助核验的单视频 URL，最多 10 个")
    verify.add_argument("--provider", choices=("yt-dlp", "opencli"), default="yt-dlp")
    identity_status = actions.add_parser("identity-status", help="只读查看账号证据，检查是否已改变")
    identity_status.add_argument("report_id")
    compare = actions.add_parser("compare", help="保存小样字幕成本方案；显式 execute 才采集")
    compare.add_argument("--sample", action="append", required=True, help="2–10 个单视频 URL")
    compare.add_argument("--provider", action="append", choices=comparison.PROVIDERS,
                         help="固定来源，可重复；默认比较 yt-dlp 和 opencli")
    compare.add_argument("--language", default="zh")
    compare.add_argument("--max-cost", type=float, default=0, help="所有来源和样本共享的美元总上限")
    compare.add_argument("--identity", help="可选：绑定已有账号核验报告")
    compare.add_argument("--pair-reason", default="", help="Agent 实读后确认同一期/版本的依据，不由标题自动认定")
    compare.add_argument("--refresh-prices", action="store_true", help="刷新已有报价；不启用服务或授权计费")
    compare.add_argument("--execute", action="store_true", help="按所列方案实际取少量字幕，不转写、不全量")
    comparison_status = actions.add_parser("comparison-status", help="只读比较结果、费用与真实产物")
    comparison_status.add_argument("comparison_id")
    comparison_resume = actions.add_parser("comparison-resume", help="明确恢复同一小样比较，保留任务与预算")
    comparison_resume.add_argument("comparison_id")
    comparison_resume.add_argument("--max-cost", type=float)


def dispatch(args):
    local = store.TrackingStore(args.workspace)
    action = args.tracking_action
    if action == "add":
        return store.add(local, args.name, args.account, wechat_biz=args.wechat_biz)
    if action == "list":
        return store.listing(local)
    if action in {"enable", "disable"}:
        return store.set_enabled(local, args.name, action == "enable")
    if action == "check":
        return checks.check(local, names=args.creator, max_cost=args.max_cost, max_items=args.max_items,
                            max_pages=args.max_pages, full=args.full, provider=args.provider, dry_run=args.dry_run)
    if action == "resume":
        return checks.resume(local, args.check_id, max_cost=args.max_cost,
                             max_items=args.max_items, max_pages=args.max_pages)
    if action == "status":
        return checks.status(local, args.check_id)
    if action == "import":
        return index.import_catalog(local, args.account, args.path)
    if action == "pending":
        return index.pending(local, args.stage, args.creator, args.output)
    if action == "record":
        return index.record(local, args.item_id, args.stage, args.file, status=args.status,
                            evidence=args.evidence, reason=args.reason)
    if action == "verify-accounts":
        return identity.verify(local, args.name, anchor=args.anchor, samples=args.sample, provider=args.provider)
    if action == "identity-status":
        return identity.status(local, args.report_id)
    if action == "compare":
        return comparison.create(local, args.sample, providers=args.provider, language=args.language,
                                 max_cost=args.max_cost, identity_id=args.identity, pair_reason=args.pair_reason,
                                 refresh_prices=args.refresh_prices, execute_now=args.execute)
    if action == "comparison-status":
        return comparison.status(local, args.comparison_id)
    if action == "comparison-resume":
        return comparison.resume(local, args.comparison_id, max_cost=args.max_cost)
    raise ValueError("未知 tracking 命令。")
