"""Park Studio 本地配置管理（~/.park-studio/config.yaml）。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

VALID_APP_MODES: tuple[str, ...] = ("full", "ops", "content")

DEFAULT_CONFIG: dict[str, Any] = {
    "owner": "Creator",
    "appMode": "full",              # full（全功能）| ops（纯运营监控）| content（纯内容生产与发布）
    "aiBackend": "gemini",          # gemini | claude | codex | api
    "aiModel": "neon",              # Gemini CLI 默认模型（留空则走 CLI 默认）
    "cutAgentBackend": "inherit",   # inherit（跟随全局）| gemini | claude | codex | custom
    "cutAgentModel": "",            # 独立剪辑 Agent 模型（留空跟随该引擎默认）
    "cutAgentCmd": "",              # 自定义剪辑 CLI / Skill 命令（选 custom 时使用）
    "cutAgentAllowExec": False,     # 是否授权剪辑 Agent 在当前视频工程目录内读写文件并执行剪辑/封面脚本
    "editEngine": "auto",           # auto（中/重动效且 Editroom 在线时直连）| ffmpeg | editroom
    "editroomMcpUrl": "http://127.0.0.1:47920/mcp",
    "platformTransportMode": "cli_first",  # cli_first（官方 CLI 优先，未就绪自动回退 Chrome CDP）| cdp_only
    "dailyCollection": True,
    "proactiveEnabled": True,       # Milestone 2 主动性引擎总开关
    "watchEnabled": True,           # 原片目录自动监听开关
    "watchDir": "~/Movies/ParkStudio/Inbox",
    "watchPollSec": 8,              # 目录监听轮询间隔（秒）
    "signalPollSec": 900,           # 24h/72h 爆款与 KPI 信号巡检间隔（秒）
    "proactiveQuietStart": "17:30", # 静默开始时间（不弹系统通知与飞书，仅静默写入收件箱）
    "proactiveQuietEnd": "11:00",   # 静默结束时间（默认仅在 11:00-17:30 主动推送）
    "proactiveNotifyMac": True,
    "proactiveNotifyFeishu": True,
    "viralMultiplier": 1.8,         # 24h/72h 播放达历史中位数多少倍触发爆款信号
    "apiBaseUrl": "https://api.deepseek.com/v1",
    "apiKey": "",
    "apiModel": "deepseek-chat",
    "geminiApiKey": "",
    "teardownMode": "standard",     # lite | standard | deep | custom
    "teardownModules": ["mainline", "opening", "segments", "angles7"],
    "teardownCustomPrompt": "",
    "benchmarkAutoTeardown": True,  # 每日同步抓到近 7 天新对标视频后自动转写并拆解（历史老片不批量拆）
    "benchmarkAutoTeardownDays": 7,
    "benchmarkAutoTeardownMaxPerDay": 5,
    "onboardingDone": False,
    "weeklyVideoGoal": 3,           # 每周目标发布条数 KPI
    "reach30dGoal": 1000000,        # 30 天目标触达人数（全平台播放量）
    "uiLang": "auto",               # auto | zh | en
    "platformStrategy": {
        "douyin":    {"lang": "zh", "format": "video"},
        "xhs":       {"lang": "zh", "format": "video"},
        "bilibili":  {"lang": "zh", "format": "video"},
        "channels":  {"lang": "zh", "format": "video"},
        "youtube":   {"lang": "zh", "format": "video"},
        "wechat":    {"lang": "zh", "format": "image_text"},
        "instagram": {"lang": "en", "format": "image_text"},
        "meta":      {"lang": "en", "format": "image_text"},
        "linkedin":  {"lang": "en", "format": "text"},
        "x":         {"lang": "en", "format": "text"},
        "threads":   {"lang": "en", "format": "text"},
        "tiktok":    {"lang": "en", "format": "image_text"},
    },
    "obsidianPath": "~/Documents/Obsidian",
    "parkOsDir": "",                # 个人操作系统正本目录（如 ~/Desktop/Park/Park OS，内含 Park OS.md / Loop Design.md / Wendy.md）
    "wendyDocPath": "",             # 可选：单独覆写 Wendy.md 路径（留空则读取 parkOsDir/Wendy.md）
    "loopDesignDocPath": "",        # 可选：单独覆写 Loop Design.md 路径（留空则读取 parkOsDir/Loop Design.md）
    "parkOsDocPath": "",            # 可选：单独覆写 Park OS.md 路径（留空则读取 parkOsDir/Park OS.md）
    "originalOutputDir": "",        # 主动创作原始内容目录（如 ~/Desktop/Park/Original Output，优先于旧软链）
    "externalWritingRoot": "",      # 兼容别名：等价于 originalOutputDir
    "transcriptDir": "",            # 每日对话与转写记录目录（如 ~/Desktop/Park/Transcript）
    "newsletterItemsPath": "",
    "newsletterFeedUrl": "https://park-ai-intel.com/newsletter/feed.xml",
    "newsletterFeedEnabled": True,
    "obsidianFolders": {
        "newsletter": "006_ai daily newsletter",
        "saved": "002_个人收藏",
        "clippings": "002_clippings",
        "benchmarks": "002_对标内容",
        "pete": "011_pete",
        "writing": "003_park原始输出",
        "kline": "007_kline daily newsletter",
    },
    "kbEnabledFolders": [],
    "catalogDir": "",
    "catalogStaticDir": "",
    "makePreviewsDir": "",
    "devRepos": [],
    "positioningFile": "",
    "profileFile": "",
    "personaDir": "",
    "projectRoot": "~/Movies/ParkStudio",
    "transcribeEngine": "mlx-whisper",
    "tikhubOptionalKey": "",
    "chromePort": 9333,
    "chromeProfile": "~/.park-studio/chrome-profile",
    "feishuEnabled": False,
    "feishuWebhook": "",
    "feishuLogin": False,
    "wechatIlinkEnabled": False,
    "siteEnabled": False,
    "siteName": "",
    "siteUrl": "",
    "siteAdminPath": "/admin",
    "siteDashApi": "/api/admin/dashboard",
    "communityKey": "",
    "sharedBenchmarkOptIn": False,
    "telemetryOptIn": False,
    "coverStyleDir": "",            # 自定义封面风格参考目录（留空则自动检查 ~/.park-studio/cover-styles/）
    "codexCoverModel": "",          # 棚拍封面 image_gen 使用的 Codex 模型（留空则走本机 Codex 默认）
    "defaultPlatformTags": {},      # 各平台默认固定话题预设（如 {"douyin": ["抖音精选app", ...]}）
    "learnLinks": True,
    "uiMode": "pro",                # pro（完整工作台）| lite（面向普通用户的 4 步极简版）
    "cloudApiUrl": "",              # 云端 SaaS 地址（留空默认直连本机内置 /cloud 演示或填 https://api.your-domain.com）
    "cloudToken": "",               # 云端 SaaS 登录态 Bearer Token
    "cloudUserEmail": "",           # 云端登录邮箱
    "brandName": "Park Studio Lite",# 白标品牌名（方便渠道合伙人 OEM 定制）
    "brandTagline": "云端 AI + 本地极速剪辑 · 3 分钟出成片",
    "partnerCode": "",              # 渠道合伙人邀请码 / 分成归因码
    "modules": {
        "source": True,
        "clients": True,
        "site": True,
        "kline": False,
        "conversion": True,
    },
}


def resolve_app_mode(cfg: dict[str, Any] | None = None) -> str:
    """Resolve active root deployment mode: PARK_STUDIO_MODE env > config.appMode > 'full'."""
    env_mode = os.environ.get("PARK_STUDIO_MODE", "").strip().lower()
    if env_mode in VALID_APP_MODES:
        return env_mode
    raw = str((cfg or {}).get("appMode") or "full").strip().lower()
    return raw if raw in VALID_APP_MODES else "full"


def data_dir() -> Path:
    raw = os.environ.get("PARK_STUDIO_DATA", "~/.park-studio")
    p = Path(raw).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_path() -> Path:
    return data_dir() / "config.yaml"


def projects_dir() -> Path:
    p = data_dir() / "projects"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict[str, Any]:
    path = config_path()
    if not path.is_file():
        save_config(DEFAULT_CONFIG)
        return _deep_merge(DEFAULT_CONFIG, {})
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        raw = {}
    return _deep_merge(DEFAULT_CONFIG, raw if isinstance(raw, dict) else {})


def save_config(patch: dict[str, Any]) -> dict[str, Any]:
    path = config_path()
    current = DEFAULT_CONFIG
    if path.is_file():
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                current = _deep_merge(DEFAULT_CONFIG, loaded)
        except Exception:
            pass
    merged = _deep_merge(current, patch)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(merged, allow_unicode=True, sort_keys=False), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return merged
