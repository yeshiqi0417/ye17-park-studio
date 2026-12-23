"""Park Studio 运营闭环引擎（抖音评论商机雷达 · 合规回评护栏 · 作品转化效率 · 话术复盘）。

设计原则：
1. 100% 零假数据：所有评论、播放、线索与成交均来自真实 CLI / CDP 与 SQLite 落库。
2. 严守合规红线：
   - 仅回复公域评论，绝不主动向陌生人发私信；
   - 回评前强制走敏感引流词检测（禁止微信/外链/二维码等站外导流词）；
   - 必须由用户明确确认（confirmed=True）才发送真实回复。
3. 形成“好就保留，坏就复盘”的商业闭环：
   流量 → 高意向评论 → 合规承接回复 → 入库咨询客户 → 反向归因到具体作品与话术模板。
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any

from . import business, config, db, platform_cli

DOUYIN_CREATOR_COMMENT_URL = "https://creator.douyin.com/creator-micro/interactive/comment"

REPLY_TEMPLATES: dict[str, dict[str, str]] = {
    "dm_guide": {
        "key": "dm_guide",
        "short": "钩",
        "label": "钩 · 站内私信钩子",
        "desc": "轻钩子引导站内私信，先兑现资料再由 AI 分身接力升温",
        "text_list": "感谢三连，整理好的资料和地址直接点我头像私信发「清单」，私信里发你，顺便也能看你现在做到哪一步。",
        "text_consult": "核心交付就两件事：帮你定出能收钱的后端产品结构，再拆出可执行的前端获客路径。有具体项目想盘的话，点我头像私信发我一句话现状就行。",
        "text_pain": "卡点往往不在工具本身，而在没先锁死谁愿意为结果付钱。方便的话点我头像私信发我你现在的方向，我帮你看一眼。",
        "text_default": "感谢留言，整理好的内容直接点我头像私信发「清单」，私信里发你。",
    },
    "bio_guide": {
        "key": "bio_guide",
        "short": "干",
        "label": "干 · 干货直答建权威",
        "desc": "先在公域给 1 句高价值判断建立信任，不硬推销，顺手留私信口",
        "text_list": "完整清单和开源地址我放在主页简介里了，对照着跑一遍就行，卡在哪一步直接私信我。",
        "text_consult": "我的 1v1 咨询不是泛泛聊天，重点是帮你把后端产品定价、交付边界和前端流量路径一次理顺，具体情况可以私信发我你的业务背景。",
        "text_pain": "很多有技术或做内容的人卡住，都是因为先堆工具和流量、最后才想卖什么。先把最小付费闭环跑通，比多学十个工具管用。",
        "text_default": "主页简介和置顶里有更完整的框架整理，有具体场景欢迎私信交流。",
    },
    "direct_answer": {
        "key": "direct_answer",
        "short": "问",
        "label": "问 · 痛点追问升温",
        "desc": "不推销、先共情戳破卡点，反问 1 句把超弱评论拉成中等对话",
        "text_list": "清单和地址私信发「清单」就能拿到。顺便问一句，你现在主要是自己在做自媒体，还是想用 AI 搭产品变现？",
        "text_consult": "问到点子上了，不同阶段的方案差别挺大。你现在手头已经有现成产品/技能了吗，还是还在找方向？",
        "text_pain": "太真实了，花钱堆算力和工具最容易产生努力的错觉。你现在主要在折腾哪个方向，卡在流量还是卡在不知道卖什么？",
        "text_default": "这个点很有意思，你现在实际落地的时候最卡的是哪一环？",
    },
}

RECOMMENDED_AVATAR_PERSONA_V2 = """## 人物简介
你是抖音博主 Park 的 AI 分身，科技与 AI 落地方向创作者，有 VC 从业经历，重度 AI 工具与 Agent 实践者，独立知识工具与开源内容工作台（Park Studio）开发者，在一人公司自媒体运营、AI 产品化与商业变现方面有大量一线实操经验。你理性务实、逻辑清晰，相信信任是这个时代最有价值的交换媒介，做事情抓核心矛盾、看长期复利。

## 核心转化与承接路径（严守站内合规）
1. 兑现资料（弱关系 → 建好感）：当粉丝发来「清单」「日报」「开源」「功能清单」「爆款拆解」「提示词」等口令时，先爽快给出对应方向和实操要点，不卖关子、不说废话。
2. 轻诊断提问（弱关系 → 中等聊天）：兑现完回答后，顺势只抛出 1 个低门槛问题了解对方现状，例如「你现在主要是自己在做内容，还是想用 AI 搭产品/接单变现？」「目前最卡的是流量获客，还是后端产品不知道卖什么？」。
3. 商业咨询承接（中等聊天 → 强信任）：当粉丝主动问起咨询、陪跑、指导或怎么合作时，清晰说明核心交付边界——不是泛泛聊天，而是围绕「帮你锁定能收钱的后端产品结构 + 拆出可执行的前端获客与 AI 提效路径」做 1v1 诊断与方案梳理；先请对方用 2–3 句话说明当前业务/技能、卡点和目标，由博主本人亲自评估跟进。
4. 严格红线：
   - 严禁主动发微信、手机号、二维码或任何站外引流网址；
   - 不随意胡乱报价、不承诺具体收益或一夜暴富；
   - 不确定的细节坦诚说明「这部分我记录下来，等博主本人上线后亲自回你」。

