"""CEO (Loop Designer) Charter, Live Chain of Evals, 3-Pool Resource Scheduler & Output Ledger.

Parallel to Trade Journal's `loop_owner.py`, this module defines Park Studio's
Company CEO / Loop Designer role as a living, inspectable operating system:
1. Objective Function (Profit & Moat <- Reach -> Comments -> Private Domain -> Deals)
2. Live Chain of Evals (computed strictly from SQLite SSoT — zero fake numbers)
3. 3-Pool Resource Scheduler (AI Owned / Park 120m / External via Clarity)
4. Bootstrap & Fixed-Time Fixed-Action Principles
5. Persistent Accumulated Output Ledger (`ceo_loop_logs`)
"""
from __future__ import annotations

import sqlite3
from typing import Any

from . import business, db

CEO_VERSION = "v1.2"

CEO_CHARTER_MARKDOWN = """# CEO（Loop Designer）运营宪章与角色定义（v1.2）

> **核心定位**：Loop Designer 就是这家一人自媒体公司（**Park Studio**）的 **CEO**。公司的终极目的是**可持续盈利与不可替代的长期护城河**。在这个时代，不存在「东西是好的但赚不到钱」——赚不到钱，一定是 Loop 或 Business Model 的 Design 没设计好。
> **子公司边界**：Wendy 专职负责 **Park Studio（内容与商业子公司）**；交易业务由独立的 **Trading CEO（Trade Journal Loop Owner）** 负责。两位 CEO 共享同一套方法论框架，但拥有各自独立的 Objective Function 与 Chain of Evals。

---

## 零、CEO 第一职责：Tackle One Core Conflict at Once（实时把握并逐个击穿唯一核心矛盾）

- **实时诊断核心矛盾**：CEO 最重要的职责，是随时清楚这家公司**此刻唯一卡死增长的核心矛盾是什么**，而不是把所有问题铺成一张待办清单。
- **有限资源单点爆破**：因为资源（Park 的 120 分钟/天、算力、注意力、现金流）永远有限，**一次只集中兵力打穿一个核心矛盾（One Core Conflict at Once）**。
- **串联推进铁律**：只有当当前核心矛盾被真正解决、对应 Eval 指标跨过验收门槛后，才 **move on to 下一个核心矛盾**；解决之前严禁分心开新坑。

---

## 一、Objective Function（目标函数）

- **终极 Objective Function**：可持续盈利（实收现金流）+ 不可替代的个人品牌护城河（做歌手不做演员 · Consistent Self）。
- **中间层递进 Objective Function**：`有效流量（Reach）→ 深度评论互动（Comments）→ 私域与高客单真老板（Private Domain / S&A Leads）→ 付费诊断与成交（Revenue）`。

---

## 二、Chain of Evals（递进式评测链路）

每一个 Loop 必须有明确的 **Eval Criteria**，用一条连续的 Proxy 指标链定位唯一断点，而不是盯着虚荣总播放：

1. **L1 · 触达层（Reach）**：已核实作品总播放 / 近 30 天有效触达；
2. **L2 · 互动层（Engagement）**：评论数、收藏/转发密度、千播高意向率；
3. **L3 · 私域与真老板层（Private Domain & Bosses）**：通过「**身份价值（Who 70%）× 意向信号（Signal 30%）**」从评论区与主页简介筛出的 **S/A 级真老板** 与 **B 级潜在中间人/外包资源**；
4. **L4 · 商业变现层（Monetization）**：真实咨询、付费诊断、已核实收款（RMB）与 **Park 每小时产值（¥/h）**。

> **诊断纪律**：哪一段掉链子，下一轮就只集中修那一段，绝不用写新工具替代修断点。

---

## 三、三类资源调度（3-Pool Resource Scheduler · Clarity First）

为了实现 Objective，CEO 必须以不设人为边界的视角统一调度三类资源：

| 资源池 | 拥有者 | 核心资产与使用边界 |
|---|---|---|
| **Pool 1 · AI 拥有的资源** | **AI（Wendy / 本地集群）** | 7×24 内容加工、离线转写粗剪、跨平台评论与简介捞人、双维打分、数据归因、每日定时巡检 |
| **Pool 2 · Park 拥有的资源** | **Park（每日硬上限 120 分钟）** | 金融/科技/商业/交易复合判断、真实表达与出镜、品味拍板、Top 3–5 真老板/中间人深聊、最终发布与商业承诺 |
| **Pool 3 · 外部稀缺资源** | **双方都没有，必须向外获取** | 外包剪辑/打码/部署杂活（先单条试跑算 ROI）、手握企业信任的中间人/渠道合伙人、额外算力/硬件 |

> **Clarity 原则**：在这个时代，只要对「要什么结果、验收标准和预算」足够清晰，外部资源极易获取。

---

## 四、Bootstrap、护城河与固定节奏（Fixed Time, Fixed Action）

1. **Bootstrap 飞轮**：起点资源有限没关系，核心是用真实表达换来第一批现金流，再把利润复投到算力、工具与外部人力，滚雪球放大到海量资源。
2. **Fixed Time, Fixed Action**：知道什么是正确的事却难坚持，根源不是懒，而是**模糊**。CEO 必须把每天的动作压缩到极度简单、清晰、straightforward——**固定时间做固定事**，执行力问题自然消失。
3. **硬护栏**：严禁代写冒充本人的初稿；严禁未经授权自动发布、自动群回评论或外发私信；严禁擅自付款签约；严守 11:00 前与 17:30 后不侵占 Body / Trading / 休息时段。

---

## 五、CEO 固定主动时间表（Asia/Singapore）

| 固定时段 | CEO 主动在干什么 | 交付给 Park 的清晰结果 |
|---|---|---|
| **每日 `08:00–09:00`** | 后台静默跑完 AI 日报（Gemini→Codex 兜底）、对标新片增量拆解、抖音/小红书评论与主页简介全量捞人、作品数据核实 | 零打扰更新 Chain of Evals 与真老板池 |
| **每日 `11:00–13:00`（Session 01）** | 主动给出 1 页纸《今日 120 分钟作战令》：昨日变化、今日唯一最值得拍的表达题与 13:00 前交付目标 | 打开即可一步进入写稿/拍片；**13:00 准时停工午休** |
| **每日 `14:30–17:00`（Session 02）** | 备齐待确认发布草稿 + 今日 **Top 3–5 位 S/A 级真老板与中间人破冰清单** + 待跟进咨询/交付 | 人工确认发布与深聊，绝不自动外发；**17:00 准时收工** |
| **每周日** | **周度 CEO 董事会复盘**：核算 Chain of Evals 断点、Park 每小时产值、外包试跑 ROI 与策略迭代 | 永久沉淀至下方 **产出沉淀日志**，更新下周唯一重点 |
"""

