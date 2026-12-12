"""Publication evidence, retry barriers and collection isolation, all offline."""

import asyncio
import json
from datetime import datetime, timedelta

import pytest

from park_studio import cdp, db, metrics, platform_cli, publisher, receipts


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("PARK_STUDIO_DATA", str(tmp_path))
    conn = db.connect(tmp_path / "isolated.db")
    conn.executescript(db.SCHEMA)
    receipts.ensure_schema(conn)
    for i in (1, 2):
        conn.execute(
            """INSERT INTO publish_episodes(id,episode,nick,title,created_at,updated_at)
                        VALUES(?,?,?, ?,?,?)""",
            (i, i + 50, "video", f"如何用好反馈 {i}", db.now_iso(), db.now_iso()),
        )
    for pid in ["douyin", "xhs", "channels"]:
        conn.execute(
            "INSERT INTO platform_status(platform,state,detail,disabled,checked_at,updated_at) VALUES (?,'ok','',0,'','')",
            (pid,),
        )
    conn.commit()
    yield conn
    conn.close()


def _work(wid, **kw):
    return dict(
        {"platform": "douyin", "work_id": wid, "title": "如何用好反馈 1", "published_at": "2026-01-03"}, **kw
    )


def test_report_then_verify_preserves_creator_and_rejects_fuzzy_guess(studio):
    conn = studio
    ack = receipts.confirm(conn, 1, "douyin", "2026-01-03")
    assert ack["status"] == "confirmed" and ack["workId"] == "" and ack["verifiedAt"] == ""
    metrics.upsert_works(
        conn, [_work("before", published_at="2026-01-02"), _work("prefix", title="如何用好反馈 1 的案例")]
    )
    assert receipts.reconcile(conn)["matched"] == 0
    assert receipts.summary(conn)["confirmed"] == 1
    metrics.upsert_works(conn, [_work("right", url="https://www.douyin.com/video/12345")])
    assert receipts.reconcile(conn)["matched"] == 1
    assert receipts.reconcile(conn)["matched"] == 0
    assert receipts.summary(conn)["verified"] == 1
    assert receipts.confirm(conn, 1, "douyin", "2026-01-03")["workId"] == "right"
    verified = publisher.get_episode(conn, 1)["tasks"]["douyin"]
    assert verified["receiptStatus"] == "verified"
    with pytest.raises(ValueError):
        receipts.match(conn, 2, "douyin", "right")
    with pytest.raises(ValueError):
        publisher.mark_platform(conn, 1, "douyin", state="planned")


def test_ambiguous_titles_need_manual_work_id(studio):
    conn = studio
    receipts.confirm(conn, 1, "channels", "2026-01-03")
    with pytest.raises(ValueError):
        receipts.confirm(conn, 1, "channels", "2026-01-03", "javascript:alert(1)")
    metrics.upsert_works(
        conn,
        [
            _work(i, platform="channels", url="https://channels.weixin.qq.com/platform/post/list")
            for i in ("a", "b")
        ],
    )
    assert receipts.reconcile(conn)["matched"] == 0
    assert {row["workId"] for row in receipts.summary(conn)["items"][0]["candidates"]} == {"a", "b"}
    with pytest.raises(ValueError):
        receipts.match(conn, 1, "douyin", "a")
    row = receipts.match(conn, 1, "channels", "b")
    assert row["status"] == "verified" and row["workId"] == "b" and not row["url"]


def test_no_repeat_after_manual_confirmation_even_if_resume_disabled(studio, monkeypatch):
    conn = studio
    receipts.confirm(conn, 1, "douyin", "2026-01-03")
    monkeypatch.setattr(
        platform_cli, "resolve_transport", lambda *args, **kwargs: pytest.fail("already published")
    )
    assert asyncio.run(publisher.fill_platform(conn, 1, "douyin", resume=False))["reused"]
    res = asyncio.run(publisher.fill_platforms_batch(conn, 1, ["douyin", "douyin"], resume=False))
    assert res["summary"] == {"total": 1, "ready": 1, "reused": 1, "failed": 0}
    assert publisher.commit_cli_publish(conn, 1, "douyin", confirmed=True)["reused"]


@pytest.mark.parametrize("stage", ["editing", "packaging", "failed"])
def test_incomplete_package_cannot_leave_studio(studio, stage):
    conn = studio
    conn.execute(
        "UPDATE publish_episodes SET publish_json=? WHERE id=1", (json.dumps({"productionState": stage}),)
    )
    with pytest.raises(ValueError, match="成片"):
        asyncio.run(publisher.fill_platform(conn, 1, "douyin"))
    with pytest.raises(ValueError, match="成片"):
        asyncio.run(publisher.fill_platforms_batch(conn, 1, ["douyin"]))
    with pytest.raises(ValueError, match="成片"):
        publisher.commit_cli_publish(conn, 1, "douyin", confirmed=True)


