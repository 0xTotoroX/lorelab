"""本机设置的显示目录；字段名直接对应现有 LoreLab / Soota 配置契约。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    group: str
    page: str
    kind: str = "text"
    options: tuple = ()
    note: str = ""
    env: str = ""
    readonly: bool = False


FIELDS = [
    Field("proxy", "代理出口", "代理出口", "capture", "proxy", env="SOOTA_PROXY_URL"),
    Field("workspace", "LoreLab 目录", "调整保存位置", "storage", "path",
          note="选择已初始化的目录；更换位置不会搬动旧材料和任务。", env="LORELAB_WORKSPACE"),
    Field("vault", "知识库根目录", "调整保存位置", "storage", "path", note="可选现有外部目录。"),
    Field("subdir", "知识子目录", "调整保存位置", "storage", note="相对于上面的根目录。"),
    Field("runbook", "操作手册（可选）", "调整保存位置", "storage", "path",
          note="给 Agent 看的操作说明；LoreLab 不依赖它运行。"),
    Field("mubu_doc", "目标文档编号", "幕布学习目标", "storage", note="只有明确要求学习时才使用。"),
    Field("mubu_parent", "父节点编号", "幕布学习目标", "storage"),
    Field("mubu_auth", "幕布登录方式", "幕布学习目标", "storage", "select", ("desktop", "password")),
    Field("cleanup_after", "清理前需要完成", "清理前置设置", "storage", "select", ("article", "outline")),
    Field("delete_verified", "已有清理设置", "清理前置设置", "storage", "boolean", readonly=True,
          note="这里只展示已有设置。实际删除仍需核验通过，并在具体任务中明确授权。"),
    Field("profile", "个人提炼要求", "个人要求", "storage", "multiline",
          note="Agent 读取这些要求来分类、提取和写作；规则本身不授予删除权限。"),
    Field("soota.output_dir", "采集资料目录", "调整保存位置", "storage", "path", env="SOOTA_OUTPUT_DIR"),
    Field("soota.default_language", "默认语言", "采集偏好", "capture"),
    Field("soota.content_selection.prefer_youtube", "优先选择 YouTube 版本", "采集偏好", "capture", "boolean", env="SOOTA_PREFER_YOUTUBE"),
    Field("soota.routing.default_provider", "默认采集来源", "来源选择", "capture", "select",
          ("auto", "opencli-mcp", "opencli", "yt-dlp", "baidu", "streaming", "tikhub", "monid", "treg")),
    Field("soota.routing.disabled_providers", "停用的来源", "来源选择", "capture", "list",
          ("opencli-mcp", "opencli", "yt-dlp", "baidu", "streaming", "tikhub", "monid", "treg", "weir", "downie", "http")),
    Field("soota.routing.priorities", "按平台与内容设置顺序", "来源选择", "capture", "json",
          note="沿用 Soota 的平台 / 能力规则。留空对象表示使用默认顺序。"),
    Field("soota.baidu.browser", "百度网盘浏览器", "来源选择", "capture", "select", ("opencli", "ego"),
          note="使用已登录网盘的浏览器；不复制登录凭据。", env="SOOTA_BAIDU_BROWSER"),
    Field("soota.routing.price_ttl_seconds", "报价有效期（秒）", "费用确认", "capture", "number"),
    Field("soota.payment.mode", "付费确认方式", "费用确认", "capture", "select", ("ask", "auto"),
          note="单次任务的付费许可和最高费用仍在发起任务时指定。"),
    Field("soota.payment.min_balance_usd", "最低保留余额（USD）", "费用确认", "capture", "number"),
    Field("soota.audio.provider", "音频来源", "音频与转写", "capture", "select",
          ("auto", "yt-dlp", "downie", "tikhub", "monid", "treg")),
    Field("soota.audio.timeout_seconds", "音频获取超时（秒）", "音频与转写", "capture", "number"),
    *[Field("soota.asr." + key, label, "音频与转写", "capture") for key, label in [
        ("model", "转写模型"), ("device", "运行设备"),
        ("whisper_bin", "Whisper 命令"), ("mlx_whisper_bin", "MLX Whisper 命令"), ("mlx_model_path", "MLX 模型位置"),
    ]],
    Field("soota.asr.engine", "转写引擎", "音频与转写", "capture", "select",
          ("auto", "whisper-cli", "faster-whisper", "mlx-whisper")),
    Field("soota.updates.enabled", "Soota 自动更新检查", "更新检查", "capture", "boolean", env="SOOTA_AUTO_UPDATE"),
    Field("soota.updates.interval_seconds", "检查间隔（秒）", "更新检查", "capture", "number"),
]

SERVICE_FIELDS = {
    "tikhub": ("TikHub", [("base_url", "服务地址", "text"), ("timeout_seconds", "请求超时（秒）", "number")]),
    "monid": ("Monid", [("enabled", "启用", "boolean"), ("base_url", "服务地址", "text"),
                         ("timeout_seconds", "请求超时（秒）", "number"), ("poll_seconds", "查询间隔（秒）", "number"),
                         ("max_polls", "最多查询次数", "number")]),
    "treg": ("Treg", [("enabled", "启用", "boolean"), ("base_url", "服务地址", "text"),
                       ("timeout_seconds", "请求超时（秒）", "number"), ("youtube_captions", "YouTube 字幕来源", "text")]),
    "weir": ("Weir", [("enabled", "启用", "boolean"), ("free_only", "仅使用免费额度", "boolean"),
                       ("monthly_credits", "每月积分上限", "number"), ("task_credits", "单任务积分上限", "number"),
                       ("timeout_seconds", "请求超时（秒）", "number"), ("cache_seconds", "缓存时间（秒）", "number")]),
    "opencli": ("OpenCLI", [("binary", "命令位置", "text"), ("profile", "浏览器配置", "text"),
                             ("timeout_seconds", "请求超时（秒）", "number"), ("max_output_bytes", "输出上限（字节）", "number"),
                             ("metadata_cache_seconds", "元数据缓存（秒）", "number")]),
    "opencli_mcp": ("OpenCLI MCP", [("enabled", "启用", "boolean"), ("binary", "命令位置", "text"),
                                     ("timeout_seconds", "请求超时（秒）", "number"), ("max_output_bytes", "输出上限（字节）", "number"),
                                     ("metadata_cache_seconds", "元数据缓存（秒）", "number")]),
}
SERVICE_ENV = {"opencli.binary": "SOOTA_OPENCLI_BINARY", "opencli.profile": "OPENCLI_PROFILE",
               "opencli_mcp.binary": "SOOTA_OPENCLI_MCP_BINARY"}
for section, (label, rows) in SERVICE_FIELDS.items():
    FIELDS.extend(Field(f"soota.{section}.{key}", name, label, "services",
                        "select" if key == "youtube_captions" else kind,
                        ("crawl4ai", "scrapecreators") if key == "youtube_captions" else (),
                        note="还受采集与费用中的停用名单约束。" if key == "enabled" else "",
                        env=SERVICE_ENV.get(f"{section}.{key}", "")) for key, name, kind in rows)

BY_KEY = {field.key: field for field in FIELDS}
