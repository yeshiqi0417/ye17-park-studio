"""只读扫描本地 Obsidian 笔记库（兼容任意标准 Obsidian 笔记目录）。

支持：
1. AI 日报按期/按条解析（快讯分区 + 视频更新 + 深读按 URL 挂载 + 本地日报管道原文匹配），严格对齐 xuanti 工作台体验。
2. 个人收藏 / Clippings / 原始输出 / K 线日报的只读扫描。
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from . import config

SKIP_DIRS = {".obsidian", ".git", ".trash", ".claude", ".codex", ".system", ".claudian", ".hermes", "node_modules"}
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
MD_HEADING_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
DAILY_DAY_RE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})|(\d{2})-(\d{2})-(\d{2})")
BULLET_RE = re.compile(r"^- \*\*(?P<src>.+?)\*\*\s*\|\s*(?P<rest>.+)$")
LINK_RE = re.compile(r"\[(?P<text>[^\]]+)\]\((?P<url>https?://[^)\s]+)\)")
HEADING_LINK_RE = re.compile(r"^###\s+\[(?P<text>[^\]]+)\]\((?P<url>https?://[^)\s]+)\)\s*$")
X_STATUS_RE = re.compile(r"/status(?:es)?/(\d+)")

ITEM_SECTIONS = ("快讯", "视频更新")
DEEP_SECTION = "深读"
SITES = (
    ("x.com", "X"),
    ("twitter.com", "X"),
    ("youtube.com", "YouTube"),
    ("youtu.be", "YouTube"),
    ("mp.weixin.qq.com", "公众号"),
    ("github.com", "GitHub"),
    ("douyin.com", "抖音"),
    ("xiaohongshu.com", "小红书"),
    ("bilibili.com", "B 站"),
)

# 缓存每一天 newsletterItemsPath/<YY-MM-DD> 的 url_key -> Path 索引
_ORIG_CACHE: dict[tuple[str, float], dict[str, Path]] = {}
# 缓存远端 RSS AI 日报列表：url -> (fetched_mono, issues_list)
_RSS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_RSS_TTL_S = 900.0
DEFAULT_NEWSLETTER_FEED_URL = "https://park-ai-intel.com/newsletter/feed.xml"


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        found = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if found:
            val = found.group(2).strip()
            if val.startswith('"') and val.endswith('"'):
                try:
                    decoded = json.loads(val)
                    if isinstance(decoded, str):
                        val = decoded
                except ValueError:
                    val = val.strip('"')
            else:
                val = val.strip('"').strip("'")
            meta[found.group(1)] = val
    return meta, text[m.end():].strip()


def _strip_frontmatter(text: str) -> str:
    _, body = parse_frontmatter(text)
    return body


def _title_of(path: Path, body: str, meta: dict[str, str] | None = None) -> str:
    m = MD_HEADING_RE.search(body)
    if m:
        return re.sub(r"^文章标题[:：]\s*", "", m.group(1).strip())[:120]
    if meta and meta.get("title"):
        return re.sub(r"^文章标题[:：]\s*", "", meta["title"])[:120]
    name = re.sub(r"__[0-9a-f]{6,}$", "", path.stem)
    return name[:120]


def _excerpt_of(body: str, limit: int = 200) -> str:
    lines = [
        ln.strip()
        for ln in body.splitlines()
        if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("![") and not re.match(r"^source:\s", ln.strip())
    ]
    joined = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", " ".join(lines))
    joined = re.sub(r"[*_`>]+", "", joined)
    joined = re.sub(r"\s+", " ", joined).strip()
    return (joined[:limit] + "…") if len(joined) > limit else joined


def url_key(url: str | None) -> str:
    if not url:
        return ""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.").removeprefix("mobile.")
    if host in ("twitter.com", "x.com"):
        m = X_STATUS_RE.search(parts.path)
        if m:
            return f"x:{m.group(1)}"
        host = "x.com"
    if host in ("youtube.com", "m.youtube.com") and parts.query:
        v = re.search(r"(?:^|&)v=([^&]+)", parts.query)
        if v:
            return f"yt:{v.group(1)}"
    if host == "youtu.be":
        return f"yt:{parts.path.strip('/')}"
    return f"{host}{parts.path.rstrip('/')}"


def site_of(url: str | None) -> str:
    host = urlsplit(url or "").netloc.lower()
    return next((name for dom, name in SITES if host == dom or host.endswith("." + dom)), "网页" if host else "")


def _daily_day(name: str) -> str | None:
    m = DAILY_DAY_RE.search(name)
    if not m:
        return None
    if m.group(1):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return f"20{m.group(4)}-{m.group(5)}-{m.group(6)}"


def _daily_edition(name: str) -> str:
    tail = DAILY_DAY_RE.sub("", Path(name).stem, count=1).strip("-_ ")
    return f"-{tail}" if tail else ""


def _issue_key(path: Path) -> str | None:
    day = _daily_day(path.name)
    if not day:
        return None
    return f"{day}{_daily_edition(path.name)}"


def _originals_index(items_root: Path | None, day: str) -> dict[str, Path]:
    if not items_root:
        return {}
    short_day = day[2:10] if len(day) >= 10 and day.startswith("20") else day[:8]
    candidates = [items_root / short_day, items_root / day[:10]]
    folder = next((c for c in candidates if c.is_dir()), None)
    if folder is None:
        return {}
    try:
        mtime = folder.stat().st_mtime
    except OSError:
        mtime = 0.0
    ck = (str(folder), mtime)
    if ck in _ORIG_CACHE:
        return _ORIG_CACHE[ck]

    index: dict[str, Path] = {}
    for p in folder.rglob("*.md"):
        if p.parent == folder:
            continue
        try:
            with p.open("r", encoding="utf-8", errors="replace") as fh:
                head = fh.read(4096)
        except OSError:
            continue
        meta, _ = parse_frontmatter(head if "\n---" in head else head + "\n---\n")
        u = meta.get("url") or meta.get("source")
        if u:
            index.setdefault(url_key(u), p)
    _ORIG_CACHE[ck] = index
    return index


def _item_id(urls: list[str], title: str) -> str:
    seed = urls[0] if urls else title
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]


@dataclass
class _ParsedItem:
    section: str
    group: str
    author: str
    title: str
    urls: list[str]
    summary_lines: list[str] = field(default_factory=list)


def _parse_newsletter_markdown(markdown: str) -> tuple[str, list[dict[str, Any]], dict[str, str]]:
    title = ""
    parts: list[dict[str, Any]] = []
    deep_map: dict[str, str] = {}
    current_kind: str | None = None  # items | deep | other
    current_part: dict[str, Any] | None = None
    current_group_name = ""
    current_group: dict[str, Any] | None = None
    item: _ParsedItem | None = None
    deep_key: str | None = None

    def ensure_group(name: str) -> dict[str, Any]:
        nonlocal current_group
        assert current_part is not None
        for g in current_part["groups"]:
            if g["name"] == name:
                current_group = g
                return g
        g = {"name": name, "items": []}
        current_part["groups"].append(g)
        current_group = g
        return g

    def flush_item() -> None:
        nonlocal item
        if item is not None and current_part is not None:
            g = ensure_group(item.group)
            g["items"].append(item)
        item = None

    for raw in markdown.splitlines():
        line = raw.rstrip()
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            flush_item()
            sec_name = line[3:].strip()
            base = sec_name.split("·")[0].strip()
            if base in ITEM_SECTIONS:
                current_kind = "items"
                current_part = {"name": base, "groups": []}
                parts.append(current_part)
            elif base == DEEP_SECTION:
                current_kind = "deep"
                current_part = None
            else:
                current_kind = "other"
                current_part = None
            current_group_name = ""
            current_group = None
            deep_key = None
            continue

        if current_kind == "deep":
            m = HEADING_LINK_RE.match(line)
            if m:
                deep_key = url_key(m.group("url"))
                deep_map[deep_key] = ""
            elif deep_key:
                if line.strip():
                    deep_map[deep_key] = (deep_map[deep_key] + "\n\n" + line.strip()).strip()
            continue

        if current_kind != "items" or current_part is None:
            continue

        if line.startswith("### "):
            flush_item()
            current_group_name = line[4:].strip()
            continue

        m = BULLET_RE.match(line)
        if m:
            flush_item()
            rest = m.group("rest")
            links = LINK_RE.findall(rest)
            it_title = links[0][0].strip() if links else rest.strip()
            urls = [u for _, u in links]
            item = _ParsedItem(
                section=current_part["name"],
                group=current_group_name,
                author=m.group("src").strip(),
                title=it_title,
                urls=urls,
            )
            continue

        if item is not None and line.strip():
            txt = line.strip()
            item.summary_lines.append(txt)
            for _, u in LINK_RE.findall(txt):
                if u not in item.urls:
                    item.urls.append(u)

    flush_item()
    return title, parts, deep_map


class _RSSHTMLToMarkdown(HTMLParser):
    """将 Park AI 日报 RSS `<description>` HTML 转为与本地 Markdown 一致的格式。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._heading: str | None = None
        self._h_buf: list[str] = []
        self._in_li = False
        self._li_lines: list[str] = []
        self._li_cur: list[str] = []
        self._in_p = False
        self._p_buf: list[str] = []
        self._link_href: str | None = None
        self._link_buf: list[str] = []

    def _active_buf(self) -> list[str] | None:
        if self._link_href is not None:
            return self._link_buf
        if self._heading is not None:
            return self._h_buf
        if self._in_li:
            return self._li_cur
        if self._in_p:
            return self._p_buf
        return None

    def _flush_li_line(self) -> None:
        s = re.sub(r"\s+", " ", "".join(self._li_cur)).strip()
        if s:
            self._li_lines.append(s)
        self._li_cur = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in ("h2", "h3"):
            self._heading = t
            self._h_buf = []
        elif t == "li":
            self._in_li = True
            self._li_lines = []
            self._li_cur = []
        elif t == "p":
            if self._in_li:
                self._flush_li_line()
            else:
                self._in_p = True
                self._p_buf = []
        elif t == "br":
            if self._in_li:
                self._flush_li_line()
            elif self._in_p:
                self._p_buf.append("\n")
        elif t in ("strong", "b"):
            buf = self._active_buf()
            if buf is not None:
                buf.append("**")
        elif t == "a":
            self._link_href = attr_map.get("href", "").strip()
            self._link_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "a" and self._link_href is not None:
            href = self._link_href
            text = re.sub(r"\s+", " ", "".join(self._link_buf)).strip()
            self._link_href = None
            self._link_buf = []
            buf = self._active_buf()
            if buf is not None:
                if href.startswith(("http://", "https://")) and text:
                    buf.append(f"[{text}]({href})")
                elif text:
                    buf.append(text)
        elif t in ("strong", "b"):
            buf = self._active_buf()
            if buf is not None:
                buf.append("**")
        elif t in ("h2", "h3") and self._heading == t:
            txt = re.sub(r"\s+", " ", "".join(self._h_buf)).strip()
            if txt:
                prefix = "## " if t == "h2" else "### "
                self.blocks.append(f"{prefix}{txt}")
            self._heading = None
            self._h_buf = []
        elif t == "p":
            if self._in_li:
                self._flush_li_line()
            elif self._in_p:
                txt = re.sub(r"[ \t]+", " ", "".join(self._p_buf)).strip()
                if txt:
                    self.blocks.append(txt)
                self._in_p = False
                self._p_buf = []
        elif t == "li" and self._in_li:
            self._flush_li_line()
            if self._li_lines:
                first = self._li_lines[0]
                rest = [f"  {ln}" for ln in self._li_lines[1:]]
                self.blocks.append("\n".join([f"- {first}", *rest]))
            self._in_li = False
            self._li_lines = []
            self._li_cur = []

    def handle_data(self, data: str) -> None:
        buf = self._active_buf()
        if buf is not None:
            buf.append(data)


