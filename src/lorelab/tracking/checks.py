"""[INPUT]: 用户关注名单、目录上限和已有 Soota 采集/预算/恢复能力。
[OUTPUT]: 所有启用账号的检查批次、差异、累计预留与同批恢复。
[POS]: tracking 的目录采集适配；不包含字幕、文章、定时任务等个人流程步骤。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import math
import re
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from soota.catalog import catalog, estimate_catalog, resume_catalog
from soota.config import StorageConfig, load_settings
from soota.errors import SootaError
from soota.models import CatalogJob
from soota.render.catalog import write_catalog
from soota.storage.jobs import JobStore

from lorelab.knowledge.workflow_state import read_json, require, write_json

from .index import merge_snapshot
from .store import TrackingStore, now, selected_creators


def _settings(store: TrackingStore, account_id: str):
    # 独立目录任务空间避免别的采集任务的 known_ids 提前截断本关注项。
    return load_settings().model_copy(update={
        "storage": StorageConfig(),
        "data_dir": store.path(f"state/tracking/acquisition/{account_id}"),
        "output_dir": store.path(f"materials/tracking/{account_id}"),
    })


def _limits(max_cost: float, max_items: int, max_pages: int):
    require(math.isfinite(max_cost) and max_cost >= 0, "费用上限须为有限非负数。")
    require(max_items >= 1 and max_pages >= 1, "条数和页数上限须大于 0。")


def _path(store: TrackingStore, check_id: str) -> Path:
    require(isinstance(check_id, str) and re.fullmatch(r"[0-9a-f]{32}", check_id), "检查批次 ID 无效。")
    return store.path(f"state/tracking/checks/{check_id}.json")


def _save(store: TrackingStore, run: dict):
    run["updated_at"] = now()
    write_json(_path(store, run["id"]), run)


def _job(store: TrackingStore, row: dict) -> CatalogJob | None:
    if not row.get("job_id"):
        return None
    # get 的 ID 校验及本层目录边界共同约束恢复路径。
    directory = store.path(f"state/tracking/acquisition/{row['account_id']}/jobs")
    store.path(f"state/tracking/acquisition/{row['account_id']}/jobs/{row['job_id']}.json")
    job = CatalogJob.model_validate(JobStore(directory).get(row["job_id"]))
    require(job.output_root == store.path(f"materials/tracking/{row['account_id']}"),
            "子任务目的地改变；不能另建任务绕过原记录。")
    return job


def _cost(job: CatalogJob | None) -> Decimal:
    return sum((Decimal(str(record.estimated_cost_usd or 0)) for record in job.requests), Decimal(0)) if job else Decimal(0)


def _reserved(store: TrackingStore, run: dict) -> Decimal:
    return sum((_cost(_job(store, row)) for row in run["accounts"]), Decimal(0))


def _report(store: TrackingStore, run: dict) -> dict:
    items = store.state()["items"]
    return {"ok": run["status"] == "completed", "check_id": run["id"], "status": run["status"],
            "path": str(_path(store, run["id"])), "max_cost_usd": run["max_cost"],
            "reserved_cost_usd": float(_reserved(store, run)), "actual_cost_usd": None,
            "initial_count": sum(len((row.get("result") or {}).get("initial_items", [])) for row in run["accounts"]),
            "new_count": sum(len((row.get("result") or {}).get("new_items", [])) for row in run["accounts"]),
            "changed_count": sum(len((row.get("result") or {}).get("changed_items", [])) for row in run["accounts"]),
            "new_items": [{"creator": row["creator"], "id": key,
                           "title": items[key]["title"], "url": items[key]["source"]["canonical_url"],
                           "published_at": items[key]["published_at"]}
                          for row in run["accounts"] for key in (row.get("result") or {}).get("new_items", [])],
            "accounts": run["accounts"],
            "scope": "新增指本地首次发现的 ID；不保证是刚发布。目录完成不代表字幕或文章完成。"}


def status(store: TrackingStore, check_id: str) -> dict:
    run = read_json(_path(store, check_id))
    require(run.get("version") == 1 and run.get("id") == check_id and run.get("workspace") == str(store.root),
            "检查批次不属于当前工作区或格式无效。")
    return _report(store, run)


def check(store: TrackingStore, *, names: list[str] | None = None, max_cost: float = 0,
          max_items: int = 100, max_pages: int = 10, full: bool = False,
          provider: str | None = None, dry_run: bool = False) -> dict:
    _limits(max_cost, max_items, max_pages)
    with store.guard():
        creators = [row for row in selected_creators(store.registry(), names) if row["enabled"]]
        observations = store.state()["accounts"]
        rows = [{"creator_id": creator["id"], "creator": creator["name"], "account_id": account["id"],
                 "source": account["source"], "job_id": None, "status": "pending", "result": None,
                 "first_check": not bool(observations.get(account["id"], {}).get("initialized_at"))}
                for creator in creators for account in creator["accounts"]]
        if not rows:
            return {"ok": True, "status": "no_sources", "accounts": [], "message": "没有启用的追踪账号。"}
        if dry_run:
            estimates = []
            for row in rows:
                try:
                    result = estimate_catalog(_settings(store, row["account_id"]), row["source"]["canonical_url"],
                                              max_items=max_items, max_pages=max_pages, max_cost=max_cost,
                                              provider=provider)
                    estimates.append({**row, "estimate": result.model_dump(mode="json")})
                except SootaError as exc:
                    estimates.append({**row, "error": {"code": exc.code, "message": exc.message}})
            return {"ok": all(not row.get("error") for row in estimates), "dry_run": True,
                    "max_cost_usd": max_cost, "accounts": estimates,
                    "scope": "离线范围与报价预估；费用上限由全部账号共享，未检查网站更新。"}
        run = {"version": 1, "id": uuid4().hex, "workspace": str(store.root), "created_at": now(),
               "max_cost": max_cost, "max_items": max_items, "max_pages": max_pages,
               "full": full, "provider": provider, "status": "running", "accounts": rows}
        _save(store, run)
        return _run(store, run)


def resume(store: TrackingStore, check_id: str, *, max_cost: float | None = None,
           max_items: int | None = None, max_pages: int | None = None) -> dict:
    with store.guard():
        run = read_json(_path(store, check_id))
        require(run.get("version") == 1 and run.get("id") == check_id and run.get("workspace") == str(store.root),
                "检查批次不属于当前工作区。")
        if run["status"] == "completed":
            return _report(store, run)
        for key, value in (("max_cost", max_cost), ("max_items", max_items), ("max_pages", max_pages)):
            if value is not None:
                require(value >= run[key], "恢复上限是本批累计总上限，不得降低或清零。")
                run[key] = value
        _limits(run["max_cost"], run["max_items"], run["max_pages"])
        require(_reserved(store, run) <= Decimal(str(run["max_cost"])), "原预留已超过当前上限；先核对账本。")
        _save(store, run)
        return _run(store, run)


def _attempt(store: TrackingStore, run: dict, row: dict):
    creator, account = store.account(row["account_id"])
    require(creator["enabled"] and creator["id"] == row["creator_id"] and account["source"] == row["source"],
            "账号已暂停或身份改变；本检查保留，未发送请求。")
    settings = _settings(store, row["account_id"])
    child = _job(store, row)
    allowance = Decimal(str(run["max_cost"])) - _reserved(store, run) + _cost(child)
    require(allowance >= _cost(child), "本批剩余额度不足；保留原预留。")
    if child is None:
        def created(job: CatalogJob):
            row["job_id"] = job.id
            _save(store, run)  # 首个计费请求前保存关联；恢复不会重新提交。

        result = catalog(settings, row["source"]["canonical_url"], max_items=run["max_items"],
                         max_pages=run["max_pages"], max_cost=float(allowance), provider=run["provider"],
                         incremental=not run["full"] and bool(store.state()["accounts"].get(row["account_id"], {})
                                                              .get("initialized_at")),
                         _on_created=created)
        row["error"] = result.data.get("error") or (None if result.ok else {"code": result.code, "message": result.message})
    elif child.status != "completed":
        result = resume_catalog(settings, child.id, max_items=run["max_items"], max_pages=run["max_pages"],
                                max_cost=float(allowance))
        row["error"] = result.data.get("error") or (None if result.ok else {"code": result.code, "message": result.message})
    child = _job(store, row)
    if child is None:
        row["status"] = "failed"
        return
    if child.items or child.status == "completed":
        store.path(f"materials/tracking/{row['account_id']}/catalogs/{child.id}/catalog.json")
        store.path(f"materials/tracking/{row['account_id']}/catalogs/{child.id}/catalog.md")
        folder = write_catalog(child, float(_cost(child)))
        receipt = merge_snapshot(store, row["account_id"], read_json(folder / "catalog.json"), resolved=True)
        if row["first_check"]:
            receipt["initial_items"] = [*receipt["initial_items"], *receipt["new_items"]]
            receipt["new_items"] = []
        # 同一检查的续跑保留前几页的差异，避免最后一页覆盖整批新增计数。
        previous = row.get("result") or {}
        for key in ("initial_items", "new_items", "changed_items"):
            receipt[key] = list(dict.fromkeys([*previous.get(key, []), *receipt[key]]))
        row["result"] = receipt
    row["status"] = "completed" if child.status == "completed" and child.completeness == "paginated" else "partial"


def _run(store: TrackingStore, run: dict) -> dict:
    run["status"] = "running"
    for row in run["accounts"]:
        if row["status"] == "completed":
            continue
        row["error"] = None
        try:
            _attempt(store, run, row)
        except SootaError as exc:
            row.update(status="failed", error={"code": exc.code, "message": exc.message})
        except (RuntimeError, ValueError, OSError) as exc:
            row.update(status="failed", error={"code": "tracking_check_failed", "message": str(exc)})
        except KeyboardInterrupt:
            row.update(status="partial", error={"code": "interrupted", "message": "检查中断；使用本批 ID 恢复。"})
            _save(store, run)
            break
        _save(store, run)
    run["status"] = "completed" if all(row["status"] == "completed" for row in run["accounts"]) else "partial"
    _save(store, run)
    return _report(store, run)
