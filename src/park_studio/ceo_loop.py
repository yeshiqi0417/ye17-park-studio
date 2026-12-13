"""CEO (Loop Designer) SSoT Reader, Live Chain of Evals & Operational Ledger.

Single Source of Truth (SSoT) architecture:
- Wendy's role, scope, eval evidence, and cadence are read live on demand from
  `Wendy.md` (configured via `parkOsDir` / `wendyDocPath`).
- Shared operating principles (6 Core Principles) are read live on demand from
  `Loop Design.md` (configured via `parkOsDir` / `loopDesignDocPath`).
- Park's persona/identity (`Park OS.md`) is referenced by path/metadata only.
- Park Studio never modifies Park OS files and never hardcodes a duplicate copy
  of Wendy's charter or Loop Design rules. Operational metrics, resource trials,
  clients, and CEO decision logs remain strictly inside Park Studio's SQLite DB.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import business, config, db

CN = timezone(timedelta(hours=8))

CEO_SCHEMA_VERSION = "ssot-v2"

_FALLBACK_WENDY_MD = """# Wendy · Park Studio CEO（未配置外部正本）

当前尚未在「系统设置」中配置 `parkOsDir`（指向包含 `Wendy.md` 与 `Loop Design.md` 的个人操作系统目录）。

配置完成后，Park Studio 将自动把本地 `Wendy.md` 作为角色与职责的唯一正本、`Loop Design.md` 作为共享经营原则的唯一正本，修改文档后刷新即生效，不再在代码中重复维护。
"""

_FALLBACK_LOOP_DESIGN_MD = """# Loop Design · 闭环设计原则（未配置外部正本）

请在「系统设置」中配置 `parkOsDir` 以直接读取本机 `Loop Design.md` 正本。
"""

_INITIAL_SEEDS: tuple[dict[str, str], ...] = (
    {
        "log_date": "2026-12-13",
        "slot_time": "SSoT 初始化",
        "category": "charter",
        "version": CEO_SCHEMA_VERSION,
        "title": "Park Studio CEO 驾驶舱切换为 Single Source of Truth 实时读取模式",
        "summary_md": (
            "- **角色与原则正本**：实时读取外部 `Wendy.md` 与 `Loop Design.md`，不在代码中维护重复副本。\n"
            "- **数据边界**：作品播放、评论线索、咨询客户、资源试做与 CEO 经营日志留在 Park Studio 本地 SQLite，不混入 Park OS。"
        ),
    },
)


def _expand_path(raw: str | None) -> Path | None:
    s = str(raw or "").strip()
    if not s:
        return None
    return Path(s).expanduser()


def resolve_park_os_paths(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve authoritative Park OS / Original Output / Transcript paths from config."""
    cfg = cfg or config.load_config()
    park_os_dir = _expand_path(cfg.get("parkOsDir"))

    def _pick_doc(override_key: str, filename: str) -> Path | None:
        explicit = _expand_path(cfg.get(override_key))
        if explicit is not None:
            return explicit
        if park_os_dir is not None:
            return park_os_dir / filename
        return None

    wendy_p = _pick_doc("wendyDocPath", "Wendy.md")
    loop_p = _pick_doc("loopDesignDocPath", "Loop Design.md")
    park_os_p = _pick_doc("parkOsDocPath", "Park OS.md")
    cohen_p = (park_os_dir / "Cohen.md") if park_os_dir is not None else None
    orig_dir = _expand_path(cfg.get("originalOutputDir") or cfg.get("externalWritingRoot"))
    transcript_dir = _expand_path(cfg.get("transcriptDir"))

    def _meta(p: Path | None, is_dir: bool = False) -> dict[str, Any]:
        if p is None:
            return {"configured": False, "exists": False, "path": "", "updatedAt": ""}
        exists = p.is_dir() if is_dir else p.is_file()
        updated = ""
        resolved_str = str(p)
        if exists:
            try:
                resolved = p.resolve()
                resolved_str = str(resolved)
                updated = datetime.fromtimestamp(resolved.stat().st_mtime, CN).strftime("%Y-%m-%d %H:%M")
            except OSError:
                pass
        return {
            "configured": True,
            "exists": exists,
            "path": resolved_str,
            "updatedAt": updated,
        }

    return {
        "parkOsDir": _meta(park_os_dir, is_dir=True),
        "wendy": _meta(wendy_p),
        "loopDesign": _meta(loop_p),
        "parkOs": _meta(park_os_p),
        "cohen": _meta(cohen_p),
        "originalOutput": _meta(orig_dir, is_dir=True),
        "transcript": _meta(transcript_dir, is_dir=True),
    }


