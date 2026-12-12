"""发布回执：人报告发布时立即停止分发，平台作品匹配后再计入已核实。"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
from urllib.parse import urlsplit, parse_qs

from . import db, platforms

CN = timezone(timedelta(hours=8))
FRESH_FOR = timedelta(hours=24)


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS publish_receipts(
        episode_id INTEGER NOT NULL REFERENCES publish_episodes(id) ON DELETE CASCADE,
        platform TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('confirmed','verified')),
        source TEXT NOT NULL,
        published_at TEXT NOT NULL,
        confirmed_at TEXT NOT NULL DEFAULT '',
        verified_at TEXT NOT NULL DEFAULT '',
        work_id TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL DEFAULT '',
        submitted_id TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(episode_id,platform))""")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS receipt_work
                    ON publish_receipts(platform,work_id) WHERE work_id!=''""")


def _when(value: str) -> datetime:
    stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return stamp.astimezone(CN) if stamp.tzinfo else stamp.replace(tzinfo=CN)


def _day(value: str) -> str:
    try:
        return _when(value).date().isoformat()
    except (TypeError, ValueError, AttributeError):
        return ""


def _url(value: str) -> str:
    """只向客户端返回 HTTP(S) 链接；创作者后台列表不能充当作品链接。"""
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
            return ""
        if parsed.hostname == "channels.weixin.qq.com" and parsed.path.rstrip("/") == "/platform/post/list":
            return ""
        return value.strip()
    except (ValueError, AttributeError):
        return ""


def _url_key(value: str) -> tuple[str, str] | None:
    if not _url(value):
        return None
    parsed = urlsplit(value)
    path = parsed.path.rstrip("/")
    if not path:
        return None
    if parsed.hostname in ("www.youtube.com", "youtube.com", "m.youtube.com") and path == "/watch":
        path = parse_qs(parsed.query).get("v", [""])[0]
        return ("youtube", path) if path else None
    if parsed.hostname == "youtu.be":
        return ("youtube", path.lstrip("/"))
    if parsed.query and not re.search(r"/[\w-]{6,}$", path):
        return parsed.hostname, path + "?" + parsed.query
    return parsed.hostname, path


def _format(r, candidates=()):
    return {
        "episodeId": r["episode_id"],
        "episode": r["episode"],
        "title": r["title"],
        "platform": r["platform"],
        "status": r["status"],
        "source": r["source"],
        "publishedAt": r["published_at"],
        "confirmedAt": r["confirmed_at"],
        "verifiedAt": r["verified_at"],
        "workId": r["work_id"],
        "url": r["url"],
        "candidates": list(candidates),
    }


_SELECT = """SELECT r.*,e.episode,e.title FROM publish_receipts r
             JOIN publish_episodes e ON e.id=r.episode_id"""


def get(conn, episode_id: int, platform: str):
    ensure_schema(conn)
    row = conn.execute(_SELECT + " WHERE r.episode_id=? AND r.platform=?", (episode_id, platform)).fetchone()
    return _format(row) if row else None


def _validate(conn, episode_id, platform):
    if platform not in platforms.PLATFORM_SPECS:
        raise ValueError("不支持的平台")
    if not conn.execute("SELECT 1 FROM publish_episodes WHERE id=?", (episode_id,)).fetchone():
        raise ValueError("发布期次不存在")


def _published(conn, episode_id, platform, detail, url):
    conn.execute(
        """INSERT INTO publish_tasks(episode_id,platform,state,detail,url,updated_at)
        VALUES(?,?,'published',?,?,?) ON CONFLICT(episode_id,platform) DO UPDATE SET
        state='published',detail=excluded.detail,url=excluded.url,updated_at=excluded.updated_at""",
        (episode_id, platform, detail, url, db.now_iso()),
    )


def confirm(
    conn,
    episode_id: int,
    platform: str,
    published_at: str,
    url: str = "",
    *,
    source: str = "creator",
    submitted_id: str = "",
) -> dict:
    """人工确认、CLI 提交均保留来源；即使带链接也需要独立的作品采集结果。"""
    ensure_schema(conn)
    _validate(conn, episode_id, platform)
    day = _day(published_at)
    if not day or day > datetime.now(CN).date().isoformat():
        raise ValueError("请填写真实发布日期，定时发布不能提前确认")
    if url and not _url(url):
        raise ValueError("请填写具体作品的 HTTP(S) 链接，或留空")
    detail = "创作者确认已发 · 待核实作品" if source == "creator" else "官方 CLI 已提交 · 待核实作品"
    with conn:
        conn.execute(
            """INSERT INTO publish_receipts
            (episode_id,platform,status,source,published_at,confirmed_at,url,submitted_id)
            VALUES (?,?,'confirmed',?,?,?,?,?)
            ON CONFLICT(episode_id,platform) DO UPDATE SET
              published_at=excluded.published_at, source=excluded.source,
              url=COALESCE(NULLIF(excluded.url,''),url),
              submitted_id=COALESCE(NULLIF(excluded.submitted_id,''),submitted_id)
            WHERE status='confirmed'""",
            (episode_id, platform, source, published_at, db.now_iso(), _url(url), submitted_id),
        )
        row = get(conn, episode_id, platform)
        if row["status"] == "confirmed":
            _published(conn, episode_id, platform, detail, row["url"])
    return row


def _is_work(w) -> bool:
    wid = w["work_id"].strip()
    # 部分旧适配器用标题冒充缺失的作品 ID。
    return bool(wid and wid not in ("0", "None", "null", w["title"][:32]) and w["collected_at"])


def match(conn, episode_id: int, platform: str, work_id: str, *, source="manual_match") -> dict:
    """手动绑定或自动匹配都必须指向该平台已采到的、尚未归属其他期次的作品。"""
    ensure_schema(conn)
    _validate(conn, episode_id, platform)
    work = conn.execute(
        "SELECT * FROM platform_works WHERE platform=? AND work_id=?", (platform, work_id)
    ).fetchone()
    if not work or not _is_work(work):
        raise ValueError("该平台无对应作品回执，请先采集")
    with conn:
        prev = get(conn, episode_id, platform)
        if prev and prev["status"] == "verified":
            if prev["workId"] != work_id:
                raise ValueError("该期已绑定其他作品")
            return prev
        date = _day(work["published_at"]) or (prev or {}).get("publishedAt", "")
        url = _url(work["url"]) or (prev or {}).get("url", "")
        try:
            updated = conn.execute(
                """INSERT INTO publish_receipts
                (episode_id,platform,status,source,published_at,verified_at,work_id,url)
                VALUES(?,?,'verified',?,?,?,?,?) ON CONFLICT(episode_id,platform)
                DO UPDATE SET status='verified',source=excluded.source,verified_at=excluded.verified_at,
                  work_id=excluded.work_id,url=excluded.url,published_at=excluded.published_at
                WHERE status='confirmed'""",
                (episode_id, platform, source, date, db.now_iso(), work_id, url),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("这条作品已绑定到其他期次") from exc
        if not updated.rowcount:
            raise ValueError("回执已更新，请刷新")
        _published(conn, episode_id, platform, f"已核实平台作品 · {work_id}", url)
        return get(conn, episode_id, platform)


def _title(value):
    return re.sub(r"\s+", "", str(value or "")).casefold()


def _available(conn):
    by_platform = defaultdict(list)
    for w in conn.execute("""SELECT w.platform,w.work_id,w.title,w.url,w.published_at,w.collected_at
             FROM platform_works w LEFT JOIN publish_receipts r
             ON r.platform=w.platform AND r.work_id=w.work_id
             WHERE r.work_id IS NULL ORDER BY w.published_at DESC,w.work_id"""):
        if _is_work(w):
            by_platform[w["platform"]].append(w)
    return by_platform


def reconcile(conn) -> dict:
    """双向唯一匹配。绝不用标题前缀、后台列表页或填表截图推断已发。"""
    ensure_schema(conn)
    available = _available(conn)
    claims = []
    for r in conn.execute("""SELECT t.episode_id,t.platform,t.updated_at,e.title,e.publish_json,
            r.published_at,r.url,r.submitted_id FROM publish_tasks t
            JOIN publish_episodes e ON e.id=t.episode_id
            LEFT JOIN publish_receipts r ON r.episode_id=t.episode_id AND r.platform=t.platform
            WHERE r.status='confirmed' OR (r.status IS NULL AND t.state IN ('awaiting_user','scheduled'))"""):
        pid = r["platform"]
        stamp = _day(r["published_at"] or r["updated_at"])
        url_key = _url_key(r["url"] or "")
        try:
            pj = json.loads(r["publish_json"])
            override = (pj.get("platforms") or {}).get(pid) or {}
            name = _title(override.get("title") or pj.get("title") or r["title"])
        except (ValueError, AttributeError, TypeError):
            continue
        hits = []
        for w in available[pid]:
            if r["submitted_id"]:
                yes = r["submitted_id"] == w["work_id"]
            elif url_key:
                yes = url_key == _url_key(w["url"])
            else:
                yes = (
                    pid in ("douyin", "xhs", "bilibili", "channels", "youtube")
                    and len(name) >= 6
                    and name == _title(w["title"])
                    and stamp
                    and stamp == _day(w["published_at"])
                )
            if yes:
                hits.append(w["work_id"])
        if len(hits) == 1:
            claims.append((r["episode_id"], pid, hits[0]))
    owners = Counter((p, w) for _, p, w in claims)
    matched = 0
    for ep, p, w in claims:
        if owners[p, w] == 1:
            match(conn, ep, p, w, source="auto_match")
            matched += 1
    return {"matched": matched}


def freshness(conn) -> list[dict]:
    records = db.get_sync_state_map(conn)
    now = datetime.now(CN)
    result = []
    for r in conn.execute("SELECT platform FROM platform_status WHERE disabled=0 ORDER BY platform"):
        pid = r["platform"]
        if not platforms.PLATFORM_CAPABILITIES.get(pid, {}).get("works"):
            continue
        state = records.get(pid, {}).get("works", {})
        success = state.get("lastSuccessAt", "")
        try:
            age = now - _when(success)
        except (ValueError, TypeError):
            age = None
        raw = state.get("status", "never")
        if raw == "partial":
            status = "partial"
        elif raw in ("error", "not_logged_in"):
            status = "failed"
        elif raw == "empty" or (raw == "ok" and not state.get("count")):
            status = "empty"
        elif age is None or raw == "never":
            status = "missing"
        else:
            status = "stale" if age >= FRESH_FOR else "fresh"
        result.append(
            dict(
                platform=pid,
                status=status,
                syncStatus=raw,
                count=state.get("count", 0),
                error=state.get("error", ""),
                lastSuccessAt=success,
                lastAttemptAt=state.get("lastAttemptAt", ""),
            )
        )
    return result


def summary(conn) -> dict:
    ensure_schema(conn)
    works = _available(conn)
    items = []
    for r in conn.execute(_SELECT + " ORDER BY r.published_at DESC, e.id DESC, r.platform"):
        candidates = []
        if r["status"] == "confirmed":
            date = _day(r["published_at"])
            options = sorted(works[r["platform"]], key=lambda w: _day(w["published_at"]) != date)
            candidates = [
                dict(workId=w["work_id"], title=w["title"], publishedAt=w["published_at"], url=_url(w["url"]))
                for w in options[:12]
            ]
        items.append(_format(r, candidates))
    verified = sum(i["status"] == "verified" for i in items)
    return dict(confirmed=len(items) - verified, verified=verified, items=items, freshness=freshness(conn))
