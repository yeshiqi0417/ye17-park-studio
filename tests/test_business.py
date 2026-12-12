from datetime import date, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from park_studio import business, db, operations, receipts


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("PARK_STUDIO_DATA", str(tmp_path))
    c = db.connect(tmp_path / "studio.db")
    c.executescript(db.SCHEMA)
    yield c
    c.close()


def seed(conn):
    conn.executemany(
        "INSERT INTO clients(name,niche,stage,amount,source,next_step,note,created_at) VALUES(?,?,?,?,?,?,?,'2026-11-22')",
        [
            ("周洋帆", "情感 / 知识IP", "已成交", 2000, "抖音 EP39", "本周五定位复盘会", "已跑通对标爆款流"),
            (
                "林晨",
                "AI 独立开发",
                "已约时间",
                2000,
                "X EP41",
                "明天 15:00 腾讯会议",
                "关注知识树内化与转化归因",
            ),
            (
                "陈思远",
                "财经科普",
                "新线索",
                0,
                "B站 EP40",
                "待发定位诊断表",
                "想把 Obsidian 笔记库接进 Park Studio",
            ),
        ],
    )
    conn.execute("INSERT INTO clients(name,created_at) VALUES('周洋帆','2026-11-23')")
    conn.commit()


def test_legacy_seed_migration_is_exact_idempotent_and_reversible(conn):
    seed(conn)
    original = conn.execute("SELECT * FROM clients ORDER BY id").fetchall()
    business.ensure_schema(conn)
    business.ensure_schema(conn)
    assert business.summary(conn)["quarantined"] == 3
    assert conn.execute("SELECT * FROM clients").fetchall() == original[3:]
    assert business.restore_quarantine(conn) == 3
    business.ensure_schema(conn)
    assert conn.execute("SELECT * FROM clients ORDER BY id").fetchall() == original


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE clients SET amount=2001 WHERE id=1",
        "UPDATE clients SET created_at='2026-12-01' WHERE id=2",
        "INSERT INTO comment_leads(work_id,comment_id,client_id,collected_at,updated_at) VALUES('id','c1',1,'x','x')",
    ],
)
def test_modified_or_linked_rows_remain_visible(conn, sql):
    seed(conn)
    conn.execute(sql)
    business.ensure_schema(conn)
    assert business.summary(conn)["totalClients"] == 4
    assert business.summary(conn)["receivedCents"] == 0


def test_comment_to_payment_no_false_wins_or_count_multiplication(conn):
    business.ensure_schema(conn)
    app = FastAPI()
    business.register(app, conn)
    api = TestClient(app)
    conn.execute("""INSERT INTO comment_leads(work_id,comment_id,author_name,work_title,intent,collected_at,updated_at)
                    VALUES('video1','comment1','test','演示','high_intent','today','today')""")
    lead = operations.convert_lead_to_client(conn, work_id="video1", comment_id="comment1", amount=5000)
    cid = lead["client"]["id"]
    assert lead["overview"]["funnel"]["highIntentReplied"] == 0
    conn.execute("UPDATE clients SET stage='已成交' WHERE id=?", (cid,))
    assert operations.build_ops_overview(conn)["funnel"]["wonAmount"] == 0
    for need in ("原样保留\n这句话", "另一笔咨询", "另一笔咨询"):
        assert api.post("/api/business/consultations", json={"clientId": cid, "need": need}).is_success
    entry = dict(clientId=cid, cents=10099, reference="TX-1")
    pay = "/api/business/payments"
    assert api.post(pay, json=entry).is_success
    assert api.post(pay, json={**entry, "reference": " tx-1 "}).status_code == 409
    assert api.post(pay, json={**entry, "reference": "TX-2"}).is_success
    for invalid in (
        dict(reference="  "),
        dict(cents=0),
        dict(cents=1.23),
        dict(clientId=99),
        dict(day=(date.today() + timedelta(days=1)).isoformat()),
    ):
        assert api.post(pay, json={**entry, **invalid}).status_code >= 400
    report = api.get("/api/business").json()
    assert report["summary"]["monthReceivedCents"] == 20198
    assert report["summary"]["paidClients"] == 1
    assert report["works"][0]["workId"] == "video1"
    assert report["clients"][0]["commentId"] == "comment1"
    assert report["works"][0]["consultations"] == 2
    assert report["works"][0]["receivedCents"] == 20198
    assert operations.build_ops_overview(conn)["funnel"]["wonAmount"] == 201.98
    with pytest.raises(HTTPException):
        business.require_deletable(conn, cid)
    assert api.post(pay + "/1/void", json={"reason": "重复"}).is_success
    assert api.post(pay + "/1/void", json={"reason": "重复"}).status_code == 409
    assert business.summary(conn)["receivedCents"] == 10099
    assert len(business.report(conn)["payments"]) == 2


def test_manual_source_only_binds_known_works_and_published_episode(conn):
    business.ensure_schema(conn)
    receipts.ensure_schema(conn)
    app = FastAPI()
    business.register(app, conn)
    api = TestClient(app)
    conn.execute("INSERT INTO clients(name,created_at) VALUES('test','today')")
    conn.execute(
        "INSERT INTO publish_episodes(episode,nick,title,created_at,updated_at) VALUES(44,'x','新片','today','today')"
    )
    conn.execute(
        "INSERT INTO platform_works(platform, work_id, title, collected_at) VALUES ('xhs','v1','旧片','today')"
    )
    conn.commit()
    source = dict(clientId=1, platform="xhs", episodeId=1)
    path = "/api/business/attribution"
    assert api.post(path, json=source).status_code == 400
    assert api.post(path, json={"clientId": 1, "platform": "xhs", "workId": "v1"}).is_success
    conn.execute("""INSERT INTO publish_receipts(episode_id,platform,status,source,published_at)
                    VALUES(1,'xhs','confirmed','human','2026-12-11')""")
    assert api.post(path, json=source).is_success
    assert business.report(conn)["clients"][0]["sourceTitle"] == "新片"
    conn.execute("UPDATE publish_receipts SET status='verified',work_id='v2' WHERE episode_id=1")
    assert business.report(conn)["clients"][0]["workId"] == "v2"


def test_material_requests_and_inquiries_are_not_consultations(conn):
    business.ensure_schema(conn)
    conn.executemany(
        """INSERT INTO comment_leads(work_id,comment_id,intent_tag,status,collected_at,updated_at)
                        VALUES ('w',?,?,?,'today','today')""",
        [("a", "问价格/咨询", "pending"), ("b", "求清单/教程", "pending"), ("c", "求合作/对接", "ignored")],
    )
    data = business.report(conn)
    assert data["summary"]["materialRequests"] == data["summary"]["inquiryCandidates"] == 1
    assert data["summary"]["consultations"] == 0
    assert [c["commentId"] for c in data["candidates"]] == ["a"]
