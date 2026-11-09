"""知识输入对双根包保持只读，并冻结实际原件绝对路径。"""

import json

import pytest
from soota.artifacts.bundle import content_from_markdown, write_bundle
from soota.models import MediaItem
from soota.routing import recognize

from lorelab.knowledge import bundles
from lorelab.knowledge.workflow_state import WorkflowError, unseal


def source(tmp_path):
    control, raw = tmp_path / ".lorelab" / "package", tmp_path / "raw"
    item = MediaItem(source=recognize("https://www.youtube.com/watch?v=Example0001"))
    content = content_from_markdown(item.source, "Original fact.\n\nConditions.", scope="full")
    bundle = write_bundle(control, item, content=content, raw_root=raw)
    return control, raw, bundle


def test_collect_freezes_both_roots_without_mutating_source(tmp_path):
    control, raw, bundle = source(tmp_path)
    before = {p: p.read_bytes() for root in (control, raw) for p in root.rglob("*") if p.is_file()}
    paths = tmp_path / "inputs.json"
    paths.write_text(json.dumps([str(control), str(control / "manifest.json")]))
    assert bundles.inputs(paths) == [control]
    job, state = tmp_path / "job", {}
    bundles.collect(job, state, [control])
    row = unseal(job, state, "sources.json")[0]
    assert row["supplement"]["bundle"] == str(control)
    files = row["supplement"]["files"]
    assert str(raw / "body.md") in files
    assert str(control / "context.md") in files
    assert files[str(control / "context.md")] == bundle.context_fingerprint
    assert (job / "supplements" / row["id"] / "manifest.json").read_bytes() == before[control / "manifest.json"]
    assert {p: p.read_bytes() for p in before} == before


def test_collect_rejects_tampered_raw_before_freezing(tmp_path):
    control, raw, _ = source(tmp_path)
    (raw / "body.md").write_text("Handwritten change")
    with pytest.raises(WorkflowError, match="产物不完整或已修改"):
        bundles.collect(tmp_path / "job", {}, [control])
    assert (raw / "body.md").read_text() == "Handwritten change"
    assert not (tmp_path / "job" / "sources.json").exists()
