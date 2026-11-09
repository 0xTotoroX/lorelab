"""[INPUT]: 明确的一组视频、固定来源、字幕要求与共享预算。
[OUTPUT]: 冻结报价、小样任务、实际文件检查、费用与可恢复的比较报告。
[POS]: 跨平台采集成本比较；执行复用 Soota，不启用服务、转写或个人完整流程。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import math
import re
import time
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from soota.artifacts.bundle import artifact_path, load_bundle, load_transcript, verify_artifacts
from soota.config import StorageConfig, load_settings
from soota.errors import SootaError
from soota.models import TranscriptMode
from soota.planning.routes import preview
from soota.secrets import redact_any
from soota.storage.jobs import JobStore
from soota.tasks.entry import prepare_task
from soota.tasks.models import TaskJob
from soota.tasks.runner import execute, result_for
from soota.tasks.runner import resume as resume_task
from soota.tasks.state import create_job, load_spec

from lorelab.knowledge.workflow_state import read_json, require, write_json

from . import identity
from .store import TrackingStore, now, public_source

PROVIDERS = ("yt-dlp", "opencli", "tikhub", "monid", "treg")
FREE = {"yt-dlp", "opencli"}


def _path(store: TrackingStore, run_id: str) -> Path:
    require(isinstance(run_id, str) and re.fullmatch(r"[0-9a-f]{32}", run_id), "成本比较 ID 无效。")
    return store.path(f"state/tracking/comparisons/{run_id}.json")


def _save(store: TrackingStore, run: dict):
    run["updated_at"] = now()
    write_json(_path(store, run["id"]), run)


def _read(store: TrackingStore, run_id: str) -> dict:
    run = read_json(_path(store, run_id))
    require(run.get("version") == 1 and run.get("id") == run_id and run.get("workspace") == str(store.root),
            "比较记录不属于当前工作区。")
    return run


def _settings(store: TrackingStore, run: dict, row: dict):
    root = f"state/tracking/comparison-jobs/{run['id']}/{row['id']}"
    from lorelab.workspace import layout

    paths = layout(store.root)
    control = store.path(f"materials/tracking/comparisons/{run['id']}/{row['id']}")
    separated = paths["manifest"].parent != store.root
    raw = paths["raw"] / "字幕小样" / run["id"] / row["id"] if separated else control
    return load_settings().model_copy(update={
        "storage": StorageConfig(control_dir=control if separated else None),
        "data_dir": store.path(root), "cache_dir": store.path(root + "/cache"),
        "output_dir": raw,
        "default_language": run["language"],
    })


def _budget(store: TrackingStore, run: dict, row: dict) -> dict:
    if not row.get("job_id"):
        return {"reserved_cost_usd": "0"}
    path = store.path(f"state/tracking/comparison-jobs/{run['id']}/{row['id']}/tasks/{row['job_id']}/budget.json")
    return read_json(path) if path.exists() else {"reserved_cost_usd": "0"}


def _reserved(store: TrackingStore, run: dict, row: dict) -> Decimal:
    value = Decimal(str(_budget(store, run, row)["reserved_cost_usd"]))
    require(value.is_finite() and value >= 0, "原任务费用记录无效，不能重置。")
    return value


def _billing_blocks(store: TrackingStore, run: dict) -> list[dict]:
    return [{"row_id": row["id"], "reason": budget["blocked_reason"]} for row in run["rows"]
            if (budget := _budget(store, run, row)).get("blocked_reason")]


def _spec(settings, run: dict, row: dict, allowance: float):
    return prepare_task(settings, row["url"], want="transcript", provider=row["provider"], fallback=None,
                        transcript=TranscriptMode.CAPTIONS_ONLY,
                        max_cost=allowance, weir_max_credits=0, max_items=1, max_pages=1, workers=1,
                        subtitle_formats="txt,json", prefer_youtube=False, exclude_promotions=False,
                        exclude_ranges=[], output=settings.output_dir)


def _quality(store: TrackingStore, run: dict, row: dict) -> dict:
    result = row.get("result") or {}
    items = result.get("items", [])
    if len(items) != 1 or items[0].get("status") != "completed" or not items[0].get("bundle"):
        return {"usable": False, "reason": "字幕尚未成功交付", "errors": items[0].get("errors", []) if items else []}
    folder = Path(items[0]["bundle"])
    expected = store.path(f"materials/tracking/comparisons/{run['id']}/{row['id']}")
    require(folder.is_relative_to(expected), "比较产物越过本任务目录。")
    store.path(str(folder.relative_to(store.root)))
    try:
        bundle = load_bundle(folder)
        for artifact in bundle.artifacts:
            store.path(str(artifact_path(folder, bundle, artifact.path).relative_to(store.root)))
        transcript = load_transcript(folder, bundle)
        issues = verify_artifacts(folder, bundle)
        if issues or not transcript or not transcript.segments:
            return {"usable": False, "reason": "字幕文件缺失或校验失败", "issues": issues}
        require(key := identity.key(bundle.source.canonical_url), "产物来源无效。")
        require(key == identity.key(row["url"]), "内容包来源与选定样本不一致。")
        chars = sum(len(s.text.strip()) for s in transcript.segments)
        language = transcript.language
        language_ok = bool(language and language.casefold().removeprefix("ai-").split("-")[0]
                           == run["language"].casefold().split("-")[0])
        duration = bundle.metadata.get("duration_seconds")
        intervals = sorted((s.start_ms / 1000, s.end_ms / 1000) for s in transcript.segments
                           if s.text.strip() and s.start_ms is not None and s.end_ms is not None)
        covered, previous_end = 0, 0
        for start, end in intervals:
            covered += max(0, min(end, duration or end) - max(previous_end, start))
            previous_end = max(previous_end, end)
        coverage = min(1, covered / duration) if intervals and duration else None
        usable = bool(chars and language_ok and (coverage is None or coverage >= .8))
        return {"usable": usable, "language": language, "language_matches": language_ok, "characters": chars,
                "segments": len(transcript.segments), "timeline_coverage_ratio": coverage,
                "bundle": str(folder), "files": [str(folder / a.path) for a in bundle.artifacts if a.kind == "transcript"],
                "reason": "文件与语言检查通过；内容覆盖仍需实读" if usable else "语言、正文或时间轴覆盖不满足要求"}
    except (SootaError, OSError, ValueError) as exc:
        return {"usable": False, "reason": str(redact_any(str(exc)))}


def status(store: TrackingStore, run_id: str) -> dict:
    run = _read(store, run_id)
    rows = []
    for row in run["rows"]:
        reserved = float(_reserved(store, run, row))
        latest = row.get("result") or {}
        data = (latest.get("items") or [{}])[0].get("data", {})
        actual = 0.0 if row["provider"] in FREE and row["attempts"] else None
        # 计费来源的诊断是单次回执；不能冒充历次恢复的累计账单。
        rows.append({**row, "reserved_cost_usd": reserved, "actual_cost_usd": actual,
                     "reported_attempt_cost_usd": data.get("actual_cost_usd"),
                     "cost_basis": "free_provider" if actual == 0 else "billing_not_reconciled",
                     "cache_hit": bool(data.get("cache_hit")) or any(r.get("cache_hit") for r in data.get("requests", [])),
                     "quality": _quality(store, run, row)})
    valid = [row for row in rows if row["quality"]["usable"] and row["actual_cost_usd"] is not None]
    cheapest = [row["id"] for row in valid if row["actual_cost_usd"] == min(r["actual_cost_usd"] for r in valid)]
    association = None
    if run.get("identity_id"):
        try:
            association = identity.status(store, run["identity_id"])["status"]
        except (RuntimeError, ValueError, OSError):
            association = "stale"
    result_status = ("needs_review" if run["status"] == "completed"
                     and not all(row["quality"]["usable"] for row in rows) else run["status"])
    return {**run, "status": result_status, "execution_status": run["status"],
            "ok": result_status == "completed", "rows": rows,
            "reserved_cost_usd": sum(r["reserved_cost_usd"] for r in rows),
            "actual_cost_usd": sum(r["actual_cost_usd"] for r in rows)
            if rows and all(r["actual_cost_usd"] is not None for r in rows) else None,
            "cheapest_usable_rows": cheapest, "account_association": association,
            "billing_blocks": _billing_blocks(store, run),
            "selection_ready": bool(cheapest and association == "linked" and run["pair_reason"]),
            "scope": "仅比较本组样本的字幕服务费用；失败不等于免费可用，报价/预留不等于账单。未测试项不参与最低价结论。"}


def create(store: TrackingStore, urls: list[str], *, providers: list[str] | None = None,
           language: str = "zh", max_cost: float = 0, identity_id: str | None = None,
           pair_reason: str = "", refresh_prices: bool = False, execute_now: bool = False) -> dict:
    urls = list(dict.fromkeys(public_source(url, account=False)["canonical_url"] for url in urls))
    require(2 <= len(urls) <= 10, "比较需要 2–10 个明确单视频 URL，不接受频道或全量输入。")
    providers = list(dict.fromkeys(providers or ["yt-dlp", "opencli"]))
    require(bool(providers) and all(p in PROVIDERS for p in providers), "采集来源不支持。")
    require(math.isfinite(max_cost) and max_cost >= 0, "费用上限须为有限非负数。")
    require(bool(re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]+)*", language)), "需要明确的字幕语言。")
    with store.guard():
        if identity_id:
            report, _ = identity.load(store, identity_id)
            known = {identity.key(s["item"]["source"]["canonical_url"]) for s in report["samples"]}
            require(all(identity.key(url) in known for url in urls), "样本未在身份报告中绑定到所选账号。")
        run = {"version": 1, "id": uuid4().hex, "workspace": str(store.root), "created_at": now(),
               "status": "planned", "urls": urls, "language": language, "max_cost": max_cost,
               "identity_id": identity_id, "pair_reason": pair_reason.strip(), "rows": []}
        for provider in providers:
            for url in urls:
                row = {"id": str(len(run["rows"]) + 1), "url": url, "provider": provider,
                       "status": "planned", "job_id": None, "attempts": [], "elapsed_seconds": 0}
                settings = _settings(store, run, row)
                try:
                    row["quote"] = preview(settings, _spec(settings, run, row, max_cost), offline=not refresh_prices)
                except SootaError as exc:
                    row["quote"] = {"error": {"code": exc.code, "message": exc.message}}
                row["quoted_at"] = now()
                run["rows"].append(row)
        _save(store, run)
    return resume(store, run["id"]) if execute_now else status(store, run["id"])


def _attempt(store: TrackingStore, run: dict, row: dict):
    require(row["provider"] in FREE or not _billing_blocks(store, run),
            "整批费用待核对；已有子任务费用冻结，未发送新的收费请求。")
    settings = _settings(store, run, row)
    total = sum((_reserved(store, run, r) for r in run["rows"]), Decimal(0))
    allowance = Decimal(str(run["max_cost"])) - total + _reserved(store, run, row)
    require(allowance >= _reserved(store, run, row), "共享预算不足，保留原任务及预留。")
    if row["job_id"] is None:
        spec = _spec(settings, run, row, float(allowance))
        job = create_job(settings, spec)
        row["job_id"] = job.id
        _save(store, run)  # 请求前绑定；崩溃后只能恢复同一任务。
        result = execute(settings, spec, job=job)
    else:
        spec = load_spec(settings, row["job_id"])
        require(spec.output == settings.output_dir and spec.provider == row["provider"] and spec.fallback is None
                and spec.wants == {"transcript"} and spec.transcript_mode == TranscriptMode.CAPTIONS_ONLY
                and len(spec.inputs) == 1 and spec.inputs[0].value == row["url"]
                and spec.language == run["language"] and not spec.prefer_youtube,
                "原采集请求已改变，不能恢复其他流程。")
        job = TaskJob.model_validate(JobStore(settings.jobs_dir).get(row["job_id"]))
        result = (result_for(settings, spec, job) if job.status == "completed"
                  else resume_task(settings, job.id, max_cost=float(allowance)))
    row["result"] = result.data
    row["status"] = "completed" if result.ok else "partial"


def resume(store: TrackingStore, run_id: str, *, max_cost: float | None = None) -> dict:
    with store.guard():
        run = _read(store, run_id)
        if max_cost is not None:
            require(math.isfinite(max_cost) and max_cost >= run["max_cost"], "上限是累计总额，不得降低或清零。")
            run["max_cost"] = max_cost
        if run.get("identity_id"):
            identity.load(store, run["identity_id"])
        if run["status"] == "completed":
            return status(store, run_id)
        run["status"] = "running"
        _save(store, run)
        for row in run["rows"]:
            if row["status"] == "completed":
                continue
            started = time.monotonic()
            row.pop("error", None)
            try:
                _attempt(store, run, row)
            except (SootaError, RuntimeError, ValueError, OSError) as exc:
                row.update(status="failed", error={"code": getattr(exc, "code", "comparison_failed"),
                                                   "message": str(redact_any(str(exc)))})
            except KeyboardInterrupt:
                row.update(status="partial", error={"code": "interrupted", "message": "使用原比较 ID 恢复。"})
                _save(store, run)
                break
            row["elapsed_seconds"] += round(time.monotonic() - started, 3)
            attempt = store.path(f"state/tracking/comparison-jobs/{run_id}/{row['id']}/attempt-{len(row['attempts']) + 1}.json")
            write_json(attempt, {"recorded_at": now(), "result": row.get("result"), "error": row.get("error")})
            row["attempts"].append(str(attempt))
            _save(store, run)
        run["status"] = "completed" if all(r["status"] == "completed" for r in run["rows"]) else "partial"
        _save(store, run)
        return status(store, run_id)
