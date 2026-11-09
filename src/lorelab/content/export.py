"""[INPUT]: 已核验的内容包及显式目的地。
[OUTPUT]: 保护人工修改的目录交付与旧导出回执。
[POS]: LoreLab 内容交付；沿用 .soota-export.json 数据兼容。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from soota.artifacts.bundle import artifact_path, bundle_folder, file_sha256, load_bundle, safe_path, verify_artifacts
from soota.artifacts.models import BundleV3
from soota.errors import InputError
from soota.storage.atomic import atomic_write

EXPORT_MANIFEST = ".soota-export.json"


def _target(bundle_path: Path, destination: Path | None, vault: Path | None, subdir: str) -> Path:
    if (destination is None) == (vault is None):
        raise InputError("导出须指定 destination 或 vault，且不能同时指定。")
    bundle = load_bundle(bundle_path)
    if vault is not None:
        if not vault.is_dir():
            raise InputError("显式指定的知识库目录不存在。")
        root = safe_path(vault, subdir)
    else:
        assert destination is not None
        root = destination
    identity = bundle.source.cache_identity
    slug = re.sub(r"[^\w.-]+", "-", bundle.source.id).strip(".-")[:60] or "item"
    platform = re.sub(r"[^\w-]+", "-", bundle.source.platform).strip("-") or "source"
    name = f"{slug}-{hashlib.sha256(identity.encode()).hexdigest()[:12]}"
    return safe_path(root, f"{platform}/{name}")


def export_bundle(
    bundle_path: Path, *, destination: Path | None = None, vault: Path | None = None, subdir: str = "Soota"
) -> Path:
    folder = bundle_folder(bundle_path)
    bundle = load_bundle(folder)
    issues = verify_artifacts(folder, bundle)
    if issues:
        raise InputError("源内容包校验失败，未导出。", details={"artifacts": issues})
    target = _target(folder, destination, vault, subdir)
    if target.resolve() == folder.resolve():
        raise InputError("导出目标与原内容包相同。")
    exported_bundle = bundle
    control_target = target
    rebased_manifest = None
    if isinstance(bundle, BundleV3):
        # 新交付副本仍保留双根契约；只在副本 manifest 中登记新的显式原件根。
        target = target.resolve()
        control_target = safe_path(target, ".lorelab")
        raw_target = safe_path(target, "raw").resolve()
        if raw_target == bundle.raw_root or control_target == folder.resolve():
            raise InputError("导出目标与源包存储根重叠。")
        exported_bundle = BundleV3.model_validate({**bundle.model_dump(), "raw_root": raw_target})
        rebased_manifest = (exported_bundle.model_dump_json(indent=2) + "\n").encode()
    record_path = safe_path(control_target, EXPORT_MANIFEST)
    previous: dict[str, Any] = {}
    if record_path.is_file():
        try:
            previous = json.loads(record_path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise InputError("导出记录损坏，未覆盖目标文件。") from exc
        if not isinstance(previous, dict) or previous.get("source_identity") != bundle.source.cache_identity:
            raise InputError("导出目录属于不同来源，未覆盖。")
    managed = previous.get("managed_sha256", {})
    if not isinstance(managed, dict):
        raise InputError("导出记录缺少受管文件校验值。")
    names = [artifact.path for artifact in bundle.artifacts] + ["manifest.json"]
    digests: dict[str, str] = {}
    conflicts: list[str] = []
    for name in names:
        source = artifact_path(folder, bundle, name)
        dest = artifact_path(control_target, exported_bundle, name)
        key = dest.relative_to(target).as_posix()
        digests[key] = (
            hashlib.sha256(rebased_manifest).hexdigest()
            if name == "manifest.json" and rebased_manifest is not None
            else file_sha256(source)
        )
        if dest.exists() and (not dest.is_file() or managed.get(key) != file_sha256(dest)):
            conflicts.append(key)
    if conflicts:
        raise InputError("导出目标存在未登记或已被人工修改的文件，未覆盖。", details={"conflicts": conflicts})
    # Preflight all collisions before writing; links remain relative because bundle layout is preserved.
    import shutil
    import tempfile

    control_target.mkdir(parents=True, exist_ok=True)
    for name in names:
        source = artifact_path(folder, bundle, name)
        dest = artifact_path(control_target, exported_bundle, name)
        key = dest.relative_to(target).as_posix()
        if dest.is_file() and file_sha256(dest) == digests[key]:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix=".soota-export-", dir=dest.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            try:
                if name == "manifest.json" and rebased_manifest is not None:
                    temporary.write(rebased_manifest)
                else:
                    with source.open("rb") as stream:
                        shutil.copyfileobj(stream, temporary)
            except BaseException:
                temporary_path.unlink(missing_ok=True)
                raise
        try:
            if file_sha256(temporary_path) != digests[key]:
                raise InputError("源文件在导出期间变化，未替换对应目标。")
            temporary_path.replace(dest)
        finally:
            temporary_path.unlink(missing_ok=True)
    record = {
        "schema_version": 1,
        "source_identity": bundle.source.cache_identity,
        "managed_sha256": {**managed, **digests},
    }
    atomic_write(record_path, json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    return control_target