def _read_doc_live(meta: dict[str, Any]) -> str:
    if not meta.get("exists") or not meta.get("path"):
        return ""
    try:
        return Path(meta["path"]).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _strip_md_inline(text: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text or "")
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_md_tables(block: str) -> list[dict[str, Any]]:
    """Extract standard GFM pipe tables from a markdown section body."""
    tables: list[dict[str, Any]] = []
    lines = block.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if ln.startswith("|") and ln.endswith("|") and i + 1 < len(lines):
            sep = lines[i + 1].strip()
            if sep.startswith("|") and re.match(r"^\|[\s:|\-]+\|$", sep):
                headers = [_strip_md_inline(c) for c in ln.strip("|").split("|")]
                rows: list[list[str]] = []
                j = i + 2
                while j < len(lines):
                    rln = lines[j].strip()
                    if not (rln.startswith("|") and rln.endswith("|")):
                        break
                    cells = [_strip_md_inline(c) for c in rln.strip("|").split("|")]
                    rows.append(cells)
                    j += 1
                tables.append({"headers": headers, "rows": rows})
                i = j
                continue
        i += 1
    return tables


def _parse_markdown_doc(md_text: str) -> dict[str, Any]:
    """Parse an authoritative markdown document into title, lead paragraph, and ## sections."""
    lines = (md_text or "").splitlines()
    title = ""
    intro_lines: list[str] = []
    sections: list[dict[str, Any]] = []
    cur_heading: str | None = None
    cur_buf: list[str] = []

    def _flush() -> None:
        if cur_heading is None:
            return
        body = "\n".join(cur_buf).strip()
        # Strip trailing horizontal rule / footer links if present inside the last section
        body_clean = re.split(r"\n---\n", body, maxsplit=1)[0].strip()
        first_para = ""
        for p in re.split(r"\n\s*\n", body_clean):
            ps = p.strip()
            if ps and not ps.startswith("|") and not ps.startswith("- "):
                first_para = _strip_md_inline(ps)
                break
        sections.append({
            "heading": cur_heading,
            "body": body_clean,
            "summary": first_para,
            "tables": _parse_md_tables(body_clean),
        })

    for ln in lines:
        s = ln.strip()
        if not title and s.startswith("# "):
            title = _strip_md_inline(s[2:])
            continue
        if s.startswith("## "):
            _flush()
            cur_heading = _strip_md_inline(s[3:])
            cur_buf = []
            continue
        if cur_heading is None:
            intro_lines.append(ln)
        else:
            cur_buf.append(ln)
    _flush()

    # Pick lead statement: skip pure nav-link lines like "[Park 的六问](...) · ..."
    lead = ""
    for para in re.split(r"\n\s*\n", "\n".join(intro_lines)):
        ps = para.strip()
        if not ps:
            continue
        # Nav breadcrumb line consists almost entirely of markdown links and separators
        stripped_links = re.sub(r"\[[^\]]+\]\([^)]+\)", "", ps)
        if not re.sub(r"[\s·•|/　\-]+", "", stripped_links):
            continue
        lead = _strip_md_inline(ps)
        break

    return {"title": title, "lead": lead, "sections": sections}


