"""Local daily plan, decision log, resource options and evidence-driven handoff."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import threading
import time
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import business, config, db, metrics, platforms, preferences, receipts

TZ = timezone(timedelta(hours=8))
BUDGET = 120


def today():
    return datetime.now(TZ).date().isoformat()


def ensure_schema(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS daily_plans(day TEXT PRIMARY KEY, goal TEXT NOT NULL, reason TEXT NOT NULL, tasks TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS wendy_notes(id INTEGER PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL,
      body TEXT NOT NULL, created_at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open');
    CREATE TABLE IF NOT EXISTS resource_options(id INTEGER PRIMARY KEY, need TEXT NOT NULL, provider TEXT NOT NULL,
      outcome TEXT NOT NULL, cost REAL NOT NULL, hours REAL NOT NULL, stage TEXT NOT NULL, result TEXT DEFAULT '',
      updated_at TEXT NOT NULL);
    """)


class Change(BaseModel):
    day: str
    key: str
    action: Literal["start", "pause", "done", "skip", "reopen", "edit"]
    note: str = Field("", max_length=3000)
    minutes: int | None = Field(None, ge=1, le=120)
    title: str = Field("", max_length=160)
    used: int | None = Field(None, ge=0, le=1440)


class Note(BaseModel):
    kind: Literal["原话", "判断", "下一步", "反馈", "结果"]
    body: str = Field(min_length=1, max_length=16000)


class Option(BaseModel):
    id: int | None = None
    need: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=180)
    outcome: str = Field(min_length=1, max_length=500)
    cost: float = Field(ge=0, le=100000000)
    hours: float = Field(ge=0, le=744)
    stage: Literal["候选", "待寻找", "试做", "采用", "搁置"] = "候选"
    result: str = Field("", max_length=500)


class TaskSpec(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    detail: str = Field(min_length=1, max_length=600)
    minutes: int = Field(ge=1, le=120)
    action: Literal[
        "#ceo",
        "#ceo/resources",
        "#ceo/notes",
        "#ceo/receipts",
        "#ceo/jobs",
        "#ceo/style",
        "#wendy",
        "#wendy/resources",
        "#wendy/receipts",
        "#wendy/jobs",
        "#wendy/style",
        "#business",
        "#cut/import",
        "#pool",
        "#pub-pack",
        "#pub-confirm",
        "#ops",
        "#review",
        "#dashboard",
        "#write",
    ]


class Agenda(BaseModel):
    day: str
    goal: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=600)
    tasks: list[TaskSpec] = Field(min_length=1, max_length=10)


class Receipt(BaseModel):
    episode_id: int
    platform: str
    published_at: str = ""
    url: str = ""
    work_id: str = ""


def resources(c):
    rows = []
    for row in c.execute("SELECT * FROM resource_options ORDER BY id DESC"):
        r = dict(row)
        r["perHour"] = round(r["cost"] / r["hours"], 2) if r["hours"] and r["cost"] else None
        if not r["hours"] or not r["cost"]:
            r["recommendation"] = "先拿一件相同的工作计时。记录内部耗时、外部交付后的复核时间和报价。"
        else:
            r["recommendation"] = (
                f"每月需要新增至少 {r['cost']:,.0f} 元毛利才能覆盖支出。用一次试做核对净节省时间。"
            )

        rows.append(r)
    return rows


def evidence(c):
    rec = receipts.summary(c)
    for item in rec["items"]:
        if item["status"] != "verified":
            continue
        w = c.execute(
            "SELECT views,likes,comments,collected_at,raw_json FROM platform_works WHERE platform=? AND work_id=?",
            (item["platform"], item["workId"]),
        ).fetchone()
        if not w:
            continue
        limited = json.loads(w["raw_json"] or "{}").get("source") == "xhs_profile"
        item.update(
            views=None if limited else w["views"],
            likes=w["likes"],
            comments=None if limited else w["comments"],
            collectedAt=w["collected_at"],
        )
    money = business.summary(c)
    prompts = [
        dict(r)
        for r in c.execute("""SELECT text,work_title AS work,comment_ts AS ts FROM comment_leads
        WHERE status='pending' AND intent_tag='问价格/咨询' AND text!=''
        ORDER BY comment_ts DESC LIMIT 5""")
    ]
    episodes = [
        dict(r)
        for r in c.execute("""SELECT id,episode,title FROM publish_episodes
        WHERE COALESCE(json_extract(publish_json,'$.archived'),0)=0 AND video_path!=''
        AND COALESCE(json_extract(publish_json,'$.productionState'),'') NOT IN ('editing','packaging','failed')
        AND NOT EXISTS (SELECT 1 FROM publish_tasks t WHERE t.episode_id=publish_episodes.id
                         GROUP BY t.episode_id HAVING count(*)=sum(t.state='skipped'))
        ORDER BY id DESC LIMIT 15""")
    ]
    return dict(receipts=rec, business=money, questions=prompts, episodes=episodes)