def _rss_html_to_markdown(raw_html: str) -> str:
    parser = _RSSHTMLToMarkdown()
    parser.feed(_html.unescape(raw_html or ""))
    parser.close()
    return "\n\n".join(parser.blocks)


def _rss_cache_file(url: str) -> Path:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    d = config.data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"newsletter_rss_{digest}.xml"


def _fetch_rss_feed_xml(url: str, *, ttl_s: float = _RSS_TTL_S) -> str:
    """拉取并本地缓存远端 RSS XML（离线时优雅回退旧缓存，绝不抛异常阻断页面）。"""
    if os.environ.get("PARK_STUDIO_DISABLE_RSS") == "1":
        return ""
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        return ""
    cache_path = _rss_cache_file(u)
    now_s = time.time()
    if cache_path.is_file():
        try:
            age = now_s - cache_path.stat().st_mtime
            if age < ttl_s:
                return cache_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass

    xml_text = ""
    for trust_env in (False, True):
        try:
            with httpx.Client(timeout=10.0, follow_redirects=True, trust_env=trust_env) as client:
                resp = client.get(u, headers={"User-Agent": "ParkStudio/0.8 (+https://github.com/zinan92/park-studio)"})
                if resp.status_code == 200 and "<rss" in resp.text[:400].lower():
                    xml_text = resp.text
                    break
        except Exception:
            continue

    if xml_text:
        try:
            cache_path.write_text(xml_text, encoding="utf-8")
        except OSError:
            pass
        return xml_text

    if cache_path.is_file():
        try:
            return cache_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    return ""