def load_live_ssot_docs(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read and parse live Wendy.md & Loop Design.md directly from disk."""
    paths = resolve_park_os_paths(cfg)
    wendy_raw = _read_doc_live(paths["wendy"])
    loop_raw = _read_doc_live(paths["loopDesign"])

    wendy_live = bool(wendy_raw)
    loop_live = bool(loop_raw)
    wendy_md = wendy_raw if wendy_live else _FALLBACK_WENDY_MD
    loop_md = loop_raw if loop_live else _FALLBACK_LOOP_DESIGN_MD

    wendy_parsed = _parse_markdown_doc(wendy_md)
    loop_parsed = _parse_markdown_doc(loop_md)

    def _find_section(parsed: dict[str, Any], *keywords: str) -> dict[str, Any] | None:
        for sec in parsed["sections"]:
            h = sec["heading"]
            if any(k in h for k in keywords):
                return sec
        return None

    focus_sec = _find_section(wendy_parsed, "先解决", "核心矛盾", "问题") or (
        wendy_parsed["sections"][0] if wendy_parsed["sections"] else None
    )
    eval_sec = _find_section(wendy_parsed, "判断", "评估", "Eval")
    cadence_sec = _find_section(wendy_parsed, "固定时间", "节奏")

    cadence_rows: list[dict[str, str]] = []
    if cadence_sec and cadence_sec["tables"]:
        for row in cadence_sec["tables"][0]["rows"]:
            if len(row) >= 3:
                cadence_rows.append({
                    "slot": row[0],
                    "wendyDeliverable": row[1],
                    "parkAction": row[2],
                })

    eval_criteria: list[dict[str, str]] = []
    if eval_sec and eval_sec["tables"]:
        for row in eval_sec["tables"][0]["rows"]:
            if len(row) >= 2:
                eval_criteria.append({"stage": row[0], "evidence": row[1]})

    principles: list[dict[str, Any]] = []
    for sec in loop_parsed["sections"]:
        principles.append({
            "heading": sec["heading"],
            "summary": sec["summary"],
            "body": sec["body"],
        })

    return {
        "sourceMode": "live_ssot" if (wendy_live and loop_live) else ("partial_ssot" if (wendy_live or loop_live) else "fallback"),
        "paths": paths,
        "wendy": {
            "live": wendy_live,
            "path": paths["wendy"]["path"],
            "updatedAt": paths["wendy"]["updatedAt"],
            "title": wendy_parsed["title"] or "Wendy · Park Studio CEO",
            "mission": wendy_parsed["lead"],
            "currentFocusHeading": focus_sec["heading"] if focus_sec else "",
            "currentFocus": focus_sec["summary"] if focus_sec else "",
            "evalSummary": eval_sec["summary"] if eval_sec else "",
            "evalCriteria": eval_criteria,
            "cadence": cadence_rows,
            "markdown": wendy_md,
            "sections": wendy_parsed["sections"],
        },
        "loopDesign": {
            "live": loop_live,
            "path": paths["loopDesign"]["path"],
            "updatedAt": paths["loopDesign"]["updatedAt"],
            "title": loop_parsed["title"] or "Loop Design · 闭环设计原则",
            "summary": loop_parsed["lead"],
            "principles": principles,
            "markdown": loop_md,
        },
    }


def build_wendy_system_prompt(conn: sqlite3.Connection, cfg: dict[str, Any] | None = None) -> str:
    """Build Wendy's live AI system prompt directly from Wendy.md + Loop Design.md SSoT."""
    docs = load_live_ssot_docs(cfg)
    evals = compute_chain_of_evals(conn)
    stages_str = " → ".join(
        f"{s['id']} {s['name']}: {'¥' + str(s['value']) if s.get('isMoney') else s['value']}"
        for s in evals["stages"]
    )
    bn = evals["bottleneck"]
    parts = [
        "以下是你的角色与职责唯一正本（实时读取自 Wendy.md）以及共享闭环经营原则正本（实时读取自 Loop Design.md）。请严格按这两份正本的立场、边界和语言风格思考与回答。",
        "=== Wendy.md（角色与职责正本）===\n" + docs["wendy"]["markdown"][:4000],
        "=== Loop Design.md（共享经营原则正本）===\n" + docs["loopDesign"]["markdown"][:4000],
        f"=== Park Studio 当前本机实时经营数据（SQLite SSoT）===\n"
        f"- Chain of Evals：{stages_str}\n"
        f"- 当前数据断点（{bn['stage']}）：{bn['title']}（{bn['detail']}）",
        "回答要求：简洁务实、直指当下唯一核心矛盾与可验证证据，不写空话鸡汤，不越权替本人做表达、发布、外联或付款决定。",
    ]
    return "\n\n".join(parts)


def ensure_ceo_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ceo_loop_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            log_date TEXT NOT NULL,
            slot_time TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT 'decision',
            version TEXT NOT NULL DEFAULT 'ssot-v2',
            title TEXT NOT NULL,
            summary_md TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ceo_logs_date ON ceo_loop_logs(log_date DESC, id DESC)")
    cnt = int(conn.execute("SELECT COUNT(*) FROM ceo_loop_logs").fetchone()[0] or 0)
    if cnt == 0:
        now = db.now_iso()
        for seed in _INITIAL_SEEDS:
            conn.execute(
                """
                INSERT INTO ceo_loop_logs(log_date, slot_time, category, version, title, summary_md, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (seed["log_date"], seed["slot_time"], seed["category"], seed["version"], seed["title"], seed["summary_md"], now),
            )
    conn.commit()


def list_ceo_logs(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    ensure_ceo_tables(conn)
    rows = conn.execute(
        "SELECT id, log_date, slot_time, category, version, title, summary_md, created_at FROM ceo_loop_logs ORDER BY log_date DESC, id DESC LIMIT ?",
        (max(1, min(int(limit or 50), 200)),),
    ).fetchall()
    return [dict(r) for r in rows]


def append_ceo_log(
    conn: sqlite3.Connection,
    *,
    title: str,
    summary_md: str = "",
    category: str = "decision",
    slot_time: str = "",
    log_date: str = "",
    version: str = CEO_SCHEMA_VERSION,
) -> dict[str, Any]:
    ensure_ceo_tables(conn)
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("日志标题不能为空")
    now = db.now_iso()
    day = (log_date or "").strip() or datetime.now(CN).strftime("%Y-%m-%d")
    cur = conn.execute(
        """
        INSERT INTO ceo_loop_logs(log_date, slot_time, category, version, title, summary_md, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (day, (slot_time or "").strip(), (category or "decision").strip(), (version or CEO_SCHEMA_VERSION).strip(), clean_title, (summary_md or "").strip(), now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM ceo_loop_logs WHERE id=?", (int(cur.lastrowid),)).fetchone()
    return dict(row)


def _compute_park_hours_logged(conn: sqlite3.Connection) -> float:
    """Sum actual elapsed seconds logged across daily_plans.tasks JSON."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='daily_plans'").fetchone():
        return 0.0
    total_sec = 0
    try:
        for row in conn.execute("SELECT tasks FROM daily_plans").fetchall():
            raw = row["tasks"] if hasattr(row, "keys") else row[0]
            items = json.loads(raw or "[]")
            if isinstance(items, list):
                for t in items:
                    if isinstance(t, dict):
                        total_sec += max(0, int(t.get("elapsed") or 0))
    except Exception:
        return 0.0
    return round(total_sec / 3600.0, 2)


def compute_chain_of_evals(conn: sqlite3.Connection) -> dict[str, Any]:
    """Compute real L1 -> L2 -> L3 -> L4 Chain of Evals directly from SQLite SSoT."""
    w_row = conn.execute(
        "SELECT COUNT(*) AS cnt, COALESCE(SUM(views), 0) AS views, COALESCE(SUM(likes), 0) AS likes, COALESCE(SUM(comments), 0) AS comments FROM platform_works"
    ).fetchone()
    works_cnt = int(w_row["cnt"] or 0)
    total_views = int(w_row["views"] or 0)
    total_likes = int(w_row["likes"] or 0)

    cols = {r[1] for r in conn.execute("PRAGMA table_info(comment_leads)").fetchall()}
    has_tier = "lead_tier" in cols
    c_row = conn.execute(
        """
        SELECT
            COUNT(*) AS scanned,
            SUM(CASE WHEN intent='high_intent' THEN 1 ELSE 0 END) AS high_intent,
            SUM(CASE WHEN status='replied' OR status='converted' THEN 1 ELSE 0 END) AS replied
        FROM comment_leads
        """
    ).fetchone()
    scanned_comments = int(c_row["scanned"] or 0)
    high_intent = int(c_row["high_intent"] or 0)
    replied_cnt = int(c_row["replied"] or 0)

    boss_sa = 0
    partner_b = 0
    if has_tier:
        t_row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN lead_tier IN ('S', 'A') THEN 1 ELSE 0 END) AS sa,
                SUM(CASE WHEN lead_tier = 'B' THEN 1 ELSE 0 END) AS b
            FROM comment_leads
            """
        ).fetchone()
        boss_sa = int(t_row["sa"] or 0)
        partner_b = int(t_row["b"] or 0)

    biz_sum = business.summary(conn)
    real_clients = int(biz_sum.get("totalClients", 0) or 0)
    inquiries = int(biz_sum.get("consultations", 0) or 0)
    paid_cents = int(biz_sum.get("receivedCents", 0) or 0)
    paid_rmb = round(paid_cents / 100.0, 2)

    park_hours = _compute_park_hours_logged(conn)
    rmb_per_hour = round(paid_rmb / park_hours, 1) if (park_hours > 0 and paid_rmb > 0) else None

    if total_views == 0 and works_cnt == 0:
        bottleneck = {
            "stage": "L1",
            "title": "尚无已核实作品触达数据",
            "detail": "先完成真实作品发布或采集平台回执，建立第一段可验证证据。",
        }
    elif scanned_comments == 0:
        bottleneck = {
            "stage": "L2",
            "title": "已有播放但评论与线索尚未入库",
            "detail": "先扫描最新作品评论与主页简介，核对谁提到了具体业务问题。",
        }
    elif (boss_sa > 0 or high_intent > 0) and replied_cnt == 0:
        bottleneck = {
            "stage": "L3",
            "title": f"L2→L3 承接断点：{boss_sa or high_intent} 位决策人/高意向线索尚未进一步跟进",
            "detail": "已有高质量评论与主页线索但尚未推进私域沟通。按 Loop Design 原则先核对承接与破冰，不分散兵力。",
        }
    elif paid_rmb <= 0:
        bottleneck = {
            "stage": "L4",
            "title": "L3→L4 变现断点：尚无已核实收款记录",
            "detail": "逐一核对来询者的真实问题、报价与交付边界，跑通首笔可重复实收。",
        }
    else:
        bottleneck = {
            "stage": "Scale",
            "title": "Bootstrap 复利阶段：已有实收，继续核算每小时产值",
            "detail": f"已核实实收 ¥{paid_rmb:,.0f}，用真实每小时产值决定下轮把时间与外部资源投向哪里。",
        }

    stages = [
        {
            "id": "L1",
            "name": "有效触达",
            "en": "Reach",
            "value": total_views,
            "sub": f"{works_cnt} 条作品 · {total_likes:,} 赞",
            "proxy": "已核实播放量 & 作品数",
            "status": "ok" if total_views > 0 else "empty",
        },
        {
            "id": "L2",
            "name": "深度互动",
            "en": "Engagement",
            "value": scanned_comments,
            "sub": f"高意向 {high_intent} 条 · 已回 {replied_cnt}",
            "proxy": "已扫评论数 & 高意向占比",
            "status": "ok" if scanned_comments > 0 else "empty",
        },
        {
            "id": "L3",
            "name": "私域与信任",
            "en": "Boss Leads",
            "value": boss_sa if has_tier else high_intent,
            "sub": f"S/A 决策人 {boss_sa} · B 级中间人 {partner_b}" if has_tier else f"待分层高意向 {high_intent}",
            "proxy": "Who(简介)×Signal 双维决策人数",
            "status": "warn" if ((boss_sa > 0 or high_intent > 0) and replied_cnt == 0) else ("ok" if boss_sa > 0 else "empty"),
        },
        {
            "id": "L4",
            "name": "付费与交付",
            "en": "Revenue",
            "value": paid_rmb,
            "isMoney": True,
            "sub": f"真实客户 {real_clients} · 咨询 {inquiries}" + (f" · ¥{rmb_per_hour}/h" if rmb_per_hour else ""),
            "proxy": "已核实收款 RMB & 每小时实收",
            "status": "good" if paid_rmb > 0 else "warn",
        },
    ]

    return {
        "stages": stages,
        "bottleneck": bottleneck,
        "parkHoursLogged": park_hours,
        "rmbPerHour": rmb_per_hour,
    }


def get_ceo_overview(conn: sqlite3.Connection, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return live CEO dashboard payload combining Park OS SSoT docs + Park Studio SQLite data."""
    ensure_ceo_tables(conn)
    docs = load_live_ssot_docs(cfg)
    evals = compute_chain_of_evals(conn)
    logs = list_ceo_logs(conn, limit=60)

    ext_resources: list[dict[str, Any]] = []
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='resource_options'").fetchone():
        try:
            for r in conn.execute("SELECT * FROM resource_options ORDER BY id DESC LIMIT 20").fetchall():
                ext_resources.append(dict(r))
        except Exception:
            pass

    wendy_doc = docs["wendy"]
    loop_doc = docs["loopDesign"]

    return {
        "ok": True,
        "version": CEO_SCHEMA_VERSION,
        "sourceMode": docs["sourceMode"],
        "role": wendy_doc["title"],
        "sources": docs["paths"],
        "wendyDoc": wendy_doc,
        "loopDesignDoc": loop_doc,
        "objective": {
            "ultimate": wendy_doc["mission"] or "由 Wendy.md 定义",
            "currentFocus": wendy_doc["currentFocus"],
            "evalSummary": wendy_doc["evalSummary"],
            "mantra": loop_doc["summary"],
        },
        "coreConflict": {
            "fromWendy": wendy_doc["currentFocus"],
            "currentStage": evals["bottleneck"]["stage"],
            "title": evals["bottleneck"]["title"],
            "detail": evals["bottleneck"]["detail"],
        },
        "chainOfEvals": evals,
        "externalResources": ext_resources,
        "cadence": wendy_doc["cadence"],
        "logs": logs,
    }
