import json
import time

import pytest
from fastapi.testclient import TestClient

from park_studio import app, db, jobs, today, preferences, mcp_server, config


def new(tmp_path, monkeypatch):
    monkeypatch.delenv("PARK_STUDIO_DEMO", raising=False)
    path = tmp_path / "live.db"
    return path, TestClient(app.create_app(path))


def test_clean_day_timer_reload_feedback_and_budget(tmp_path, monkeypatch):
    path, client = new(tmp_path, monkeypatch)
    j = client.get("/api/today").json()
    assert not j["episodes"] and not j["business"]["totalClients"]
    assert sum(t["minutes"] for t in j["plan"]["tasks"]) <= 120
    day = j["plan"]["day"]
    first = j["plan"]["tasks"][0]

    def change(action, **kwargs):
        return client.post("/api/today/tasks", json=dict(day=day, key=first["key"], action=action, **kwargs))

    assert change("edit", minutes=115).status_code == 409
    assert change("start").json()["tasks"][0]["state"] == "running"
    assert TestClient(app.create_app(path)).get("/api/today").json()["plan"]["tasks"][0]["state"] == "running"
    assert change("done", used=12, note="只收到了询问").json()["remaining"] == 108 * 60
    assert change("done", used=23, note="只收到了询问").status_code == 200
    assert len(client.get("/api/today").json()["notes"]) == 1
    spec = {
        "reason": "看实际需求",
        "day": day,
        "goal": "追踪客户",
        "tasks": [{"title": "核对", "detail": "核对上一期的回执", "minutes": 109, "action": "#wendy/resources"}],
    }
    assert client.post("/api/today/plan", json=spec).status_code == 409
    spec["tasks"][0]["minutes"] = 108
    assert client.post("/api/today/plan", json=spec).json()["tasks"][0]["state"] == "done"
    client.post("/api/wendy/notes", json={"kind": "下一步", "body": "验证素材使用频次"})
    monkeypatch.setattr(today, "today", lambda: "2033-01-02")
    j = client.get("/api/today").json()
    assert j["plan"]["tasks"][0]["title"] == "验证素材使用频次"
    assert change("start").status_code == 409


def test_resources_and_mcp_no_side_effect(tmp_path, monkeypatch):
    path, client = new(tmp_path, monkeypatch)

    def request(method, url, body=None, **kw):
        return client.request(method, url, json=body).json()

    monkeypatch.setattr(mcp_server, "_call_backend", request)
    x = mcp_server.dispatch_tool(
        "studio_resource_option",
        dict(need="字幕核查", provider="候选人", outcome="验收一条", cost=5000, hours=20),
    )
    assert x["items"][0]["perHour"] == 250
    brief = mcp_server.dispatch_tool("studio_daily_brief", {})
    assert brief["business"]["receivedCents"] == 0 and brief["resources"][0]["stage"] == "候选"
    assert brief["jobs"] == []


def test_personalization_on_distinct_projects(tmp_path, monkeypatch):
    path, client = new(tmp_path, monkeypatch)
    c = db.connect(path)
    for video in ["a", "a"]:
        preferences.observe(c, video, dict(burn_subs=False, pause_s=1.2))
    assert not preferences.effective(c)
    preferences.observe(c, "b", dict(burn_subs=False, pause_s=1.2))
    assert preferences.effective(c) == dict(burn_subs=False, pause_s=1.2)
    for i in [1, 1, 2, 3]:
        preferences.record_title(c, i, "为什么？")
    assert "偏好问句" in preferences.voice(c)
    assert client.post("/api/preferences", json={"burn_subs": True}).json()["values"]["burn_subs"]
    client.post("/api/preferences", json={"reset": True})
    assert not preferences.effective(c) and not preferences.voice(c)


def test_recover_job_once_skip_sensitive_and_stale(tmp_path):
    path = tmp_path / "jobs.db"
    q = jobs.Queue(path)
    f = tmp_path / "raw.mov"
    f.write_bytes(b"test")
    p = json.dumps({"cut_id": None, "request": {}, "path": str(f), "identity": jobs.identity(f)})
    for kind in ["autopilot", "install_deps", "render_motion"]:
        q._write(
            "INSERT INTO durable_jobs(id,kind,title,state,payload,logs,started,attempts,owner) VALUES(?,?,?,'running',?,'[]',?,1,99999999)",
            (kind, kind, kind, p, time.time()),
        )
    second = jobs.Queue(path)
    restored = []

    def replay(cid, data):
        restored.append("autopilot")
        return dict(job=second.start("autopilot", "任务", lambda log: {"ok": True}, source=f))

    second.handlers.update(autopilot=replay, install_deps=replay, render_motion=replay)
    second.recover()
    for _ in range(100):
        if second.get("autopilot")["state"] == "done":
            break
        time.sleep(0.02)
    assert q.get("autopilot")["result"] == {"ok": True}
    second.recover()
    assert restored == ["autopilot"]
    assert q.get("render_motion")["state"] == "failed"
    f.write_bytes(b"changed")
    with pytest.raises(ValueError, match="原片"):
        second.retry("install_deps")