def _parse_rss_feed_issues(xml_text: str, feed_url: str, *, limit: int = 90) -> list[dict[str, Any]]:
    """解析标准 RSS 2.0 XML（兼容 Park 每日 AI 情报全文 RSS）。"""
    if not xml_text or not xml_text.strip():
        return []
    start = xml_text.find("<?xml")
    if start < 0:
        start = xml_text.find("<rss")
    raw = xml_text[start:] if start >= 0 else xml_text
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = (
            item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
            or item.findtext("description")
            or ""
        )
        day = _daily_day(title) or _daily_day(link)
        if not day and pub_date:
            try:
                from email.utils import parsedate_to_datetime
                day = parsedate_to_datetime(pub_date).strftime("%Y-%m-%d")
            except Exception:
                day = None
        if not day or day in seen:
            continue
        seen.add(day)
        md = _rss_html_to_markdown(desc)
        if "## 快讯" not in md and "## 视频更新" not in md and title:
            plain = re.sub(r"<[^>]+>", " ", _html.unescape(desc or ""))
            plain = re.sub(r"\s+", " ", plain).strip()
            md = f"## 快讯\n### RSS\n- **RSS** | [{title}]({link or feed_url})\n  {plain[:300]}"
        full_md = f"# {title or f'每日 AI 情报 · {day}'}\n\n{md}".strip()
        out.append({
            "day": day,
            "date": day,
            "source": "rss",
            "path": None,
            "file": feed_url,
            "url": link or feed_url,
            "title": title or f"每日 AI 情报 · {day}",
            "markdown": full_md,
        })
        if len(out) >= limit:
            break
    out.sort(key=lambda x: (x["date"], x["day"]), reverse=True)
    return out


def _list_rss_newsletter_issues(cfg: dict[str, Any], *, limit: int = 90) -> list[dict[str, Any]]:
    if not cfg.get("newsletterFeedEnabled", True):
        return []
    url = str(cfg.get("newsletterFeedUrl") or DEFAULT_NEWSLETTER_FEED_URL).strip()
    if not url:
        return []
    now_m = time.monotonic()
    hit = _RSS_CACHE.get(url)
    if hit and (now_m - hit[0]) < _RSS_TTL_S and os.environ.get("PARK_STUDIO_DISABLE_RSS") != "1":
        return hit[1][:limit]
    xml_text = _fetch_rss_feed_xml(url)
    if not xml_text:
        return []
    issues = _parse_rss_feed_issues(xml_text, url, limit=max(limit, 90))
    if issues:
        _RSS_CACHE[url] = (now_m, issues)
    return issues[:limit]