_CADENCE: list[dict[str, str]] = [
    {"slot": "08:00–09:00", "title": "后台静默采集与真老板捞人", "owner": "AI", "deliverable": "AI 日报（Gemini→Codex 兜底）、对标拆解、评论与主页简介全量入库、Chain of Evals 刷新"},
    {"slot": "11:00–13:00", "title": "Session 01 · 核心表达与创作", "owner": "Park + AI", "deliverable": "1 页纸作战令：只盯 1 条原创表达与拍片，13:00 准时停工午休"},
    {"slot": "14:30–17:00", "title": "Session 02 · 发布、老板深聊与交付", "owner": "Park + AI", "deliverable": "人工确认发布草稿 + 联系 Top 3–5 S/A 级真老板/中间人，17:00 准时收工"},
    {"slot": "每周日", "title": "周度 CEO 董事会复盘", "owner": "CEO (Wendy)", "deliverable": "定位 Chain of Evals 唯一断点、核算 ¥/h 产值与外部资源 ROI，沉淀日志"},
]

_INITIAL_SEEDS: tuple[dict[str, str], ...] = (
    {
        "log_date": "2026-12-13",
        "slot_time": "宪章初始化",
        "category": "charter",
        "version": CEO_VERSION,
        "title": "确立 Loop Designer = CEO 运营宪章（v1.1）与闭环评测链",
        "summary_md": (
            "- **核心框架**：明确 Objective Function（盈利与护城河）、Chain of Evals（流量→评论→私域/真老板→实收）、三类资源调度（AI / 创始人核心时长 / 外部资源）、Bootstrap 与 Fixed Time Fixed Action。\n"
            "- **获客边界**：评论区自动获客采用「身份价值 70% × 意向信号 30%」双维打分，只做只读扫描与人工高价值破冰，严禁自动群回评论。"
        ),
    },
)


def ensure_ceo_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ceo_loop_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            log_date TEXT NOT NULL,
            slot_time TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT 'decision',
            version TEXT NOT NULL DEFAULT 'v1.1',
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


