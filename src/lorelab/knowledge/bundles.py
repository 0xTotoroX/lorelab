"""[INPUT]: 已审阅资料文稿回执，或旧 Soota v2/v3 内容包、登记产物及正文/字幕。
[OUTPUT]: 私有来源快照与可复用的本地分析输入；不修改或删除原包。
[POS]: 知识任务的非 Cubox 输入适配，复用 artifacts 校验。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from pathlib import Path

from soota.artifacts.bundle import artifact_path, load_bundle, verify_artifacts

from .workflow_sources import protected
from .workflow_state import check_file, digest, immutable, inside, read_json, require, seal


def inputs(path: Path) -> list[Path]:
    path = path.expanduser().resolve()
    values = read_json(path)
    require(
        isinstance(values, list) and values and all(isinstance(x, str) and x for x in values),
        "bundles-file 必须是非空 JSON 路径数组。",
    )
    result = []
    for value in values:
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = path.parent / candidate
        candidate = candidate.absolute()
        require(candidate.resolve() == candidate, "来源包路径不能包含符号链接或越界片段。")
        if candidate.name == "manifest.json":
            candidate = candidate.parent
        require(
            candidate.is_dir()
            or (
                candidate.is_file()
                and (candidate.name == "context-receipt.json" or candidate.suffix.lower() == ".md")
            ),
            "来源包必须是现有目录、manifest.json、context-receipt.json 或已审阅阅读稿 .md。",
        )
        if candidate not in result:
            result.append(candidate)
    return result


def identities(paths: list[Path]) -> list[str]:
    return ["bundle-" + digest(str(path).encode()) for path in paths]


def collect(job: Path, state: dict, paths: list[Path]):
    sources, mapping, by_path = [], [], {}
    for identity, folder in zip(identities(paths), paths, strict=True):
        receipt_path = None
        if folder.is_file() and (folder.name == "context-receipt.json" or folder.suffix.lower() == ".md"):
            receipt_path = folder
        elif folder.is_dir() and (folder / "context-receipt.json").is_file():
            receipt_path = folder / "context-receipt.json"
        if receipt_path is not None:
            from lorelab import workspace
            from lorelab.content.context import _find_receipt_for_note, verified_context

            folder, _, _, _ = verified_context(receipt_path)
            if receipt_path.suffix.lower() == ".md":
                found_rcpt = _find_receipt_for_note(receipt_path, workspace.resolve_workspace())
                receipt_path = found_rcpt or (folder / "context-receipt.json")
        manifest_path = inside(folder, "manifest.json")
        raw_manifest = manifest_path.read_bytes()
        require(read_json(manifest_path).get("schema_version") in {2, 3}, "知识输入只接受 Soota v2/v3 内容包。")
        bundle = load_bundle(folder)
        require(not verify_artifacts(folder, bundle), "来源包登记产物不完整或已修改。")
        artifacts = {a.path: a for a in bundle.artifacts}
        if receipt_path is not None:
            _, _, context, receipt = verified_context(receipt_path)
            context_fingerprint = digest(context.read_bytes())
        else:
            require(
                "context.md" in artifacts
                and artifacts["context.md"].verification == "hash"
                and artifacts["context.md"].sha256 == bundle.context_fingerprint,
                "来源包缺少已验证 context。",
            )
            context = artifact_path(folder, bundle, "context.md")
            context_fingerprint = bundle.context_fingerprint
        check_file(context, context_fingerprint)
        required = []
        scope = "unknown"
        if bundle.content is not None and bundle.content.has_text:
            required.append(("body.md", "body"))
            scope = bundle.content.scope
        if bundle.transcript.status.value == "ready":
            required.append(("transcript.md", "transcript"))
            scope = "excerpt" if scope == "excerpt" else "unknown"
        require(required or receipt_path is not None, "来源包没有可用正文或字幕。")
        for name, kind in required:
            require(
                name in artifacts and artifacts[name].kind == kind and artifacts[name].verification == "hash",
                "来源包缺少已验证的正文/字幕产物。",
            )
            require(artifact_path(folder, bundle, name).read_bytes().strip(), "来源正文不能为空。")
        # context 保留正文和字幕；若阅读笔记内含有受管总结折叠块，知识取材仅提取纯净阅读正文。
        raw_file = context.read_bytes()
        require(digest(raw_file) == context_fingerprint, "来源 context 在读取时已改变。")
        raw_text = raw_file.decode("utf-8", errors="ignore")
        if receipt_path is not None and "<!-- lorelab:summary:start" in raw_text:
            from lorelab.content.fidelity import strip_managed_summary

            raw = strip_managed_summary(raw_text).encode("utf-8")
        else:
            raw = raw_file
        source_path = job / "sources" / digest(raw) / "source.txt"
        immutable(source_path, raw)
        files = {str(artifact_path(folder, bundle, a.path)): a.sha256 for a in bundle.artifacts}
        files[str(manifest_path)] = digest(raw_manifest)
        if receipt_path is not None:
            files[str(receipt_path)] = digest(receipt_path.read_bytes())
            files[str(context)] = context_fingerprint
        check_file(manifest_path, files[str(manifest_path)])
        snapshot = job / "supplements" / identity
        immutable(snapshot / "manifest.json", raw_manifest)
        immutable(snapshot / "context.md", raw)
        url = bundle.source.canonical_url or bundle.source.url
        is_protected = protected({"url": url, "domain": ""}, [])
        sources.append(
            {
                "id": identity,
                "status": "ok",
                "content_status": "body_available",
                "protected": is_protected,
                "url": url,
                "title": bundle.content.title if bundle.content else bundle.source.id,
                "error": None,
                "source_sha256": digest(raw),
                "source_path": str(source_path),
                "scope": scope,
                "origin": "soota_bundle",
                "supplement": {
                    "bundle": str(folder),
                    "source": bundle.source.model_dump(mode="json"),
                    "scope": scope,
                    "files": files,
                    "snapshot": str(snapshot),
                },
            }
        )
        if not is_protected:
            if str(source_path) not in by_path:
                by_path[str(source_path)] = len(mapping)
                mapping.append({"path": str(source_path), "source_ids": []})
            mapping[by_path[str(source_path)]]["source_ids"].append(identity)
    seal(job, state, "sources.json", sources)
    seal(job, state, "source-inputs.json", {"inputs": [row["path"] for row in mapping]})
    seal(job, state, "input-map.json", mapping)