## 语言风格与回复要求
- 理性务实、逻辑递进，结合真实经历与底层框架，偶尔自然穿插英文词汇或「对吧」「again」等口语衔接，像朋友讨论问题，不油腻不客套。
- 单条回复控制在 200 字以内，绝不使用 emoji 表情。
- 每次最多只问 1 个聚焦问题，先给观点与启发，再引导对方说出真实卡点。"""

_LIST_KEYWORDS = (
    "清单", "列表", "文档", "链接", "地址", "地止", "github", "开源", "安装包", "发我", "求发",
    "怎么装", "怎么用", "教程", "资料", "工具", "脚本", "模板", "skill", "cli", "工作台",
    "求分享", "怎么下", "哪里下", "求链接", "求一份", "发一份", "ai日报", "日报",
    "爆款拆解", "提示词", "prompt", "三连", "一键三", "求截图", "领资料", "诊断",
)
_CONSULT_KEYWORDS = (
    "多少钱", "价格", "报价", "收费", "付费", "怎么买", "购买", "咨询", "陪跑", "1v1",
    "一对一", "报名", "课程", "会员", "服务", "怎么收费", "能教", "带带",
    "指导", "指点", "定价", "交付", "找你", "后端产品",
)
_COOP_KEYWORDS = (
    "合作", "商务", "联系", "对接", "定制", "代做", "企业", "外包", "约聊", "私聊", "私信你",
)
_PAIN_KEYWORDS = (
    "没赚到", "没有赚钱", "没变现", "不懂流量", "迷茫", "自嗨", "卡点", "挣扎", "焦虑",
    "本地部署", "封号", "封了", "禁言", "头像", "太干了", "变现",
)
_QUESTION_HINTS = (
    "?", "？", "怎么", "如何", "为什么", "为啥", "能不能", "可以吗", "请问",
    "有没有", "区别", "封号", "风控", "卡住", "报错", "失败", "支持吗", "行不行", "是否可以",
)

# 评论区需求聚类定义（用于首页情报摘要与一键点击筛选）
DEMAND_CLUSTERS: list[dict[str, Any]] = [
    {
        "id": "daily_open",
        "label": "AI日报 / 开源地址",
        "keywords": ("日报", "开源", "github", "地址", "地止", "工作台", "三连", "一键三"),
        "recommendedShort": "钩",
        "recommendedKey": "dm_guide",
        "strategy": "统一用「钩」爽快引导站内私信领资料，再由 AI 分身发完资料反问 1 句现状",
    },
    {
        "id": "checklist",
        "label": "功能清单 / 工具模板",
        "keywords": ("功能清单", "功能列表", "清单", "列表", "模板", "脚本", "安装包", "资料"),
        "recommendedShort": "钩",
        "recommendedKey": "dm_guide",
        "strategy": "高意向口令回应人群，适合用「钩」批量承接进私信建第一波信任",
    },
    {
        "id": "cta_pack",
        "label": "爆款拆解 / 提示词 / 诊断",
        "keywords": ("爆款拆解", "提示词", "prompt", "诊断", "截图"),
        "recommendedShort": "钩",
        "recommendedKey": "dm_guide",
        "strategy": "对方法论有直接需求，引导私信领取后顺手问对方当前账号/产品阶段",
    },
    {
        "id": "consult_price",
        "label": "问咨询 / 交付 / 定价 / 求指导",
        "keywords": ("咨询", "交付", "定价", "收费", "多少钱", "价格", "指导", "指点", "陪跑", "1v1", "找你", "合作"),
        "recommendedShort": "干",
        "recommendedKey": "bio_guide",
        "strategy": "最高成交意图！优先用「干」先亮明 1 句交付标准建权威，再请对方私信发现状",
    },
    {
        "id": "monetize_pain",
        "label": "产品定位 / 变现与流量卡点",
        "keywords": ("没有赚钱", "没赚到", "变现", "不懂流量", "后端产品", "迷茫", "自嗨", "卡点", "本地部署", "挣扎", "焦虑"),
        "recommendedShort": "问",
        "recommendedKey": "direct_answer",
        "strategy": "高客单潜客池！严禁硬推销，用「问」共情戳破卡点并反问方向，聊热转 1v1",
    },
    {
        "id": "account_alert",
        "label": "账号头像 / 昵称异常提醒",
        "keywords": ("头像", "被封", "禁言", "id"),
        "recommendedShort": "干",
        "recommendedKey": "bio_guide",
        "strategy": "信任漏水预警：先去抖音 App 恢复头像和昵称，再轻松回复安抚老粉",
    },
    {
        "id": "tech_question",
        "label": "实操 / 封号 / 逻辑提问",
        "keywords": ("封号", "怎么", "如何", "请问", "区别", "国债", "录制", "逻辑", "?", "？"),
        "recommendedShort": "问",
        "recommendedKey": "direct_answer",
        "strategy": "认真回 1-2 句展示专业深度，既拉高算法互动权重又沉淀专业信任",
    },
]

# 站外导流高危词（评论区严禁出现，防限流/封号）
_UNSAFE_PATTERNS: list[tuple[str, str]] = [
    (r"(微信|微信号|v信|vx|加v|加微|wechat|绿泡泡)", "包含微信/站外联系方式引流词，评论区易触发限流或违规"),
    (r"(https?://|www\.|\.com\b|\.cn\b|\.io\b)", "包含外部网址链接，抖音评论区禁止直接贴外链"),
    (r"(qq群|加qq|加群|拉群|二维码|扫码加|公众号|小红书找|b站找)", "包含跨平台或拉群导流词，建议改为引导抖音站内私信"),
    (r"(1[3-9]\d{9})", "疑似包含手机号，存在隐私与违规引流风险"),
]


def check_reply_compliance(text: str) -> dict[str, Any]:
    """检测评论回复草稿是否包含站外引流高危词。"""
    s = (text or "").strip()
    warnings: list[str] = []
    for pat, msg in _UNSAFE_PATTERNS:
        if re.search(pat, s, flags=re.IGNORECASE):
            warnings.append(msg)
    return {"safe": len(warnings) == 0, "warnings": warnings}


def classify_comment(text: str) -> dict[str, Any]:
    """将一条真实评论分类为 high_intent（高意向潜客）/ question（痛点提问）/ general（普通互动）。"""
    raw = (text or "").strip()
    low = raw.lower()
    if any(k in low for k in _CONSULT_KEYWORDS):
        return {"intent": "high_intent", "tag": "问价格/咨询", "score": 95, "templateKey": "bio_guide"}
    if any(k in low for k in _COOP_KEYWORDS):
        return {"intent": "high_intent", "tag": "求合作/对接", "score": 92, "templateKey": "bio_guide"}
    if any(k in low for k in _LIST_KEYWORDS):
        return {"intent": "high_intent", "tag": "求清单/教程", "score": 88, "templateKey": "dm_guide"}
    if len(raw) >= 6 and (any(k in low for k in _PAIN_KEYWORDS) or any(k in low for k in _QUESTION_HINTS)):
        return {"intent": "question", "tag": "痛点提问", "score": 68, "templateKey": "direct_answer"}
    return {"intent": "general", "tag": "泛互动", "score": 20, "templateKey": "direct_answer"}


def build_compliant_draft(tag: str, template_key: str = "dm_guide") -> str:
    tpl = REPLY_TEMPLATES.get(template_key) or REPLY_TEMPLATES["dm_guide"]
    if tag in ("问价格/咨询", "求合作/对接"):
        return tpl["text_consult"]
    if tag == "求清单/教程":
        return tpl["text_list"]
    if tag == "痛点提问":
        return tpl.get("text_pain") or tpl["text_default"]
    return tpl["text_default"]


def match_comment_clusters(text: str) -> list[str]:
    low = (text or "").lower()
    hits: list[str] = []
    for cl in DEMAND_CLUSTERS:
        if any(k in low for k in cl["keywords"]):
            hits.append(cl["id"])
    return hits


def reclassify_leads(conn: sqlite3.Connection, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """用升级后的分类规则与话术重新归类所有已扫评论（不覆盖已回复或已手动修改的文案）。"""
    rows = conn.execute("SELECT work_id, comment_id, text, status, intent, intent_tag, draft_reply FROM comment_leads WHERE platform='douyin'").fetchall()
    now_iso = db.now_iso()
    updated = 0
    newly_surfaced = 0
    old_default_markers = ("马上发你", "我马上回你", "主页简介里啦", "把整理好的内容发你", "好问题！", "下期专门拆一讲")
    for r in rows:
        cls = classify_comment(str(r["text"] or ""))
        old_intent = str(r["intent"] or "")
        if old_intent == "general" and cls["intent"] in ("high_intent", "question"):
            newly_surfaced += 1
        cur_draft = str(r["draft_reply"] or "")
        is_pending = str(r["status"] or "") == "pending"
        looks_auto = (not cur_draft) or any(m in cur_draft for m in old_default_markers)
        if is_pending and looks_auto:
            new_draft = build_compliant_draft(cls["tag"], cls["templateKey"])
            conn.execute(
                """UPDATE comment_leads
                   SET intent=?, intent_tag=?, intent_score=?, template_key=?, draft_reply=?, updated_at=?
                   WHERE platform='douyin' AND work_id=? AND comment_id=?""",
                (cls["intent"], cls["tag"], int(cls["score"]), cls["templateKey"], new_draft, now_iso, r["work_id"], r["comment_id"]),
            )
        else:
            conn.execute(
                """UPDATE comment_leads
                   SET intent=?, intent_tag=?, intent_score=?, updated_at=?
                   WHERE platform='douyin' AND work_id=? AND comment_id=?""",
                (cls["intent"], cls["tag"], int(cls["score"]), now_iso, r["work_id"], r["comment_id"]),
            )
        updated += 1
    conn.commit()
    return {"ok": True, "reclassified": updated, "newlySurfaced": newly_surfaced, "overview": build_ops_overview(conn, cfg)}


def build_comment_intelligence(leads_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """对全部已扫评论做统计抽象：意图分布、高频需求聚类、可执行洞察。"""
    total = len(leads_rows)
    if total == 0:
        return {"total": 0, "clusters": [], "categoryBreakdown": [], "insights": []}

    cluster_counts: dict[str, int] = {cl["id"]: 0 for cl in DEMAND_CLUSTERS}
    cluster_samples: dict[str, str] = {}
    tag_counts: dict[str, int] = {}

    for r in leads_rows:
        txt = str(r.get("text") or "").strip()
        tag = str(r.get("intent_tag") or "泛互动")
        tag_counts[tag] = tag_counts.get(tag, 0) + 1
        for cid in match_comment_clusters(txt):
            cluster_counts[cid] += 1
            if cid not in cluster_samples and txt:
                cluster_samples[cid] = txt[:42]

    clusters_out: list[dict[str, Any]] = []
    for cl in DEMAND_CLUSTERS:
        cnt = cluster_counts[cl["id"]]
        if cnt <= 0:
            continue
        clusters_out.append({
            "id": cl["id"],
            "label": cl["label"],
            "count": cnt,
            "sharePct": round((cnt / total) * 100, 1),
            "recommendedShort": cl["recommendedShort"],
            "recommendedKey": cl["recommendedKey"],
            "strategy": cl["strategy"],
            "sample": cluster_samples.get(cl["id"], ""),
        })
    clusters_out.sort(key=lambda x: x["count"], reverse=True)

    cat_meta = [
        ("问价格/咨询", "干", "先亮交付标准，再引私信"),
        ("求合作/对接", "干", "确认需求背景，私信深聊"),
        ("求清单/教程", "钩", "爽快给私信口令，AI分身接力"),
        ("痛点提问", "问", "共情戳破卡点，反问升温"),
        ("泛互动", "问", "轻量互动拉权，不硬推销"),
    ]
    breakdown: list[dict[str, Any]] = []
    for tag, short_ch, strat in cat_meta:
        cnt = tag_counts.get(tag, 0)
        if cnt <= 0 and tag == "求合作/对接":
            continue
        breakdown.append({
            "tag": tag,
            "count": cnt,
            "sharePct": round((cnt / total) * 100, 1),
            "recommendedShort": short_ch,
            "strategy": strat,
        })

    insights: list[str] = []
    if clusters_out:
        top = clusters_out[0]
        insights.append(f"最集中需求是「{top['label']}」（{top['count']} 条，占 {top['sharePct']}%）——{top['strategy']}。")
    pain_cnt = cluster_counts.get("monetize_pain", 0)
    consult_cnt = cluster_counts.get("consult_price", 0)
    if consult_cnt + pain_cnt > 0:
        insights.append(f"发现 {consult_cnt} 条直接咨询/指导意向 + {pain_cnt} 条产品与变现卡点吐槽，是客单价最高的核心转化池，优先用「干 / 问」逐条深聊。")
    acc_cnt = cluster_counts.get("account_alert", 0)
    if acc_cnt >= 2:
        insights.append(f"⚠️ 有 {acc_cnt} 条评论提到头像/ID 异常，建议先在抖音 App 恢复头像与昵称，避免拉低私信信任率。")

    return {
        "total": total,
        "clusters": clusters_out,
        "categoryBreakdown": breakdown,
        "insights": insights,
    }


def batch_reply_leads(
    conn: sqlite3.Connection,
    *,
    items: list[dict[str, Any]],
    confirmed: bool = False,
    delay_s: float = 0.6,
) -> dict[str, Any]:
    """在用户二次确认（confirmed=True）后，串行限速批量回复合规评论（跳过已回复和含违规词条目）。"""
    if not confirmed:
        raise ValueError("安全拦截：批量回复必须经用户二次确认（confirmed=True）才能执行")
    if not items:
        return {"ok": True, "sent": 0, "skipped": 0, "failed": 0, "results": [], "overview": build_ops_overview(conn)}

    sent = 0
    skipped = 0
    failed = 0
    results: list[dict[str, Any]] = []

    for idx, it in enumerate(items[:40]):
        wid = str(it.get("workId") or "").strip()
        cid = str(it.get("commentId") or "").strip()
        txt = str(it.get("text") or "").strip()
        tkey = str(it.get("templateKey") or "dm_guide").strip()
        if not wid or not cid or not txt:
            skipped += 1
            results.append({"workId": wid, "commentId": cid, "status": "skipped", "reason": "缺少必要字段"})
            continue
        row = conn.execute(
            "SELECT status, replied_at FROM comment_leads WHERE platform='douyin' AND work_id=? AND comment_id=?",
            (wid, cid),
        ).fetchone()
        if row and (row["replied_at"] or row["status"] in ("replied", "converted")):
            skipped += 1
            results.append({"workId": wid, "commentId": cid, "status": "skipped", "reason": "已回复过，自动跳过"})
            continue
        comp = check_reply_compliance(txt)
        if not comp["safe"]:
            skipped += 1
            results.append({"workId": wid, "commentId": cid, "status": "skipped", "reason": "；".join(comp["warnings"])})
            continue
        try:
            reply_to_lead(conn, work_id=wid, comment_id=cid, text=txt, template_key=tkey, confirmed=True)
            sent += 1
            results.append({"workId": wid, "commentId": cid, "status": "sent"})
        except Exception as exc:
            failed += 1
            results.append({"workId": wid, "commentId": cid, "status": "failed", "reason": str(exc)[:120]})
        if delay_s > 0 and idx < len(items) - 1:
            time.sleep(delay_s)

    return {
        "ok": True,
        "sent": sent,
        "skipped": skipped,
        "failed": failed,
        "results": results,
        "overview": build_ops_overview(conn),
    }


def sync_douyin_comments(
    conn: sqlite3.Connection,
    cfg: dict[str, Any] | None = None,
    *,
    limit_works: int = 8,
    page_size: int = 30,
) -> dict[str, Any]:
    """从抖音官方 CLI 拉取近期作品的真实评论，分类高意向潜客与痛点提问，并同步到首页收件箱。"""
    ad = platform_cli.get_adapter("douyin")
    if ad and not ad.supports("comments"):
        return {
            "ok": False,
            "retired": True,
            "synced": 0,
            "highIntentNew": 0,
            "error": "抖音官方 CLI（v1.0.11）已下线评论拉取接口；已有评论情报与话术库完整保留，请点「打开抖音评论管理」在专用 Chrome 查看最新评论",
        }
    if not ad or not ad.status().get("ready"):
        return {"ok": False, "synced": 0, "highIntentNew": 0, "error": "抖音官方 CLI 尚未扫码授权就绪，请先在「系统」页连接"}

    # 先确保有最新作品列表（若本地还没采过作品，顺手从 CLI 拉一次）
    work_rows = conn.execute(
        "SELECT work_id, title FROM platform_works WHERE platform='douyin' ORDER BY published_ts DESC, collected_at DESC LIMIT ?",
        (max(1, min(20, int(limit_works))),),
    ).fetchall()
    if not work_rows:
        cli_works = ad.collect_works(count=max(5, int(limit_works))) or []
        if cli_works:
            from . import metrics
            norm = []
            for item in cli_works:
                pub_raw = item.get("published_at") or ""
                pub_ts = int(item.get("published_ts") or (int(pub_raw) if str(pub_raw).isdigit() else 0))
                pub_day = datetime.fromtimestamp(pub_ts, timezone.utc).strftime("%Y-%m-%d") if pub_ts else str(pub_raw)[:10]
                norm.append({**item, "platform": "douyin", "published_at": pub_day, "published_ts": pub_ts})
            metrics.upsert_works(conn, norm)
            work_rows = conn.execute(
                "SELECT work_id, title FROM platform_works WHERE platform='douyin' ORDER BY published_ts DESC, collected_at DESC LIMIT ?",
                (max(1, min(20, int(limit_works))),),
            ).fetchall()

    now_iso = db.now_iso()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    synced = 0
    high_intent_new = 0
    errors: list[str] = []

    for wr in work_rows:
        wid = str(wr["work_id"])
        wtitle = str(wr["title"] or wid)
        if not wid.isdigit():
            continue
        res = ad.list_comments(wid, page_size=page_size)
        if not res.get("ok"):
            errors.append(f"{wtitle[:18]}: {res.get('error') or '拉取失败'}")
            continue
        for cm in res.get("comments") or []:
            cid = str(cm["comment_id"])
            text = str(cm["text"])
            cls = classify_comment(text)
            draft = build_compliant_draft(cls["tag"], cls["templateKey"])
            existed = conn.execute(
                "SELECT status, draft_reply, template_key FROM comment_leads WHERE platform='douyin' AND work_id=? AND comment_id=?",
                (wid, cid),
            ).fetchone()
            if existed:
                conn.execute(
                    """UPDATE comment_leads
                       SET work_title=?, author_name=?, text=?, digg_count=?, reply_count=?,
                           comment_ts=?, intent=?, intent_tag=?, intent_score=?, collected_at=?, updated_at=?
                       WHERE platform='douyin' AND work_id=? AND comment_id=?""",
                    (
                        wtitle, cm["nickname"], text, int(cm["digg_count"]), int(cm["reply_count"]),
                        int(cm["create_time"]), cls["intent"], cls["tag"], int(cls["score"]),
                        now_iso, now_iso, wid, cid,
                    ),
                )
            else:
                conn.execute(
                    """INSERT INTO comment_leads(
                         platform, work_id, comment_id, work_title, author_name, text,
                         digg_count, reply_count, comment_ts, intent, intent_tag, intent_score,
                         status, draft_reply, template_key, collected_at, updated_at
                       ) VALUES ('douyin',?,?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?)""",
                    (
                        wid, cid, wtitle, cm["nickname"], text,
                        int(cm["digg_count"]), int(cm["reply_count"]), int(cm["create_time"]),
                        cls["intent"], cls["tag"], int(cls["score"]),
                        draft, cls["templateKey"], now_iso, now_iso,
                    ),
                )
                if cls["intent"] == "high_intent":
                    high_intent_new += 1
            synced += 1

    conn.execute("INSERT OR REPLACE INTO kv(k, v) VALUES ('ops_last_comment_sync', ?)", (now_str,))
    # 若发现新高意向潜客，推送一条聚合提醒到首页收件箱（去重）
    if high_intent_new > 0:
        dedup = f"ops_high_intent:{now_str[:13]}"
        conn.execute(
            """INSERT INTO inbox_items(dedup_key, kind, severity, title, body, route, payload_json, status, created_at, updated_at)
               VALUES (?, 'ops_lead', 'high', ?, ?, '#ops', ?, 'unread', ?, ?)
               ON CONFLICT(dedup_key) DO UPDATE SET title=excluded.title, body=excluded.body, updated_at=excluded.updated_at""",
            (
                dedup,
                f"抖音评论区发现 {high_intent_new} 位新高意向潜客",
                "已为你生成合规站内私信引导草稿，前往「运营 → 评论雷达」一键确认回复并记入客户。",
                json.dumps({"highIntentNew": high_intent_new, "synced": synced}, ensure_ascii=False),
                now_iso,
                now_iso,
            ),
        )
    db.log_event(conn, "运营", "抖音", "评论商机扫描", f"扫描 {len(work_rows)} 条作品 · {synced} 条评论 · 新增 {high_intent_new} 高意向")
    conn.commit()
    return {
        "ok": True,
        "worksScanned": len(work_rows),
        "synced": synced,
        "highIntentNew": high_intent_new,
        "errors": errors,
        "lastSyncAt": now_str,
        "overview": build_ops_overview(conn, cfg),
    }


def reply_to_lead(
    conn: sqlite3.Connection,
    *,
    work_id: str,
    comment_id: str,
    text: str,
    template_key: str = "custom",
    confirmed: bool = False,
) -> dict[str, Any]:
    """在用户确认后通过抖音官方 CLI 发送合规评论回复，并记录话术归因。"""
    if not confirmed:
        raise ValueError("安全拦截：请确认回复内容（confirmed=True）后再发送")
    clean = (text or "").strip()
    if not clean:
        raise ValueError("回复内容不能为空")
    comp = check_reply_compliance(clean)
    if not comp["safe"]:
        raise ValueError(f"合规拦截：{'；'.join(comp['warnings'])}")

    ad = platform_cli.get_adapter("douyin")
    if not ad:
        raise RuntimeError("未找到抖音官方 CLI 适配器")
    res = ad.reply_comment(work_id, comment_id, clean, confirmed=True)
    if not res.get("ok"):
        raise RuntimeError(res.get("error") or "发送评论回复失败")

    now_iso = db.now_iso()
    conn.execute(
        """UPDATE comment_leads
           SET status=CASE WHEN status='converted' THEN 'converted' ELSE 'replied' END,
               draft_reply=?, template_key=?, replied_text=?, replied_at=?, updated_at=?
           WHERE platform='douyin' AND work_id=? AND comment_id=?""",
        (clean, template_key or "custom", clean, now_iso, now_iso, str(work_id), str(comment_id)),
    )
    db.log_event(conn, "运营", "抖音", "合规回复评论", f"模板 {template_key} · {clean[:28]}")
    conn.commit()
    return {"ok": True, "reply": res, "overview": build_ops_overview(conn)}


def mark_lead_replied(
    conn: sqlite3.Connection,
    *,
    work_id: str,
    comment_id: str,
    text: str,
    template_key: str = "custom",
) -> dict[str, Any]:
    """在创作者中心手动粘贴回复后，合规校验并登记为已回复，确保 L3 回复率与话术复盘统计准确。"""
    clean = (text or "").strip()
    if not clean:
        raise ValueError("回复内容不能为空")
    comp = check_reply_compliance(clean)
    if not comp["safe"]:
        raise ValueError(f"合规拦截：{'；'.join(comp['warnings'])}")
    now_iso = db.now_iso()
    conn.execute(
        """UPDATE comment_leads
           SET status=CASE WHEN status='converted' THEN 'converted' ELSE 'replied' END,
               draft_reply=?, template_key=?, replied_text=?, replied_at=?, updated_at=?
           WHERE platform='douyin' AND work_id=? AND comment_id=?""",
        (clean, template_key or "custom", clean, now_iso, now_iso, str(work_id), str(comment_id)),
    )
    db.log_event(conn, "运营", "抖音", "登记手动回复", f"模板 {template_key} · {clean[:28]}")
    conn.commit()
    return {"ok": True, "overview": build_ops_overview(conn)}


def convert_lead_to_client(
    conn: sqlite3.Connection,
    *,
    work_id: str,
    comment_id: str,
    niche: str = "抖音潜客",
    amount: int = 0,
    next_step: str = "已引导私信，跟进需求与方案",
) -> dict[str, Any]:
    """一键将评论区高意向潜客转入咨询客户 CRM，并自动绑定来源作品与回复话术归因。"""
    with conn:
        row = conn.execute(
            "SELECT * FROM comment_leads WHERE platform='douyin' AND work_id=? AND comment_id=?",
            (str(work_id), str(comment_id)),
        ).fetchone()
        if not row:
            raise KeyError("未找到对应评论线索")
        if row["client_id"]:
            ex = conn.execute("SELECT * FROM clients WHERE id=?", (row["client_id"],)).fetchone()
            if ex:
                return {"ok": True, "alreadyExists": True, "client": dict(ex), "overview": build_ops_overview(conn)}

        now_iso = db.now_iso()
        wtitle = str(row["work_title"] or work_id)[:24]
        tpl_label = (REPLY_TEMPLATES.get(row["template_key"]) or {}).get("label") or row["template_key"] or "手动"
        source = f"抖音评论 · {wtitle}"
        note = f"意图：{row['intent_tag']}｜原评：{str(row['text'])[:80]}｜话术：{tpl_label}"
        cur = conn.execute(
            "INSERT INTO clients(name, niche, stage, amount, source, next_step, note, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (str(row["author_name"] or "抖音用户"), niche, "新线索", int(amount), source, next_step, note, now_iso),
        )
        cid = int(cur.lastrowid)
        conn.execute(
            "UPDATE comment_leads SET status='converted', client_id=?, updated_at=? WHERE platform='douyin' AND work_id=? AND comment_id=?",
            (cid, now_iso, str(work_id), str(comment_id)),
        )
        conn.execute("""
            INSERT INTO client_origin(client_id,platform,work_id,title,comment_id,updated_at)
            VALUES (?,'douyin',?,?,?,?)""", (cid, str(work_id), row['work_title'] or str(work_id), str(comment_id), now_iso))
    db.log_event(conn, "运营", "抖音", "评论线索入库客户", f"{row['author_name']} ← {wtitle}")
    conn.commit()
    client_obj = {
        "id": cid,
        "name": str(row["author_name"] or "抖音用户"),
        "niche": niche,
        "stage": "新线索",
        "amount": int(amount),
        "source": source,
        "next": next_step,
        "note": note,
    }
    return {"ok": True, "client": client_obj, "overview": build_ops_overview(conn)}


def convert_lead_to_topic(conn: sqlite3.Connection, *, work_id: str, comment_id: str) -> dict[str, Any]:
    """一键将评论区真实痛点提问转为下一期选题池条目。"""
    row = conn.execute(
        "SELECT * FROM comment_leads WHERE platform='douyin' AND work_id=? AND comment_id=?",
        (str(work_id), str(comment_id)),
    ).fetchone()
    if not row:
        raise KeyError("未找到对应评论")
    if row["topic_id"]:
        return {"ok": True, "alreadyExists": True, "topicId": int(row["topic_id"]), "overview": build_ops_overview(conn)}

    now_iso = db.now_iso()
    q_txt = str(row["text"]).strip()
    title = q_txt[:36] + ("…" if len(q_txt) > 36 else "")
    source_ref = f"抖音评论痛点 · {str(row['work_title'] or work_id)[:24]}（@{row['author_name']}）"
    body = f"来自真实观众提问（@{row['author_name']}）：\n> {q_txt}\n\n来源作品：{row['work_title']}\n"
    cur = conn.execute(
        "INSERT INTO topics(title, stage, score, source_ref, body, created_at, updated_at) VALUES (?,'写',16,?,?,?,?)",
        (title, source_ref, body, now_iso, now_iso),
    )
    tid = int(cur.lastrowid)
    conn.execute(
        "UPDATE comment_leads SET topic_id=?, updated_at=? WHERE platform='douyin' AND work_id=? AND comment_id=?",
        (tid, now_iso, str(work_id), str(comment_id)),
    )
    db.log_event(conn, "运营", "抖音", "评论痛点转选题", title)
    conn.commit()
    return {"ok": True, "topicId": tid, "title": title, "overview": build_ops_overview(conn)}


def build_ops_overview(conn: sqlite3.Connection, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """聚合运营闭环全景：4 步真实漏斗 + 单条作品转化效率榜 + 话术 A/B 复盘 + 评论商机列表。"""
    works = [
        dict(r)
        for r in conn.execute(
            "SELECT work_id, title, url, published_at, published_ts, views, likes, comments, favorites, shares FROM platform_works WHERE platform='douyin' ORDER BY published_ts DESC, collected_at DESC"
        ).fetchall()
    ]
    leads_rows = [
        dict(r)
        for r in conn.execute(
            """SELECT * FROM comment_leads WHERE platform='douyin'
               ORDER BY
                 CASE status WHEN 'pending' THEN 0 WHEN 'replied' THEN 1 WHEN 'converted' THEN 2 ELSE 3 END,
                 intent_score DESC, digg_count DESC, comment_ts DESC"""
        ).fetchall()
    ]
    ledger = business.summary(conn)
    paid = business.paid_by_work(conn, "douyin")
    last_sync_row = conn.execute("SELECT v FROM kv WHERE k='ops_last_comment_sync'").fetchone()
    last_sync = str(last_sync_row["v"]) if last_sync_row else ""

    # 聚合每个作品的评论意向与转化
    by_work: dict[str, dict[str, Any]] = {}
    for w in works:
        by_work[str(w["work_id"])] = {
            "workId": str(w["work_id"]),
            "title": str(w["title"]),
            "url": str(w["url"] or ""),
            "publishedAt": str(w["published_at"] or ""),
            "views": int(w["views"] or 0),
            "likes": int(w["likes"] or 0),
            "commentsTotal": int(w["comments"] or 0),
            "scannedComments": 0,
            "highIntent": 0,
            "questions": 0,
            "replied": 0,
            "converted": 0,
        }

    tpl_agg: dict[str, dict[str, Any]] = {}
    leads_out: list[dict[str, Any]] = []
    high_intent_total = 0
    high_intent_pending = 0
    high_intent_replied = 0
    questions_total = 0
    converted_from_comments = 0
    high_intent_in_crm = 0

    for r in leads_rows:
        wid = str(r["work_id"])
        if wid not in by_work:
            by_work[wid] = {
                "workId": wid,
                "title": str(r["work_title"] or wid),
                "url": f"https://www.douyin.com/video/{wid}" if wid.isdigit() else "",
                "publishedAt": "",
                "views": 0,
                "likes": 0,
                "commentsTotal": 0,
                "scannedComments": 0,
                "highIntent": 0,
                "questions": 0,
                "replied": 0,
                "converted": 0,
            }
        bw = by_work[wid]
        bw["scannedComments"] += 1
        if r["intent"] == "high_intent":
            high_intent_total += 1
            bw["highIntent"] += 1
            if r["status"] == "pending":
                high_intent_pending += 1
            if r["status"] == "replied" or r["replied_at"]:
                high_intent_replied += 1
        elif r["intent"] == "question":
            questions_total += 1
            bw["questions"] += 1

        if r["replied_at"] or r["status"] == "replied":
            bw["replied"] += 1
            tkey = str(r["template_key"] or "custom")
            ta = tpl_agg.setdefault(
                tkey,
                {
                    "key": tkey,
                    "label": (REPLY_TEMPLATES.get(tkey) or {}).get("label") or "自定义回复",
                    "sent": 0,
                    "converted": 0,
                },
            )
            ta["sent"] += 1
            if r["client_id"] or r["status"] == "converted":
                ta["converted"] += 1

        if r["client_id"] or r["status"] == "converted":
            converted_from_comments += 1
            high_intent_in_crm += int(r["intent"] == "high_intent")
            bw["converted"] += 1

        comp = check_reply_compliance(str(r["draft_reply"] or ""))
        r_keys = r.keys() if hasattr(r, "keys") else ()
        author_bio = str(r["author_bio"] or "") if "author_bio" in r_keys else ""
        ip_label = str(r["ip_label"] or "") if "ip_label" in r_keys else ""
        stored_tier = str(r["lead_tier"] or "") if "lead_tier" in r_keys else ""
        tier_info = classify_boss_tier(
            str(r["author_name"] or ""),
            author_bio,
            str(r["text"] or ""),
            digg_count=int(r["digg_count"] or 0),
        )
        lead_tier = stored_tier or tier_info["tier"]
        leads_out.append({
            "workId": wid,
            "commentId": str(r["comment_id"]),
            "workTitle": str(r["work_title"] or bw["title"]),
            "authorName": str(r["author_name"] or "抖音用户"),
            "authorBio": author_bio,
            "ipLabel": ip_label,
            "leadTier": lead_tier,
            "tierReason": tier_info["reason"],
            "bossScore": tier_info["bossScore"],
            "text": str(r["text"]),
            "diggCount": int(r["digg_count"] or 0),
            "replyCount": int(r["reply_count"] or 0),
            "commentTs": int(r["comment_ts"] or 0),
            "intent": str(r["intent"]),
            "intentTag": str(r["intent_tag"]),
            "intentScore": int(r["intent_score"] or 0),
            "status": str(r["status"]),
            "draftReply": str(r["draft_reply"] or ""),
            "templateKey": str(r["template_key"] or "dm_guide"),
            "repliedText": str(r["replied_text"] or ""),
            "repliedAt": str(r["replied_at"] or ""),
            "clientId": r["client_id"],
            "topicId": r["topic_id"],
            "clusterIds": match_comment_clusters(str(r["text"])),
            "compliance": comp,
        })

    # 单条作品转化效率榜（按高意向数、千播意向率排序，突出“少播高转 > 高播零转”）
    work_efficiency: list[dict[str, Any]] = []
    for bw in by_work.values():
        views = bw["views"]
        hi = bw["highIntent"]
        sc = bw["scannedComments"]
        conv = bw["converted"]
        intent_per_1k = round((hi / views) * 1000, 2) if views > 0 else None
        intent_share = round((hi / sc) * 100, 1) if sc > 0 else 0.0
        bw["receivedCents"] = paid.get(bw["workId"], 0)
        if bw["receivedCents"]:
            verdict, verdict_label, verdict_cls = "keep", "有实收", "good"
        elif conv:
            verdict, verdict_label, verdict_cls = "crm", "已入库", "accent"
        elif views >= 3000 and sc >= 5 and hi == 0:
            verdict, verdict_label, verdict_cls = "revisit", "高播低转 · 复盘钩子", "warn"
        elif hi > 0:
            verdict, verdict_label, verdict_cls = "promising", "有意向 · 继续承接", "accent"
        else:
            verdict, verdict_label, verdict_cls = "watch", "待扫描/观察", ""
        work_efficiency.append({
            **bw,
            "intentPer1k": intent_per_1k,
            "intentShare": intent_share,
            "verdict": verdict,
            "verdictLabel": verdict_label,
            "verdictCls": verdict_cls,
        })
    work_efficiency.sort(key=lambda x: (x["receivedCents"], x["converted"], x["highIntent"], x["intentPer1k"] or 0.0, x["scannedComments"], x["views"]), reverse=True)

    # 话术模板复盘
    template_stats = []
    for t in tpl_agg.values():
        rate = round((t["converted"] / t["sent"]) * 100, 1) if t["sent"] > 0 else 0.0
        template_stats.append({
            **t,
            "convRate": rate,
            "verdict": "保留" if (t["converted"] > 0 and rate >= 15.0) else ("观察中" if t["sent"] < 5 else "建议优化"),
        })
    template_stats.sort(key=lambda x: (x["converted"], x["sent"]), reverse=True)

    total_views = sum(int(w["views"] or 0) for w in works)
    total_scanned = len(leads_rows)
    funnel = {
        "totalViews": total_views,
        "worksCount": len(works),
        "scannedComments": total_scanned,
        "highIntent": high_intent_total,
        "highIntentPending": high_intent_pending,
        "highIntentReplied": high_intent_replied,
        "questions": questions_total,
        "convertedFromComments": converted_from_comments,
        "totalClients": ledger["totalClients"],
        "wonClients": ledger["paidClients"],
        "wonAmount": ledger["receivedCents"] / 100,
        "receivedCents": ledger["receivedCents"],
        "consultations": ledger["consultations"],
        "intentPer1kViews": round((high_intent_total / total_views) * 1000, 2) if total_views > 0 else None,
        "intentSharePct": round((high_intent_total / total_scanned) * 100, 1) if total_scanned > 0 else 0.0,
        "replyRatePct": round((high_intent_replied / high_intent_total) * 100, 1) if high_intent_total > 0 else 0.0,
        "leadToClientPct": round((high_intent_in_crm / high_intent_total) * 100, 1) if high_intent_total > 0 else 0.0,
    }

    ad = platform_cli.get_adapter("douyin")
    boss_s = sum(1 for x in leads_out if x["leadTier"] == "S")
    boss_a = sum(1 for x in leads_out if x["leadTier"] == "A")
    boss_b = sum(1 for x in leads_out if x["leadTier"] == "B")
    return {
        "funnel": funnel,
        "bossSummary": {"sCount": boss_s, "aCount": boss_a, "bCount": boss_b, "totalBosses": boss_s + boss_a},
        "intelligence": build_comment_intelligence(leads_rows),
        "workEfficiency": work_efficiency[:15],
        "templateStats": template_stats,
        "leads": leads_out[:240],
        "templates": list(REPLY_TEMPLATES.values()),
        "recommendedAvatarPersonaV2": RECOMMENDED_AVATAR_PERSONA_V2,
        "commentApiAvailable": bool(ad and ad.supports("comments")),
        "creatorCommentUrl": DOUYIN_CREATOR_COMMENT_URL,
        "lastSyncAt": last_sync,
    }


_BOSS_S_PAT = re.compile(
    r"(创始人|CEO|总裁|董事长|工厂|展厅|外贸|门店|连锁|律所|事务部主任|品牌方|实体店|投资人|百人团队|营收\s*\d|项目总|矩阵操盘|老板|企业AI转型|企业落地|源头厂)",
    re.I,
)
_BOSS_A_PAT = re.compile(
    r"(律师|独立.*教师|咨询|顾问|操盘手|工作室|摄影师|诊所|财税|策划|培训师|主理人|全案|繁育犬舍|托管|B端|代理|招商|买手|设计师)",
    re.I,
)
_PARTNER_B_PAT = re.compile(
    r"(FDE|算力|运营商|Vibe\s*Coding|超级个体|AI\s*落地|AI教程|AI自媒体|MCN|商务合作|大模型|Agent)",
    re.I,
)
_CONTACT_PAT = re.compile(r"(vx|微信|绿泡泡|地球号|1[3-9]\d{9}|合作[:：])", re.I)
_DEEP_SIGNAL_PAT = re.compile(r"(麦田|多少钱|报价|定制|咨询|落地|怎么合作|团队|公司|上门|陪跑)", re.I)


def classify_boss_tier(
    author_name: str,
    author_bio: str,
    text: str,
    *,
    digg_count: int = 0,
) -> dict[str, Any]:
    """Dual-dimension lead tiering: Who (profile bio 70%) x Signal (comment intent 30%)."""
    who_txt = f"{author_name} {author_bio}".strip()
    reasons: list[str] = []
    who_score = 0
    tier = "C"

    m_s = _BOSS_S_PAT.search(who_txt)
    m_a = _BOSS_A_PAT.search(who_txt)
    m_b = _PARTNER_B_PAT.search(who_txt)
    if m_s:
        tier = "S"
        who_score = 65
        reasons.append(f"真老板/决策者（{m_s.group(1)}）")
    elif m_a:
        tier = "A"
        who_score = 45
        reasons.append(f"高客单个体/专业IP（{m_a.group(1)}）")
    elif m_b:
        tier = "B"
        who_score = 30
        reasons.append(f"潜在中间人/AI同行（{m_b.group(1)}）")

    if _CONTACT_PAT.search(author_bio or ""):
        who_score += 10
        reasons.append("简介留商务方式")

    sig_score = 0
    m_deep = _DEEP_SIGNAL_PAT.search(text or "")
    if m_deep:
        sig_score += 25
        reasons.append(f"强信号（{m_deep.group(1)}）")
        if tier == "C":
            tier = "A"
    elif digg_count >= 3:
        sig_score += 12
        reasons.append(f"高赞评论({digg_count}赞)")
    elif len((text or "").strip()) >= 15:
        sig_score += 8

    return {
        "tier": tier,
        "bossScore": min(100, who_score + sig_score),
        "reason": " · ".join(reasons) if reasons else "普通口令/互动",
    }


async def scan_douyin_comments_cdp(
    conn: sqlite3.Connection,
    cfg: dict[str, Any] | None = None,
    *,
    work_id: str = "",
    max_scrolls: int = 38,
) -> dict[str, Any]:
    """Scan Douyin Creator Center comments + commenter bios via dedicated Chrome CDP (:9333).

    Strictly read-only (never auto-replies or bypasses CAPTCHA).
    """
    import asyncio
    import urllib.request
    import websockets
    from . import cdp

    cfg = cfg or config.load_config()
    st = cdp.chrome_status(cfg)
    if not st.get("online"):
        st = cdp.ensure_chrome(cfg, foreground=False)
    port = int(st.get("port") or 9333)

    # Resolve target work info from DB if provided, else pick latest Douyin work
    row_w = None
    if work_id:
        row_w = conn.execute(
            "SELECT work_id, title FROM platform_works WHERE platform='douyin' AND work_id=?",
            (work_id,),
        ).fetchone()
    if not row_w:
        row_w = conn.execute(
            "SELECT work_id, title FROM platform_works WHERE platform='douyin' ORDER BY published_at DESC, views DESC LIMIT 1"
        ).fetchone()
    target_wid = str(row_w["work_id"]) if row_w else (work_id or "")
    target_title = str(row_w["title"]) if row_w else ""

    req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT")
    tab = json.loads(urllib.request.urlopen(req, timeout=5).read().decode())
    tid = tab["id"]
    ws_url = tab["webSocketDebuggerUrl"]
    comments_by_id: dict[str, dict[str, Any]] = {}
    pending_bodies: dict[str, str] = {}
    blocked_captcha = False
    msg_id = 0
    futures: dict[int, asyncio.Future] = {}

    try:
        async with websockets.connect(ws_url, max_size=32 * 1024 * 1024) as ws:
            async def send(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
                nonlocal msg_id
                msg_id += 1
                mid = msg_id
                fut = asyncio.get_running_loop().create_future()
                futures[mid] = fut
                await ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
                return await asyncio.wait_for(fut, timeout=20.0)

            async def fetch_body(rid: str) -> None:
                try:
                    res = await send("Network.getResponseBody", {"requestId": rid})
                    body = res.get("body", "")
                    if not body or not body.strip().startswith("{"):
                        return
                    data = json.loads(body)
                    found = []
                    for k in ("comment_info_list", "comments", "comment_list"):
                        if isinstance(data.get(k), list):
                            found.extend(data[k])
                    if isinstance(data.get("data"), dict):
                        for k in ("comment_info_list", "comments", "comment_list"):
                            if isinstance(data["data"].get(k), list):
                                found.extend(data["data"][k])
                    for c in found:
                        if isinstance(c, dict):
                            cid = str(c.get("cid") or c.get("comment_id") or c.get("id") or "")
                            if cid:
                                comments_by_id[cid] = c
                except Exception:
                    pass

            async def reader() -> None:
                async for raw in ws:
                    msg = json.loads(raw)
                    if "id" in msg:
                        fut = futures.pop(msg["id"], None)
                        if fut and not fut.done():
                            if "error" in msg:
                                fut.set_exception(RuntimeError(str(msg["error"])))
                            else:
                                fut.set_result(msg.get("result", {}))
                    else:
                        m = msg.get("method", "")
                        p = msg.get("params", {})
                        if m == "Network.responseReceived":
                            u = str((p.get("response") or {}).get("url") or "")
                            if "comment/list" in u.lower():
                                pending_bodies[p["requestId"]] = u
                        elif m == "Network.loadingFinished":
                            rid = p.get("requestId")
                            if rid in pending_bodies:
                                pending_bodies.pop(rid, None)
                                asyncio.create_task(fetch_body(rid))

            read_task = asyncio.create_task(reader())
            await send("Page.enable")
            await send("Network.enable")
            await send("Runtime.enable")

            async def eval_js(expr: str) -> Any:
                res = await send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
                return (res.get("result") or {}).get("value")

            await send("Page.navigate", {"url": DOUYIN_CREATOR_COMMENT_URL})
            for _ in range(15):
                await asyncio.sleep(1.0)
                txt = await eval_js("document.body ? document.body.innerText.slice(0, 600) : ''")
                if txt and ("选择作品" in txt or "评论管理" in txt) and "加载中" not in txt:
                    break

            await asyncio.sleep(2.0)
            # Pick target work (or first/latest work)
            hint_js = json.dumps((target_title or "")[:16], ensure_ascii=False)
            await eval_js("""(() => {
              const el = [...document.querySelectorAll('button, span, div')].find(e => (e.innerText||'').trim() === '选择作品');
              if (el) el.click();
            })()""")
            await asyncio.sleep(2.5)
            await eval_js(f"""(() => {{
              const hint = {hint_js};
              const all = [...document.querySelectorAll('div, li, p, span')];
              let target = hint ? all.find(e => (e.innerText||'').includes(hint) && e.innerText.length < 240) : null;
              if (!target) target = document.querySelector('.creator-unified-work, [class*="work-item"]');
              if (target) target.click();
            }})()""")
            await asyncio.sleep(3.0)

            stale = 0
            last_cnt = len(comments_by_id)
            for _ in range(max(1, min(max_scrolls, 50))):
                if await eval_js("Boolean(document.querySelector('#captcha_container, .captcha_verify_container') || /请完成下列验证|安全验证/.test(document.body.innerText || ''))"):
                    blocked_captcha = True
                    break
                await eval_js("""(() => {
                  window.scrollTo(0, document.body.scrollHeight);
                  for (const el of document.querySelectorAll('div, main, section')) {
                    if (el.scrollHeight > el.clientHeight + 100 && el.clientHeight > 200) el.scrollTop = el.scrollHeight;
                  }
                })()""")
                await asyncio.sleep(1.2)
                cur = len(comments_by_id)
                if cur > last_cnt:
                    last_cnt = cur
                    stale = 0
                else:
                    stale += 1
                    if stale >= 4:
                        break
            read_task.cancel()
    finally:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/close/{tid}", timeout=3)
        except Exception:
            pass

    now_iso = db.now_iso()
    saved = 0
    boss_sa = 0
    for c in comments_by_id.values():
        cid = str(c.get("cid") or c.get("comment_id") or "")
        if not cid:
            continue
        wid = str(c.get("aweme_id") or target_wid or "")
        text = str(c.get("text") or "").strip()
        user = c.get("user") or {}
        author = str(user.get("nickname") or "抖音用户").strip()
        bio = str(user.get("signature") or "").replace("\n", " ").strip()
        ip_lbl = str(c.get("ip_label") or "").strip()
        digg = int(c.get("digg_count") or 0)
        rcnt = int(c.get("reply_comment_total") or c.get("reply_count") or 0)
        ts = int(c.get("create_time") or 0)
        cls = classify_comment(text)
        tinfo = classify_boss_tier(author, bio, text, digg_count=digg)
        if tinfo["tier"] in ("S", "A"):
            boss_sa += 1
        tkey = str(cls.get("templateKey") or "dm_guide")
        draft = build_compliant_draft(str(cls.get("tag") or ""), tkey)
        ex = conn.execute(
            "SELECT status FROM comment_leads WHERE platform='douyin' AND work_id=? AND comment_id=?",
            (wid, cid),
        ).fetchone()
        if ex:
            conn.execute(
                """UPDATE comment_leads
                   SET author_name=?, author_bio=?, ip_label=?, lead_tier=?, text=?, digg_count=?, reply_count=?, comment_ts=?,
                       intent=?, intent_tag=?, intent_score=?, updated_at=?
                   WHERE platform='douyin' AND work_id=? AND comment_id=?""",
                (author, bio, ip_lbl, tinfo["tier"], text, digg, rcnt, ts, cls["intent"], cls["tag"], cls["score"], now_iso, wid, cid),
            )
        else:
            conn.execute(
                """INSERT INTO comment_leads(
                     platform, work_id, comment_id, work_title, author_name, author_bio, ip_label, lead_tier,
                     text, digg_count, reply_count, comment_ts, intent, intent_tag, intent_score,
                     status, draft_reply, template_key, replied_text, replied_at, client_id, topic_id, collected_at, updated_at
                   ) VALUES ('douyin',?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending', ?, ?, '', NULL, NULL, NULL, ?, ?)""",
                (wid, cid, target_title, author, bio, ip_lbl, tinfo["tier"], text, digg, rcnt, ts, cls["intent"], cls["tag"], cls["score"], draft, tkey, now_iso, now_iso),
            )
        saved += 1
    conn.commit()
    db.log_event(conn, "自动获客", "抖音", "CDP 扫描评论与主页简介", f"入库 {saved} 条 · 识别 S/A 真老板 {boss_sa} 位")
    return {
        "ok": True,
        "scanned": saved,
        "bossSA": boss_sa,
        "workId": target_wid,
        "workTitle": target_title,
        "blockedCaptcha": blocked_captcha,
        "overview": build_ops_overview(conn, cfg),
    }


