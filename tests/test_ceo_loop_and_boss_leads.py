from fastapi.testclient import TestClient

from park_studio import app, ceo_loop, config, db, mcp_server, operations, vault


def _client(tmp_path, monkeypatch):
    monkeypatch.delenv("PARK_STUDIO_DEMO", raising=False)
    path = tmp_path / "ceo.db"
    return path, TestClient(app.create_app(path))


def test_classify_boss_tier_dual_dimension():
    s = operations.classify_boss_tier(
        author_name="张总",
        author_bio="20年外贸工厂创始人｜100人团队｜主营跨境供应链",
        text="工作台",
        digg_count=2,
    )
    assert s["tier"] == "S"
    assert s["bossScore"] >= 65
    assert s["reason"]

    a = operations.classify_boss_tier(
        author_name="李律师",
        author_bio="执业12年企业法务律师｜专攻股权与劳动仲裁",
        text="讲得很透彻，想要资料",
        digg_count=1,
    )
    assert a["tier"] in ("S", "A")
    assert a["bossScore"] >= 45

    b = operations.classify_boss_tier(
        author_name="全栈开发老王",
        author_bio="独立开发者｜AI Agent 与自动化工作流交付",
        text="交流下",
        digg_count=0,
    )
    assert b["tier"] in ("B", "S", "A")
    assert b["bossScore"] >= 30

    c = operations.classify_boss_tier(
        author_name="路人甲",
        author_bio="",
        text="工作台",
        digg_count=0,
    )
    assert c["tier"] == "C"


def test_ceo_ssot_live_reload_and_chain_of_evals(tmp_path, monkeypatch):
    path, client = _client(tmp_path, monkeypatch)

    # 1) Unconfigured parkOsDir -> graceful open-source fallback, zero fake numbers
    res0 = client.get("/api/ceo")
    assert res0.status_code == 200
    d0 = res0.json()
    assert d0["version"] == ceo_loop.CEO_SCHEMA_VERSION
    assert d0["sourceMode"] == "fallback"
    assert len(d0["chainOfEvals"]["stages"]) == 4
    assert d0["chainOfEvals"]["bottleneck"]["stage"] == "L1"
    assert len(d0["logs"]) >= 1

    # 2) Configure temporary Park OS SSoT docs -> live_ssot mode reads straight from disk
    os_dir = tmp_path / "Park OS"
    os_dir.mkdir()
    wendy_md = os_dir / "Wendy.md"
    loop_md = os_dir / "Loop Design.md"
    park_os_md = os_dir / "Park OS.md"

    wendy_md.write_text(
        "# Wendy · Park Studio CEO\n\n"
        "**Wendy 负责让真正需要 Park 的人看见他的工作并愿意付费。**\n\n"
        "## 今天先解决什么\n\n"
        "验证哪条作品带来真实来询。\n\n"
        "## 怎样判断做得好不好\n\n"
        "看实收现金流与 120 分钟投入产出。\n\n"
        "| 环节 | 证据 |\n|---|---|\n| 有效触达 | 作品播放 |\n| 付费与交付 | 实收金额 |\n\n"
        "## 固定时间做固定事\n\n"
        "| 时间 | Wendy 先交付什么 | 留给 Park 的动作 |\n|---|---|---|\n"
        "| 08:00–09:00 | 核对日报与线索 | 不打扰 |\n"
        "| 11:00–13:00 | 一页作战令 | 拍片表达 |\n",
        encoding="utf-8",
    )
    loop_md.write_text(
        "# Loop Design · 闭环设计原则\n\n"
        "**用手里已有的资源，拿到一次能验证的结果。**\n\n"
        "## 1 · Tackle One Core Conflict at a Time\n\n一次只打穿一个核心矛盾。\n\n"
        "## 2 · Objective Function\n\n先定义什么变好、什么代价不能接受。\n",
        encoding="utf-8",
    )
    park_os_md.write_text("# Park OS\n\n## Park 的六个问题\n", encoding="utf-8")

    config.save_config({"parkOsDir": str(os_dir)})

    res1 = client.get("/api/ceo")
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["sourceMode"] == "live_ssot"
    assert d1["wendyDoc"]["live"] is True
    assert "真正需要 Park" in d1["wendyDoc"]["mission"]
    assert len(d1["cadence"]) == 2
    assert len(d1["loopDesignDoc"]["principles"]) == 2
    assert d1["sources"]["parkOs"]["exists"] is True

    # 3) Editing Wendy.md or Loop Design.md immediately reflects on next API & prompt read
    wendy_md.write_text(
        wendy_md.read_text(encoding="utf-8").replace("验证哪条作品带来真实来询。", "聚焦 1v1 付费诊断转化率。"),
        encoding="utf-8",
    )
    loop_md.write_text(
        loop_md.read_text(encoding="utf-8") + "\n## 3 · Chain of Evals\n\n从最后结果往前找断点。\n",
        encoding="utf-8",
    )

    res_live = client.get("/api/ceo").json()
    assert "聚焦 1v1 付费诊断转化率" in res_live["wendyDoc"]["currentFocus"]
    assert len(res_live["loopDesignDoc"]["principles"]) == 3

    conn = db.connect(path)
    sys_prompt = ceo_loop.build_wendy_system_prompt(conn, cfg=config.load_config())
    assert "聚焦 1v1 付费诊断转化率" in sys_prompt
    assert "3 · Chain of Evals" in sys_prompt

    # 4) Seed real SSoT operational rows -> bottleneck moves to L3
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

    res2 = client.get("/api/ceo").json()
    stages = {s["id"]: s for s in res2["chainOfEvals"]["stages"]}
    assert stages["L1"]["value"] == 52000
    assert stages["L2"]["value"] == 1
    assert stages["L3"]["value"] == 1
    assert stages["L4"]["value"] == 0
    assert res2["chainOfEvals"]["bottleneck"]["stage"] == "L3"

    # 5) Append CEO log persists in Park Studio SQLite without touching Park OS files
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

    # 6) Ops overview exposes bossSummary + authorBio + leadTier
    ops = client.get("/api/ops/overview").json()
    assert ops["bossSummary"]["sCount"] == 1
    assert ops["bossSummary"]["totalBosses"] == 1
    assert ops["leads"][0]["authorBio"] == "50家门店连锁品牌创始人 CEO"
    assert ops["leads"][0]["ipLabel"] == "浙江"
    assert ops["leads"][0]["leadTier"] == "S"

    # 7) MCP tool studio_get_ceo_context dispatches to /api/ceo
    monkeypatch.setattr(mcp_server, "_call_backend", lambda m, u, b=None, **kw: client.request(m, u, json=b).json())
    mcp_res = mcp_server.dispatch_tool("studio_get_ceo_context", {})
    assert mcp_res["sourceMode"] == "live_ssot"
    assert len(mcp_res["loopDesignDoc"]["principles"]) == 3


