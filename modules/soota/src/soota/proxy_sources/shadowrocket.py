"""[INPUT]: 用户授权的本机节点归档，或显式测试/导出归档路径。
[OUTPUT]: 内存节点记录；不执行归档类，不返回或保存完整认证。
[POS]: macOS 节点来源适配器，只读原应用数据。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import os
import plistlib
import sys
import uuid
from pathlib import Path
from typing import Any

from soota.errors import InputError, StorageError


def archive_path() -> Path:
    override = os.environ.get("SOOTA_SHADOWROCKET_ARCHIVE")
    if override:
        return Path(override).expanduser()
    if sys.platform != "darwin":
        raise InputError("读取本机代理软件节点当前仅支持 macOS。")
    return Path.home() / "Library/Group Containers/group.com.liguangming.Shadowrocket" / "ServerManager"


def decode_archive(raw: bytes) -> list[dict[str, Any]]:
    try:
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError("size")
        archive = plistlib.loads(raw)
        if archive.get("$archiver") != "NSKeyedArchiver":
            raise ValueError("format")
        objects = archive["$objects"]
        if not isinstance(objects, list) or len(objects) > 100000:
            raise ValueError("objects")

        remaining = 200000

        def decode(value: Any, depth: int = 0) -> Any:
            nonlocal remaining
            remaining -= 1
            if depth > 40 or remaining < 0:
                raise ValueError("depth")
            if isinstance(value, plistlib.UID):
                return None if value.data == 0 else decode(objects[value.data], depth + 1)
            if isinstance(value, list):
                return [decode(item, depth + 1) for item in value]
            if isinstance(value, dict):
                if "NS.string" in value:
                    return decode(value["NS.string"], depth + 1)
                if "NS.keys" in value:
                    return dict(
                        zip(decode(value["NS.keys"], depth + 1), decode(value["NS.objects"], depth + 1), strict=True)
                    )
                if "NS.objects" in value:
                    return decode(value["NS.objects"], depth + 1)
                return {key: decode(item, depth + 1) for key, item in value.items() if key != "$class"}
            return value

        nodes = decode(archive["$top"]["root"])
        if not isinstance(nodes, list) or len(nodes) > 10000 or any(not isinstance(n, dict) for n in nodes):
            raise ValueError("nodes")
        result, seen = [], set()
        for node in nodes:
            if node.get("type") == "Subscribe":
                continue
            identity = str(uuid.UUID(node["uuid"]))
            if identity in seen:
                raise ValueError("duplicate identity")
            seen.add(identity)
            result.append({**node, "uuid": identity})
        return result
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, plistlib.InvalidFileException):
        raise StorageError("本机节点归档格式不受支持或已损坏；未显示认证、未更改原应用。") from None


def read_nodes() -> list[dict[str, Any]]:
    path = archive_path()
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            raise OSError("size")
        return decode_archive(path.read_bytes())
    except OSError:
        raise StorageError("无法读取本机代理软件节点，请检查应用是否已配置节点及文件读取权限。") from None
