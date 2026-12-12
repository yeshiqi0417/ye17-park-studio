"""Local consultation ledger. CRM amounts are estimates. Only posted receipts count."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, datetime, timezone, timedelta
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, StrictInt

from . import db

# Ordered tuples (name,niche,stage,amount,source,next_step,note) from 23dd09c^.
# Do not match on names alone. Only the unchanged three-row seed is eligible.
_SEED = "bf1dcf01d5900d8efca1251684ce0417a4a2e63d178fec07e31511333f470a5e"
_ARCHIVE = "business:v1:legacy_clients"
_COLUMNS = "id,name,niche,stage,amount,source,next_step,note,created_at"
_PENDING = """platform='douyin' AND status='pending' AND client_id IS NULL AND replied_at IS NULL"""
_INQUIRY = """intent_tag IN ('问价格/咨询','求合作/对接')"""


def _today() -> date:
    return datetime.now(timezone(timedelta(hours=8))).date()


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS client_origin (
        client_id INTEGER PRIMARY KEY REFERENCES clients(id) ON DELETE CASCADE,
        platform TEXT NOT NULL, work_id TEXT NOT NULL DEFAULT '', episode_id INTEGER,
        title TEXT NOT NULL, comment_id TEXT, updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS client_consultations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
        day TEXT NOT NULL, need TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(client_id,day,need)
    );
    CREATE TABLE IF NOT EXISTS client_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
        day TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents > 0),
        reference TEXT COLLATE NOCASE NOT NULL,
        created_at TEXT NOT NULL, voided_at TEXT, void_reason TEXT
    );
    CREATE UNIQUE INDEX IF NOT EXISTS unique_active_payment
        ON client_payments(reference) WHERE voided_at IS NULL;
    CREATE INDEX IF NOT EXISTS payments_by_client ON client_payments(client_id);
    """)
    with conn:
        if not conn.execute("SELECT 1 FROM kv WHERE k=?", (_ARCHIVE,)).fetchone():
            rows = [
                tuple(r)
                for r in conn.execute(f"SELECT {_COLUMNS} FROM clients WHERE id IN (1,2,3) ORDER BY id")
            ]
            payload = json.dumps([r[1:-1] for r in rows], ensure_ascii=False).encode()
            if (
                hashlib.sha256(payload).hexdigest() == _SEED
                and len({r[-1] for r in rows}) == 1
                and not any(
                    conn.execute(f"SELECT 1 FROM {table} WHERE client_id IN (1,2,3)").fetchone()
                    for table in ("comment_leads", "client_origin", "client_consultations", "client_payments")
                )
            ):
                conn.execute(
                    "INSERT INTO kv(k,v) VALUES (?,?)", (_ARCHIVE, json.dumps(rows, ensure_ascii=False))
                )
                conn.execute("DELETE FROM clients WHERE id IN (1,2,3)")
        # Existing comment links take precedence over guesses based on a truncated CRM label.
        conn.execute("""
            INSERT OR IGNORE INTO client_origin(client_id,platform,work_id,title,comment_id,updated_at)
            SELECT c.id,l.platform,l.work_id,l.work_title,l.comment_id,l.updated_at
            FROM comment_leads l JOIN clients c ON c.id=l.client_id
            ORDER BY l.comment_ts, l.comment_id
        """)


def restore_quarantine(conn: sqlite3.Connection) -> int:
    """Explicit operator rollback. Preserve IDs and abort if any now conflict."""
    with conn:
        row = conn.execute("SELECT v FROM kv WHERE k=?", (_ARCHIVE,)).fetchone()
        if not row or not json.loads(row[0]):
            return 0
        rows = json.loads(row[0])
        conn.executemany(f"INSERT INTO clients({_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?)", rows)
        conn.execute("UPDATE kv SET v='[]' WHERE k=?", (_ARCHIVE,))
        return len(rows)


def require_deletable(conn: sqlite3.Connection, client_id: int) -> None:
    for table in ("client_consultations", "client_payments", "comment_leads"):
        if conn.execute(f"SELECT 1 FROM {table} WHERE client_id=?", (client_id,)).fetchone():
            raise HTTPException(409, "该客户关联了评论、咨询或收款记录，请将阶段改为已暂停。")


