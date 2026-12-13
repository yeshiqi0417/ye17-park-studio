from fastapi.testclient import TestClient

from park_studio import app, ceo_loop, db, operations


def _client(tmp_path, monkeypatch):
    monkeypatch.delenv("PARK_STUDIO_DEMO", raising=False)
    path = tmp_path / "ceo.db"
    return path, TestClient(app.create_app(path))


def test_classify_boss_tier_dual_dimension():
    # S-tier: plain keyword comment, but real founder/factory owner in profile bio
    s = operations.classify_boss_tier(
        author_name="张总",
        author_bio="20年外贸工厂创始人｜100人团队｜主营跨境供应链",
        text="工作台",
        digg_count=2,
    )
    assert s["tier"] == "S"
    assert s["bossScore"] >= 65
    assert s["reason"]

    # A-tier: professional IP / expert bio
    a = operations.classify_boss_tier(
        author_name="李律师",
        author_bio="执业12年企业法务律师｜专攻股权与劳动仲裁",
        text="讲得很透彻，想要资料",
        digg_count=1,
    )
    assert a["tier"] in ("S", "A")
    assert a["bossScore"] >= 45

    # B-tier: peer / builder / potential channel partner or external FDE
    b = operations.classify_boss_tier(
        author_name="全栈开发老王",
        author_bio="独立开发者｜AI Agent 与自动化工作流交付",
        text="交流下",
        digg_count=0,
    )
    assert b["tier"] in ("B", "S", "A")
    assert b["bossScore"] >= 30

    # C-tier: plain keyword with empty bio
    c = operations.classify_boss_tier(
        author_name="路人甲",
        author_bio="",
        text="工作台",
        digg_count=0,
    )
    assert c["tier"] == "C"


def test_ceo_api_chain_of_evals_and_log_persistence(tmp_path, monkeypatch):
    path, client = _client(tmp_path, monkeypatch)

    # Fresh empty DB should have zero fake numbers and identify L1 bottleneck
    res = client.get("/api/ceo")
    assert res.status_code == 200
    data = res.json()
    assert data["version"] == ceo_loop.CEO_VERSION
    assert len(data["chainOfEvals"]["stages"]) == 4
    assert data["chainOfEvals"]["bottleneck"]["stage"] == "L1"
    assert len(data["resourcePools"]) == 3
    assert len(data["cadence"]) >= 3
    assert len(data["logs"]) >= 1

    # Seed real SSoT rows: views + comments (with an S-tier boss bio) -> bottleneck moves to L3
    conn = db.connect(path)
    now = db.now_iso()
    conn.execute(
        """
        INSERT INTO platform_works(platform, work_id, title, views, likes, comments, shares, published_at, collected_at)
        VALUES ('douyin', 'w_ep1', 'AI工作台演示', 52000, 1800, 120, 90, ?, ?)
        """,
        (now, now),
    )
    conn.execute(
        """
        INSERT INTO comment_leads(platform, work_id, work_title, comment_id, author_name, author_bio, ip_label, text, intent, intent_tag, intent_score, lead_tier, status, collected_at, updated_at)
        VALUES ('douyin', 'w_ep1', 'AI工作台演示', 'c_1', '陈总', '50家门店连锁品牌创始人 CEO', '浙江', '工作台，企业怎么接入', 'high_intent', '商业咨询', 92, 'S', 'pending', ?, ?)
        """,
        (now, now),
    )
    conn.commit()
    conn.close()

    res2 = client.get("/api/ceo")
    assert res2.status_code == 200
    d2 = res2.json()
    stages = {s["id"]: s for s in d2["chainOfEvals"]["stages"]}
    assert stages["L1"]["value"] == 52000
    assert stages["L2"]["value"] == 1
    assert stages["L3"]["value"] == 1
    assert stages["L4"]["value"] == 0
    assert d2["chainOfEvals"]["bottleneck"]["stage"] == "L3"

    # Append a new CEO loop log and verify persistence
    post = client.post(
        "/api/ceo/logs",
        json={
            "category": "decision",
            "title": "锁定本周核心动作：联系评论区 Top 3 真老板",
            "summaryMd": "- 先联系浙江连锁餐饮老板与外贸工厂老板。",
        },
    )
    assert post.status_code == 200
    assert post.json()["ok"] is True
    assert post.json()["item"]["title"] == "锁定本周核心动作：联系评论区 Top 3 真老板"

    # Ops overview should surface authorBio, ipLabel, leadTier, and bossSummary
    ops = client.get("/api/ops/overview").json()
    assert ops["bossSummary"]["sCount"] == 1
    assert ops["bossSummary"]["totalBosses"] == 1
    assert ops["leads"][0]["authorBio"] == "50家门店连锁品牌创始人 CEO"
    assert ops["leads"][0]["ipLabel"] == "浙江"
    assert ops["leads"][0]["leadTier"] == "S"
