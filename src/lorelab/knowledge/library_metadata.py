"""[INPUT]: 知识目录、已选工作区及分类任务冻结的元数据位置。
[OUTPUT]: v2 自有知识库的跨目录控制文件；外部库与旧任务保持原路径。
[POS]: library 的元数据归属边界；只检查已选工作区或知识目录的直接父级。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .workflow_state import digest, inside, read_json, require

TAXONOMY = "分类体系.json"
ALLOCATION = "分类编号.json"
INDEX = "图书馆目录.md"


@dataclass(frozen=True)
class Metadata:
    taxonomy: Path
    allocation: Path
    index: Path | None
    workspace: Path | None = None
    manifest_sha256: str | None = None

    def checked(self, path: Path) -> Path:
        anchor = self.workspace or path.parent
        return inside(anchor, path.relative_to(anchor).as_posix())

    def controls(self) -> dict[str, Path]:
        return {TAXONOMY: self.taxonomy, **({INDEX: self.index} if self.index is not None else {})}

    def identity(self) -> dict:
        return {"version": 2, "workspace": str(self.workspace), "manifest_sha256": self.manifest_sha256,
                "taxonomy": str(self.taxonomy), "allocation": str(self.allocation)}


def legacy(root: Path) -> Metadata:
    return Metadata(root / TAXONOMY, root / ALLOCATION, root / INDEX)


def _owned(root: Path, owner: Path) -> Metadata | None:
    from lorelab import workspace

    manifest = inside(owner, ".lorelab/workspace.json")
    if not manifest.exists():
        return None
    value = read_json(manifest)
    require(isinstance(value, dict) and type(value.get("version")) is int and value["version"] == 2,
            "知识库工作区 manifest 版本无效。")
    paths = workspace.layout(owner)
    if root != paths["knowledge"]:
        return None
    require(inside(owner, root.relative_to(owner).as_posix()) == root, "知识库归属已改变。")
    taxonomy = inside(owner, (paths["config"] / "知识" / TAXONOMY).relative_to(owner).as_posix())
    allocation = inside(owner, (paths["state"] / "library" / ALLOCATION).relative_to(owner).as_posix())
    return Metadata(taxonomy, allocation, None, owner, digest(manifest.read_bytes()))


def resolve(root: Path) -> Metadata:
    """已选工作区优先；不匹配时只识别直接父级的 v2 manifest，不搜索祖先。"""
    from lorelab import workspace

    selected = workspace.resolve_workspace()
    if selected is not None:
        owned = _owned(root, selected)
        if owned is not None:
            return owned
    if selected != root.parent:
        owned = _owned(root, root.parent)
        if owned is not None:
            return owned
    # 未匹配任何自有默认知识目录，外部库继续原契约，不迁移或复制分类。
    return legacy(root)


def for_spec(root: Path, spec: dict) -> Metadata:
    """恢复任务只使用冻结的归属；缺少身份字段的旧任务始终走 legacy。"""
    frozen = spec.get("library_metadata")
    if frozen is None:
        return legacy(root)
    require(isinstance(frozen, dict) and frozen.get("version") == 2
            and isinstance(frozen.get("workspace"), str), "分类元数据身份无效。")
    owner = Path(frozen["workspace"])
    require(owner.is_absolute() and owner == root.parent, "分类元数据工作区归属已改变。")
    current = _owned(root, owner)
    require(current is not None and current.identity() == frozen, "分类元数据位置或工作区身份已改变。")
    return current