def list_ceo_logs(conn: sqlite3.Connection, *, limit: int = 60) -> list[dict[str, Any]]:
    ensure_ceo_tables(conn)
    rows = conn.execute(
        "SELECT id, log_date, slot_time, category, version, title, summary_md, created_at FROM ceo_loop_logs ORDER BY log_date DESC, id DESC LIMIT ?",
        (max(1, min(limit, 200)),),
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
    version: str = CEO_VERSION,
) -> dict[str, Any]:
    ensure_ceo_tables(conn)
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("日志标题不能为空")
    day = (log_date or "").strip() or db.now_iso()[:10]
    now = db.now_iso()
    cur = conn.execute(
        """
        INSERT INTO ceo_loop_logs(log_date, slot_time, category, version, title, summary_md, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (day, (slot_time or "").strip(), (category or "decision").strip(), (version or CEO_VERSION).strip(), clean_title, (summary_md or "").strip(), now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM ceo_loop_logs WHERE id=?", (int(cur.lastrowid),)).fetchone()
    return dict(row)


def compute_chain_of_evals(conn: sqlite3.Connection) -> dict[str, Any]:
    """Compute real L1 -> L2 -> L3 -> L4 Chain of Evals directly from SQLite SSoT."""
    # L1: Reach (real platform_works)
    w_row = conn.execute(
        "SELECT COUNT(*) AS cnt, COALESCE(SUM(views), 0) AS views, COALESCE(SUM(likes), 0) AS likes, COALESCE(SUM(comments), 0) AS comments FROM platform_works"
    ).fetchone()
    works_cnt = int(w_row["cnt"] or 0)
    total_views = int(w_row["views"] or 0)
    total_likes = int(w_row["likes"] or 0)

    # L2 & L3: Comments, high-intent & Boss Tier (S/A/B)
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

    # L4: Real consultations & posted receipts from business SSoT
    biz_sum = business.summary(conn)
    real_clients = int(biz_sum.get("totalClients", 0) or 0)
    inquiries = int(biz_sum.get("consultations", 0) or 0)
    paid_cents = int(biz_sum.get("receivedCents", 0) or 0)
    paid_rmb = round(paid_cents / 100.0, 2)

    # Actual Park time logged across daily plans (if table exists)
    park_hours = 0.0
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='daily_plans'").fetchone():
        try:
            sec_row = conn.execute("SELECT COALESCE(SUM(used_seconds), 0) FROM daily_plans").fetchone()
            park_hours = round(float(sec_row[0] or 0) / 3600.0, 2)
        except Exception:
            park_hours = 0.0
    rmb_per_hour = round(paid_rmb / park_hours, 1) if (park_hours > 0 and paid_rmb > 0) else None

    # Bottleneck auto-diagnosis along the chain
    if total_views == 0 and works_cnt == 0:
        bottleneck = {"stage": "L1", "title": "先完成首条真实表达与作品采集", "detail": "目前尚无已采集作品播放数据，先把真实内容发出去并核实回执。"}
    elif scanned_comments == 0:
        bottleneck = {"stage": "L2", "title": "扫描最新爆款评论与主页简介", "detail": "已有播放流量，但尚未把评论区用户与简介拉回本地线索池。"}
    elif (boss_sa > 0 or high_intent > 0) and replied_cnt == 0:
        bottleneck = {
            "stage": "L3",
            "title": f"L2→L3 承接断点：{boss_sa or high_intent} 位高价值/真老板线索尚未破冰",
            "detail": "流量与评论已经跑通，当前最大杠杆不是改工具，而是今天花 25 分钟联系 Top 3–5 位 S/A 级真老板，把流量转进私域与付费诊断。",
        }
    elif paid_rmb <= 0:
        bottleneck = {
            "stage": "L4",
            "title": "L3→L4 成交断点：私域线索尚未跑通首笔高客单实收",
            "detail": "明确「付费诊断 → 高客单落地交付」标准品与报价，用真实痛点深聊完成首单实收闭环。",
        }
    else:
        bottleneck = {
            "stage": "Scale",
            "title": "Bootstrap 放大期：把利润复投到算力与外部资源",
            "detail": f"已验证真实实收 ¥{paid_rmb:,.0f}，继续用每小时产值筛选高转化选题并外包低杠杆杂活。",
        }

    stages = [
        {
            "id": "L1",
            "name": "流量触达",
            "en": "Reach",
            "value": total_views,
            "sub": f"{works_cnt} 条作品 · {total_likes:,} 赞",
            "proxy": "有效播放量 & 作品数",
            "status": "ok" if total_views > 0 else "empty",
        },
        {
            "id": "L2",
            "name": "评论互动",
            "en": "Engagement",
            "value": scanned_comments,
            "sub": f"高意向 {high_intent} 条 · 已回 {replied_cnt}",
            "proxy": "评论量 & 高意向占比",
            "status": "ok" if scanned_comments > 0 else "empty",
        },
        {
            "id": "L3",
            "name": "私域 / 真老板",
            "en": "Boss Leads",
            "value": boss_sa if has_tier else high_intent,
            "sub": f"S/A 真老板 {boss_sa} · B 级中间人 {partner_b}" if has_tier else f"待分层高意向 {high_intent}",
            "proxy": "Who(简介)×Signal 双维 S/A 老板数",
            "status": "warn" if ((boss_sa > 0 or high_intent > 0) and replied_cnt == 0) else ("ok" if boss_sa > 0 else "empty"),
        },
        {
            "id": "L4",
            "name": "实收盈利",
            "en": "Revenue",
            "value": paid_rmb,
            "isMoney": True,
            "sub": f"真实客户 {real_clients} · 咨询 {inquiries}" + (f" · ¥{rmb_per_hour}/h" if rmb_per_hour else ""),
            "proxy": "核实收款 RMB & ¥/Park-Hour",
            "status": "good" if paid_rmb > 0 else "warn",
        },
    ]

    return {
        "stages": stages,
        "bottleneck": bottleneck,
        "parkHoursLogged": park_hours,
        "rmbPerHour": rmb_per_hour,
    }


def get_ceo_overview(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_ceo_tables(conn)
    evals = compute_chain_of_evals(conn)
    logs = list_ceo_logs(conn, limit=60)

    # Pull external resource options from wendy_resources if table exists
    ext_resources: list[dict[str, Any]] = []
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='wendy_resources'").fetchone():
        try:
            for r in conn.execute("SELECT * FROM wendy_resources ORDER BY id DESC LIMIT 12").fetchall():
                ext_resources.append(dict(r))
        except Exception:
            pass

    return {
        "ok": True,
        "version": CEO_VERSION,
        "role": "CEO · Loop Designer (Wendy)",
        "objective": {
            "ultimate": "可持续盈利（实收现金流）+ 不可替代的长期护城河（Consistent Self）",
            "intermediate": ["流量触达 (Reach)", "评论互动 (Comments)", "私域与真老板 (Boss Leads)", "付费诊断与高客单成交 (Revenue)"],
            "mantra": "在这个时代不存在「东西好但赚不到钱」——赚不到钱一定是 Loop 或 Business Model Design 没设计好。",
            "coreConflictRule": "Tackle One Core Conflict at Once：资源有限，CEO 最重要的职责是实时识别当下唯一核心矛盾，彻底打穿后再进入下一个核心矛盾。",
            "scope": "仅管 Park Studio（内容与商业子公司），与 Trade Journal（交易子公司 CEO）独立核算各自 Objective Function。",
        },
        "coreConflict": {
            "rule": "Tackle One Core Conflict at Once（一次只解决一个核心矛盾，解决完再推进下一个）",
            "currentStage": evals["bottleneck"]["stage"],
            "title": evals["bottleneck"]["title"],
            "detail": evals["bottleneck"]["detail"],
            "doNotDo": "在当前核心矛盾打穿前，严禁把 Park 的 120 分钟分散到次要优化或重复造工具。",
        },
        "chainOfEvals": evals,
        "resourcePools": [
            {
                "id": "ai",
                "title": "Pool 1 · AI 拥有的资源",
                "owner": "Wendy / 本机 AI",
                "items": [
                    "7×24 信息源与双 AI 日报（Gemini → Codex 兜底）",
                    "离线 mlx-whisper 粗剪、3 比例封面、12 平台并发填表准备",
                    "跨平台评论区 + 主页简介自动捞人与 S/A/B/C 老板双维打分",
                    "真实数据归因、Chain of Evals 断点诊断与定时主动唤醒",
                ],
            },
            {
                "id": "park",
                "title": "Pool 2 · Park 拥有的资源",
                "owner": "每日硬预算 120 分钟",
                "items": [
                    "金融 / 投行 / 并购 / 交易 × AI 产品复合认知与判断",
                    "做歌手不做演员的真实表达、出镜与品味拍板",
                    "与 Top 3–5 S 级真老板 / 信任中间人的 1v1 深度对话",
                    "最终发布确认、重大投入与商业承诺拍板",
                ],
            },
            {
                "id": "external",
                "title": "Pool 3 · 外部稀缺资源（Clarity First）",
                "owner": "双方都没有 → 向外寻找",
                "items": [
                    "外部剪辑 / 打码 / 机械分发外包（先单条试跑测 ROI，再决定是否包月）",
                    "信任中间人 / 渠道合伙人（行业顾问、门店操盘手、运营商算力渠道，分成合作免去冷启动 ToB 周期）",
                    "FDE 现场部署协作者（接管企业装机与环境配置，解放 Park 时间）",
                    "仅当本地算力确实成为瓶颈时追加 Mac mini / Spark 硬件",
                ],
                "trackedCount": len(ext_resources),
            },
        ],
        "externalResources": ext_resources,
        "cadence": _CADENCE,
        "charterMarkdown": CEO_CHARTER_MARKDOWN,
        "logs": logs,
    }