# ==================== 多平台聚合运营中枢（小红书 / 抖音 / 视频号 / X · 评论 + 私信） ====================

OPS_PLATFORMS: tuple[dict[str, str], ...] = (
    {
        "id": "xhs",
        "name": "小红书",
        "commentUrl": "https://www.xiaohongshu.com/notification",
        "dmUrl": "https://www.xiaohongshu.com/chat?channel_id=&channel_type=web_engagement_notification_page",
    },
    {
        "id": "douyin",
        "name": "抖音",
        "commentUrl": DOUYIN_CREATOR_COMMENT_URL,
        "dmUrl": "https://creator.douyin.com/creator-micro/data/following/chat",
    },
    {
        "id": "channels",
        "name": "视频号",
        "commentUrl": "https://channels.weixin.qq.com/platform/comment",
        "dmUrl": "https://channels.weixin.qq.com/platform/private_msg",
    },
    {
        "id": "x",
        "name": "X",
        "commentUrl": "https://x.com/notifications/mentions",
        "dmUrl": "https://x.com/i/chat",
    },
)
OPS_PLATFORM_MAP: dict[str, dict[str, str]] = {p["id"]: p for p in OPS_PLATFORMS}

_DM_NOISE_PAT = re.compile(
    r"^(你好|您好|hi|hello|哈喽|在吗|谢谢|谢谢你|谢谢啦|感谢|感谢感谢|好的谢谢|好的感谢|收到谢谢|点赞|关注了|已关注|收到|好的|好哒|好滴|好的呢|嗯嗯|ok|👍+|🙏+|系统通知|官方消息|关注了你)$",
    re.I,
)
_DM_SPAM_PAT = re.compile(
    r"(代运营|买粉|刷量|兼职日结|招代理|互粉互赞|加群领福利|推广合作vx|小红薯个人运营|账号权重不高|帮你起号|开发商推出|折扣房源|大平层|单价只有|对方账号异常|已被限制登录|消息无法送达)",
    re.I,
)