def draft(c, day):
    e = evidence(c)
    published = e["receipts"]["items"]
    last = published[0] if published else None
    pending = next(
        (ep for ep in e["episodes"] if not any(x["episodeId"] == ep["id"] for x in published)), None
    )
    next_note = c.execute(
        "SELECT id,body FROM wendy_notes WHERE kind='下一步' AND state='open' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not next_note:
        # Turn repeated friction into a concrete sourcing task rather than another reminder.
        repeated = c.execute(
            """SELECT json_extract(value,'$.title') title, COUNT(*) n
            FROM daily_plans, json_each(tasks) WHERE day < ? AND day >= date(?, '-7 days')
              AND json_extract(value,'$.state')='skip' AND json_extract(value,'$.note')!=''
            GROUP BY json_extract(value,'$.title') HAVING n>=2 ORDER BY n DESC LIMIT 1""",
            (day, day),
        ).fetchone()
    else:
        repeated = None
    tasks = []

    def task(key, title, minutes, action, detail):
        tasks.append(
            dict(
                key=key,
                title=title,
                minutes=minutes,
                action=action,
                detail=detail,
                state="pending",
                elapsed=0,
                started=None,
                note="",
            )
        )

    if pending:
        goal = "看完成片，决定发到哪里"
        why = f"第 {pending['episode']} 期有成片，还没有收到发布确认。先核对已发平台。"
        task("approve", goal, 20, "#pub-pack", pending["title"])
        tasks[-1]["episodeId"] = pending["id"]
    elif (
        last
        and last["publishedAt"][:10] >= (datetime.fromisoformat(day) - timedelta(days=3)).date().isoformat()
    ):
        goal = "听听看过作品的人怎么说"
        items = [i for i in published if i["episodeId"] == last["episodeId"]]
        count = sum(i["status"] == "verified" for i in items)
        why = f"第 {last['episode']} 期已在 {len(items)} 个平台记录发布，其中 {count} 个已匹配平台作品。"
        task(
            "follow",
            "看一次反馈，留下一句真实问题",
            20,
            "#ops",
            why + " 找到一个对方愿意继续聊的具体困难。没有新反馈就记下这个结果。",
        )
    else:
        goal = "把今天的一个真实判断讲清楚"
        why = "从手头正在做的事开始，先留下一条自己的原话。"
        task("brief", "回看上次留下的问题", 15, "#wendy", "没有历史记录时，留下一项想通过自媒体验证的结果。")
    if next_note:
        goal = next_note["body"][:180]
        tasks[0].update(
            title=goal,
            detail="来自上次复盘 · " + next_note["body"][:500],
            action="#wendy",
            noteId=next_note["id"],
        )
        why = "按上次复盘中留下的下一步推进。"
    elif repeated:
        title = repeated["title"]
        goal = "解决反复卡住的工作"
        why = f"近 7 天「{title}」已跳过 {repeated['n']} 次。"
        tasks[0].update(
            title=goal,
            detail=why + " 先确认原因。能自动化就先交给工具，需要人工的部分比较试做时间和成本。",
            action="#wendy/resources",
            resourceReview=True,
        )
    task(
        "idea", "定下今天想讲的判断", 15, "#pool", "选一个亲身经历，写清原来的判断、发生的事和你现在的看法。"
    )
    task(
        "record",
        "拍一段原片，交给剪辑台",
        40,
        "#cut/import",
        "由你决定主题和原话。拍完导入原片，转写与制作在后台继续。",
    )
    inquiries = e["business"].get("inquiryCandidates", 0)
    people = "和一个有实际问题的人聊聊" if not inquiries else "核对一条咨询，判断是否值得继续聊"
    detail = (
        f"有 {inquiries} 条历史评论待核对，未确认购买意向。" if inquiries else ""
    ) + "先问对方今天怎么做、最费时间的步骤和已经尝试过的办法。"
    task("people", people, 25, "#business", detail)
    task(
        "review",
        "今天只改一件事",
        10,
        "#wendy",
        "记下今天的结果和下次要调整的一点。需要协助的工作可以作为资源需求。",
    )
    c.execute(
        "INSERT OR IGNORE INTO daily_plans VALUES(?,?,?,?)",
        (day, goal, why, json.dumps(tasks, ensure_ascii=False)),
    )
    c.commit()


def seconds(task, now):
    return task["elapsed"] + max(0, int(now - task["started"])) if task.get("started") else task["elapsed"]


def read_plan(c, day, now=None):
    now = time.time() if now is None else now
    r = c.execute("SELECT * FROM daily_plans WHERE day=?", (day,)).fetchone()
    if not r:
        return None
    tasks = json.loads(r["tasks"])
    end = datetime.fromisoformat(day).replace(tzinfo=TZ) + timedelta(days=1)
    for t in tasks:
        t["seconds"] = seconds(t, min(now, end.timestamp()))
    used = sum(t["seconds"] for t in tasks)
    return dict(
        day=day,
        goal=r["goal"],
        reason=r["reason"],
        tasks=tasks,
        seconds=used,
        remaining=max(0, BUDGET * 60 - used),
        budget=BUDGET,
        now=now,
    )


def update(c, req, now=None):
    now = time.time() if now is None else now
    if req.day != today():
        raise ValueError("日期已切换，请刷新今天的安排")
    plan = read_plan(c, req.day, now)
    if not plan:
        raise ValueError("今天的安排还未生成")
    tasks = plan["tasks"]
    t = next((t for t in tasks if t["key"] == req.key), None)
    if not t:
        raise ValueError("任务不存在")
    if req.action == "start":
        if t["state"] in ("done", "skip"):
            raise ValueError("先重新打开任务")
        if plan["remaining"] <= 0:
            raise ValueError("已到两小时，今天收工")
        for x in tasks:
            if x["started"] is not None:
                x.update(state="paused", elapsed=x["seconds"], started=None)
        t.update(state="running", started=now)
    elif req.action == "edit":
        if req.title.strip():
            t["title"] = req.title.strip()
        if req.minutes:
            t["minutes"] = req.minutes
        if sum(x["minutes"] for x in tasks if x["state"] != "skip") > BUDGET:
            raise ValueError("已超 120 分钟，请先缩短或跳过其他任务")
    else:
        state = {"done": "done", "skip": "skip", "pause": "paused", "reopen": "pending"}[req.action]
        if t["state"] == state:
            return plan
        if req.action == "skip" and not req.note.strip():
            raise ValueError("写下跳过的原因")
        if (
            req.action == "reopen"
            and sum(x["minutes"] for x in tasks if x != t and x["state"] != "skip") + t["minutes"] > BUDGET
        ):
            raise ValueError("先为这项任务腾出时间")
        t.update(state=state, started=None, elapsed=t["seconds"] if req.used is None else req.used * 60)
        if req.note.strip():
            t["note"] = req.note
            c.execute(
                "INSERT INTO wendy_notes(day,kind,body,created_at) VALUES (?,?,?,?)",
                (req.day, "反馈" if state == "skip" else "结果", req.note, db.now_iso()),
            )
        if t.get("noteId") and state == "done":
            c.execute("UPDATE wendy_notes SET state='done' WHERE id=?", (t["noteId"],))
    for x in tasks:
        x.pop("seconds", None)
    c.execute("UPDATE daily_plans SET tasks=? WHERE day=?", (json.dumps(tasks, ensure_ascii=False), req.day))
    c.commit()
    return read_plan(c, req.day, now)


def context(c):
    return dict(
        notes=[dict(x) for x in c.execute("SELECT * FROM wendy_notes ORDER BY id DESC LIMIT 60")],
        resources=resources(c),
        preferences=preferences.snapshot(c),
        history=[
            read_plan(c, x[0])
            for x in c.execute(
                "SELECT day FROM daily_plans WHERE day<? ORDER BY day DESC LIMIT 7", (today(),)
            )
        ],
    )


class Collector:
    def __init__(self, q):
        self.q = q
        self.stopped = threading.Event()
        q.handlers["collect"] = lambda cid, p: self.collect(p.get("platforms"))

    def collect(self, targets=None):
        status = platforms.get_platform_status_map(self.q.conn)
        tracked = {x[0] for x in self.q.conn.execute("SELECT DISTINCT platform FROM publish_receipts")}
        tracked.update(x[0] for x in self.q.conn.execute("SELECT DISTINCT platform FROM platform_works"))
        selected = [
            p
            for p, s in status.items()
            if not s["disabled"]
            and p in metrics.COLLECTORS
            and (p in targets if targets else p in tracked or s["state"] == "ok")
        ]
        if not selected:
            raise ValueError("暂无已接入且支持采集作品的平台")

        def run(log):
            conn = db.connect(self.q.path)
            try:
                cfg = config.load_config()
                log("采集作品 · " + " / ".join(selected))
                data = asyncio.run(metrics.collect_all_works(conn, cfg=cfg, target_platforms=selected))
                receipts.reconcile(conn)
                failed = [p for p in selected if not data.get("platforms", {}).get(p, {}).get("ok")]
                partial = [
                    p for p in failed if data.get("platforms", {}).get(p, {}).get("status") == "partial"
                ]
                if failed:
                    log("未成功 · " + " / ".join(failed))
                if len(failed) == len(selected) and not partial:
                    raise ValueError("未取得作品数据，请查看平台同步状态")
                return dict(
                    collected=data.get("collected"), failed=failed, partial=partial, platforms=selected
                )
            finally:
                conn.close()

        return {"job": self.q.start("collect", "同步作品并核实发布", run, extra={"platforms": selected})}

    def tick(self):
        now = datetime.now(TZ)
        cfg = config.load_config()
        if now.hour < 8 or not cfg.get("dailyCollection", True) or not cfg.get("proactiveEnabled", True):
            return
        # At most one successful daily sync and one retry after a failed/partial run.
        start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        attempts = self.q.conn.execute(
            "SELECT * FROM durable_jobs WHERE kind='collect' AND started>=? ORDER BY started DESC", (start,)
        ).fetchall()
        if len(attempts) >= 2:
            return
        targets = None
        if attempts:
            last = attempts[0]
            if last["state"] == "running" or time.time() - last["finished"] < 3600:
                return
            if last["state"] == "done":
                last_result = json.loads(last["result"] or "{}")
                targets = [
                    p for p in last_result.get("failed", []) if p not in last_result.get("partial", [])
                ]
                if not targets:
                    return
        self.collect(targets)

    def start(self):
        def loop():
            while not self.stopped.wait(30):
                try:
                    self.tick()
                except ValueError:
                    pass
                except Exception as exc:
                    db.log_event(self.q.conn, "Wendy", "采集", "调度异常", str(exc)[:160])
                if self.stopped.wait(870):
                    break

        threading.Thread(target=loop, name="studio-daily", daemon=True).start()

    def stop(self):
        self.stopped.set()


def register(app: FastAPI, conn, queue):
    # Separate connection so notes cannot accidentally commit an in-flight commercial transaction.
    c = db.connect(queue.path)
    ensure_schema(c)
    collector = Collector(queue)
    lock = threading.RLock()

    @app.get("/api/today")
    def overview():
        with lock:
            day = today()
            if not read_plan(c, day):
                draft(c, day)
            data = evidence(c)
            plan = read_plan(c, day)
            latest = data["receipts"]["items"]
            if (
                latest
                and plan["tasks"][0]["key"] == "follow"
                and not plan["tasks"][0].get("noteId")
                and not plan["tasks"][0].get("resourceReview")
            ):
                group = [i for i in latest if i["episodeId"] == latest[0]["episodeId"]]
                verified = sum(i["status"] == "verified" for i in group)
                reason = f"第 {group[0]['episode']} 期 · {verified} 个平台已核实"
                if len(group) != verified:
                    reason += f"，另有 {len(group) - verified} 个待核实"
                work = next((x for x in group if x["platform"] == "douyin" and x.get("comments")), None)
                plan["reason"] = reason + "。"
                plan["tasks"][0]["detail"] = (
                    f"抖音上这条作品有 {work['comments']} 条评论。先看原文，找出一个对方正在解决的具体问题。"
                    if work
                    else reason + "。看真实反馈，记下一个具体问题。"
                )
                plan["tasks"][0]["openComments"] = bool(work)
            return dict(
                plan=plan,
                **data,
                **context(c),
                jobs=queue.recent(),
                dailyCollection=config.load_config().get("dailyCollection", True),
            )

    @app.post("/api/today/plan")
    def set_plan(req: Agenda):
        with lock:
            if req.day != today() or not req.goal.strip():
                raise HTTPException(400, "仅能安排今天，需明确目标")
            current = read_plan(c, req.day)
            fixed = [x for x in current["tasks"] if x["state"] != "pending"] if current else []
            if any(x["state"] == "running" for x in fixed):
                raise HTTPException(409, "先暂停当前任务")
            if (
                sum(t.minutes for t in req.tasks)
                + sum(max(t["seconds"] / 60, t["minutes"] if t["state"] == "paused" else 0) for t in fixed)
                > 120
            ):
                raise HTTPException(409, "不能超过每日 120 分钟，请先取舍")
            for t in fixed:
                t.pop("seconds", None)
            tasks = fixed + [
                dict(
                    key="plan" + str(time.time_ns()) + str(i),
                    state="pending",
                    elapsed=0,
                    started=None,
                    note="",
                    **item.model_dump(),
                )
                for i, item in enumerate(req.tasks)
            ]
            c.execute(
                "INSERT OR REPLACE INTO daily_plans VALUES(?,?,?,?)",
                (req.day, req.goal, req.reason, json.dumps(tasks, ensure_ascii=False)),
            )
            c.execute(
                "INSERT INTO wendy_notes(day,kind,body,created_at) VALUES(?,?,?,?)",
                (req.day, "判断", req.goal + " · " + req.reason, db.now_iso()),
            )
            c.commit()
            return read_plan(c, req.day)

    @app.post("/api/today/tasks")
    def change_task(req: Change):
        with lock:
            try:
                return update(c, req)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc

    @app.post("/api/wendy/notes")
    def note(req: Note):
        if not req.body.strip():
            raise HTTPException(400, "请填写内容")
        with lock:
            c.execute(
                "INSERT INTO wendy_notes(day,kind,body,created_at) VALUES(?,?,?,?)",
                (today(), req.kind, req.body, db.now_iso()),
            )
            c.commit()
            return context(c)

    @app.post("/api/wendy/resources")
    def resource(req: Option):
        if not all(s.strip() for s in (req.need, req.provider, req.outcome)):
            raise HTTPException(400, "请填写需求、来源和验收结果")
        with lock:
            vals = (
                req.need,
                req.provider,
                req.outcome,
                req.cost,
                req.hours,
                req.stage,
                req.result,
                db.now_iso(),
            )
            if req.id:
                cur = c.execute(
                    "UPDATE resource_options SET need=?,provider=?,outcome=?,cost=?,hours=?,stage=?,result=?,updated_at=? WHERE id=?",
                    (*vals, req.id),
                )
                if not cur.rowcount:
                    c.rollback()
                    raise HTTPException(404, "资源不存在")
            else:
                c.execute(
                    "INSERT INTO resource_options(need,provider,outcome,cost,hours,stage,result,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                    vals,
                )
            c.commit()
            return resources(c)

    @app.post("/api/preferences")
    def preference(values: dict):
        with lock:
            try:
                if values.get("reset"):
                    c.execute("DELETE FROM edit_choices")
                    c.execute("DELETE FROM voice_choices")
                    c.commit()
                elif values.get("auto") in preferences.OPTIONS:
                    c.execute("DELETE FROM edit_choices WHERE asset='@manual' AND field=?", (values["auto"],))
                    c.commit()
                else:
                    preferences.observe(c, "manual", values, manual=True)
                return preferences.snapshot(c)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

    @app.post("/api/receipts")
    def record(req: Receipt):
        with lock:
            try:
                if req.work_id:
                    return receipts.match(c, req.episode_id, req.platform, req.work_id)
                return receipts.confirm(c, req.episode_id, req.platform, req.published_at, req.url)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

    @app.post("/api/today/collect")
    def collect():
        try:
            return collector.collect()
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/today/jobs")
    def jobs():
        return queue.recent()

    @app.post("/api/today/jobs/{jid}/retry")
    def retry(jid: str):
        try:
            return queue.retry(jid)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    return collector
