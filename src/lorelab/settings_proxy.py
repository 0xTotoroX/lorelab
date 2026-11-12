"""[INPUT]: Soota 私有节点文档与 GUI 的显式节点修改。
[OUTPUT]: 不含认证的编辑快照和保留既有认证、维护策略的候选字节。
[POS]: GUI 代理适配器；校验、编码和执行契约继续归 Soota proxy。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import os
from urllib.parse import quote, urlsplit

from pydantic import SecretStr
from soota.errors import SootaError
from soota.proxy import ProxyConfig, ProxyNode, encode_config, parse_config


def _config(raw):
    try:
        return parse_config(raw)
    except SootaError:
        raise ValueError("代理配置无效，请先检查原配置文件；未显示认证或重置节点。") from None


def snapshot(raw):
    config = _config(raw)
    nodes = []
    for node in config.nodes:
        if node.source != "manual":
            nodes.append(
                {
                    "name": node.name,
                    "original_name": node.name,
                    "source": node.source,
                    "source_id": node.source_id,
                    "label": node.label,
                    "enabled": node.enabled,
                }
            )
            continue
        assert node.url is not None
        address = urlsplit(node.url.get_secret_value())
        nodes.append(
            {
                "name": node.name,
                "original_name": node.name,
                "scheme": address.scheme,
                "host": address.hostname,
                "port": address.port,
                "enabled": node.enabled,
                "authenticated": address.username is not None or address.password is not None,
            }
        )
    return {"nodes": nodes, "selected": config.selected, "auto_failover": config.auto_failover}


def prepare(raw, value):
    if "SOOTA_PROXY_URL" in os.environ:
        raise ValueError("代理由 SOOTA_PROXY_URL 临时指定，移除覆盖后再保存。")
    config = _config(raw)
    if (
        not isinstance(value, dict)
        or set(value) != {"nodes", "selected", "auto_failover"}
        or type(value["auto_failover"]) is not bool
        or not isinstance(value["selected"], dict)
        or not isinstance(value["nodes"], list)
        or len(value["nodes"]) > 512
    ):
        raise ValueError("代理设置格式无效，请重新读取后再编辑。")
    originals = {n.name: n for n in config.nodes}
    nodes, claimed = [], set()
    source_rows = None
    for node in value["nodes"]:
        if isinstance(node, dict) and node.get("source") == "shadowrocket":
            if (
                set(node) - {"name", "original_name", "source", "source_id", "label", "enabled"}
                or type(node.get("enabled")) is not bool
            ):
                raise ValueError("独立节点只能保存来源引用。")
            original = node.get("original_name")
            old = originals.get(original) if isinstance(original, str) else None
            if original is not None and (old is None or original in claimed):
                raise ValueError("节点已变化，请重新读取。")
            try:
                if old and old.source == "shadowrocket" and old.source_id == node.get("source_id"):
                    reference = old.model_dump(exclude={"url"})
                else:
                    from soota.proxy_sources import catalog

                    if source_rows is None:
                        source_rows = {row["id"]: row for row in catalog()["nodes"] if row["supported"]}
                    row = source_rows[node.get("source_id")]
                    reference = {"source": "shadowrocket", "source_id": row["id"], "label": row["label"]}
                nodes.append(ProxyNode(**{**reference, "name": node["name"], "enabled": node["enabled"]}))
            except (ValueError, SootaError, KeyError):
                raise ValueError("独立节点不存在或参数不受支持，请重新读取节点列表。") from None
            claimed.add(original)
            continue
        if (
            not isinstance(node, dict)
            or set(node)
            - {"name", "original_name", "scheme", "host", "port", "enabled", "authenticated", "auth", "clear_auth"}
            or type(node.get("enabled")) is not bool
            or type(node.get("port")) is not int
            or not 1 <= node["port"] <= 65535
        ):
            raise ValueError("请填写有效节点和 1–65535 的端口。")
        name, host, scheme = (node.get(k) for k in ("name", "host", "scheme"))
        if (
            not all(isinstance(v, str) and v for v in (name, host, scheme))
            or any(c in host for c in "@/\\?#[]")
            or any(c.isspace() for c in host)
        ):
            raise ValueError("请填写节点名称、代理类型和主机地址；主机不要包含协议或账号密码。")
        original = node.get("original_name")
        if original is not None and (not isinstance(original, str) or original not in originals or original in claimed):
            raise ValueError("节点已变化，请重新读取后再编辑。")
        claimed.add(original)
        previous = originals[original] if original is not None else None
        if previous is not None and previous.url is None:
            raise ValueError("独立节点不能改写为手动地址，请移除后重新添加。")
        old = urlsplit(previous.url.get_secret_value()) if previous is not None and previous.url is not None else None
        auth = old.netloc.rsplit("@", 1)[0] + "@" if old is not None and "@" in old.netloc else ""
        if "clear_auth" in node and type(node["clear_auth"]) is not bool:
            raise ValueError("清除认证选项无效。")
        if node.get("clear_auth"):
            auth = ""
        if "auth" in node:
            credentials = node["auth"]
            if (
                node.get("clear_auth")
                or not isinstance(credentials, dict)
                or set(credentials) != {"username", "password"}
                or any(not isinstance(v, str) or any(ord(c) < 32 for c in v) for v in credentials.values())
            ):
                raise ValueError("请检查代理账号密码；输入未显示。")
            auth = quote(credentials["username"], safe="") + ":" + quote(credentials["password"], safe="") + "@"
        address = f"[{host}]" if ":" in host else host
        try:
            nodes.append(
                ProxyNode(
                    name=name, enabled=node["enabled"], url=SecretStr(f"{scheme}://{auth}{address}:{node['port']}")
                )
            )
        except (ValueError, SootaError):
            raise ValueError("节点名称须为字母、数字、下划线或连字符，代理类型须为 HTTP、HTTPS 或 SOCKS5。") from None
    try:
        candidate = ProxyConfig.model_validate(
            {
                **config.model_dump(),
                "nodes": nodes,
                "selected": value["selected"],
                "auto_failover": value["auto_failover"],
            }
        )
        return encode_config(candidate).encode()
    except (ValueError, SootaError):
        raise ValueError("节点名称或地址重复，或选中的节点已停用、移除；请先选择可用节点。") from None
