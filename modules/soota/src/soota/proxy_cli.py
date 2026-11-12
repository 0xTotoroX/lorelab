"""[INPUT]: 节点名称、环境变量中的代理凭据和平台策略。
[OUTPUT]: 私有节点配置和不含代理地址/凭据的状态。
[POS]: soota proxy 手动选择与自动切换管理入口；不修改系统网络。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import os
from typing import Annotated, Any

import typer
from pydantic import SecretStr, ValidationError

from soota.cli_output import run_settings
from soota.config import SootaSettings
from soota.errors import InputError
from soota.models import CommandResult
from soota.proxy import PLATFORMS, RESERVED, ProxyConfig, ProxyNode, inventory, update_config

app = typer.Typer(help="管理 yt-dlp 出口节点、手动选择和限流后切换。", no_args_is_help=True)


def _result(data: dict[str, Any]) -> CommandResult:
    return CommandResult(
        ok=True, status="success", code="ok", exit_code=0, message="代理设置已读取。", data={"proxy": data}
    )


def _list(settings: SootaSettings) -> CommandResult:
    return _result(inventory(settings))


@app.command("list")
def list_nodes(json_output: Annotated[bool, typer.Option("--json")] = False) -> None:
    run_settings(json_output, _list)


def _add(settings: SootaSettings, name: str, url_env: str) -> CommandResult:
    raw = os.environ.get(url_env)
    if not raw:
        raise InputError("指定环境变量中没有代理地址，未写入配置。")
    try:
        node = ProxyNode(name=name, url=SecretStr(raw))
    except ValidationError:
        raise InputError("节点名称须为 1–48 位字母、数字、下划线或连字符；system/direct 为保留名称。") from None

    def change(config: ProxyConfig) -> None:
        config.nodes = [n for n in config.nodes if n.name != name] + [node]

    return _result(update_config(settings, change))


@app.command("add")
def add_node(
    name: str,
    url_env: Annotated[str, typer.Option("--url-env", help="从环境变量读取代理 URL，避免凭据进入命令参数")],
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    run_settings(json_output, _add, name, url_env)


def _use(settings: SootaSettings, name: str, platform: str) -> CommandResult:
    if platform not in PLATFORMS:
        raise InputError("平台须为 default、youtube、bilibili 或 other。")

    def change(config: ProxyConfig) -> None:
        if name not in RESERVED and not any(n.name == name and n.enabled for n in config.nodes):
            raise InputError("节点不存在或已停用，未更改选择。")
        config.selected[platform] = name

    return _result(update_config(settings, change))


@app.command("use")
def use_node(
    name: Annotated[str, typer.Argument(help="节点名称；system 沿用环境代理，direct 显式直连")],
    platform: Annotated[str, typer.Option("--platform")] = "default",
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    run_settings(json_output, _use, name, platform)


def _policy(
    settings: SootaSettings, auto: bool | None, interval: float | None, cooldown: float | None, attempts: int | None
) -> CommandResult:
    def change(config: ProxyConfig) -> None:
        for key, value in (
            ("auto_failover", auto),
            ("interval_seconds", interval),
            ("cooldown_seconds", cooldown),
            ("max_attempts", attempts),
        ):
            if value is not None:
                setattr(config, key, value)

    return _result(update_config(settings, change))


@app.command("policy")
def policy(
    auto: Annotated[bool | None, typer.Option("--auto-failover/--manual")] = None,
    interval: Annotated[float | None, typer.Option("--interval", min=0, max=60)] = None,
    cooldown: Annotated[float | None, typer.Option("--cooldown", min=1, max=86400)] = None,
    attempts: Annotated[int | None, typer.Option("--attempts", min=1, max=8)] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    run_settings(json_output, _policy, auto, interval, cooldown, attempts)


def _discover(settings: SootaSettings) -> CommandResult:
    from soota.proxy_sources import catalog

    return _result(catalog())


@app.command("discover")
def discover_nodes(json_output: Annotated[bool, typer.Option("--json")] = False) -> None:
    """只读列出本机代理软件节点，不更改任何应用的选择。"""
    run_settings(json_output, _discover)


def _import_node(settings: SootaSettings, identity: str) -> CommandResult:
    from soota.proxy_sources import reference

    node = ProxyNode(**reference(identity))

    def change(config: ProxyConfig) -> None:
        config.nodes = [n for n in config.nodes if n.source_id != node.source_id] + [node]

    return _result(update_config(settings, change))


@app.command("import")
def import_node(identity: str, json_output: Annotated[bool, typer.Option("--json")] = False) -> None:
    """将 discover 显示的节点 ID 加入独立候选池，只保存来源引用。"""
    run_settings(json_output, _import_node, identity)
