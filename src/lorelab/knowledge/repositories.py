"""[INPUT]: 来源中的显式 GitHub 地址与 GitHub 官方仓库元数据。
[OUTPUT]: 可追溯的仓库候选、规范地址和稳定仓库 ID；不按项目名猜链接。
[POS]: GitHub 提取共用的地址与只读身份检查，不访问 Cubox 或用户手册。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
"""

from __future__ import annotations

import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .workflow_state import WorkflowError, require

RESERVED = {
    "about", "apps", "collections", "contact", "customer-stories", "enterprise", "events", "explore",
    "features", "issues", "login", "marketplace", "new", "notifications", "orgs", "organizations",
    "pricing", "pulls", "readme", "search", "security", "settings", "site", "sponsors", "topics", "users",
}
URL = re.compile(
    r"(?<![\w./@-])(?:https?://)?(?:www\.)?github\.com/[^\s<>\"'`，。；、）】]+", re.IGNORECASE,
)


def repository_url(value: str, *, direct: bool = False) -> str:
    require(isinstance(value, str) and value.strip() == value, "仓库地址必须是完整文字。")
    parsed = urlsplit(value if "://" in value else "https://" + value)
    require(parsed.scheme in {"http", "https"} and parsed.netloc.lower() in {"github.com", "www.github.com"},
            "仅接受 github.com 的显式仓库地址。")
    path = parsed.path.rstrip("/").split("/")[1:]
    require(len(path) >= 2 and (not direct or len(path) == 2), "必须提供 owner/repository。")
    owner, name = path[:2]
    require(re.fullmatch(r"[A-Za-z0-9-]+", owner) and re.fullmatch(r"[A-Za-z0-9_.-]+", name)
            and owner.casefold() not in RESERVED and name not in {".", ".."}, "不是有效的仓库路径。")
    name = name.removesuffix(".git")
    require(bool(name) and name not in {".", ".."}, "仓库名称无效。")
    return f"https://github.com/{owner}/{name}"


def candidates(text: str) -> list[dict]:
    result = []
    for match in URL.finditer(text):
        literal = match.group().rstrip(".,;:!?)]}，。；：！？）】")
        try:
            url = repository_url(literal)
        except (WorkflowError, ValueError):
            continue
        result.append({"url": url, "literal": literal, "line": text.count("\n", 0, match.start()) + 1})
    return result


class RepositoryError(WorkflowError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        require(parsed.scheme == "https" and parsed.netloc == "api.github.com"
                and parsed.path.startswith(("/repos/", "/repositories/")), "拒绝 GitHub API 之外的重定向。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def resolve(url: str) -> dict:
    """串行读取官方仓库身份；凭据只取环境，不写入回执，不自动重试。"""
    normalized = repository_url(url, direct=True)
    endpoint = "https://api.github.com/repos/" + normalized.split("github.com/", 1)[1]
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10",
               "User-Agent": "LoreLab-repository-extraction"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with build_opener(GitHubRedirects()).open(Request(endpoint, headers=headers), timeout=20) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
        require(len(raw) <= 2 * 1024 * 1024, "GitHub 仓库响应超出限制。")
        value = json.loads(raw)
    except HTTPError as exc:
        raise RepositoryError(f"GitHub HTTP {exc.code}；保留来源，不自动重试。", exc.code) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise RepositoryError("GitHub 身份查询失败；未将不可达视为仓库不存在。") from None
    require(isinstance(value, dict) and type(value.get("id")) is int and value["id"] > 0,
            "GitHub 响应缺少稳定仓库 ID。")
    require(value.get("private") is False, "本流程仅交付可公开访问的 GitHub 项目。")
    canonical = repository_url(value.get("html_url"), direct=True)
    require(value.get("full_name") == canonical.split("github.com/", 1)[1], "GitHub 仓库身份字段不一致。")
    return {"id": value["id"], "url": canonical, "full_name": value["full_name"],
            "description": value.get("description") or "", "archived": bool(value.get("archived"))}