def test_daily_collect_disabled_and_partial(tmp_path, monkeypatch):
    path, client = new(tmp_path, monkeypatch)
    conn = db.connect(path)
    conn.execute("UPDATE platform_status SET state='ok' WHERE platform IN ('xhs','douyin')")
    conn.commit()
    seen = []

    async def fake(c, cfg, target_platforms):
        seen.extend(target_platforms)
        return {"platforms": {"douyin": {"ok": True}, "xhs": {"ok": False}}, "collected": 1}

    monkeypatch.setattr(today.metrics, "collect_all_works", fake)
    job = client.post("/api/today/collect").json()["job"]
    for _ in range(100):
        result = client.get("/api/cut/jobs/" + job["id"]).json()
        if result["state"] != "running":
            break
        time.sleep(0.01)
    assert set(seen) == {"douyin", "xhs"}
    assert result["result"]["failed"] == ["xhs"]
    monkeypatch.setattr(config, "load_config", lambda: {"dailyCollection": False})
    today.Collector(jobs.Queue(path)).tick()
    assert len(seen) == 2


def test_reported_and_verified_brief_preserve_time(tmp_path, monkeypatch):
    path, client = new(tmp_path, monkeypatch)
    c = db.connect(path)
    stamp = db.now_iso()
    c.execute(
        """INSERT INTO publish_episodes(episode,nick,title,created_at,updated_at,publish_json,video_path)
              VALUES(1,'ep','demo',?,?,?,?)""",
        (stamp, stamp, "{}", "video.mp4"),
    )
    c.commit()
    for p in ("douyin", "channels"):
        assert (
            client.post(
                "/api/receipts", json=dict(episode_id=1, platform=p, published_at=today.today())
            ).status_code
            == 200
        )
    p = client.get("/api/today").json()["plan"]
    assert p["tasks"][0]["key"] == "follow"
    client.post("/api/today/tasks", json={"action": "start", "day": p["day"], "key": "follow"})
    today.metrics.upsert_works(
        c,
        [
            dict(
                work_id="12345",
                platform="douyin",
                title="demo",
                url="https://www.douyin.com/video/12345",
                published_at=today.today(),
                published_ts=int(time.time()),
                views=150,
                comments=25,
            )
        ],
    )
    assert (
        client.post("/api/receipts", json=dict(episode_id=1, platform="douyin", work_id="12345")).status_code
        == 200
    )
    r = client.get("/api/today").json()
    assert r["receipts"]["verified"] == 1 and r["receipts"]["confirmed"] == 1
    assert "25 条评论" in r["plan"]["tasks"][0]["detail"]
    assert r["plan"]["tasks"][0]["state"] == "running"


def test_partial_profile_and_expired_creator_login(tmp_path, monkeypatch):
    import asyncio
    from park_studio import metrics

    path, client = new(tmp_path, monkeypatch)
    c = db.connect(path)

    async def works(client):
        return [
            dict(
                work_id="p123", title="some article", platform="xhs", likes=5, raw=dict(source="xhs_profile")
            )
        ]

    async def channels(client):
        raise PermissionError("需要重新登录")

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

    monkeypatch.setattr(metrics.cdp, "chrome_status", lambda cfg: {"online": True, "ws_url": "local"})
    monkeypatch.setattr(metrics.cdp, "CDPClient", FakeClient)
    monkeypatch.setattr(metrics.platform_cli, "resolve_transport", lambda *a, **kw: {"transport": "cdp"})
    monkeypatch.setitem(metrics.COLLECTORS, "xhs", works)
    monkeypatch.setitem(metrics.COLLECTORS, "channels", channels)
    r = asyncio.run(metrics.collect_all_works(c, {"test": True}, ["channels", "xhs"]))
    assert r["platforms"]["channels"]["status"] == "not_logged_in"
    assert r["platforms"]["xhs"]["status"] == "partial"
    assert r["platforms"]["xhs"]["views"] is None