def summary(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("""
        SELECT COUNT(*), COUNT(*) FILTER (WHERE stage NOT IN ('已暂停','已成交')),
               COUNT(*) FILTER (WHERE o.client_id IS NULL)
          FROM clients c LEFT JOIN client_origin o ON c.id=o.client_id
    """).fetchone()
    cash = conn.execute(
        """
        SELECT COUNT(DISTINCT client_id), COALESCE(SUM(cents),0),
               COALESCE(SUM(cents) FILTER (WHERE substr(day,1,7)=?),0)
        FROM client_payments WHERE voided_at IS NULL
    """,
        (_today().isoformat()[:7],),
    ).fetchone()
    signals = conn.execute(f"""SELECT COUNT(*) FILTER (WHERE {_INQUIRY}),
            COUNT(*) FILTER (WHERE intent_tag='求清单/教程')
        FROM comment_leads WHERE {_PENDING}""").fetchone()
    archive = conn.execute("SELECT v FROM kv WHERE k=?", (_ARCHIVE,)).fetchone()
    return {
        "totalClients": row[0],
        "openClients": row[1],
        "unattributed": row[2],
        "consultations": conn.execute("SELECT COUNT(*) FROM client_consultations").fetchone()[0],
        "paidClients": cash[0],
        "receivedCents": cash[1],
        "monthReceivedCents": cash[2],
        "inquiryCandidates": signals[0],
        "materialRequests": signals[1],
        "quarantined": len(json.loads(archive[0])) if archive else 0,
    }


def _has_receipts(conn: sqlite3.Connection) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name='publish_receipts'").fetchone())


def _sources(conn: sqlite3.Connection) -> list[dict]:
    """Offer platform posts plus creator-confirmed episodes still waiting on a platform match."""
    rows = [
        dict(r)
        for r in conn.execute("""
        SELECT platform,work_id AS workId,NULL AS episodeId,title,published_at AS day
        FROM platform_works ORDER BY published_ts DESC
    """)
    ]
    if _has_receipts(conn):
        rows.extend(
            dict(r)
            for r in conn.execute("""
            SELECT r.platform,r.work_id AS workId,r.episode_id AS episodeId,
                   e.title,r.published_at AS day
            FROM publish_receipts r JOIN publish_episodes e ON e.id=r.episode_id
            WHERE r.status IN ('verified','confirmed')
                AND NOT EXISTS (SELECT 1 FROM platform_works w WHERE w.platform=r.platform AND w.work_id=r.work_id)
        """)
        )
    return sorted(rows, key=lambda row: row["day"] or "", reverse=True)


def _receipt_join(conn):
    return (
        "LEFT JOIN publish_receipts r ON o.platform=r.platform AND o.episode_id=r.episode_id"
        if _has_receipts(conn)
        else "LEFT JOIN (SELECT NULL AS work_id) r ON 0"
    )


def paid_by_work(conn, platform: str) -> dict[str, int]:
    """Canonical work ID for manual receipt links and imported comments."""
    return {
        str(wid): cents
        for wid, cents in conn.execute(
            f"""
        SELECT COALESCE(NULLIF(o.work_id,''),r.work_id),SUM(p.cents)
        FROM client_origin o JOIN client_payments p USING(client_id)
        {_receipt_join(conn)}
        WHERE o.platform=? AND p.voided_at IS NULL GROUP BY 1
    """,
            (platform,),
        )
        if wid
    }


def report(conn: sqlite3.Connection) -> dict:
    # One origin per client; aggregate cash and contacts separately to avoid multiplying amounts.
    rows = conn.execute(f"""
        SELECT c.id,c.name,c.niche,c.stage,c.amount,c.source,c.next_step AS next,c.note,
               o.platform,COALESCE(NULLIF(o.work_id,''),r.work_id,'') AS workId,
               o.episode_id AS episodeId,o.title AS sourceTitle,o.comment_id AS commentId,
               COALESCE(m.cents,0) AS receivedCents,COALESCE(q.n,0) AS consultations,
               COALESCE(q.lastDay,'') AS lastDay
        FROM clients c LEFT JOIN client_origin o ON o.client_id=c.id
        {_receipt_join(conn)}
        LEFT JOIN (SELECT client_id,SUM(cents) AS cents FROM client_payments
                   WHERE voided_at IS NULL GROUP BY client_id) m ON m.client_id=c.id
        LEFT JOIN (SELECT client_id,COUNT(*) AS n,MAX(day) AS lastDay FROM client_consultations
                   GROUP BY client_id) q ON q.client_id=c.id
        ORDER BY c.id DESC
    """).fetchall()
    clients = [dict(r) for r in rows]
    works = {}
    for c in clients:
        key = (c["platform"], c["workId"] or c["episodeId"])
        item = works.setdefault(
            key,
            {
                "platform": c["platform"],
                "title": c["sourceTitle"] or "来源待确认",
                "workId": c["workId"],
                "episodeId": c["episodeId"],
                "clients": 0,
                "consultations": 0,
                "paidClients": 0,
                "receivedCents": 0,
            },
        )
        item["clients"] += 1
        item["consultations"] += c["consultations"]
        item["paidClients"] += int(c["receivedCents"] > 0)
        item["receivedCents"] += c["receivedCents"]
    return {
        "candidates": [
            dict(r)
            for r in conn.execute(f"""
            SELECT work_id AS workId,comment_id AS commentId,work_title AS workTitle,
                   author_name AS authorName,text,comment_ts AS commentTs
            FROM comment_leads WHERE {_PENDING} AND {_INQUIRY}
            ORDER BY comment_ts DESC, intent_score DESC LIMIT 10""")
        ],
        "summary": summary(conn),
        "clients": clients,
        "sources": _sources(conn),
        "works": sorted(
            works.values(), key=lambda item: (item["receivedCents"], item["consultations"]), reverse=True
        ),
        "payments": [
            dict(r)
            for r in conn.execute("""
            SELECT id,client_id AS clientId,day,cents,reference,voided_at AS voidedAt,void_reason AS voidReason
            FROM client_payments ORDER BY day DESC,id DESC""")
        ],
        "consultations": [
            dict(r)
            for r in conn.execute("""
            SELECT client_id AS clientId,day,need FROM client_consultations ORDER BY day DESC,id DESC""")
        ],
        "today": _today().isoformat(),
    }


class Attribution(BaseModel):
    clientId: StrictInt
    platform: str
    workId: str = ""
    episodeId: StrictInt | None = None


class Contact(BaseModel):
    clientId: StrictInt
    day: date = Field(default_factory=_today)
    need: str = Field(max_length=2000)


class Payment(BaseModel):
    clientId: StrictInt
    day: date = Field(default_factory=_today)
    cents: StrictInt = Field(gt=0, le=100_000_000_000)
    reference: str = Field(max_length=200)


class Void(BaseModel):
    reason: str = Field(max_length=300)


def _client(conn, client_id: int, day: date | None = None):
    if day and day > _today():
        raise HTTPException(400, "只能登记已发生的记录")
    if not conn.execute("SELECT 1 FROM clients WHERE id=?", (client_id,)).fetchone():
        raise HTTPException(404, "客户不存在，请刷新")


def register(app: FastAPI, conn: sqlite3.Connection) -> None:
    @app.get("/api/business")
    def get_business():
        return report(conn)

    @app.post("/api/business/attribution")
    def set_source(req: Attribution):
        with conn:
            _client(conn, req.clientId)
            src = next(
                (
                    x
                    for x in _sources(conn)
                    if x["platform"] == req.platform
                    and x["workId"] == req.workId
                    and x["episodeId"] == req.episodeId
                ),
                None,
            )
            if not src:
                raise HTTPException(400, "请选择已采集的作品或已确认发布的期次")
            conn.execute(
                """
                INSERT INTO client_origin(client_id,platform,work_id,episode_id,title,updated_at)
                VALUES (?,?,?,?,?,?)
                ON CONFLICT(client_id) DO UPDATE SET platform=excluded.platform,work_id=excluded.work_id,
                    episode_id=excluded.episode_id,title=excluded.title,comment_id=NULL,updated_at=excluded.updated_at
            """,
                (req.clientId, req.platform, req.workId, req.episodeId, src["title"], db.now_iso()),
            )
        return {"ok": True}

    @app.post("/api/business/consultations")
    def record_consultation(req: Contact):
        if not req.need.strip():
            raise HTTPException(400, "请填写客户需求原话")
        with conn:
            _client(conn, req.clientId, req.day)
            conn.execute(
                """INSERT OR IGNORE INTO client_consultations(client_id,day,need,created_at)
                            VALUES(?,?,?,?)""",
                (req.clientId, req.day.isoformat(), req.need, db.now_iso()),
            )
        return {"ok": True}

    @app.post("/api/business/payments")
    def payment(req: Payment):
        if not req.reference.strip():
            raise HTTPException(400, "需要收款凭证编号")
        with conn:
            _client(conn, req.clientId, req.day)
            try:
                conn.execute(
                    """INSERT INTO client_payments(client_id,day,cents,reference,created_at)
                                VALUES(?,?,?,?,?)""",
                    (req.clientId, req.day.isoformat(), req.cents, req.reference.strip(), db.now_iso()),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "凭证编号已登记，请核对原收款记录") from exc
        return {"ok": True}

    @app.post("/api/business/payments/{payment_id}/void")
    def void_payment(payment_id: int, req: Void):
        if not req.reason.strip():
            raise HTTPException(400, "请填写作废原因")
        with conn:
            result = conn.execute(
                """UPDATE client_payments SET voided_at=?,void_reason=?
                                     WHERE id=? AND voided_at IS NULL""",
                (db.now_iso(), req.reason.strip(), payment_id),
            )
            if not result.rowcount:
                raise HTTPException(409, "未找到可作废的凭证")
        return {"ok": True}