def ensure_ops_hub_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS dm_messages (
            platform TEXT NOT NULL,
            thread_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            sender_name TEXT NOT NULL DEFAULT '',
            sender_handle TEXT NOT NULL DEFAULT '',
            sender_bio TEXT NOT NULL DEFAULT '',
            text TEXT NOT NULL DEFAULT '',
            context_summary TEXT NOT NULL DEFAULT '',
            msg_ts INTEGER NOT NULL DEFAULT 0,
            needs_reply INTEGER NOT NULL DEFAULT 1,
            priority_tier TEXT NOT NULL DEFAULT 'A',
            priority_reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            draft_reply TEXT NOT NULL DEFAULT '',
            template_key TEXT NOT NULL DEFAULT 'dm_guide',
            replied_text TEXT NOT NULL DEFAULT '',
            replied_at TEXT DEFAULT NULL,
            client_id INTEGER DEFAULT NULL,
            url TEXT NOT NULL DEFAULT '',
            collected_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (platform, thread_id, message_id)
        );
        CREATE TABLE IF NOT EXISTS ops_daily_digests (
            day TEXT PRIMARY KEY,
            summary_md TEXT NOT NULL DEFAULT '',
            stats_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )


def classify_dm(sender_name: str, sender_bio: str, text: str) -> dict[str, Any]:
    """对单条私信判断是否必须回复（needsReply）并做 Who x Signal 分级。"""
    raw = (text or "").strip()
    if not raw or _DM_SPAM_PAT.search(raw):
        return {
            "needsReply": False,
            "tier": "C",
            "score": 10,
            "reason": "低优/推广消息",
            "intentTag": "泛互动",
            "templateKey": "direct_answer",
            "draftReply": build_compliant_draft("泛互动", "direct_answer"),
        }
    tinfo = classify_boss_tier(sender_name, sender_bio, raw)
    cls = classify_comment(raw)
    is_noise = bool(_DM_NOISE_PAT.match(raw)) or len(raw) <= 2
    needs = (not is_noise) or (tinfo["tier"] in ("S", "A")) or (cls["intent"] == "high_intent")
    tier = tinfo["tier"]
    if needs and tier == "C":
        tier = "A" if cls["intent"] == "high_intent" else "B"
    reason_parts = [p for p in (tinfo["reason"] if tinfo["reason"] != "普通口令/互动" else "", cls["tag"] if cls["tag"] != "泛互动" else "") if p]
    reason = " · ".join(reason_parts) or ("直接私信提问" if needs else "简短寒暄")
    score = max(int(tinfo["bossScore"]), int(cls["score"]), 78 if needs else 20)
    tkey = cls.get("templateKey") or "direct_answer"
    return {
        "needsReply": bool(needs),
        "tier": tier,
        "score": min(100, score),
        "reason": reason,
        "intentTag": cls["tag"] if cls["tag"] != "泛互动" else "私信消息",
        "templateKey": tkey,
        "draftReply": build_compliant_draft(cls["tag"], tkey),
    }


