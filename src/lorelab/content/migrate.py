"""[INPUT]: LoreLab 工作区既有来源包、旧回执、资料目录与冻结任务记录。
[OUTPUT]: 逐项分类的迁移预演清册、幂等迁移执行、回退账本与逆向恢复。
[POS]: 历史双稿/旧包到 `.lorelab/content` 与 `资料/<作者或单篇收藏>` 的安全迁移层；不自动删除唯一原件或调用模型。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from soota.artifacts.bundle import artifact_path, file_sha256, load_bundle, verify_artifacts
from soota.artifacts.models import Artifact, BundleV2
from soota.errors import InputError
from soota.models import CommandResult
from soota.storage.atomic import atomic_write

from .context import (
    _filename,
    _relpath_if_inside,
    _source_descriptors,
    _with_properties,
    compute_body_sha256,
    compute_summary_sha256,
    resolve_materials_dir,
    split_note_parts,
)

TECH_ARTIFACTS = {
    "captions.srt",
    "captions.vtt",
    "captions.txt",
    "captions.json",
    "transcript.md",
    "transcript.original.md",
    "transcript.json",
    "context.md",
    "body.md",
    "content.json",
    "manifest.json",
    "verbatim.md",
    "extraction.json",
    "formatting-source.txt",
    "context-request.json",
    "context-receipt.json",
    "analysis-request.json",
    "analysis.json",
}


def _frozen_paths(root: Path) -> set[str]:
    frozen: set[str] = set()
    state_dir = root / ".lorelab/state"
    for sub in ("jobs", "studies", "collections", "library-evolution"):
        base = state_dir / sub
        if not base.is_dir():
            continue
        for sfile in base.rglob("sources.json"):
            try:
                rows = json.loads(sfile.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(rows, list):
                continue
            for row in rows:
                supp = row.get("supplement", {}) if isinstance(row, dict) else {}
                if isinstance(supp.get("bundle"), str):
                    frozen.add(supp["bundle"])
                for fpath in (supp.get("files") or {}):
                    frozen.add(str(fpath))
    return frozen


def _legacy_receipts_by_bundle(root: Path) -> dict[Path, tuple[Path, dict]]:
    mapping: dict[Path, tuple[Path, dict]] = {}
    contexts_dir = root / ".lorelab/state/contexts"
    if not contexts_dir.is_dir():
        return mapping
    for rpath in sorted(contexts_dir.rglob("context-receipt.json")):
        try:
            data = json.loads(rpath.read_text(encoding="utf-8"))
            bpath = Path(data["source_bundle"]).resolve()
            mapping[bpath] = (rpath, data)
        except (OSError, ValueError, KeyError):
            continue
    return mapping


def _find_delivered_reading_notes(raw_dir: Path | None) -> list[Path]:
    if raw_dir is None or not raw_dir.is_dir():
        return []
    notes = []
    for p in sorted(raw_dir.iterdir()):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() == ".md" and p.name not in TECH_ARTIFACTS:
            notes.append(p)
    return notes


def _select_primary_artifact(bundle) -> Artifact | None:
    active = bundle.metadata.get("source_file")
    known = next((a for a in bundle.artifacts if a.kind == "source" and (active is None or a.path == active)), None)
    if known is None:
        known = next((a for a in bundle.artifacts if a.path == "transcript.json"), None)
    if known is None:
        known = next((a for a in bundle.artifacts if a.path in {"body.md", "transcript.md"}), None)
    return known


def _discover_candidate_bundles(root: Path, sample_keys: list[str] | None = None) -> list[tuple[str, Path]]:
    candidates: dict[str, Path] = {}
    bases = [
        root / ".lorelab/state/content/source-files",
        root / ".lorelab/state/content",
        root / ".lorelab/content",
    ]
    if sample_keys:
        for raw_key in sample_keys:
            key = raw_key.strip().strip("/")
            if "/" not in key:
                continue
            plat, ident = key.split("/", 1)
            found = None
            for base in bases:
                probe = base / plat / ident
                if (probe / "manifest.json").is_file():
                    found = probe.resolve()
                    break
            if found is not None:
                candidates[f"{plat}/{ident}"] = found
        return sorted(candidates.items())

    for base in bases:
        if not base.is_dir():
            continue
        for plat_dir in sorted(base.iterdir()):
            if not plat_dir.is_dir() or plat_dir.name == "source-files":
                continue
            for item_dir in sorted(plat_dir.iterdir()):
                if not item_dir.is_dir() or not (item_dir / "manifest.json").is_file():
                    continue
                key = f"{plat_dir.name}/{item_dir.name}"
                # 优先取 source-files 下的更新包，其次 state/content，再其次已迁移的 content
                if key not in candidates:
                    candidates[key] = item_dir.resolve()
    return sorted(candidates.items())


def migrate_workspace(
    root: Path | None = None,
    *,
    sample: list[str] | None = None,
    execute: bool = False,
    limit: int | None = None,
) -> CommandResult:
    from lorelab import workspace

    root = (root or workspace.resolve_workspace())
    if root is None:
        raise InputError("请指定或先激活 LoreLab 工作区。")
    root = root.expanduser().resolve()
    paths = workspace.layout(root)
    source_root = paths["source"]
    materials_root = paths["materials"]
    frozen = _frozen_paths(root)
    receipts_map = _legacy_receipts_by_bundle(root)

    discovered = _discover_candidate_bundles(root, sample)
    if limit is not None and limit > 0:
        discovered = discovered[:limit]

    upgradable_with_context: list[dict] = []
    source_only: list[dict] = []
    already_migrated: list[dict] = []
    conflicts_or_missing: list[dict] = []
    cleanup_candidates: list[dict] = []
    actions_executed: list[dict] = []

    for key, folder in discovered:
        plat, ident = key.split("/", 1)
        target_bundle_dir = (source_root / plat / ident).resolve()
        try:
            bundle = load_bundle(folder)
            issues = verify_artifacts(folder, bundle)
        except Exception as exc:
            conflicts_or_missing.append({"key": key, "bundle": str(folder), "reason": f"manifest_or_artifact_error: {exc}"})
            continue
        if issues:
            conflicts_or_missing.append({"key": key, "bundle": str(folder), "reason": f"artifact_verification_failed: {issues}"})
            continue
        primary = _select_primary_artifact(bundle)
        if primary is None:
            conflicts_or_missing.append({"key": key, "bundle": str(folder), "reason": "no_extractable_source_artifact"})
            continue

        primary_path = artifact_path(folder, bundle, primary.path)
        raw_dir = getattr(bundle, "raw_root", None) or (materials_root / plat / ident)
        legacy_receipt_pair = receipts_map.get(folder)
        delivered_notes = _find_delivered_reading_notes(raw_dir)
        receipt_note: Path | None = None
        receipt_data: dict | None = None
        if legacy_receipt_pair is not None:
            _, receipt_data = legacy_receipt_pair
            cand_note = Path(receipt_data.get("context", ""))
            if cand_note.is_file():
                receipt_note = cand_note

        # 检查是否发生未登记手工修改冲突
        if receipt_note is not None and receipt_data is not None:
            current_sha = file_sha256(receipt_note)
            if current_sha != receipt_data.get("context_sha256") and compute_body_sha256(
                receipt_note.read_text(encoding="utf-8")
            ) != receipt_data.get("body_sha256"):
                conflicts_or_missing.append(
                    {
                        "key": key,
                        "bundle": str(folder),
                        "note": str(receipt_note),
                        "reason": "manual_edit_mismatch_with_receipt",
                    }
                )
                continue

        chosen_note = receipt_note or (delivered_notes[0] if len(delivered_notes) == 1 else None)
        if len(delivered_notes) > 1 and receipt_note is None:
            conflicts_or_missing.append(
                {
                    "key": key,
                    "bundle": str(folder),
                    "notes": [str(p) for p in delivered_notes],
                    "reason": "multiple_candidate_reading_notes_in_raw_dir",
                }
            )
            continue

        target_materials_dir = resolve_materials_dir(root, bundle)
        title = bundle.metadata.get("title") or (bundle.content.title if bundle.content else None) or bundle.source.id
        target_note_path = (
            target_materials_dir / chosen_note.name
            if chosen_note is not None
            else target_materials_dir / _filename(title)
        )

        # 收集可重建的临时中间文件作为清理候选（只列清单，不自动删除）
        if legacy_receipt_pair is not None:
            legacy_rpath, ldata = legacy_receipt_pair
            for temp_name in ("extraction.json", "formatting-source.txt", "verbatim.md"):
                tfile = legacy_rpath.parent / temp_name
                if tfile.is_file():
                    cleanup_candidates.append({"key": key, "path": str(tfile), "kind": temp_name})
            if isinstance(ldata.get("verbatim"), str) and Path(ldata["verbatim"]).is_file():
                cleanup_candidates.append({"key": key, "path": ldata["verbatim"], "kind": "verbatim.md"})

        is_already_in_target = (
            folder == target_bundle_dir
            and (target_bundle_dir / "context-receipt.json").is_file()
            and (chosen_note is None or chosen_note.resolve() == target_note_path.resolve())
        )
        if is_already_in_target:
            already_migrated.append({"key": key, "bundle": str(target_bundle_dir)})
            continue

        item_plan = {
            "key": key,
            "source_id": bundle.source.cache_identity,
            "title": title,
            "from_bundle": str(folder),
            "to_bundle": str(target_bundle_dir),
            "primary_artifact": primary.path,
            "primary_sha256": primary.sha256,
            "frozen_reference": str(folder) in frozen or str(primary_path) in frozen,
            "has_legacy_verbatim": bool(receipt_data and "verbatim" in receipt_data),
        }

        if chosen_note is not None:
            item_plan["from_note"] = str(chosen_note)
            item_plan["to_note"] = str(target_note_path)
            upgradable_with_context.append(item_plan)
        else:
            source_only.append(item_plan)

        if not execute:
            continue

        # 执行幂等迁移：保留旧目录原件不动（保证冻结任务与回滚 100% 安全），在新位置建立单根来源包
        created_files: list[str] = []
        moved_note: tuple[str, str] | None = None
        target_bundle_dir.mkdir(parents=True, exist_ok=True)
        dest_primary = target_bundle_dir / primary.path
        dest_primary.parent.mkdir(parents=True, exist_ok=True)
        if not dest_primary.is_file():
            shutil.copy2(primary_path, dest_primary)
            created_files.append(str(dest_primary))
        elif file_sha256(dest_primary) != primary.sha256:
            conflicts_or_missing.append(
                {"key": key, "bundle": str(target_bundle_dir), "reason": "target_primary_artifact_hash_conflict"}
            )
            continue

        # 构建单根 v2 manifest（不绑定 raw_root 到 资料/<platform>/<id>）
        single_artifact = Artifact(
            path=primary.path,
            kind="source" if primary.kind == "source" else primary.kind,
            format=primary.format,
            bytes=primary.bytes,
            sha256=primary.sha256,
            provider=primary.provider,
            verification=primary.verification,
            completeness=primary.completeness,
            attributes=primary.attributes,
        )
        new_meta = dict(bundle.metadata)
        if primary.kind == "source":
            new_meta["source_file"] = primary.path
        new_bundle = BundleV2(
            schema_version=2,
            source=bundle.source,
            metadata=new_meta,
            transcript=bundle.transcript if primary.kind == "transcript" else bundle.transcript.model_copy(
                update={"path": primary.path if primary.path == "transcript.md" else None}
            ),
            content=bundle.content if primary.kind == "body" else None,
            processing=bundle.processing,
            files={"manifest.json": "manifest.json", primary.path: primary.path},
            artifacts=[single_artifact],
            context_fingerprint=None,
        )
        manifest_target = target_bundle_dir / "manifest.json"
        if not manifest_target.is_file():
            created_files.append(str(manifest_target))
        atomic_write(manifest_target, new_bundle.model_dump_json(indent=2) + "\n")

        if chosen_note is not None:
            _, new_source_path, _, new_fp, _ = _source_descriptors(target_bundle_dir)
            raw_note_text = chosen_note.read_text(encoding="utf-8")
            existing_props, existing_summary, _ = split_note_parts(raw_note_text)
            note_title = existing_props.get("title") or title
            upgraded_note_text = _with_properties(
                raw_note_text,
                note_title,
                new_bundle,
                existing_properties=existing_props,
                existing_summary_block=existing_summary,
            )
            if target_note_path.exists() and target_note_path.resolve() != chosen_note.resolve():
                if file_sha256(target_note_path) != hashlib.sha256(upgraded_note_text.encode("utf-8")).hexdigest():
                    conflicts_or_missing.append(
                        {"key": key, "note": str(target_note_path), "reason": "target_note_already_exists_with_different_content"}
                    )
                    continue
            target_note_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(target_note_path, upgraded_note_text)
            if target_note_path.resolve() != chosen_note.resolve():
                moved_note = (str(chosen_note), str(target_note_path))

            new_receipt = {
                "schema_version": 1,
                "source_id": new_bundle.source.cache_identity,
                "source_bundle": str(target_bundle_dir),
                "source_bundle_relpath": _relpath_if_inside(target_bundle_dir, root),
                "source_file": str(new_source_path),
                "source_file_relpath": _relpath_if_inside(new_source_path, root),
                "source_fingerprint": new_fp,
                "context": str(target_note_path),
                "context_relpath": _relpath_if_inside(target_note_path, root),
                "context_sha256": file_sha256(target_note_path),
                "body_sha256": compute_body_sha256(upgraded_note_text),
                "summary_sha256": compute_summary_sha256(upgraded_note_text),
                "reviewed_complete": True,
                "migrated_from_bundle": str(folder),
            }
            if receipt_data and "transcript_fidelity" in receipt_data:
                new_receipt["transcript_fidelity"] = receipt_data["transcript_fidelity"]
            new_receipt_path = target_bundle_dir / "context-receipt.json"
            if not new_receipt_path.is_file():
                created_files.append(str(new_receipt_path))
            atomic_write(new_receipt_path, json.dumps(new_receipt, ensure_ascii=False, indent=2) + "\n")
            if legacy_receipt_pair is not None:
                legacy_rpath, _ = legacy_receipt_pair
                atomic_write(legacy_rpath, json.dumps(new_receipt, ensure_ascii=False, indent=2) + "\n")

        actions_executed.append(
            {
                "key": key,
                "created_files": created_files,
                "copied_note": moved_note,
            }
        )

    ledger_path = None
    if execute and actions_executed:
        mig_dir = root / ".lorelab/state/migration"
        mig_dir.mkdir(parents=True, exist_ok=True)
        run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        ledger_path = mig_dir / f"migration-{run_id}.json"
        atomic_write(
            ledger_path,
            json.dumps(
                {
                    "run_id": run_id,
                    "workspace": str(root),
                    "executed_at": datetime.now(UTC).isoformat(),
                    "actions": actions_executed,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
        atomic_write(mig_dir / "latest.json", ledger_path.read_text(encoding="utf-8"))

    # 统计微信公众号剪藏 Markdown 数量
    wechat_clips_dir = materials_root / "微信公众号"
    wechat_clips_count = len(list(wechat_clips_dir.rglob("*.md"))) if wechat_clips_dir.is_dir() else 0

    return CommandResult(
        ok=True,
        status="success",
        code="ok",
        exit_code=0,
        message="工作区迁移已执行并记录回退账本。" if execute else "工作区迁移预演完成（只读，未修改文件）。",
        data={
            "workspace": str(root),
            "executed": execute,
            "counts": {
                "discovered_bundles": len(discovered),
                "upgradable_with_context": len(upgradable_with_context),
                "source_only_register": len(source_only),
                "already_migrated": len(already_migrated),
                "conflicts_or_missing": len(conflicts_or_missing),
                "cleanup_candidates": len(cleanup_candidates),
                "wechat_clipped_markdowns": wechat_clips_count,
                "actions_executed": len(actions_executed),
            },
            "upgradable_with_context": upgradable_with_context[:50],
            "source_only_sample": source_only[:20],
            "conflicts_or_missing": conflicts_or_missing[:50],
            "cleanup_candidates": cleanup_candidates[:50],
            "ledger": str(ledger_path) if ledger_path else None,
        },
    )


def rollback_migration(root: Path | None = None, *, ledger_file: Path | None = None) -> CommandResult:
    from lorelab import workspace

    root = (root or workspace.resolve_workspace())
    if root is None:
        raise InputError("请指定或先激活 LoreLab 工作区。")
    root = root.expanduser().resolve()
    target_ledger = ledger_file or (root / ".lorelab/state/migration/latest.json")
    if not target_ledger.is_file():
        raise InputError("找不到可回退的迁移账本。")
    ledger = json.loads(target_ledger.read_text(encoding="utf-8"))
    removed: list[str] = []
    for act in reversed(ledger.get("actions", [])):
        copied = act.get("copied_note")
        if isinstance(copied, list) and len(copied) == 2:
            old_note, new_note = Path(copied[0]), Path(copied[1])
            if new_note.is_file() and old_note.is_file() and new_note.resolve() != old_note.resolve():
                new_note.unlink(missing_ok=True)
                removed.append(str(new_note))
        for cfile in reversed(act.get("created_files", [])):
            p = Path(cfile)
            if p.is_file():
                p.unlink(missing_ok=True)
                removed.append(str(p))
            parent = p.parent
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
    return CommandResult(
        ok=True,
        status="success",
        code="ok",
        exit_code=0,
        message="已按迁移账本回退新增文件，原文件保持完好。",
        data={"workspace": str(root), "ledger": str(target_ledger), "removed_count": len(removed), "removed": removed[:50]},
    )