def list_newsletter_issues(cfg: dict[str, Any] | None = None, limit: int = 90) -> list[dict[str, Any]]:
    cfg = cfg or config.load_config()
    root = Path(str(cfg.get("obsidianPath") or "")).expanduser()
    folder = root / (cfg.get("obsidianFolders") or {}).get("newsletter", "006_ai daily newsletter")
    merged: dict[str, dict[str, Any]] = {}
    if folder.is_dir():
        for p in folder.iterdir():
            if not p.is_file() or p.suffix.lower() != ".md" or p.name.startswith("."):
                continue
            key = _issue_key(p)
            if not key:
                continue
            merged[key] = {
                "day": key,
                "date": _daily_day(p.name) or "",
                "source": "local",
                "path": p,
                "file": str(p.relative_to(root)),
                "url": "",
            }

    for rss_it in _list_rss_newsletter_issues(cfg, limit=limit):
        if rss_it["day"] not in merged:
            merged[rss_it["day"]] = rss_it

    ordered = sorted(merged.values(), key=lambda x: (x["date"], x["day"]), reverse=True)
    return ordered[:limit]


_UNVERIFIED_RE = re.compile(r"未经核验|未核验|自述|自报|据称|未披露|未说明比较基期|尚缺.*依据|未公布")

# 仅匹配「钱（收入/ARR/MRR/变现/订阅/客单）」与「流量/用户增长（涨粉/粉丝/播放/View/日活/用户/收藏/Star）」硬数字，过滤模型参数/版本/日期
_MONEY_NUM_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"((?:[$¥￥]\s*)?\d[\d,.]*(?:\s*(?:万亿|亿|万|[kKmMbB]))?\+?\s*(?:美元|美金|人民币|万元|亿元|元))(?=[^。；，,\n]{0,14}(?:年化收入|年收入|月收入|营收|收入|ARR|MRR|变现|赚|盈利|成交|客单|订阅|付费|收费|卖|定价|估值|融资))", re.I), ""),
    (re.compile(r"(?:年化收入|年收入|月收入|营收|收入|ARR|MRR|赚了|赚到|成交|客单价|定价|售价|收费|变现)[^。；，,\n]{0,8}?((?:[$¥￥]\s*)?\d[\d,.]*(?:\s*(?:万亿|亿|万|[kKmMbB]))?\+?\s*(?:美元|美金|人民币|万元|亿元|元)?)", re.I), "收入"),
    (re.compile(r"([$¥￥]\s*\d[\d,.]*(?:\s*(?:万|亿|[kKmMbB]))?\+?(?:\s*/\s*(?:月|年|mo|yr))?)", re.I), "金额"),
    (re.compile(r"((?:付费订阅|订阅|营收|收入|GMV|ARR|MRR)[^。；，,\n]{0,8}?(?:翻倍|暴涨|增长(?:超过|超)?\s*\d[\d,.]*%|\d+(?:\.\d+)?\s*倍))", re.I), "付费增长"),
]

_GROWTH_NUM_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:涨粉|新增粉丝|粉丝(?:数|量|破|达|超)?|关注者)[^。；，,\n]{0,6}?(\d[\d,.]*(?:\s*(?:万|亿|[kKmMwW]))?\+?)", re.I), "涨粉"),
    (re.compile(r"(\d[\d,.]*(?:\s*(?:万|亿|[kKmMwW]))?\+?)\s*(?:名|位|个)?(?:新增)?(?:粉|粉丝|关注者)", re.I), "粉丝"),
    (re.compile(r"(?:播放(?:量)?|浏览(?:量)?|曝光(?:量)?|阅读(?:量)?|观看(?:量)?|views?)[^。；，,\n]{0,6}?(\d[\d,.]*(?:\s*(?:万|亿|[kKmMwW]))?\+?)", re.I), "浏览/播放"),
    (re.compile(r"(\d[\d,.]*(?:\s*(?:万|亿|[kKmMwW]))?\+?)\s*(?:次?播放|次?浏览|曝光|views?|收藏|点赞|赞|stars?|星标)", re.I), "流量/互动"),
    (re.compile(r"(?:日活|月活|DAU|MAU|活跃用户|注册用户|用户(?:数|量|规模))[^。；，,\n]{0,10}?((?:增长(?:超过|超)?\s*\d[\d,.]*%)|(?:翻倍)|(?:\d[\d,.]*(?:\s*(?:万|亿|[kKmM]))?\+?))", re.I), "用户增长"),
]

_MONEY_CTX_LABELS: tuple[tuple[str, str], ...] = (
    ("年化收入", "年化收入"),
    ("ARR", "ARR"),
    ("MRR", "MRR"),
    ("月收入", "月收入"),
    ("营收", "营收"),
    ("收入", "收入"),
    ("付费订阅", "付费订阅"),
    ("订阅", "订阅"),
    ("客单", "客单价"),
    ("成交", "成交"),
    ("赚", "收入"),
    ("收费", "收费"),
    ("定价", "定价"),
    ("变现", "变现"),
)


def _infer_money_label(clause: str, fallback: str) -> str:
    low = clause.lower()
    for kw, lab in _MONEY_CTX_LABELS:
        if kw.lower() in low:
            return lab
    return fallback or "商业数字"