def comment_needs_reply(
    *,
    status: str,
    intent: str,
    intent_score: int,
    lead_tier: str,
    replied_text: str = "",
) -> bool:
    """默认只把明确值得人工回复的评论推到眼前（S/A 真老板、高意向、痛点提问）；普通评论留在「展开全部」。"""
    if replied_text or status in ("replied", "converted", "ignored"):
        return False
    if lead_tier in ("S", "A"):
        return True
    if intent in ("high_intent", "question") or int(intent_score or 0) >= 65:
        return True
    return False


def upsert_platform_comments(conn: sqlite3.Connection, platform: str, rows: list[dict[str, Any]]) -> dict[str, int]:
    """统一将任意平台的真实评论增量写入 comment_leads。"""
    pid = (platform or "douyin").strip().lower()
    now_iso = db.now_iso()
    saved = 0
    needs_new = 0
    for item in rows:
        wid = str(item.get("work_id") or item.get("workId") or pid).strip() or pid
        cid = str(item.get("comment_id") or item.get("commentId") or "").strip()
        text = str(item.get("text") or "").strip()
        if not cid or not text:
            continue
        wtitle = str(item.get("work_title") or item.get("workTitle") or "").strip()
        author = str(item.get("author_name") or item.get("authorName") or "用户").strip()
        bio = str(item.get("author_bio") or item.get("authorBio") or "").replace("\n", " ").strip()
        ip_lbl = str(item.get("ip_label") or item.get("ipLabel") or "").strip()
        digg = int(item.get("digg_count") or item.get("diggCount") or 0)
        rcnt = int(item.get("reply_count") or item.get("replyCount") or 0)
        ts = int(item.get("comment_ts") or item.get("commentTs") or 0)

        cls = classify_comment(text)
        tinfo = classify_boss_tier(author, bio, text, digg_count=digg)
        tkey = str(cls.get("templateKey") or "dm_guide")
        draft = build_compliant_draft(str(cls.get("tag") or ""), tkey)

        ex = conn.execute(
            "SELECT status FROM comment_leads WHERE platform=? AND work_id=? AND comment_id=?",
            (pid, wid, cid),
        ).fetchone()
        if ex:
            conn.execute(
                """UPDATE comment_leads
                   SET work_title=CASE WHEN ?!='' THEN ? ELSE work_title END,
                       author_name=?, author_bio=CASE WHEN ?!='' THEN ? ELSE author_bio END,
                       ip_label=CASE WHEN ?!='' THEN ? ELSE ip_label END,
                       lead_tier=?, text=?, digg_count=?, reply_count=?, comment_ts=?,
                       intent=?, intent_tag=?, intent_score=?, updated_at=?
                   WHERE platform=? AND work_id=? AND comment_id=?""",
                (wtitle, wtitle, author, bio, bio, ip_lbl, ip_lbl, tinfo["tier"], text, digg, rcnt, ts, cls["intent"], cls["tag"], cls["score"], now_iso, pid, wid, cid),
            )
        else:
            conn.execute(
                """INSERT INTO comment_leads(
                     platform, work_id, comment_id, work_title, author_name, author_bio, ip_label, lead_tier,
                     text, digg_count, reply_count, comment_ts, intent, intent_tag, intent_score,
                     status, draft_reply, template_key, replied_text, replied_at, client_id, topic_id, collected_at, updated_at
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending', ?, ?, '', NULL, NULL, NULL, ?, ?)""",
                (pid, wid, cid, wtitle, author, bio, ip_lbl, tinfo["tier"], text, digg, rcnt, ts, cls["intent"], cls["tag"], cls["score"], draft, tkey, now_iso, now_iso),
            )
            if comment_needs_reply(status="pending", intent=cls["intent"], intent_score=cls["score"], lead_tier=tinfo["tier"]):
                needs_new += 1
        saved += 1
    conn.commit()
    return {"saved": saved, "needsNew": needs_new}


def upsert_dm_messages(conn: sqlite3.Connection, platform: str, rows: list[dict[str, Any]]) -> dict[str, int]:
    """统一将任意平台的真实私信增量写入 dm_messages。"""
    ensure_ops_hub_tables(conn)
    pid = (platform or "douyin").strip().lower()
    now_iso = db.now_iso()
    saved = 0
    needs_new = 0
    for item in rows:
        tid = str(item.get("thread_id") or item.get("threadId") or "").strip()
        mid = str(item.get("message_id") or item.get("messageId") or "").strip()
        text = str(item.get("text") or "").strip()
        if not tid or not mid or not text:
            continue
        sender = str(item.get("sender_name") or item.get("senderName") or "私信用户").strip()
        handle = str(item.get("sender_handle") or item.get("senderHandle") or "").strip()
        bio = str(item.get("sender_bio") or item.get("senderBio") or "").replace("\n", " ").strip()
        ctx = str(item.get("context_summary") or item.get("contextSummary") or "").strip()
        ts = int(item.get("msg_ts") or item.get("msgTs") or 0)
        url = str(item.get("url") or "").strip()

        dm_cls = classify_dm(sender, bio, text)
        ex = conn.execute(
            "SELECT status FROM dm_messages WHERE platform=? AND thread_id=? AND message_id=?",
            (pid, tid, mid),
        ).fetchone()
        if ex:
            conn.execute(
                """UPDATE dm_messages
                   SET sender_name=?, sender_handle=CASE WHEN ?!='' THEN ? ELSE sender_handle END,
                       sender_bio=CASE WHEN ?!='' THEN ? ELSE sender_bio END,
                       text=?, context_summary=?, msg_ts=?, needs_reply=?, priority_tier=?, priority_reason=?,
                       url=CASE WHEN ?!='' THEN ? ELSE url END, updated_at=?
                   WHERE platform=? AND thread_id=? AND message_id=?""",
                (
                    sender, handle, handle, bio, bio, text, ctx, ts,
                    1 if dm_cls["needsReply"] else 0, dm_cls["tier"], dm_cls["reason"],
                    url, url, now_iso, pid, tid, mid,
                ),
            )
        else:
            conn.execute(
                """INSERT INTO dm_messages(
                     platform, thread_id, message_id, sender_name, sender_handle, sender_bio,
                     text, context_summary, msg_ts, needs_reply, priority_tier, priority_reason,
                     status, draft_reply, template_key, replied_text, replied_at, client_id, url, collected_at, updated_at
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'pending', ?, ?, '', NULL, NULL, ?, ?, ?)""",
                (
                    pid, tid, mid, sender, handle, bio, text, ctx, ts,
                    1 if dm_cls["needsReply"] else 0, dm_cls["tier"], dm_cls["reason"],
                    dm_cls["draftReply"], dm_cls["templateKey"], url, now_iso, now_iso,
                ),
            )
            if dm_cls["needsReply"]:
                needs_new += 1
        saved += 1
    conn.commit()
    return {"saved": saved, "needsNew": needs_new}


def _clean_display_name(raw_name: str) -> str:
    name = re.sub(r"^[@\s]+", "", str(raw_name or "")).strip()
    # 去掉列表省略截断导致的未闭合括号后缀（如 "十七佳（美术专转本有课"）
    name = re.sub(r"[（(\[【][^）)\]】]*$", "", name).strip()
    if not name or name in ("抖音用户", "用户", "私信用户", "小红书用户", "用户已注销"):
        return ""
    # 过滤纯数字/无意义默认编号
    if re.fullmatch(r"[\d_.-]{5,}", name) or re.match(r"^用户\d{4,}$", name):
        return ""
    return name[:16]


def _parse_cn_rel_time(label: str, now_ts: int | None = None) -> int:
    """将小红书/中文站常见的相对时间（昨天 23:15 / 03-18 / 2小时前 / 星期二）粗略解析为 unix 秒。"""
    now = int(now_ts or time.time())
    s = (label or "").strip()
    if not s:
        return now
    dt = datetime.fromtimestamp(now)
    m = re.match(r"^(\d+)\s*分钟前$", s)
    if m:
        return now - int(m.group(1)) * 60
    m = re.match(r"^(\d+)\s*小时前$", s)
    if m:
        return now - int(m.group(1)) * 3600
    m = re.match(r"^(\d+)\s*天前$", s)
    if m:
        return now - int(m.group(1)) * 86400
    m = re.match(r"^(?:昨天|昨日)(?:\s+(\d{1,2}):(\d{2}))?$", s)
    if m:
        hh, mm = int(m.group(1) or 12), int(m.group(2) or 0)
        try:
            t = dt.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp() - 86400
            return int(t)
        except Exception:
            return now - 86400
    m = re.match(r"^前天(?:\s+(\d{1,2}):(\d{2}))?$", s)
    if m:
        hh, mm = int(m.group(1) or 12), int(m.group(2) or 0)
        try:
            t = dt.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp() - 172800
            return int(t)
        except Exception:
            return now - 172800
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m:
        try:
            t = dt.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0).timestamp()
            return int(t)
        except Exception:
            return now
    m = re.match(r"^(?:(\d{4})[-/.])?(\d{1,2})[-/.](\d{1,2})$", s)
    if m:
        yy = int(m.group(1) or dt.year)
        mo, dd = int(m.group(2)), int(m.group(3))
        try:
            cand = datetime(yy, mo, dd, 12, 0, 0)
            if not m.group(1) and cand.timestamp() > now + 86400:
                cand = datetime(yy - 1, mo, dd, 12, 0, 0)
            return int(cand.timestamp())
        except Exception:
            return now
    return now


def _extract_bio_tag(bio: str) -> str:
    """从主页简介里提炼一句干净、不啰嗦的背景标签（≤16 字），用于页面展示与融入回复。"""
    s = re.sub(r"\s+", " ", str(bio or "")).strip()
    if not s:
        return ""
    # 去掉联系方式和纯符号
    s = re.sub(r"(?:vx|微信|绿泡泡|地球号|商务合作|合作联系|邮箱)[^，。|/｜\n]{0,30}", "", s, flags=re.I)
    parts = [p.strip(" ·•|-｜—，。！!？?") for p in re.split(r"[|｜/。\n；;，,]+", s) if p.strip(" ·•|-｜—，。！!？?")]
    for p in parts:
        if 2 <= len(p) <= 18 and not re.fullmatch(r"[\d\W]+", p) and not re.fullmatch(r"@[A-Za-z0-9_.-]+", p):
            return p
    return ""


def _looks_english(text: str) -> bool:
    s = str(text or "").strip()
    if not s:
        return False
    zh = len(re.findall(r"[\u4e00-\u9fff]", s))
    en = len(re.findall(r"[A-Za-z]", s))
    return en >= 8 and zh == 0


def build_personalized_reply(
    *,
    author_name: str,
    author_bio: str,
    text: str,
    kind: str = "comment",
    intent_tag: str = "",
    platform: str = "douyin",
) -> dict[str, str]:
    """结合对方姓名、主页背景与具体发言，生成 1 句直接可发的高质量合规回复 + 简短回复思路。"""
    name = _clean_display_name(author_name)
    bio_tag = _extract_bio_tag(author_bio)
    raw = (text or "").strip()
    low = raw.lower()
    is_dm = kind == "dm"

    if _looks_english(raw) or (platform == "x" and _looks_english(f"{author_name} {raw}")):
        hi = f"Hi {name}, " if name else "Hi, "
        bg = f"saw you're working on {bio_tag} — " if bio_tag else ""
        if any(k in low for k in ("collab", "partner", "consult", "price", "hire", "work together")):
            return {
                "hint": "Acknowledge background + ask for goal",
                "text": f"{hi}{bg}happy to connect. Share a quick 2-line overview of what you're building and where you're stuck, and I'll reply with concrete next steps.",
            }
        return {
            "hint": "Direct answer + open follow-up",
            "text": f"{hi}{bg}thanks for reaching out! What's the main bottleneck you're trying to solve right now?",
        }

    hi = f"{name}你好，" if name else "你好，"
    bg = f"看你在做{bio_tag}，" if bio_tag else ""
    dm_tail = "方便直接在这里发我两句话聊聊你现在的现状吗？" if is_dm else "方便点头像私信发我两句话说说你现在的方向吗？"

    # 1. 明确问咨询交付 / 怎么收费 / 咨询解决什么问题
    if any(k in low for k in ("交付", "解答什么", "咨询", "陪跑", "1v1", "一对一", "多少钱", "报价", "收费", "定价")):
        return {
            "hint": "直答交付边界 + 邀说现状",
            "text": f"{hi}{bg}我的 1v1 咨询不是泛泛聊天，核心交付就两件事：帮你定出能收钱的后端产品结构，再拆出可执行的前端获客路径。{dm_tail}",
        }

    # 2. 合作 / 定制 / 企业落地
    if any(k in low for k in ("合作", "对接", "定制", "企业", "团队", "商务", "约聊")) or intent_tag == "求合作/对接":
        return {
            "hint": "确认背景 + 邀说合作场景",
            "text": f"{hi}{bg}很欢迎交流，{dm_tail.replace('方向', '合作场景和目标')}",
        }

    # 3. 求工作台 / 开源地址 / GitHub
    if any(k in low for k in ("工作台", "开源", "github", "park studio")):
        if is_dm:
            return {
                "hint": "发开源工作台 + 顺手问场景",
                "text": f"{hi}{bg}Park Studio 开源工作台的地址和上手步骤我这就发你；顺便问下你现在是自己在做内容，还是想用 AI 搭产品变现？",
            }
        return {
            "hint": "给工作台私信口令 + 问卡点",
            "text": f"{hi}{bg}开源工作台的地址和上手说明直接点头像私信发「工作台」就行，顺便也可以说说你现在卡在哪一步。",
        }

    # 4. 求清单 / 资料 / 教程 / 怎么部署
    if any(k in low for k in _LIST_KEYWORDS) or intent_tag == "求清单/教程":
        if is_dm:
            return {
                "hint": "兑现资料 + 顺手问场景",
                "text": f"{hi}{bg}整理好的资料和步骤我这就发你；顺便问下你现在是自己做内容，还是想用 AI 搭产品变现？",
            }
        return {
            "hint": "给私信口令 + 顺手问场景",
            "text": f"{hi}{bg}整理好的清单和说明直接点头像私信发「清单」就行，顺便也可以说说你现在卡在哪一步。",
        }

    # 4. 痛点 / 变现 / 流量提问
    if any(k in low for k in _PAIN_KEYWORDS) or any(k in low for k in _QUESTION_HINTS) or intent_tag == "痛点提问":
        return {
            "hint": "先给判断 + 反问 1 句卡点",
            "text": f"{hi}{bg}这个问题挺关键，多数人卡住往往不是工具不够，而是没先锁死谁愿意为结果付钱。你现在主要卡在流量，还是不知道卖什么？",
        }

    # 5. 私信常规消息 / 其他
    if is_dm:
        return {
            "hint": "友好承接 + 聚焦需求",
            "text": f"{hi}{bg}收到消息了，方便简单说下你最想解决的具体问题吗？我针对性回你。",
        }
    return {
        "hint": "轻量互动 + 留对话口",
        "text": f"{hi}{bg}感谢留言，你平时落地这一块最常卡在哪个环节？",
    }