def test_cdp_startup_failure_and_cli_fallback_are_per_platform(studio, monkeypatch):
    conn = studio
    old = (datetime.now(metrics.CN) - timedelta(days=2)).isoformat()
    db.record_sync_state(conn, "douyin", "works", "ok", count=2, at_str=old)
    assert next(f for f in receipts.freshness(conn) if f["platform"] == "douyin")["status"] == "stale"
    receipts.confirm(conn, 1, "xhs", "2026-01-03")
    attempts = []

    def status(cfg):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("connection lost")
        return {"online": True, "ws_url": "local"}

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    async def collect(client):
        return [_work("aa", platform="xhs", views=9)]

    async def empty(client):
        return []

    def offline(*args, **kwargs):
        raise TimeoutError("CLI timeout")

    monkeypatch.setattr(platform_cli, "resolve_transport", offline)
    monkeypatch.setattr(cdp, "chrome_status", status)
    monkeypatch.setattr(cdp, "CDPClient", Client)
    monkeypatch.setitem(metrics.COLLECTORS, "xhs", collect)
    monkeypatch.setitem(metrics.COLLECTORS, "channels", empty)
    result = asyncio.run(metrics.collect_all_works(conn, {"test": True}, ["douyin", "xhs", "channels"]))
    assert result["partial"] and not result["ok"] and result["collected"] == 1
    assert result["matched"] == 1
    per = {f["platform"]: f for f in receipts.freshness(conn)}
    assert per["douyin"]["status"] == "failed" and per["douyin"]["lastSuccessAt"] == old
    assert per["channels"]["status"] == "empty" and not per["channels"]["lastSuccessAt"]
    assert per["xhs"]["status"] == "fresh"
    failure = asyncio.run(metrics.collect_all_works(conn, {"test": True}, ["channels"]))
    assert not failure["ok"] and failure["last_metrics_at"] == result["last_metrics_at"]


def test_lifecycle_never_promotes_prefix_matches_and_does_not_hide_pending(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from park_studio import app, config

    monkeypatch.setenv("PARK_STUDIO_DATA", str(tmp_path))
    config.save_config({"obsidianPath": str(tmp_path / "empty")})
    path = tmp_path / "test.db"
    client = TestClient(app.create_app(path))
    conn = db.connect(path)
    title = "如何用好反馈 1"
    now = db.now_iso()
    ep = conn.execute(
        """INSERT INTO publish_episodes(episode,nick,title,created_at,updated_at)
                        VALUES(88,'video',?,?,?)""",
        (title, now, now),
    ).lastrowid
    conn.execute("UPDATE platform_status SET disabled=0 WHERE platform IN ('douyin','xhs')")
    conn.execute(
        "INSERT INTO publish_tasks(episode_id,platform,state,updated_at) VALUES(?,'xhs','awaiting_user',?)",
        (ep, now),
    )
    metrics.upsert_works(conn, [_work("id1", title=title + " 的案例", views=235)])

    def current():
        return next(it for it in client.get("/api/lifecycle").json()["items"] if it.get("episodeId") == ep)

    assert current()["currentStage"] == "publish" and not current()["archived"]
    receipts.match(conn, ep, "douyin", "id1")
    assert current()["currentStage"] == "publish"  # 小红书仍待确认
    receipts.confirm(conn, ep, "xhs", "2026-01-03")
    item = current()
    assert item["currentStage"] == "review" and not item["archived"]
    assert "待核实" in item["currentLabel"]
    conn.close()


def test_identical_cli_request_blocked_after_uncertain_submit(studio, monkeypatch):
    conn = studio
    monkeypatch.setattr(platform_cli, "resolve_transport", lambda *a, **kw: {"transport": "official_cli"})
    ad = platform_cli.get_adapter("douyin")
    calls = []

    def timeout(**kw):
        calls.append(kw)
        raise TimeoutError("reply lost")

    monkeypatch.setattr(ad, "commit_publish", timeout)
    with pytest.raises(TimeoutError):
        publisher.commit_cli_publish(conn, 1, "douyin", confirmed=True)
    retry = publisher.commit_cli_publish(conn, 1, "douyin", confirmed=True)
    assert not retry["ok"] and retry["state"] == "uncertain" and len(calls) == 1