def test_vault_reads_original_output_and_transcript_without_symlinks(tmp_path):
    orig = tmp_path / "Original Output"
    (orig / "认知提升").mkdir(parents=True)
    (orig / "_整理前").mkdir(parents=True)
    (orig / "认知提升" / "思考1.md").write_text("# 终局与闭环\n\n实操体会。", encoding="utf-8")
    (orig / "_整理前" / "old.md").write_text("# 归档副本\n\n不应重复扫描。", encoding="utf-8")

    tr = tmp_path / "Transcript"
    (tr / "每日" / "2026").mkdir(parents=True)
    (tr / "每日" / "2026" / "2026-12-13.md").write_text("# 2026-12-13 原话\n\n一次只打穿一个核心矛盾。", encoding="utf-8")

    cfg = {
        "obsidianPath": str(tmp_path / "empty-obsidian"),
        "originalOutputDir": str(orig),
        "transcriptDir": str(tr),
        "obsidianFolders": {},
    }
    w_items = vault.scan_bucket("writing", cfg=cfg)
    assert len(w_items) == 1
    assert w_items[0]["file"] == "Original Output/认知提升/思考1.md"

    t_items = vault.scan_bucket("transcript", cfg=cfg)
    assert len(t_items) == 1
    assert t_items[0]["file"] == "Transcript/每日/2026/2026-12-13.md"

    note_w = vault.read_note("Original Output/认知提升/思考1.md", cfg=cfg)
    note_t = vault.read_note("Transcript/每日/2026/2026-12-13.md", cfg=cfg)
    assert note_w and "实操体会" in note_w["body"]
    assert note_t and "一次只打穿一个核心矛盾" in note_t["body"]
    # Path traversal must remain blocked
    assert vault.read_note("Original Output/../../etc/passwd", cfg=cfg) is None

    kb = vault.list_kb_folders(cfg)
    names = [f["name"] for f in kb["folders"]]
    assert "Original Output" in names
    assert "Transcript" in names