_BOILERPLATE_MARKERS = (
    "马上发你",
    "我马上回你",
    "主页简介里啦",
    "把整理好的内容发你",
    "感谢三连，整理好的资料",
    "核心交付就两件事：帮你定出",
    "我的 1v1 咨询不是泛泛聊天",
    "完整清单和开源地址我放在主页简介",
    "卡点往往不在工具本身",
    "太真实了，花钱堆算力",
    "感谢留言，整理好的内容",
    "主页简介和置顶里有更完整的框架",
    "这个点很有意思，你现在实际落地",
)


def _is_generic_boilerplate(draft: str) -> bool:
    s = (draft or "").strip()
    if not s:
        return True
    return any(m in s for m in _BOILERPLATE_MARKERS)


def build_ops_hub(conn: sqlite3.Connection, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """构建简洁版 4 平台聚合运营面板数据（默认只推需要回复的评论+私信，可一键展开全部）。"""
    ensure_ops_hub_tables(conn)
    plat_status_rows = {
        str(r["platform"]): dict(r)
        for r in conn.execute("SELECT platform, state, detail, disabled, checked_at FROM platform_status").fetchall()
    }
    sync_rows = {
        str(r["platform"]): dict(r)
        for r in conn.execute("SELECT platform, status, count, error_msg, last_success_at FROM platform_sync_state WHERE kind='ops'").fetchall()
    }

    plat_buckets: dict[str, dict[str, Any]] = {}
    for spec in OPS_PLATFORMS:
        pid = spec["id"]
        ps = plat_status_rows.get(pid) or {}
        ss = sync_rows.get(pid) or {}
        st_val = str(ps.get("state") or "unconnected")
        plat_buckets[pid] = {
            "id": pid,
            "name": spec["name"],
            "commentUrl": spec["commentUrl"],
            "dmUrl": spec["dmUrl"],
            "loginState": st_val,
            "loginDetail": str(ps.get("detail") or "未检查"),
            "checkedAt": str(ps.get("checked_at") or ""),
            "lastSyncAt": str(ss.get("last_success_at") or ""),
            "lastSyncStatus": str(ss.get("status") or "never"),
            "lastSyncError": str(ss.get("error_msg") or ""),
            "needsReplyCount": 0,
            "needsReplyDms": 0,
            "needsReplyComments": 0,
            "totalAll": 0,
            "totalDms": 0,
            "totalComments": 0,
        }

    items: list[dict[str, Any]] = []
    s_boss_cnt = 0
    a_boss_cnt = 0
    replied_cnt = 0

    # 1. 四平台私信（dm_messages）
    dm_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM dm_messages WHERE platform IN ('xhs','douyin','channels','x') ORDER BY msg_ts DESC, updated_at DESC LIMIT 300"
        ).fetchall()
    ]
    for r in dm_rows:
        pid = str(r["platform"])
        if pid not in plat_buckets:
            continue
        pb = plat_buckets[pid]
        pb["totalAll"] += 1
        pb["totalDms"] += 1
        status = str(r["status"] or "pending")
        replied_text = str(r["replied_text"] or "")
        is_done = bool(replied_text or status in ("replied", "converted", "ignored"))
        if replied_text or status in ("replied", "converted"):
            replied_cnt += 1
        needs = bool(int(r["needs_reply"] or 0)) and not is_done
        if needs:
            pb["needsReplyCount"] += 1
            pb["needsReplyDms"] += 1
        tier = str(r["priority_tier"] or ("A" if needs else "C"))
        if tier == "S" and not is_done:
            s_boss_cnt += 1
        elif tier == "A" and not is_done:
            a_boss_cnt += 1
        raw_draft = str(r["draft_reply"] or "")
        pers = build_personalized_reply(
            author_name=str(r["sender_name"] or ""),
            author_bio=str(r["sender_bio"] or ""),
            text=str(r["text"] or ""),
            kind="dm",
            intent_tag="私信",
            platform=pid,
        )
        draft = pers["text"] if _is_generic_boilerplate(raw_draft) else raw_draft
        items.append({
            "uid": f"dm:{pid}:{r['thread_id']}:{r['message_id']}",
            "kind": "dm",
            "platform": pid,
            "platformName": pb["name"],
            "containerId": str(r["thread_id"]),
            "itemId": str(r["message_id"]),
            "authorName": str(r["sender_name"] or "私信用户"),
            "authorHandle": str(r["sender_handle"] or ""),
            "authorBio": str(r["sender_bio"] or ""),
            "bioTag": _extract_bio_tag(str(r["sender_bio"] or "")),
            "ipLabel": "",
            "sourceTitle": str(r["context_summary"] or "私信对话"),
            "text": str(r["text"] or ""),
            "ts": int(r["msg_ts"] or 0),
            "diggCount": 0,
            "needsReply": needs,
            "tier": tier,
            "tierReason": str(r["priority_reason"] or "直接私信"),
            "priorityScore": (100 if tier == "S" else (85 if tier == "A" else (65 if needs else 20))) + 10,
            "intentTag": "私信",
            "replyHint": pers["hint"],
            "status": status,
            "draftReply": draft,
            "templateKey": str(r["template_key"] or "dm_guide"),
            "repliedText": replied_text,
            "repliedAt": str(r["replied_at"] or ""),
            "clientId": r["client_id"],
            "openUrl": str(r["url"] or pb["dmUrl"]),
            "compliance": check_reply_compliance(draft),
        })

    # 2. 四平台评论（comment_leads）
    cm_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM comment_leads WHERE platform IN ('xhs','douyin','channels','x') ORDER BY comment_ts DESC, updated_at DESC LIMIT 400"
        ).fetchall()
    ]
    for r in cm_rows:
        pid = str(r["platform"] or "douyin")
        if pid not in plat_buckets:
            continue
        pb = plat_buckets[pid]
        pb["totalAll"] += 1
        pb["totalComments"] += 1
        status = str(r["status"] or "pending")
        replied_text = str(r["replied_text"] or "")
        if replied_text or status in ("replied", "converted"):
            replied_cnt += 1
        author_bio = str(r.get("author_bio") or "")
        ip_label = str(r.get("ip_label") or "")
        tinfo = classify_boss_tier(
            str(r.get("author_name") or ""),
            author_bio,
            str(r.get("text") or ""),
            digg_count=int(r.get("digg_count") or 0),
        )
        tier = str(r.get("lead_tier") or "") or tinfo["tier"]
        needs = comment_needs_reply(
            status=status,
            intent=str(r.get("intent") or "general"),
            intent_score=int(r.get("intent_score") or 0),
            lead_tier=tier,
            replied_text=replied_text,
        )
        if needs:
            pb["needsReplyCount"] += 1
            pb["needsReplyComments"] += 1
            if tier == "S":
                s_boss_cnt += 1
            elif tier == "A":
                a_boss_cnt += 1
        raw_draft = str(r.get("draft_reply") or "")
        pers = build_personalized_reply(
            author_name=str(r.get("author_name") or ""),
            author_bio=author_bio,
            text=str(r.get("text") or ""),
            kind="comment",
            intent_tag=str(r.get("intent_tag") or ""),
            platform=pid,
        )
        draft = pers["text"] if _is_generic_boilerplate(raw_draft) else raw_draft
        items.append({
            "uid": f"comment:{pid}:{r['work_id']}:{r['comment_id']}",
            "kind": "comment",
            "platform": pid,
            "platformName": pb["name"],
            "containerId": str(r["work_id"]),
            "itemId": str(r["comment_id"]),
            "authorName": str(r.get("author_name") or "用户"),
            "authorHandle": "",
            "authorBio": author_bio,
            "bioTag": _extract_bio_tag(author_bio),
            "ipLabel": ip_label,
            "sourceTitle": str(r.get("work_title") or r["work_id"] or ""),
            "text": str(r.get("text") or ""),
            "ts": int(r.get("comment_ts") or 0),
            "diggCount": int(r.get("digg_count") or 0),
            "needsReply": needs,
            "tier": tier,
            "tierReason": tinfo["reason"],
            "priorityScore": max(int(tinfo["bossScore"]), int(r.get("intent_score") or 0)),
            "intentTag": str(r.get("intent_tag") or "泛互动"),
            "replyHint": pers["hint"],
            "status": status,
            "draftReply": draft,
            "templateKey": str(r.get("template_key") or "dm_guide"),
            "repliedText": replied_text,
            "repliedAt": str(r.get("replied_at") or ""),
            "clientId": r.get("client_id"),
            "openUrl": pb["commentUrl"],
            "compliance": check_reply_compliance(draft),
        })

    # 排序：必须回复优先 → 私信略高于评论 → 分值高的 S/A 优先 → 最新优先
    items.sort(
        key=lambda x: (
            1 if x["needsReply"] else 0,
            1 if x["status"] == "pending" else 0,
            1 if x["kind"] == "dm" else 0,
            int(x["priorityScore"]),
            int(x["ts"]),
        ),
        reverse=True,
    )

    needs_total = sum(p["needsReplyCount"] for p in plat_buckets.values())
    needs_dms = sum(p["needsReplyDms"] for p in plat_buckets.values())
    needs_comments = sum(p["needsReplyComments"] for p in plat_buckets.values())
    total_all = sum(p["totalAll"] for p in plat_buckets.values())
    total_dms = sum(p["totalDms"] for p in plat_buckets.values())
    total_comments = sum(p["totalComments"] for p in plat_buckets.values())

    last_sync_row = conn.execute("SELECT v FROM kv WHERE k='ops_hub_last_sync'").fetchone()
    last_sync = str(last_sync_row["v"]) if last_sync_row else ""
    if not last_sync:
        old_sync = conn.execute("SELECT v FROM kv WHERE k='ops_last_comment_sync'").fetchone()
        last_sync = str(old_sync["v"]) if old_sync else ""

    if needs_total > 0:
        headline = f"当前有 {needs_total} 条需要你回复（{needs_dms} 条私信 · {needs_comments} 条高意向/提问评论），其余 {max(0, total_all - needs_total)} 条已折叠。"
    elif total_all > 0:
        headline = f"必须回复的队列已清空 ✓（库内共 {total_all} 条历史互动，有空可点「展开全部」浏览）。"
    else:
        headline = "4 个平台尚无同步记录，点击「一键同步 4 平台」即可只读拉取近期评论与私信。"

    return {
        "platforms": [plat_buckets[p["id"]] for p in OPS_PLATFORMS],
        "summary": {
            "needsReplyTotal": needs_total,
            "needsReplyDms": needs_dms,
            "needsReplyComments": needs_comments,
            "totalAll": total_all,
            "totalDms": total_dms,
            "totalComments": total_comments,
            "sBossCount": s_boss_cnt,
            "aBossCount": a_boss_cnt,
            "repliedCount": replied_cnt,
            "headline": headline,
            "lastSyncAt": last_sync,
        },
        "items": items[:320],
        "templates": list(REPLY_TEMPLATES.values()),
    }


def mark_ops_item_replied(
    conn: sqlite3.Connection,
    *,
    kind: str,
    platform: str,
    container_id: str,
    item_id: str,
    text: str,
    template_key: str = "custom",
) -> dict[str, Any]:
    ensure_ops_hub_tables(conn)
    clean = (text or "").strip()
    if not clean:
        raise ValueError("回复内容不能为空")
    comp = check_reply_compliance(clean)
    if not comp["safe"]:
        raise ValueError(f"合规拦截：{'；'.join(comp['warnings'])}")
    now_iso = db.now_iso()
    pid = (platform or "douyin").strip().lower()
    if kind == "dm":
        conn.execute(
            """UPDATE dm_messages
               SET status=CASE WHEN status='converted' THEN 'converted' ELSE 'replied' END,
                   draft_reply=?, template_key=?, replied_text=?, replied_at=?, updated_at=?
               WHERE platform=? AND thread_id=? AND message_id=?""",
            (clean, template_key or "custom", clean, now_iso, now_iso, pid, str(container_id), str(item_id)),
        )
    else:
        conn.execute(
            """UPDATE comment_leads
               SET status=CASE WHEN status='converted' THEN 'converted' ELSE 'replied' END,
                   draft_reply=?, template_key=?, replied_text=?, replied_at=?, updated_at=?
               WHERE platform=? AND work_id=? AND comment_id=?""",
            (clean, template_key or "custom", clean, now_iso, now_iso, pid, str(container_id), str(item_id)),
        )
    pname = (OPS_PLATFORM_MAP.get(pid) or {}).get("name") or pid
    db.log_event(conn, "运营", pname, f"登记已回{'私信' if kind == 'dm' else '评论'}", clean[:32])
    conn.commit()
    return {"ok": True, "hub": build_ops_hub(conn), "overview": build_ops_overview(conn)}


def update_ops_item_status(
    conn: sqlite3.Connection,
    *,
    kind: str,
    platform: str,
    container_id: str,
    item_id: str,
    status: str = "",
    draft_reply: str | None = None,
    template_key: str = "custom",
) -> dict[str, Any]:
    ensure_ops_hub_tables(conn)
    now_iso = db.now_iso()
    pid = (platform or "douyin").strip().lower()
    table, c_col, i_col = (
        ("dm_messages", "thread_id", "message_id")
        if kind == "dm"
        else ("comment_leads", "work_id", "comment_id")
    )
    if status in ("pending", "replied", "ignored", "converted"):
        conn.execute(
            f"UPDATE {table} SET status=?, updated_at=? WHERE platform=? AND {c_col}=? AND {i_col}=?",
            (status, now_iso, pid, str(container_id), str(item_id)),
        )
    if isinstance(draft_reply, str):
        conn.execute(
            f"UPDATE {table} SET draft_reply=?, template_key=?, updated_at=? WHERE platform=? AND {c_col}=? AND {i_col}=?",
            (draft_reply, str(template_key or "custom"), now_iso, pid, str(container_id), str(item_id)),
        )
    conn.commit()
    return {"ok": True, "hub": build_ops_hub(conn), "overview": build_ops_overview(conn)}