def extract_money_growth_stats(title: str, summary: str) -> list[dict[str, str]]:
    """从单条 AI 日报中提取「钱 + 流量/用户增长」硬数字（严格排除模型参数、显存、日期、纯技术耗时）。"""
    text = f"{title or ''}。{summary or ''}"
    stats: list[dict[str, str]] = []
    seen_vals: set[str] = set()

    def _add(val: str, label: str, kind: str) -> None:
        v = re.sub(r"\s+", " ", (val or "").strip())
        if not v or len(v) > 26:
            return
        norm = re.sub(r"[\s,+]+", "", v.lower())
        if not norm or norm in seen_vals:
            return
        # 过滤纯年份（2024–2030）与孤立小数字（如 1、2）
        if re.fullmatch(r"20[23]\d", norm):
            return
        if re.fullmatch(r"\d", norm) and label not in ("付费增长", "用户增长"):
            return
        seen_vals.add(norm)
        stats.append({"value": v, "label": label, "kind": kind})

    # 1. 钱（优先排最前）
    for pat, default_lab in _MONEY_NUM_PATTERNS:
        for m in pat.finditer(text):
            raw_val = m.group(1).strip()
            ctx = text[max(0, m.start() - 12): min(len(text), m.end() + 18)]
            # 排除纯硬件规格或厂商 API 每百万 token 定价（不属于商业营收/变现数字）
            if re.search(r"\b(?:GB|TB|MB|FLOPs|ms|毫秒|核|B参数)\b", raw_val, re.I):
                continue
            if re.search(r"token\s*定价|每百万.*token|输入[／/]输出", ctx, re.I):
                continue
            if re.fullmatch(r"\d+\.\d+", raw_val) and not re.search(r"[$¥￥美元美金元万亿kKmMbB]", raw_val):
                continue
            if default_lab == "付费增长":
                # 拆出更精炼的徽章文案
                vm = re.search(r"(翻倍|\+?\d[\d,.]*%|\d+(?:\.\d+)?\s*倍)", raw_val)
                val_short = vm.group(1) if vm else raw_val[:14]
                if val_short.endswith("%") and not val_short.startswith("+"):
                    val_short = f"+{val_short}"
                _add(val_short, _infer_money_label(raw_val, "付费订阅"), "money")
            else:
                _add(raw_val, _infer_money_label(ctx, default_lab), "money")

    # 2. 流量与用户增长
    for pat, default_lab in _GROWTH_NUM_PATTERNS:
        for m in pat.finditer(text):
            raw_val = m.group(1).strip()
            ctx = text[max(0, m.start() - 10): min(len(text), m.end() + 12)]
            if default_lab == "用户增长":
                pm = re.search(r"(\d[\d,.]*%)", raw_val)
                if pm:
                    val_short = f"+{pm.group(1)}"
                elif "翻倍" in raw_val:
                    val_short = "翻倍"
                else:
                    val_short = raw_val
                lab = "日活" if ("日活" in ctx or "DAU" in ctx.upper()) else ("月活" if ("月活" in ctx or "MAU" in ctx.upper()) else "用户增长")
                _add(val_short, lab, "growth")
            elif default_lab == "流量/互动":
                full = m.group(0)
                lab = "Star" if re.search(r"star|星标", full, re.I) else ("收藏" if "收藏" in full else ("点赞" if "赞" in full else "播放/浏览"))
                _add(raw_val, lab, "growth")
            else:
                _add(raw_val, default_lab, "growth")

    # 钱排前，流量/用户增长排后，最多取 3 个最硬指标
    stats.sort(key=lambda s: 0 if s["kind"] == "money" else 1)
    return stats[:3]


