"""[INPUT]: LoreLab 工作区既有来源包、旧回执、微信公众号剪藏、资料目录与冻结任务记录。
[OUTPUT]: 只读核验回执的迁移预演清册、写前事务账本、幂等迁移执行与带指纹/边界检查的逆向回退。
[POS]: 历史双稿/旧包/公众号剪藏到 `.lorelab/content` 与 `资料/<作者或单篇收藏>` 的安全迁移层；不覆写旧回执、不伪造审阅状态、不自动删原件。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from soota.artifacts.bundle import artifact_path, file_sha256, load_bundle, verify_artifacts
from soota.artifacts.models import Artifact, BundleV2
from soota.errors import InputError, SootaError
from soota.models import CommandResult, MediaItem, SourceRef
from soota.routing import recognize
from soota.storage.atomic import atomic_write
from soota.tasks.state import _bundle_lock

from .context import (
    _relpath_if_inside,
    _safe_segment,
    _with_properties,
    compute_body_sha256,
    compute_summary_sha256,
    resolve_materials_dir,
    split_note_parts,
    verified_context,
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


def _check_inside_workspace(root: Path, target: Path) -> None:
    from lorelab import workspace

    workspace._no_links(root, target)
    if target.is_symlink() or not target.resolve().is_relative_to(root.resolve()):
        raise InputError(f"路径越出工作区边界或包含符号链接：{target}")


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


def _find_non_tech_markdowns(raw_dir: Path | None) -> list[Path]:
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
            if not plat_dir.is_dir() or plat_dir.name in {"source-files", "wechat_clip"}:
                continue
            for item_dir in sorted(plat_dir.iterdir()):
                if not item_dir.is_dir() or not (item_dir / "manifest.json").is_file():
                    continue
                key = f"{plat_dir.name}/{item_dir.name}"
                if key not in candidates:
                    candidates[key] = item_dir.resolve()
    return sorted(candidates.items())


def _is_target_bundle_synced(
    target_bundle_dir: Path,
    expected_cache_identity: str,
    expected_primary_path: str,
    expected_primary_sha256: str,
    *,
    root: Path | None = None,
    require_receipt: bool = False,
    expected_note_path: Path | None = None,
    expected_body_sha256: str | None = None,
) -> bool:
    if not (target_bundle_dir / "manifest.json").is_file():
        return False
    try:
        t_bundle = load_bundle(target_bundle_dir)
        if verify_artifacts(target_bundle_dir, t_bundle):
            return False
    except (OSError, ValueError, KeyError, TypeError, SootaError):
        return False
    if t_bundle.source.cache_identity != expected_cache_identity:
        return False
    t_primary = _select_primary_artifact(t_bundle)
    if t_primary is None or t_primary.path != expected_primary_path or t_primary.sha256 != expected_primary_sha256:
        return False
    if require_receipt:
        rcpt_file = target_bundle_dir / "context-receipt.json"
        if not rcpt_file.is_file() or expected_note_path is None or not expected_note_path.is_file():
            return False
        try:
            _, _, v_note, v_rcpt = verified_context(rcpt_file, root=root, repair=False)
        except (OSError, ValueError, SootaError):
            return False
        if v_note.resolve() != expected_note_path.resolve():
            return False
        if expected_body_sha256 and v_rcpt.get("body_sha256") != expected_body_sha256:
            return False
    return True


def _inventory_wechat_clips(
    root: Path,
    materials_root: Path,
    source_root: Path,
    sample_keys: list[str] | None,
) -> tuple[list[dict], list[dict], list[dict]]:
    """逐篇盘点 资料/微信公众号/ 下的剪藏 Markdown：校验属性与正文，登记到 .lorelab/content/wechat_clip/<id>，不伪造审阅回执。"""
    clips_dir = materials_root / "微信公众号"
    to_register: list[dict] = []
    already_synced: list[dict] = []
    clip_conflicts: list[dict] = []
    if not clips_dir.is_dir():
        return to_register, already_synced, clip_conflicts
    if sample_keys and not any(k.startswith("wechat_clip/") for k in sample_keys):
        return to_register, already_synced, clip_conflicts

    seen_ids: dict[str, str] = {}
    for md in sorted(clips_dir.rglob("*.md")):
        rel = str(md.relative_to(root))
        if md.is_symlink():
            clip_conflicts.append({"path": rel, "reason": "symlink_not_allowed"})
            continue
        try:
            raw_bytes = md.read_bytes()
            raw_text = raw_bytes.decode("utf-8")
            props, _, pure_body = split_note_parts(raw_text)
        except (OSError, ValueError, InputError) as exc:
            clip_conflicts.append({"path": rel, "reason": f"invalid_markdown_or_frontmatter: {exc}"})
            continue
        if not pure_body.strip():
            clip_conflicts.append({"path": rel, "reason": "empty_clip_body"})
            continue
        title = str(props.get("title") or md.stem).strip()
        url = str(props.get("url") or "").strip()
        author = str(props.get("author") or md.parent.name).strip()
        cubox_id = str(props.get("cubox_id") or "").strip()
        raw_sha = hashlib.sha256(raw_bytes).hexdigest()

        source_ref: SourceRef | None = None
        if url:
            try:
                rec = recognize(url)
                ident = _safe_segment(f"{rec.id}-{cubox_id}" if cubox_id and rec.id == "s" else rec.id, label="剪藏ID")
                source_ref = SourceRef(
                    platform="wechat_mp",
                    kind="article",
                    id=ident,
                    url=url,
                    canonical_url=rec.canonical_url or url,
                )
            except (SootaError, InputError, ValueError):
                pass
        if source_ref is None:
            fallback_id = f"cubox-{cubox_id}" if cubox_id else f"clip-{hashlib.sha256(rel.encode('utf-8')).hexdigest()[:16]}"
            fallback_id = _safe_segment(fallback_id, label="剪藏ID")
            fallback_url = url or md.as_uri()
            source_ref = SourceRef(
                platform="wechat_mp",
                kind="article",
                id=fallback_id,
                url=fallback_url,
                canonical_url=fallback_url,
            )

        key = f"wechat_clip/{source_ref.id}"
        if sample_keys and key not in sample_keys and "wechat_clip/*" not in sample_keys:
            continue
        if source_ref.id in seen_ids and seen_ids[source_ref.id] != rel:
            clip_conflicts.append(
                {"key": key, "path": rel, "other_path": seen_ids[source_ref.id], "reason": "duplicate_clip_source_id"}
            )
            continue
        seen_ids[source_ref.id] = rel

        target_bundle_dir = (source_root / "wechat_clip" / source_ref.id).resolve()
        if _is_target_bundle_synced(
            target_bundle_dir,
            source_ref.cache_identity,
            "source.md",
            raw_sha,
            root=root,
            require_receipt=False,
        ):
            already_synced.append({"key": key, "path": rel, "bundle": str(target_bundle_dir)})
            continue
        dest_md = target_bundle_dir / "source.md"
        if dest_md.exists() and (not dest_md.is_file() or file_sha256(dest_md) != raw_sha):
            clip_conflicts.append(
                {
                    "key": key,
                    "path": rel,
                    "bundle": str(target_bundle_dir),
                    "reason": "target_clip_source_md_hash_conflict",
                }
            )
            continue

        to_register.append(
            {
                "key": key,
                "path": rel,
                "abs_path": str(md.resolve()),
                "title": title,
                "author": author,
                "url": source_ref.canonical_url,
                "cubox_id": cubox_id or None,
                "sha256": raw_sha,
                "bytes": len(raw_bytes),
                "source_ref": source_ref.model_dump(mode="json"),
                "to_bundle": str(target_bundle_dir),
            }
        )
    return to_register, already_synced, clip_conflicts


def migrate_workspace(
    root: Path | None = None,
    *,
    sample: list[str] | None = None,
    execute: bool = False,
    limit: int | None = None,
) -> CommandResult:
    from lorelab import workspace

    root = root or workspace.resolve_workspace()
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
    planned_bundle_ops: list[dict] = []

    for key, folder in discovered:
        try:
            plat, ident = key.split("/", 1)
            target_bundle_dir = (source_root / plat / ident).resolve()
            _check_inside_workspace(root, target_bundle_dir)
            try:
                bundle = load_bundle(folder)
                issues = verify_artifacts(folder, bundle)
            except (OSError, ValueError, KeyError, TypeError, SootaError) as exc:
                conflicts_or_missing.append(
                    {"key": key, "bundle": str(folder), "reason": f"manifest_or_artifact_error: {exc}"}
                )
                continue
            if issues:
                conflicts_or_missing.append(
                    {"key": key, "bundle": str(folder), "reason": f"artifact_verification_failed: {issues}"}
                )
                continue
            primary = _select_primary_artifact(bundle)
            if primary is None:
                conflicts_or_missing.append(
                    {"key": key, "bundle": str(folder), "reason": "no_extractable_source_artifact"}
                )
                continue

            primary_path = artifact_path(folder, bundle, primary.path)
            raw_dir = getattr(bundle, "raw_root", None) or (materials_root / plat / ident)
            legacy_receipt_pair = receipts_map.get(folder)
            non_tech_mds = _find_non_tech_markdowns(raw_dir)
            receipt_note: Path | None = None
            receipt_data: dict | None = None
            if legacy_receipt_pair is not None:
                _, receipt_data = legacy_receipt_pair
                cand_note = Path(receipt_data.get("context", ""))
                if cand_note.is_file() and receipt_data.get("reviewed_complete") is True:
                    receipt_note = cand_note

            # 若旧回执指向的阅读稿已被人工修改，且与回执不一致，登记冲突并拒绝覆盖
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

            # 严格禁止将未登记回执的单个 .md 自动签发 reviewed_complete=true！
            unregistered_mds = [
                p for p in non_tech_mds if receipt_note is None or p.resolve() != receipt_note.resolve()
            ]
            if unregistered_mds:
                conflicts_or_missing.append(
                    {
                        "key": key,
                        "bundle": str(folder),
                        "notes": [str(p) for p in unregistered_mds],
                        "reason": "unregistered_markdown_in_raw_dir_without_verified_receipt",
                    }
                )
                continue

            chosen_note = receipt_note
            title = (
                bundle.metadata.get("title") or (bundle.content.title if bundle.content else None) or bundle.source.id
            )
            target_note_path: Path | None = None
            if chosen_note is not None:
                target_materials_dir = resolve_materials_dir(root, bundle)
                target_note_path = target_materials_dir / chosen_note.name
                _check_inside_workspace(root, target_note_path)

            # 收集可重建的临时中间文件作为清理候选（只列清单，不自动删除）
            if legacy_receipt_pair is not None:
                legacy_rpath, ldata = legacy_receipt_pair
                for temp_name in ("extraction.json", "formatting-source.txt", "verbatim.md"):
                    tfile = legacy_rpath.parent / temp_name
                    if tfile.is_file():
                        cleanup_candidates.append({"key": key, "path": str(tfile), "kind": temp_name})
                if isinstance(ldata.get("verbatim"), str) and Path(ldata["verbatim"]).is_file():
                    vpath = str(Path(ldata["verbatim"]))
                    if not any(c["path"] == vpath for c in cleanup_candidates):
                        cleanup_candidates.append({"key": key, "path": vpath, "kind": "verbatim.md"})

            expected_body_sha = (
                compute_body_sha256(chosen_note.read_text(encoding="utf-8")) if chosen_note is not None else None
            )
            if _is_target_bundle_synced(
                target_bundle_dir,
                bundle.source.cache_identity,
                primary.path,
                primary.sha256,
                root=root,
                require_receipt=chosen_note is not None,
                expected_note_path=target_note_path,
                expected_body_sha256=expected_body_sha,
            ):
                already_migrated.append(
                    {
                        "key": key,
                        "bundle": str(target_bundle_dir),
                        "note": str(target_note_path) if target_note_path is not None else None,
                    }
                )
                continue

            # 预检目标文件冲突
            dest_primary = target_bundle_dir / primary.path
            _check_inside_workspace(root, dest_primary)
            if dest_primary.is_file() and file_sha256(dest_primary) != primary.sha256:
                conflicts_or_missing.append(
                    {"key": key, "bundle": str(target_bundle_dir), "reason": "target_primary_artifact_hash_conflict"}
                )
                continue

            upgraded_note_text: str | None = None
            if chosen_note is not None and target_note_path is not None:
                raw_note_text = chosen_note.read_text(encoding="utf-8")
                existing_props, existing_summary, _ = split_note_parts(raw_note_text)
                note_title = existing_props.get("title") or title
                upgraded_note_text = _with_properties(
                    raw_note_text,
                    note_title,
                    bundle,
                    existing_properties=existing_props,
                    existing_summary_block=existing_summary,
                )
                if target_note_path.exists() and target_note_path.resolve() != chosen_note.resolve():
                    expected_new_sha = hashlib.sha256(upgraded_note_text.encode("utf-8")).hexdigest()
                    if file_sha256(target_note_path) != expected_new_sha:
                        conflicts_or_missing.append(
                            {
                                "key": key,
                                "note": str(target_note_path),
                                "reason": "target_note_already_exists_with_different_content",
                            }
                        )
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
            if chosen_note is not None and target_note_path is not None:
                item_plan["from_note"] = str(chosen_note)
                item_plan["to_note"] = str(target_note_path)
                upgradable_with_context.append(item_plan)
            else:
                source_only.append(item_plan)

            planned_bundle_ops.append(
                {
                    "plan": item_plan,
                    "bundle": bundle,
                    "primary": primary,
                    "primary_path": primary_path,
                    "target_bundle_dir": target_bundle_dir,
                    "chosen_note": chosen_note,
                    "target_note_path": target_note_path,
                    "upgraded_note_text": upgraded_note_text,
                    "receipt_data": receipt_data,
                }
            )
        except (OSError, ValueError, KeyError, TypeError, SootaError) as exc:
            conflicts_or_missing.append({"key": key, "bundle": str(folder), "reason": f"unexpected_item_error: {exc}"})
            continue

    # 盘点 资料/微信公众号/ 剪藏 Markdown
    clips_to_register, clips_synced, clip_conflicts = _inventory_wechat_clips(
        root, materials_root, source_root, sample
    )
    if limit is not None and limit > 0:
        clips_to_register = clips_to_register[: max(0, limit - len(planned_bundle_ops))]
    already_migrated.extend(clips_synced)
    conflicts_or_missing.extend(clip_conflicts)

    actions_executed: list[dict] = []
    ledger_path: Path | None = None

    if execute and (planned_bundle_ops or clips_to_register):
        mig_dir = root / ".lorelab/state/migration"
        mig_dir.mkdir(parents=True, exist_ok=True)
        with _bundle_lock(mig_dir):
            run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex[:8]
            ledger_path = mig_dir / f"migration-{run_id}.json"

            # 写前事务清单（pre-write journal）：每项动盘前预先登记 before_sha256 与 expected_after_sha256
            journal = {
                "run_id": run_id,
                "status": "in_progress",
                "workspace": str(root),
                "started_at": datetime.now(UTC).isoformat(),
                "planned_bundles": [op["plan"] for op in planned_bundle_ops],
                "planned_wechat_clips": clips_to_register,
                "actions": actions_executed,
            }

            def _flush_journal():
                payload = json.dumps(journal, ensure_ascii=False, indent=2) + "\n"
                atomic_write(ledger_path, payload)
                atomic_write(mig_dir / "latest.json", payload)

            _flush_journal()

            for op in planned_bundle_ops:
                item_plan = op["plan"]
                bundle = op["bundle"]
                primary = op["primary"]
                primary_path = op["primary_path"]
                target_bundle_dir = op["target_bundle_dir"]
                chosen_note = op["chosen_note"]
                target_note_path = op["target_note_path"]
                upgraded_note_text = op["upgraded_note_text"]
                receipt_data = op["receipt_data"]

                dest_primary = target_bundle_dir / primary.path
                manifest_target = target_bundle_dir / "manifest.json"
                new_receipt_path = target_bundle_dir / "context-receipt.json"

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
                    transcript=bundle.transcript
                    if primary.kind == "transcript"
                    else bundle.transcript.model_copy(
                        update={"path": primary.path if primary.path == "transcript.md" else None}
                    ),
                    content=bundle.content if primary.kind == "body" else None,
                    processing=bundle.processing,
                    files={"manifest.json": "manifest.json", primary.path: primary.path},
                    artifacts=[single_artifact],
                    context_fingerprint=None,
                )
                manifest_text = new_bundle.model_dump_json(indent=2) + "\n"
                expected_manifest_sha = hashlib.sha256(manifest_text.encode("utf-8")).hexdigest()

                planned_writes: list[tuple[Path, str, str | None]] = [
                    (dest_primary, primary.sha256, None),
                    (manifest_target, expected_manifest_sha, manifest_text),
                ]

                if chosen_note is not None and target_note_path is not None and upgraded_note_text is not None:
                    expected_note_sha = hashlib.sha256(upgraded_note_text.encode("utf-8")).hexdigest()
                    format_val = single_artifact.attributes.get("source_format", single_artifact.format)
                    if single_artifact.path == "transcript.json":
                        format_val = "soota-segments-document"
                    elif single_artifact.path == "transcript.md":
                        format_val = "soota-transcript-markdown"
                    clean_meta = {k: v for k, v in new_bundle.metadata.items() if k != "task"}
                    stable_desc = {
                        "source": new_bundle.source.model_dump(mode="json"),
                        "metadata": clean_meta,
                        "path": single_artifact.path,
                        "sha256": single_artifact.sha256,
                        "format": format_val,
                        "attributes": single_artifact.attributes,
                    }
                    new_fp = hashlib.sha256(
                        json.dumps(stable_desc, ensure_ascii=False, sort_keys=True).encode("utf-8")
                    ).hexdigest()
                    new_receipt = {
                        "schema_version": 1,
                        "source_id": new_bundle.source.cache_identity,
                        "source_bundle": str(target_bundle_dir),
                        "source_bundle_relpath": _relpath_if_inside(target_bundle_dir, root),
                        "source_file": str(dest_primary),
                        "source_file_relpath": _relpath_if_inside(dest_primary, root),
                        "source_fingerprint": new_fp,
                        "context": str(target_note_path),
                        "context_relpath": _relpath_if_inside(target_note_path, root),
                        "context_sha256": expected_note_sha,
                        "body_sha256": compute_body_sha256(upgraded_note_text),
                        "summary_sha256": compute_summary_sha256(upgraded_note_text),
                        "reviewed_complete": True,
                        "migrated_from_bundle": item_plan["from_bundle"],
                    }
                    if receipt_data and "transcript_fidelity" in receipt_data:
                        new_receipt["transcript_fidelity"] = receipt_data["transcript_fidelity"]
                    receipt_text = json.dumps(new_receipt, ensure_ascii=False, indent=2) + "\n"
                    expected_rcpt_sha = hashlib.sha256(receipt_text.encode("utf-8")).hexdigest()
                    planned_writes.append((target_note_path, expected_note_sha, upgraded_note_text))
                    planned_writes.append((new_receipt_path, expected_rcpt_sha, receipt_text))

                file_records: list[dict] = []
                for tpath, exp_sha, _ in planned_writes:
                    existed = tpath.is_file()
                    before_sha = file_sha256(tpath) if existed else None
                    file_records.append(
                        {
                            "path": str(tpath),
                            "existed_before": existed,
                            "before_sha256": before_sha,
                            "before_b64": base64.b64encode(tpath.read_bytes()).decode("ascii") if existed else None,
                            "expected_after_sha256": exp_sha,
                            "after_sha256": before_sha,
                        }
                    )
                act_entry = {"key": item_plan["key"], "status": "writing", "files": file_records}
                actions_executed.append(act_entry)
                _flush_journal()

                for idx_w, (tpath, _, text_payload) in enumerate(planned_writes):
                    tpath.parent.mkdir(parents=True, exist_ok=True)
                    if text_payload is None:
                        if not tpath.is_file():
                            shutil.copy2(primary_path, tpath)
                    else:
                        atomic_write(tpath, text_payload)
                    file_records[idx_w]["after_sha256"] = file_sha256(tpath)

                act_entry["status"] = "completed"
                _flush_journal()

            for clip in clips_to_register:
                target_bundle_dir = Path(clip["to_bundle"])
                _check_inside_workspace(root, target_bundle_dir)
                src_md = Path(clip["abs_path"])
                dest_md = target_bundle_dir / "source.md"
                manifest_target = target_bundle_dir / "manifest.json"
                if dest_md.exists() and (not dest_md.is_file() or file_sha256(dest_md) != clip["sha256"]):
                    conflicts_or_missing.append(
                        {
                            "key": clip["key"],
                            "path": clip["path"],
                            "bundle": str(target_bundle_dir),
                            "reason": "target_clip_source_md_hash_conflict",
                        }
                    )
                    continue
                sref = SourceRef.model_validate(clip["source_ref"])
                item = MediaItem(
                    source=sref,
                    title=clip["title"],
                    creator=clip["author"],
                    provenance={
                        "provider": "cubox_clip",
                        "cubox_id": clip["cubox_id"],
                        "original_relpath": clip["path"],
                    },
                )
                clip_artifact = Artifact(
                    path="source.md",
                    kind="source",
                    format="md",
                    bytes=clip["bytes"],
                    sha256=clip["sha256"],
                    provider="local",
                    verification="hash",
                    completeness="unknown",
                    attributes={"source_format": "md", "source_type": "wechat_clipped_markdown"},
                )
                clip_bundle = BundleV2(
                    schema_version=2,
                    source=sref,
                    metadata={
                        "title": clip["title"],
                        "creator": clip["author"],
                        "source_file": "source.md",
                        "provenance": item.provenance,
                    },
                    files={"manifest.json": "manifest.json", "source.md": "source.md"},
                    artifacts=[clip_artifact],
                )
                clip_manifest_text = clip_bundle.model_dump_json(indent=2) + "\n"
                expected_clip_manifest_sha = hashlib.sha256(clip_manifest_text.encode("utf-8")).hexdigest()
                file_records = []
                for tpath, exp_sha in ((dest_md, clip["sha256"]), (manifest_target, expected_clip_manifest_sha)):
                    existed = tpath.is_file()
                    before_sha = file_sha256(tpath) if existed else None
                    file_records.append(
                        {
                            "path": str(tpath),
                            "existed_before": existed,
                            "before_sha256": before_sha,
                            "before_b64": base64.b64encode(tpath.read_bytes()).decode("ascii") if existed else None,
                            "expected_after_sha256": exp_sha,
                            "after_sha256": before_sha,
                        }
                    )
                act_entry = {"key": clip["key"], "status": "writing", "files": file_records}
                actions_executed.append(act_entry)
                _flush_journal()

                target_bundle_dir.mkdir(parents=True, exist_ok=True)
                if not dest_md.is_file():
                    shutil.copy2(src_md, dest_md)
                file_records[0]["after_sha256"] = file_sha256(dest_md)
                atomic_write(manifest_target, clip_manifest_text)
                file_records[1]["after_sha256"] = file_sha256(manifest_target)
                act_entry["status"] = "completed"
                _flush_journal()

            journal["status"] = "completed"
            journal["completed_at"] = datetime.now(UTC).isoformat()
            _flush_journal()

    return CommandResult(
        ok=True,
        status="success",
        code="ok",
        exit_code=0,
        message="工作区迁移已执行并记录完整事务账本。" if execute else "工作区迁移预演完成（只读，未修改文件）。",
        data={
            "workspace": str(root),
            "executed": execute,
            "counts": {
                "discovered_bundles": len(discovered),
                "upgradable_with_context": len(upgradable_with_context),
                "source_only_register": len(source_only),
                "wechat_clipped_to_register": len(clips_to_register),
                "already_migrated": len(already_migrated),
                "conflicts_or_missing": len(conflicts_or_missing),
                "cleanup_candidates": len(cleanup_candidates),
                "actions_executed": len(actions_executed),
            },
            "upgradable_with_context": upgradable_with_context[:50],
            "source_only_sample": source_only[:20],
            "wechat_clipped_sample": clips_to_register[:20],
            "conflicts_or_missing": conflicts_or_missing[:50],
            "cleanup_candidates": cleanup_candidates[:50],
            "ledger": str(ledger_path) if ledger_path else None,
        },
    )


def rollback_migration(root: Path | None = None, *, ledger_file: Path | None = None) -> CommandResult:
    from lorelab import workspace

    root = root or workspace.resolve_workspace()
    if root is None:
        raise InputError("请指定或先激活 LoreLab 工作区。")
    root = root.expanduser().resolve()
    mig_dir = root / ".lorelab/state/migration"
    mig_dir.mkdir(parents=True, exist_ok=True)
    with _bundle_lock(mig_dir):
        target_ledger = (ledger_file or (mig_dir / "latest.json")).expanduser().resolve()
        _check_inside_workspace(root, target_ledger)
        if not target_ledger.is_file():
            raise InputError("找不到可回退的迁移账本。")
        ledger = json.loads(target_ledger.read_text(encoding="utf-8"))
        if ledger.get("workspace") and Path(ledger["workspace"]).resolve() != root:
            raise InputError("迁移账本不属于当前工作区，拒绝跨库回退。")

        # 第一步：全量预检（无论 status 是 completed 还是 writing，只接受迁移前或预期新摘要，未知人工改动一律拒绝删除/覆盖）
        all_records: list[dict] = []
        for act in reversed(ledger.get("actions", [])):
            for rec in reversed(act.get("files", [])):
                p = Path(rec["path"])
                _check_inside_workspace(root, p)
                if p.exists():
                    if not p.is_file():
                        raise InputError(f"回退目标不是普通文件：{p}")
                    current_sha = file_sha256(p)
                    allowed_shas = {
                        sha
                        for sha in (
                            rec.get("before_sha256"),
                            rec.get("expected_after_sha256"),
                            rec.get("after_sha256"),
                        )
                        if isinstance(sha, str) and sha
                    }
                    if not allowed_shas or current_sha not in allowed_shas:
                        raise InputError(
                            f"迁移后文件已被人工修改（指纹既非迁移前也非预期迁移值），拒绝回退删除或覆盖：{p}"
                        )
                all_records.append(rec)

        # 第二步：预检全部通过后，按逆序恢复原字节或移除新增文件
        restored_or_removed: list[str] = []
        for rec in all_records:
            p = Path(rec["path"])
            if rec.get("existed_before") and isinstance(rec.get("before_b64"), str):
                raw_before = base64.b64decode(rec["before_b64"].encode("ascii"))
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(raw_before)
                restored_or_removed.append(f"restored:{p}")
            else:
                if p.is_file():
                    p.unlink(missing_ok=True)
                    restored_or_removed.append(f"removed:{p}")
                parent = p.parent
                while parent != root and parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
                    parent = parent.parent

    return CommandResult(
        ok=True,
        status="success",
        code="ok",
        exit_code=0,
        message="已通过边界与指纹预检，按迁移账本完整回退。",
        data={
            "workspace": str(root),
            "ledger": str(target_ledger),
            "removed_count": len(restored_or_removed),
            "changes": restored_or_removed[:50],
        },
    )
