"""测试：Root 级部署模式（full / ops / content）与 4 平台极简聚合运营收件箱（评论 + 私信）。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from park_studio import app as app_mod, config, db, operations


def test_root_app_modes_and_entrypoints(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PARK_STUDIO_DATA", str(tmp_path / "data"))
    monkeypatch.delenv("PARK_STUDIO_MODE", raising=False)
    db_file = tmp_path / "data" / "studio.db"
    client = TestClient(app_mod.create_app(db_file, start_proactive=False))

    # 默认 full 模式
    r0 = client.get("/api/health")
    assert r0.status_code == 200
    assert r0.json()["appMode"] == "full"

    # 切换到 ops 模式并验证持久化
    r1 = client.post("/api/mode", json={"mode": "ops"})
    assert r1.status_code == 200 and r1.json()["appMode"] == "ops"
    assert client.get("/api/health").json()["appMode"] == "ops"

    # 切换到 content 模式
    r2 = client.post("/api/mode", json={"mode": "content"})
    assert r2.status_code == 200 and r2.json()["appMode"] == "content"
    assert client.get("/api/bootstrap").json()["appMode"] == "content"

    # /ops 与 /content 独立根路径均可正常返回前端入口
    assert client.get("/ops").status_code == 200
    assert client.get("/content").status_code == 200

    # 环境变量 PARK_STUDIO_MODE 优先级高于 config.yaml
    monkeypatch.setenv("PARK_STUDIO_MODE", "ops")
    assert config.resolve_app_mode(config.load_config()) == "ops"


def test_multi_platform_ops_hub_triage_and_actions(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PARK_STUDIO_DATA", str(tmp_path / "data"))
    db_file = tmp_path / "data" / "studio.db"
    client = TestClient(app_mod.create_app(db_file, start_proactive=False))
    conn = db.connect(db_file)

    # 写入 4 平台评论与私信（含必须回复与可折叠低优互动）
    operations.upsert_platform_comments(conn, "xhs", [
        {"work_id": "n1", "comment_id": "c1", "work_title": "AI工作流实测", "author_name": "张总", "author_bio": "外贸工厂创始人", "text": "怎么咨询1v1合作？"},
        {"work_id": "n1", "comment_id": "c2", "work_title": "AI工作流实测", "author_name": "路人甲", "text": "不错"},
    ])
    operations.upsert_dm_messages(conn, "xhs", [
        {"thread_id": "t1", "message_id": "m1", "sender_name": "李主理人", "sender_bio": "独立咨询顾问", "text": "想了解下你们的落地方案和报价"},
        {"thread_id": "t2", "message_id": "m2", "sender_name": "广告号", "text": "专业代运营刷量买粉加群领福利"},
    ])
    operations.upsert_dm_messages(conn, "x", [
        {"thread_id": "xt1", "message_id": "xm1", "sender_name": "Alex", "sender_bio": "SaaS Founder", "text": "Interested in collaborating on Park Studio"},
    ])
    operations.upsert_platform_comments(conn, "channels", [
        {"work_id": "v1", "comment_id": "vc1", "work_title": "双机分工方案", "author_name": "王老板", "text": "请问怎么部署这套工具？"},
    ])

    r = client.get("/api/ops/hub")
    assert r.status_code == 200
    hub = r.json()
    assert len(hub["platforms"]) == 4
    # 总计 6 条，其中 4 条必须回复（张总咨询评 + 李主理人私信 + Alex 私信 + 王老板提问评），2 条自动折叠（路人甲"不错" + 广告号私信）
    assert hub["summary"]["totalAll"] == 6
    assert hub["summary"]["needsReplyTotal"] == 4
    assert hub["summary"]["needsReplyDms"] == 2
    assert hub["summary"]["needsReplyComments"] == 2

    by_plat = {p["id"]: p for p in hub["platforms"]}
    assert by_plat["xhs"]["needsReplyCount"] == 2 and by_plat["xhs"]["totalAll"] == 4
    assert by_plat["x"]["needsReplyCount"] == 1 and by_plat["x"]["needsReplyDms"] == 1
    assert by_plat["channels"]["needsReplyCount"] == 1

    # 验证系统生成的建议回复自动结合对方姓名与背景（含英文自动适配）
    by_author = {it["authorName"]: it for it in hub["items"]}
    assert "张总" in by_author["张总"]["draftReply"] and "外贸工厂创始人" in by_author["张总"]["draftReply"]
    assert by_author["张总"]["bioTag"] == "外贸工厂创始人"
    assert by_author["张总"]["replyHint"]
    assert "Alex" in by_author["Alex"]["draftReply"] and "SaaS Founder" in by_author["Alex"]["draftReply"]

    # 标记小红书私信已回复 → 待回复数立刻减 1
    rm = client.post("/api/ops/item/mark-replied", json={
        "kind": "dm",
        "platform": "xhs",
        "containerId": "t1",
        "itemId": "m1",
        "text": "感谢私信，具体交付方案和排期我整理好发你，方便说说你目前的团队规模吗？",
        "templateKey": "bio_guide",
    })
    assert rm.status_code == 200
    assert rm.json()["hub"]["summary"]["needsReplyTotal"] == 3

    # 将 X 私信一键记入客户 CRM
    rc = client.post("/api/ops/item/to-client", json={
        "kind": "dm",
        "platform": "x",
        "containerId": "xt1",
        "itemId": "xm1",
    })
    assert rc.status_code == 200
    assert rc.json()["client"]["name"] == "Alex"
    assert rc.json()["hub"]["summary"]["needsReplyTotal"] == 2
    conn.close()