def build_newsletter_highlights(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """从当日 AI 日报各分组中自动抽出含「钱 + 流量/用户增长」硬数字的高亮条，置顶展示。"""
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for p in parts:
        for g in p.get("groups") or []:
            for it in g.get("items") or []:
                iid = str(it.get("id") or "")
                if not iid or iid in seen_ids:
                    continue
                stats = extract_money_growth_stats(str(it.get("title") or ""), str(it.get("summary") or ""))
                if not stats:
                    continue
                seen_ids.add(iid)
                full_txt = f"{it.get('title') or ''} {it.get('summary') or ''}"
                has_money = any(s["kind"] == "money" for s in stats)
                out.append({
                    "id": iid,
                    "title": it.get("title") or "",
                    "author": it.get("author") or "",
                    "site": it.get("site") or "",
                    "url": it.get("url") or "",
                    "group": it.get("group") or p.get("name") or "",
                    "summary": it.get("summary") or "",
                    "hasDeep": bool(it.get("hasDeep")),
                    "stats": stats,
                    "hasMoney": has_money,
                    "unverified": bool(_UNVERIFIED_RE.search(full_txt)),
                })
    # 带钱的数字排最前，其次按命中硬指标数量排序
    out.sort(key=lambda x: (0 if x["hasMoney"] else 1, -len(x["stats"])))
    return out


def parse_newsletter_issue(
    day: str | None = None,
    *,
    include_bodies: bool = False,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    cfg = cfg or config.load_config()
    issues = list_newsletter_issues(cfg)
    if not issues:
        return None
    days = [x["day"] for x in issues]
    picked = next((x for x in issues if x["day"] == day), issues[0])
    if picked.get("source") == "rss":
        body = str(picked.get("markdown") or "")
    else:
        raw_text = picked["path"].read_text(encoding="utf-8", errors="replace")
        _, body = parse_frontmatter(raw_text)
    raw_title, raw_parts, deep_map = _parse_newsletter_markdown(body)

    items_root_raw = str(cfg.get("newsletterItemsPath") or "").strip()
    items_root = Path(items_root_raw).expanduser() if items_root_raw else None
    orig_index = _originals_index(items_root, picked["date"])

    out_parts: list[dict[str, Any]] = []
    total_items = 0
    for p in raw_parts:
        out_groups: list[dict[str, Any]] = []
        part_count = 0
        for g in p["groups"]:
            out_items: list[dict[str, Any]] = []
            for it in g["items"]:
                keys = [url_key(u) for u in it.urls if u]
                deep_text = next((deep_map[k] for k in keys if k in deep_map and deep_map[k]), "")
                orig_path = next((orig_index[k] for k in keys if k in orig_index), None)
                primary_url = it.urls[0] if it.urls else ""
                summary = "\n".join(it.summary_lines).strip()
                # 去掉 summary 里的 markdown 链接噪音，保留纯文本摘要
                summary_clean = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", summary)
                item_obj: dict[str, Any] = {
                    "id": _item_id(it.urls, it.title),
                    "author": it.author,
                    "site": site_of(primary_url),
                    "title": it.title,
                    "url": primary_url,
                    "summary": summary_clean,
                    "group": it.group,
                    "section": it.section,
                    "day": picked["date"],
                    "issueDay": picked["day"],
                    "hasDeep": bool(deep_text),
                    "hasOriginal": orig_path is not None,
                }
                if include_bodies:
                    item_obj["deep"] = deep_text
                    if orig_path is not None:
                        try:
                            _, ob = parse_frontmatter(orig_path.read_text(encoding="utf-8", errors="replace"))
                            item_obj["original"] = ob
                        except OSError:
                            item_obj["original"] = ""
                    else:
                        item_obj["original"] = ""
                out_items.append(item_obj)
            if out_items:
                out_groups.append({"name": g["name"], "items": out_items})
                part_count += len(out_items)
        if out_groups:
            out_parts.append({"name": p["name"], "count": part_count, "groups": out_groups})
            total_items += part_count

    highlights = build_newsletter_highlights(out_parts)
    display_title = f"每日 AI 情报 · {picked['day']}"
    return {
        "day": picked["day"],
        "date": picked["date"],
        "latest": picked["day"] == days[0],
        "title": display_title,
        "rawTitle": raw_title,
        "source": picked.get("source") or "local",
        "sourceUrl": picked.get("url") or "",
        "file": picked["file"],
        "days": days,
        "total": total_items,
        "highlights": highlights,
        "parts": out_parts,
    }


def read_newsletter_item(day: str | None, item_id: str, *, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    issue = parse_newsletter_issue(day, include_bodies=False, cfg=cfg)
    if not issue:
        return None
    # 重新解析该期以提取 deep 与 original（仅读命中的那 1 个原文文件，毫秒级）
    cfg = cfg or config.load_config()
    issues = list_newsletter_issues(cfg)
    picked = next((x for x in issues if x["day"] == issue["day"]), None)
    if not picked:
        return None
    if picked.get("source") == "rss":
        body = str(picked.get("markdown") or "")
    else:
        _, body = parse_frontmatter(picked["path"].read_text(encoding="utf-8", errors="replace"))
    _, _, deep_map = _parse_newsletter_markdown(body)
    items_root_raw = str(cfg.get("newsletterItemsPath") or "").strip()
    items_root = Path(items_root_raw).expanduser() if items_root_raw else None
    orig_index = _originals_index(items_root, picked["date"])

    for p in issue["parts"]:
        for g in p["groups"]:
            for it in g["items"]:
                if it["id"] == item_id:
                    k = url_key(it.get("url"))
                    deep_text = deep_map.get(k, "")
                    orig_text = ""
                    orig_path = orig_index.get(k)
                    if orig_path is not None:
                        try:
                            _, ob = parse_frontmatter(orig_path.read_text(encoding="utf-8", errors="replace"))
                            # 若原文开头重复了与 # 标题相同的第一行，保留自然 Markdown 交给前端渲染
                            orig_text = ob
                        except OSError:
                            orig_text = ""
                    return {**it, "deep": deep_text, "original": orig_text}
    return None


def _external_roots(cfg: dict[str, Any]) -> dict[str, Path]:
    """Explicitly configured external read-only roots (independent of legacy Obsidian symlinks)."""
    out: dict[str, Path] = {}
    mapping = (
        ("Original Output", cfg.get("originalOutputDir") or cfg.get("externalWritingRoot")),
        ("Transcript", cfg.get("transcriptDir")),
        ("Park OS", cfg.get("parkOsDir")),
    )
    for label, raw in mapping:
        s = str(raw or "").strip()
        if not s:
            continue
        p = Path(s).expanduser()
        if p.is_dir():
            out[label] = p.resolve()
    return out


def _scan_dir(
    root: Path,
    sub: Path,
    tag: str,
    limit: int = 25,
    *,
    rel_prefix: str = "",
) -> list[dict[str, Any]]:
    if not sub.is_dir():
        return []
    files: list[Path] = []
    for p in sub.rglob("*.md"):
        if p.is_symlink():
            continue
        rel_parts = p.relative_to(sub).parts
        if any(part in SKIP_DIRS or part.startswith(".") or part.startswith("_") for part in rel_parts[:-1]):
            continue
        if p.name.startswith("_") or p.name.lower() == "readme.md":
            continue
        files.append(p)
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    out: list[dict[str, Any]] = []
    for p in files[:limit]:
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        meta, body = parse_frontmatter(raw)
        stat = p.stat()
        rel = f"{rel_prefix}/{p.relative_to(sub)}" if rel_prefix else str(p.relative_to(root))
        url = meta.get("url") or meta.get("source") or ""
        if url and not re.match(r"^https?://", url):
            url = ""
        out.append({
            "id": rel,
            "tag": tag,
            "file": rel,
            "title": _title_of(p, body, meta),
            "author": meta.get("author") or "",
            "site": site_of(url) if url else "",
            "url": url,
            "date": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "words": len(re.sub(r"\s+", "", body)),
            "excerpt": _excerpt_of(body),
            "body": body[:16000],
        })
    return out


def _count_md(d: Path) -> int:
    if not d.is_dir():
        return 0
    return sum(
        1
        for p in d.rglob("*.md")
        if not p.is_symlink()
        and not any(part in SKIP_DIRS or part.startswith(".") or part.startswith("_") for part in p.relative_to(d).parts[:-1])
        and not p.name.startswith("_")
        and p.name.lower() != "readme.md"
    )


def vault_status(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or config.load_config()
    root = Path(str(cfg.get("obsidianPath") or "")).expanduser()
    exists = root.is_dir()
    folders = cfg.get("obsidianFolders") or {}
    ext = _external_roots(cfg)
    counts: dict[str, int] = {}
    if exists:
        for key, rel in folders.items():
            if key == "writing" and "Original Output" in ext:
                counts[key] = _count_md(ext["Original Output"])
            else:
                counts[key] = _count_md(root / rel)
    elif "Original Output" in ext:
        counts["writing"] = _count_md(ext["Original Output"])
    if "Transcript" in ext:
        counts["transcript"] = _count_md(ext["Transcript"])
    if "Park OS" in ext:
        counts["parkOs"] = _count_md(ext["Park OS"])
    return {
        "path": str(root),
        "mounted": exists or bool(ext),
        "counts": counts,
        "externalRoots": {k: str(v) for k, v in ext.items()},
    }


def scan_bucket(bucket: str, *, limit: int = 20, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cfg = cfg or config.load_config()
    root = Path(str(cfg.get("obsidianPath") or "")).expanduser()
    ext = _external_roots(cfg)
    folders = cfg.get("obsidianFolders") or {}

    if bucket == "writing":
        if "Original Output" in ext:
            return _scan_dir(ext["Original Output"], ext["Original Output"], "原始输出", limit=limit, rel_prefix="Original Output")
        if root.is_dir():
            items = _scan_dir(root, root / folders.get("writing", "003_park原始输出"), "原始输出", limit=limit)
            return items if items else _scan_dir(root, root, "Obsidian", limit=limit)
        return []
    if bucket == "transcript":
        if "Transcript" in ext:
            return _scan_dir(ext["Transcript"], ext["Transcript"], "每日原话", limit=limit, rel_prefix="Transcript")
        return []
    if bucket == "park_os":
        if "Park OS" in ext:
            return _scan_dir(ext["Park OS"], ext["Park OS"], "Park OS", limit=limit, rel_prefix="Park OS")
        return []
    if bucket == "newsletter":
        local_items = _scan_dir(root, root / folders.get("newsletter", "006_ai daily newsletter"), "AI 日报", limit=limit) if root.is_dir() else []
        if local_items:
            return local_items
        rss_issues = _list_rss_newsletter_issues(cfg, limit=limit)
        return [
            {
                "id": f"rss:{x['day']}",
                "tag": "AI 日报 · RSS",
                "title": x.get("title") or f"每日 AI 情报 · {x['day']}",
                "date": x["date"],
                "file": x.get("url") or x["file"],
                "words": len(re.sub(r"\s+", "", x.get("markdown") or "")),
                "excerpt": _excerpt_of(x.get("markdown") or ""),
                "body": (x.get("markdown") or "")[:20000],
            }
            for x in rss_issues
        ]
    if not root.is_dir():
        return []
    if bucket == "saved":
        a = _scan_dir(root, root / folders.get("saved", "002_个人收藏"), "个人收藏", limit=limit)
        b = _scan_dir(root, root / folders.get("clippings", "002_clippings"), "剪藏", limit=limit)
        merged = sorted(a + b, key=lambda x: x["date"], reverse=True)
        return merged[:limit]
    if bucket == "kline":
        return _scan_dir(root, root / folders.get("kline", "007_kline daily newsletter"), "K 线日报", limit=limit)
    return _scan_dir(root, root, "Obsidian", limit=limit)


def _is_external_writing(root: Path, relative: Path, cfg: dict[str, Any]) -> bool:
    """Backwards-compat check for legacy symlinked writing folder inside Obsidian root."""
    dest = cfg.get("originalOutputDir") or cfg.get("externalWritingRoot")
    folder = (cfg.get("obsidianFolders") or {}).get("writing", "003_park原始输出")
    if not dest or not folder or Path(folder).name != folder or folder in (".", ".."):
        return False
    if relative.is_absolute() or ".." in relative.parts or relative.parts[:1] != (folder,):
        return False
    allowed = Path(str(dest)).expanduser().resolve()
    return ((root / folder).is_symlink() and (root / folder).resolve() == allowed
            and (root / relative).resolve().is_relative_to(allowed))


def read_note(rel_path: str, *, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    cfg = cfg or config.load_config()
    rel = Path(rel_path)
    if rel.is_absolute() or ".." in rel.parts:
        return None
    ext = _external_roots(cfg)
    if rel.parts and rel.parts[0] in ext and len(rel.parts) >= 2:
        base = ext[rel.parts[0]]
        target = (base / Path(*rel.parts[1:])).resolve()
        if not target.is_file() or target.suffix.lower() != ".md" or not target.is_relative_to(base):
            return None
        meta, body = parse_frontmatter(target.read_text(encoding="utf-8", errors="replace"))
        return {
            "file": rel_path,
            "title": _title_of(target, body, meta),
            "body": body,
            "words": len(re.sub(r"\s+", "", body)),
        }

    root = Path(str(cfg.get("obsidianPath") or "")).expanduser().resolve()
    target = (root / rel_path).resolve()
    if not target.is_file():
        return None
    if not target.is_relative_to(root) and not (_is_external_writing(root, rel, cfg) and target.suffix.lower() == ".md"):
        return None
    meta, body = parse_frontmatter(target.read_text(encoding="utf-8", errors="replace"))
    return {
        "file": rel_path,
        "title": _title_of(target, body, meta),
        "body": body,
        "words": len(re.sub(r"\s+", "", body)),
    }


KB_SKIP_PREFIXES = (".", "_secrets", "_archive", "_bot_export", "_scripts", "_inbox", "_contact", "_source", "node_modules")


def list_kb_folders(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """列出本地知识库文件夹（含直连的 Park OS / Original Output / Transcript 与 Obsidian 目录）。"""
    cfg = cfg or config.load_config()
    root = Path(str(cfg.get("obsidianPath") or "")).expanduser()
    ext = _external_roots(cfg)
    if not root.is_dir() and not ext:
        return {"path": str(root), "mounted": False, "totalNotes": 0, "folders": []}
    enabled_cfg = cfg.get("kbEnabledFolders") or []
    enabled_set = set(enabled_cfg) if isinstance(enabled_cfg, list) and enabled_cfg else None

    folders: list[dict[str, Any]] = []
    total_notes = 0
    seen_resolved: set[Path] = set()

    # First-class explicitly configured roots (Original Output, Transcript, Park OS)
    for label, ext_path in ext.items():
        cnt = _count_md(ext_path)
        if cnt == 0:
            continue
        seen_resolved.add(ext_path)
        total_notes += cnt
        folders.append({
            "name": label,
            "count": cnt,
            "enabled": True if enabled_set is None else (label in enabled_set),
            "source": "external",
            "path": str(ext_path),
        })

    if root.is_dir():
        for child in sorted(root.iterdir(), key=lambda p: p.name):
            if not child.is_dir():
                continue
            name = child.name
            if any(name.startswith(pref) for pref in KB_SKIP_PREFIXES) or name in SKIP_DIRS:
                continue
            try:
                resolved_child = child.resolve()
            except OSError:
                continue
            # Avoid duplicating folders that are compatibility symlinks to an already-mounted external root
            if resolved_child in seen_resolved:
                continue
            cnt = _count_md(child)
            if cnt == 0:
                continue
            total_notes += cnt
            folders.append({
                "name": name,
                "count": cnt,
                "enabled": True if enabled_set is None else (name in enabled_set),
            })
    return {"path": str(root), "mounted": True, "totalNotes": total_notes, "folders": folders}


def scan_kb_folder(
    folder: str = "",
    *,
    q: str = "",
    limit: int = 50,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """按指定文件夹（支持直连 Original Output / Transcript / Park OS 与 Obsidian 目录）列出知识库笔记。"""
    cfg = cfg or config.load_config()
    root = Path(str(cfg.get("obsidianPath") or "")).expanduser()
    ext = _external_roots(cfg)
    if not root.is_dir() and not ext:
        return {"folder": folder, "items": []}
    qq = q.strip().lower()
    if folder:
        if folder in ext:
            items = _scan_dir(ext[folder], ext[folder], folder, limit=120 if qq else limit, rel_prefix=folder)
        else:
            sub = root / folder
            if not root.is_dir() or not sub.is_dir() or Path(folder).name != folder or (root.resolve() not in sub.resolve().parents and not _is_external_writing(root, Path(folder), cfg)):
                return {"folder": folder, "items": []}
            items = _scan_dir(root, sub, folder, limit=120 if qq else limit)
    else:
        meta = list_kb_folders(cfg)
        items = []
        for f in meta["folders"]:
            if not f["enabled"]:
                continue
            fname = f["name"]
            if fname in ext:
                items.extend(_scan_dir(ext[fname], ext[fname], fname, limit=20, rel_prefix=fname))
            elif root.is_dir():
                items.extend(_scan_dir(root, root / fname, fname, limit=20))
        items.sort(key=lambda x: x["date"], reverse=True)
    if qq:
        items = [it for it in items if qq in f"{it['title']} {it['excerpt']} {it['tag']} {it['author']}".lower()]
    return {"folder": folder, "items": items[:limit]}