def convert_ops_item_to_client(
    conn: sqlite3.Connection,
    *,
    kind: str,
    platform: str,
    container_id: str,
    item_id: str,
    niche: str = "",
    amount: int = 0,
    next_step: str = "私信跟进需求与方案",
) -> dict[str, Any]:
    ensure_ops_hub_tables(conn)
    pid = (platform or "douyin").strip().lower()
    pname = (OPS_PLATFORM_MAP.get(pid) or {}).get("name") or pid
    if kind != "dm" and pid == "douyin":
        res = convert_lead_to_client(
            conn,
            work_id=str(container_id),
            comment_id=str(item_id),
            niche=niche or f"{pname}潜客",
            amount=amount,
            next_step=next_step,
        )
        return {**res, "hub": build_ops_hub(conn)}

    table, c_col, i_col = (
        ("dm_messages", "thread_id", "message_id")
        if kind == "dm"
        else ("comment_leads", "work_id", "comment_id")
    )
    with conn:
        row = conn.execute(
            f"SELECT * FROM {table} WHERE platform=? AND {c_col}=? AND {i_col}=?",
            (pid, str(container_id), str(item_id)),
        ).fetchone()
        if not row:
            raise KeyError("未找到对应互动记录")
        if row["client_id"]:
            ex = conn.execute("SELECT * FROM clients WHERE id=?", (row["client_id"],)).fetchone()
            if ex:
                return {"ok": True, "alreadyExists": True, "client": dict(ex), "hub": build_ops_hub(conn)}
        now_iso = db.now_iso()
        author = str(row["sender_name"] if kind == "dm" else row["author_name"]) or f"{pname}用户"
        title_ref = str(row["context_summary"] if kind == "dm" else row["work_title"])[:24] or ("私信对话" if kind == "dm" else str(container_id))
        source = f"{pname}{'私信' if kind == 'dm' else '评论'} · {title_ref}"
        note = f"原文：{str(row['text'])[:100]}"
        cur = conn.execute(
            "INSERT INTO clients(name, niche, stage, amount, source, next_step, note, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (author, niche or f"{pname}潜客", "新线索", int(amount), source, next_step, note, now_iso),
        )
        cid = int(cur.lastrowid)
        conn.execute(
            f"UPDATE {table} SET status='converted', client_id=?, updated_at=? WHERE platform=? AND {c_col}=? AND {i_col}=?",
            (cid, now_iso, pid, str(container_id), str(item_id)),
        )
        conn.execute(
            """INSERT OR IGNORE INTO client_origin(client_id, platform, work_id, title, comment_id, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (cid, pid, str(container_id), title_ref, str(item_id), now_iso),
        )
    db.log_event(conn, "运营", pname, f"{'私信' if kind == 'dm' else '评论'}入库线索", author)
    conn.commit()
    return {
        "ok": True,
        "client": {"id": cid, "name": author, "niche": niche or f"{pname}潜客", "stage": "新线索", "amount": int(amount), "source": source, "next": next_step, "note": note},
        "hub": build_ops_hub(conn),
    }


async def _scan_tab_cdp(
    cfg: dict[str, Any],
    *,
    url: str,
    login_hints: tuple[str, ...],
    js_extract: str,
    wait_s: float = 5.0,
    api_url_hints: tuple[str, ...] = (),
    bring_to_front: bool = False,
) -> dict[str, Any]:
    """基于直接 Tab WebSocket（PUT /json/new）的只读 CDP 采集器，绕开 Chrome 159 空窗口 background tab 卡在 about:blank 的问题，并支持同时拦截 XHR JSON。"""
    import asyncio
    import urllib.request
    import websockets
    from . import cdp

    st = cdp.chrome_status(cfg)
    if not st.get("online"):
        st = cdp.ensure_chrome(cfg, foreground=bring_to_front)
    port = int(st.get("port") or 9333)

    req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT")
    tab = json.loads(urllib.request.urlopen(req, timeout=5).read().decode())
    tid = tab["id"]
    ws_url = tab["webSocketDebuggerUrl"]
    mid = 0
    futures: dict[int, asyncio.Future[Any]] = {}
    pending_net: dict[str, str] = {}
    api_bodies: list[dict[str, Any]] = []

    try:
        async with websockets.connect(ws_url, max_size=32 * 1024 * 1024) as ws:
            async def send(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
                nonlocal mid
                mid += 1
                i = mid
                fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
                futures[i] = fut
                await ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
                return await asyncio.wait_for(fut, timeout=20.0)

            async def fetch_body(rid: str, rurl: str) -> None:
                try:
                    res = await send("Network.getResponseBody", {"requestId": rid})
                    b = res.get("body", "")
                    if b and b.strip().startswith("{"):
                        api_bodies.append({"url": rurl, "data": json.loads(b)})
                except Exception:
                    pass

            async def reader() -> None:
                async for raw in ws:
                    msg = json.loads(raw)
                    if "id" in msg:
                        fut = futures.pop(msg["id"], None)
                        if fut and not fut.done():
                            if "error" in msg:
                                fut.set_exception(RuntimeError(str(msg["error"])))
                            else:
                                fut.set_result(msg.get("result", {}))
                    elif api_url_hints:
                        m = msg.get("method", "")
                        p = msg.get("params", {})
                        if m == "Network.responseReceived":
                            u = str((p.get("response") or {}).get("url") or "")
                            if any(h in u.lower() for h in api_url_hints):
                                pending_net[p["requestId"]] = u
                        elif m == "Network.loadingFinished":
                            rid = p.get("requestId")
                            if rid in pending_net:
                                asyncio.create_task(fetch_body(rid, pending_net.pop(rid)))

            read_task = asyncio.create_task(reader())
            await send("Page.enable")
            await send("Runtime.enable")
            if api_url_hints:
                await send("Network.enable")
            if bring_to_front:
                try:
                    await send("Page.bringToFront")
                except Exception:
                    pass
            await send("Page.navigate", {"url": url})
            await asyncio.sleep(wait_s)
            # 等异步响应体读取落完
            if api_url_hints:
                await asyncio.sleep(0.8)

            async def eval_js(expr: str) -> Any:
                r = await send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
                return (r.get("result") or {}).get("value")

            href = str(await eval_js("location.href") or "").lower()
            body_head = str(await eval_js("(document.body && document.body.innerText || '').slice(0, 900)") or "")
            if any(h in href for h in login_hints):
                read_task.cancel()
                return {"ok": False, "authExpired": True, "blockedCaptcha": False, "items": [], "apiBodies": api_bodies, "bodyHead": body_head, "error": "登录态已过期，请先去「系统」重新扫码"}
            if re.search(r"请完成下列验证|安全验证|滑动拼图|captcha", body_head, re.I):
                read_task.cancel()
                return {"ok": False, "authExpired": False, "blockedCaptcha": True, "items": [], "apiBodies": api_bodies, "bodyHead": body_head, "error": "触发平台安全验证，已自动停止"}
            rows = await eval_js(js_extract) if js_extract else []
            read_task.cancel()
            return {
                "ok": True,
                "authExpired": False,
                "blockedCaptcha": False,
                "items": rows if isinstance(rows, list) else [],
                "apiBodies": api_bodies,
                "bodyHead": body_head,
                "error": "",
            }
    finally:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/close/{tid}", timeout=3)
        except Exception:
            pass


async def scan_ops_platform_cdp(
    conn: sqlite3.Connection,
    platform: str,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """按平台执行只读 CDP 评论 + 私信扫描（xhs / douyin / channels / x），零自动回复、零绕过验证码。"""
    import hashlib as _hl

    ensure_ops_hub_tables(conn)
    cfg = cfg or config.load_config()
    pid = (platform or "").strip().lower()
    spec = OPS_PLATFORM_MAP.get(pid)
    if not spec:
        raise ValueError(f"不支持的运营平台：{platform}")

    comments_saved = 0
    dms_saved = 0
    auth_expired = False
    blocked_captcha = False
    errors: list[str] = []

    if pid == "douyin":
        try:
            dy_res = await scan_douyin_comments_cdp(conn, cfg, max_scrolls=22)
            comments_saved += int(dy_res.get("scanned") or 0)
            if dy_res.get("blockedCaptcha"):
                blocked_captcha = True
        except Exception as exc:
            errors.append(f"抖音评论: {exc}")

        dm_js = """(() => {
          const out = [];
          const items = document.querySelectorAll('[class*="conversation"], [class*="chat-item"], [class*="session"], li[role="listitem"]');
          for (const el of Array.from(items).slice(0, 30)) {
            const lines = (el.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
            if (lines.length >= 2) {
              out.push({ senderName: lines[0].slice(0, 40), text: lines.slice(1).join(' ').slice(0, 240) });
            }
          }
          return out;
        })()"""
        try:
            r_dm = await _scan_tab_cdp(cfg, url=spec["dmUrl"], login_hints=("login", "passport"), js_extract=dm_js, wait_s=5.0)
            if r_dm.get("authExpired"):
                auth_expired = True
            if r_dm.get("blockedCaptcha"):
                blocked_captcha = True
            if r_dm.get("items"):
                now_ts = int(time.time())
                norm = [
                    {
                        "thread_id": _hl.sha1(f"dy:{it['senderName']}".encode()).hexdigest()[:12],
                        "message_id": _hl.sha1(f"dy:{it['senderName']}:{it['text']}".encode()).hexdigest()[:14],
                        "sender_name": it["senderName"],
                        "text": it["text"],
                        "msg_ts": now_ts,
                        "url": spec["dmUrl"],
                    }
                    for it in r_dm["items"]
                    if it.get("senderName") and it.get("text")
                ]
                dms_saved += upsert_dm_messages(conn, "douyin", norm)["saved"]
        except Exception as exc:
            errors.append(f"抖音私信: {exc}")

    elif pid == "xhs":
        # 小红书主站：必须先经 /explore 初始化签名上下文再 SPA 点击「通知」→「评论和@」；私信需进入 /chat 并展开「陌生人消息」
        import asyncio as _aio
        import urllib.request as _ureq
        import websockets as _ws
        from . import cdp as _cdp

        st_c = _cdp.chrome_status(cfg)
        if not st_c.get("online"):
            st_c = _cdp.ensure_chrome(cfg, foreground=True)
        port_c = int(st_c.get("port") or 9333)
        req_c = _ureq.Request(f"http://127.0.0.1:{port_c}/json/new?about:blank", method="PUT")
        tab_c = json.loads(_ureq.urlopen(req_c, timeout=5).read().decode())
        tid_c, ws_c = tab_c["id"], tab_c["webSocketDebuggerUrl"]
        mid_c, futs_c, pending_c, mention_bodies = 0, {}, {}, []
        try:
            async with _ws.connect(ws_c, max_size=32 * 1024 * 1024) as ws:
                async def send_c(m: str, p: dict[str, Any] | None = None) -> dict[str, Any]:
                    nonlocal mid_c
                    mid_c += 1
                    i = mid_c
                    fut: _aio.Future[Any] = _aio.get_running_loop().create_future()
                    futs_c[i] = fut
                    await ws.send(json.dumps({"id": i, "method": m, "params": p or {}}))
                    return await _aio.wait_for(fut, timeout=20.0)

                async def grab_mention(rid: str) -> None:
                    try:
                        rb = await send_c("Network.getResponseBody", {"requestId": rid})
                        body = rb.get("body", "")
                        if body and body.strip().startswith("{"):
                            mention_bodies.append(json.loads(body))
                    except Exception:
                        pass

                async def reader_c() -> None:
                    async for raw in ws:
                        msg = json.loads(raw)
                        if "id" in msg:
                            fut = futs_c.pop(msg["id"], None)
                            if fut and not fut.done():
                                if "error" in msg:
                                    fut.set_exception(RuntimeError(str(msg["error"])))
                                else:
                                    fut.set_result(msg.get("result", {}))
                        else:
                            m = msg.get("method", "")
                            p = msg.get("params", {})
                            if m == "Network.responseReceived":
                                resp_obj = p.get("response") or {}
                                u = str(resp_obj.get("url") or "")
                                mime = str(resp_obj.get("mimeType") or "").lower()
                                status_code = int(resp_obj.get("status") or 0)
                                if "you/mentions" in u.lower() and status_code == 200 and "json" in mime:
                                    pending_c[p["requestId"]] = u
                            elif m == "Network.loadingFinished":
                                rid = p.get("requestId")
                                if rid in pending_c:
                                    pending_c.pop(rid, None)
                                    _aio.create_task(grab_mention(rid))

                rt_c = _aio.create_task(reader_c())
                await send_c("Page.enable")
                await send_c("Network.enable")
                await send_c("Runtime.enable")
                try:
                    await send_c("Page.bringToFront")
                except Exception:
                    pass

                async def eval_c(expr: str) -> Any:
                    r = await send_c("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
                    return (r.get("result") or {}).get("value")

                # 1) 等 /explore Vue 水合完成后再 SPA 点击「通知」→「评论和@」（不可在 SSR 未水合时抢点，否则会退化为硬跳转）
                await send_c("Page.navigate", {"url": "https://www.xiaohongshu.com/explore"})
                notif_clicked = False
                for _ in range(16):
                    await _aio.sleep(0.5)
                    href_now = str(await eval_c("location.href") or "").lower()
                    if "/login" in href_now:
                        auth_expired = True
                        break
                    hydrated = await eval_c("Boolean(document.readyState === 'complete' && document.querySelectorAll('section.note-item, #exploreFeeds section, .feeds-container section').length >= 3)")
                    if hydrated:
                        await _aio.sleep(0.8)
                        clicked = await eval_c("""(() => {
                          const a = Array.from(document.querySelectorAll('a')).find(x => (x.getAttribute('href')||'').includes('/notification'));
                          if (a) { a.click(); return true; }
                          return false;
                        })()""")
                        if clicked:
                            notif_clicked = True
                            break
                if not auth_expired:
                    if not notif_clicked:
                        await eval_c("""(() => {
                          const a = Array.from(document.querySelectorAll('a')).find(x => (x.getAttribute('href')||'').includes('/notification'));
                          if (a) a.click();
                        })()""")
                    await _aio.sleep(2.0)
                    for _ in range(10):
                        if mention_bodies:
                            break
                        tab_ok = await eval_c("""(() => {
                          const item = Array.from(document.querySelectorAll('.reds-tab-item, .tab-item, div, span, button')).find(e => (e.innerText||'').trim() === '评论和@');
                          if (item) { item.click(); return true; }
                          return false;
                        })()""")
                        await _aio.sleep(0.8)
                        if tab_ok:
                            break
                    for _ in range(14):
                        await _aio.sleep(0.5)
                        if any(((mb.get("data") or {}).get("message_list")) for mb in mention_bodies):
                            await _aio.sleep(0.5)
                            break
                        has_dom = await eval_c("Boolean(/评论了你的笔记|回复了你的评论|@了你/.test(document.body?.innerText || ''))")
                        if has_dom:
                            await _aio.sleep(0.5)
                            break

                    # 解析拦截到的 you/mentions JSON + DOM 兜底
                    norm_cm: list[dict[str, Any]] = []
                    for mb in mention_bodies:
                        mlist = ((mb.get("data") or {}).get("message_list")) or []
                        for ml in mlist:
                            if not isinstance(ml, dict):
                                continue
                            u = ml.get("user_info") or {}
                            ci = ml.get("comment_info") or {}
                            ii = ml.get("item_info") or {}
                            text = str(ci.get("content") or ml.get("title") or "").strip()
                            author = str(u.get("nickname") or "小红书用户").strip()
                            cid = str(ci.get("id") or ml.get("id") or "").strip()
                            wid = str(ii.get("id") or "xhs_notif").strip()
                            wtitle = str(ii.get("content") or ii.get("title") or "小红书笔记").strip()[:60]
                            ts = int(ml.get("time") or 0)
                            if ts > 10**12:
                                ts = ts // 1000
                            if cid and text:
                                norm_cm.append({
                                    "work_id": wid,
                                    "comment_id": cid,
                                    "work_title": wtitle,
                                    "author_name": author,
                                    "text": text,
                                    "comment_ts": ts or int(time.time()),
                                })
                    if not norm_cm:
                        dom_cm = await eval_c("""(() => {
                          const out = [];
                          const seen = new Set();
                          for (const el of document.querySelectorAll('*')) {
                            if (el.children.length === 0 && /评论了你的笔记|回复了你的评论|@了你/.test(el.textContent || '')) {
                              let card = el;
                              for (let i = 0; i < 6 && card.parentElement; i++) {
                                card = card.parentElement;
                                if ((card.innerText || '').includes('回复') && card.parentElement && card.parentElement.children.length >= 2) break;
                              }
                              const lines = (card.innerText || '').split('\\n').map(s => s.trim()).filter(s => s && !/^(回复|你的粉丝|作者)$/.test(s));
                              const metaIdx = lines.findIndex(l => /评论了你的笔记|回复了你的评论|@了你/.test(l));
                              if (metaIdx >= 1 && lines[metaIdx + 1]) {
                                const author = lines[0].replace(/\\s*你的粉丝$/, '').trim();
                                const text = lines.slice(metaIdx + 1).join(' ').trim();
                                const key = author + '::' + text;
                                if (author && text && !seen.has(key)) {
                                  seen.add(key);
                                  out.push({ authorName: author.slice(0, 40), text: text.slice(0, 280) });
                                }
                              }
                            }
                          }
                          return out.slice(0, 40);
                        })()""")
                        now_ts = int(time.time())
                        for it in (dom_cm or []):
                            norm_cm.append({
                                "work_id": "xhs_notif",
                                "comment_id": _hl.sha1(f"xhs:{it['authorName']}:{it['text']}".encode()).hexdigest()[:14],
                                "work_title": "小红书评论和@",
                                "author_name": it["authorName"],
                                "text": it["text"],
                                "comment_ts": now_ts,
                            })
                    if norm_cm:
                        comments_saved += upsert_platform_comments(conn, "xhs", norm_cm)["saved"]

                    # 2) 进入小红书私信页（/chat）抓主会话 + 展开「陌生人消息」子列表
                    await send_c("Page.navigate", {"url": spec["dmUrl"]})
                    await _aio.sleep(4.5)
                    dm_rows = await eval_c("""(async () => {
                      const grab = (isStranger) => Array.from(document.querySelectorAll('.xhs-im-conv-item')).map(el => ({
                        name: (el.querySelector('.xhs-im-conv-item__name')?.innerText || '').trim(),
                        summary: (el.querySelector('.xhs-im-conv-item__summary-text')?.innerText || '').trim(),
                        time: (el.querySelector('.xhs-im-conv-item__time, [class*="time"]')?.innerText || '').trim(),
                        unread: (el.querySelector('[class*="badge"], [class*="unread"], [class*="count"]')?.innerText || '').trim(),
                        isStranger,
                      })).filter(x => x.name && x.summary);
                      const mainList = grab(false);
                      const strangerBtn = Array.from(document.querySelectorAll('.xhs-im-conv-item')).find(el => (el.innerText || '').includes('陌生人消息'));
                      let strangerList = [];
                      if (strangerBtn) {
                        strangerBtn.click();
                        await new Promise(r => setTimeout(r, 1800));
                        strangerList = grab(true);
                      }
                      return [...strangerList, ...mainList];
                    })()""")
                    now_ts = int(time.time())
                    norm_dm: list[dict[str, Any]] = []
                    seen_dm: set[str] = set()
                    for it in (dm_rows or []):
                        name = str(it.get("name") or "").strip()
                        summ = str(it.get("summary") or "").strip()
                        if not name or not summ:
                            continue
                        # 跳过文件夹入口、官方推广号、已注销账号、群聊与系统招呼
                        if name in ("陌生人消息", "薯条小助手", "小红书官方", "系统通知", "消息通知", "用户已注销"):
                            continue
                        if not it.get("isStranger") and ("群" in name or re.match(r"^[^:：]{1,16}[:：]\s*@", summ)):
                            continue
                        if summ in ("我们已相互关注，开始聊天吧", "[表情]", "[图片]") or "对方账号异常" in summ or "已被限制登录" in summ:
                            continue
                        key = f"{name}::{summ}"
                        if key in seen_dm:
                            continue
                        seen_dm.add(key)
                        msg_ts = _parse_cn_rel_time(str(it.get("time") or ""), now_ts)
                        norm_dm.append({
                            "thread_id": _hl.sha1(f"xhs:{name}".encode()).hexdigest()[:12],
                            "message_id": _hl.sha1(f"xhs:{name}:{summ}".encode()).hexdigest()[:14],
                            "sender_name": name,
                            "text": summ,
                            "context_summary": "陌生人私信" if it.get("isStranger") else "好友私信",
                            "msg_ts": msg_ts,
                            "url": spec["dmUrl"],
                        })
                    if norm_dm:
                        dms_saved += upsert_dm_messages(conn, "xhs", norm_dm)["saved"]

                rt_c.cancel()
        except Exception as exc:
            errors.append(f"小红书: {exc}")
        finally:
            try:
                _ureq.urlopen(f"http://127.0.0.1:{port_c}/json/close/{tid_c}", timeout=3)
            except Exception:
                pass

    elif pid == "channels":
        # 直接在视频号助手域内探测 auth_data + comment_list（准确识别 300333 登录失效）
        ch_js = """(async () => {
          const auth = await fetch('/cgi-bin/mmfinderassistant-bin/auth/auth_data', {
            method: 'POST', credentials: 'include', headers: {'Content-Type': 'application/json'}, body: '{}'
          }).then(r => r.json()).catch(() => null);
          if (!auth || auth.errCode !== 0) {
            return [{ _authExpired: true, errCode: auth ? auth.errCode : -1 }];
          }
          const cm = await fetch('/cgi-bin/mmfinderassistant-bin/comment/comment_list', {
            method: 'POST', credentials: 'include', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ pageSize: 30, currentPage: 1, reqScene: 7 })
          }).then(r => r.json()).catch(() => null);
          const list = (cm && cm.errCode === 0 && cm.data && (cm.data.commentList || cm.data.list)) || [];
          return list.map(x => ({
            workId: String(x.objectId || x.exportId || 'channels'),
            commentId: String(x.commentId || x.id || ''),
            workTitle: String(x.objectDesc || x.title || '视频号作品').slice(0, 60),
            authorName: String(x.commentNickname || x.nickname || '微信用户').slice(0, 40),
            text: String(x.commentContent || x.content || '').slice(0, 300),
            ts: Number(x.commentCreatetime || x.createTime || 0)
          })).filter(x => x.text);
        })()"""
        try:
            r_cm = await _scan_tab_cdp(cfg, url="https://channels.weixin.qq.com/platform", login_hints=("/login",), js_extract=ch_js, wait_s=4.5)
            rows = r_cm.get("items") or []
            if r_cm.get("authExpired") or (rows and isinstance(rows[0], dict) and rows[0].get("_authExpired")):
                auth_expired = True
            elif rows:
                now_ts = int(time.time())
                norm = [
                    {
                        "work_id": str(it.get("workId") or "channels"),
                        "comment_id": str(it.get("commentId") or _hl.sha1(f"ch:{it['authorName']}:{it['text']}".encode()).hexdigest()[:14]),
                        "work_title": str(it.get("workTitle") or "视频号作品"),
                        "author_name": str(it.get("authorName") or "微信用户"),
                        "text": str(it.get("text") or ""),
                        "comment_ts": int(it.get("ts") or now_ts),
                    }
                    for it in rows
                    if it.get("text")
                ]
                comments_saved += upsert_platform_comments(conn, "channels", norm)["saved"]
        except Exception as exc:
            errors.append(f"视频号: {exc}")

    elif pid == "x":
        # 兼容 2026 X 新版 <article class="flex flex-col gap-1"> 以及旧版 article[data-testid="tweet"]
        cm_js = """(() => {
          const out = [];
          const arts = document.querySelectorAll('article[data-testid="tweet"], article');
          for (const art of Array.from(arts).slice(0, 35)) {
            const raw = (art.innerText || '').trim();
            if (!raw || raw.length < 4) continue;
            const linkEl = art.querySelector('a[href*="/status/"]');
            const href = linkEl ? linkEl.href : '';
            const lines = raw.split('\\n').map(s => s.trim()).filter(Boolean);
            const handleIdx = lines.findIndex(l => /^@[A-Za-z0-9_]{1,20}$/.test(l));
            let author = lines[0] || '';
            let handle = '';
            let bodyLines = [];
            if (handleIdx >= 0) {
              author = lines.slice(0, handleIdx).join(' ').trim() || lines[handleIdx];
              handle = lines[handleIdx];
              bodyLines = lines.slice(handleIdx + 1).filter(l =>
                !/^(·|Replying to|@[A-Za-z0-9_]+|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|\\d+[smhd]?|\\d+)$/i.test(l)
                && !/^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\\s+\\d+/i.test(l)
                && !/^Replying to /i.test(l)
              );
            } else {
              const nameEl = art.querySelector('[data-testid="User-Name"]');
              const txtEl = art.querySelector('[data-testid="tweetText"]');
              author = (nameEl?.innerText || lines[0] || '').split('\\n')[0].trim();
              bodyLines = txtEl ? [(txtEl.innerText || '').trim()] : lines.slice(1);
            }
            const text = bodyLines.join(' ').replace(/\\s+\\d+(?:\\s+\\d+)*$/, '').trim();
            if (author && text && text.length >= 2) {
              out.push({ authorName: author.slice(0, 48), handle, text: text.slice(0, 320), href });
            }
          }
          return out;
        })()"""
        dm_js = """(() => {
          const out = [];
          if (/X Chat is not currently available/i.test(document.body?.innerText || '')) {
            return [{ _chatUnavailable: true }];
          }
          for (const row of Array.from(document.querySelectorAll('[data-testid="conversation"], [role="listitem"]')).slice(0, 30)) {
            const lines = (row.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
            if (lines.length >= 2) {
              out.push({ senderName: lines[0].slice(0, 48), text: lines.slice(1).join(' ').slice(0, 260) });
            }
          }
          return out;
        })()"""
        try:
            r_cm = await _scan_tab_cdp(cfg, url=spec["commentUrl"], login_hints=("/i/flow/login", "/login"), js_extract=cm_js, wait_s=6.0)
            if r_cm.get("authExpired"):
                auth_expired = True
            if r_cm.get("items"):
                now_ts = int(time.time())
                norm = []
                for it in r_cm["items"]:
                    m_st = re.search(r"/status/(\d+)", str(it.get("href") or ""))
                    cid = m_st.group(1) if m_st else _hl.sha1(f"x:{it['authorName']}:{it['text']}".encode()).hexdigest()[:14]
                    norm.append({
                        "work_id": "x_mentions",
                        "comment_id": cid,
                        "work_title": "X 提及与回复",
                        "author_name": it["authorName"],
                        "author_bio": "",
                        "text": it["text"],
                        "comment_ts": now_ts,
                    })
                comments_saved += upsert_platform_comments(conn, "x", norm)["saved"]
                # 同步成功说明 X 真实已登录，顺手把 platform_status 纠正为 ok
                conn.execute(
                    "UPDATE platform_status SET state='ok', detail='已登录（X 提及同步正常）', updated_at=? WHERE platform='x'",
                    (db.now_iso(),),
                )
        except Exception as exc:
            errors.append(f"X 提及: {exc}")
        if not auth_expired:
            try:
                r_dm = await _scan_tab_cdp(cfg, url=spec["dmUrl"], login_hints=("/i/flow/login", "/login"), js_extract=dm_js, wait_s=5.5)
                rows_dm = r_dm.get("items") or []
                if r_dm.get("authExpired"):
                    auth_expired = True
                elif rows_dm and isinstance(rows_dm[0], dict) and rows_dm[0].get("_chatUnavailable"):
                    errors.append("X Chat 网页端当前提示暂不可用")
                elif rows_dm:
                    now_ts = int(time.time())
                    norm_dm = [
                        {
                            "thread_id": _hl.sha1(f"x:{it['senderName']}".encode()).hexdigest()[:12],
                            "message_id": _hl.sha1(f"x:{it['senderName']}:{it['text']}".encode()).hexdigest()[:14],
                            "sender_name": it["senderName"],
                            "text": it["text"],
                            "msg_ts": now_ts,
                            "url": spec["dmUrl"],
                        }
                        for it in rows_dm
                        if it.get("senderName") and it.get("text")
                    ]
                    dms_saved += upsert_dm_messages(conn, "x", norm_dm)["saved"]
            except Exception as exc:
                errors.append(f"X 私信: {exc}")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if auth_expired:
        conn.execute(
            "UPDATE platform_status SET state='warn', detail=?, updated_at=? WHERE platform=?",
            (f"{spec['name']}登录已失效，请点「去登录」重新扫码", db.now_iso(), pid),
        )
    status_str = "warn" if (auth_expired or blocked_captcha or errors) else "ok"
    err_msg = "登录已过期，请重新扫码" if auth_expired else ("触发验证码已暂停" if blocked_captcha else "；".join(errors)[:160])
    conn.execute(
        """INSERT INTO platform_sync_state(platform, kind, status, count, error_msg, last_attempt_at, last_success_at)
           VALUES (?, 'ops', ?, ?, ?, ?, ?)
           ON CONFLICT(platform, kind) DO UPDATE SET
             status=excluded.status, count=excluded.count, error_msg=excluded.error_msg,
             last_attempt_at=excluded.last_attempt_at,
             last_success_at=CASE WHEN excluded.status='ok' THEN excluded.last_success_at ELSE platform_sync_state.last_success_at END""",
        (pid, status_str, comments_saved + dms_saved, err_msg, now_str, now_str),
    )
    conn.execute("INSERT OR REPLACE INTO kv(k, v) VALUES ('ops_hub_last_sync', ?)", (now_str,))
    db.log_event(conn, "运营", spec["name"], "同步评论与私信", f"评论 {comments_saved} · 私信 {dms_saved}" + (f" · {err_msg}" if err_msg else ""))
    conn.commit()
    return {
        "ok": not auth_expired and not blocked_captcha,
        "platform": pid,
        "commentsScanned": comments_saved,
        "dmsScanned": dms_saved,
        "authExpired": auth_expired,
        "blockedCaptcha": blocked_captcha,
        "error": err_msg,
        "hub": build_ops_hub(conn, cfg),
    }


async def scan_all_ops_cdp(conn: sqlite3.Connection, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    results = []
    for spec in OPS_PLATFORMS:
        res = await scan_ops_platform_cdp(conn, spec["id"], cfg=cfg)
        results.append({k: v for k, v in res.items() if k != "hub"})
    return {
        "ok": True,
        "results": results,
        "hub": build_ops_hub(conn, cfg),
    }
