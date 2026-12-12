from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from park_studio import ai, config, cutter, db, events, preferences, production, publisher, workflow


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("PARK_STUDIO_DATA", str(tmp_path / "data"))
    cfg = config.save_config(
        {
            "projectRoot": str(tmp_path / "exports"),
            "obsidianPath": str(tmp_path / "vault"),
            "editEngine": "ffmpeg",
        }
    )
    conn = db.connect(tmp_path / "data/studio.db")
    db.init_db(conn)
    monkeypatch.setattr(workflow, "get_studio_status", lambda *a, **kw: {})
    monkeypatch.setattr(ai, "run_prompt", lambda *a, **kw: (_ for _ in ()).throw(ai.AIError("offline")))
    yield conn, cfg
    conn.close()


def test_workflow_true_render_retry_and_preferences(tmp_path: Path, studio, monkeypatch):
    """Use the ASR segments interface and a real generated input; never depend on user media."""
    conn, cfg = studio
    if not cutter._which("ffmpeg") or not cutter._which("ffprobe"):
        pytest.skip("requires ffmpeg + ffprobe")
    source = tmp_path / "talk.mp4"
    subprocess.run(
        [
            cutter._which("ffmpeg"),
            "-loglevel",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:r=25:d=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=600:sample_rate=48000:duration=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(source),
        ],
        check=True,
    )
    before = source.read_bytes()
    for asset in ("a", "b"):
        preferences.observe(conn, asset, dict(burn_subs=False, motion_level="light", pause_s=0.3))
    monkeypatch.setattr(
        cutter,
        "transcribe_video",
        lambda *a, **kw: {
            "segments": [
                {"start": 0.05, "end": 0.8, "text": "嗯", "words": []},
                {"start": 1.0, "end": 2.8, "text": "这是一个完整测试。", "words": []},
            ]
        },
    )
    ing = workflow.ingest_video(conn, title="测试", video_path=str(source), cfg=cfg)
    assert ing["droppedFillersCount"] == 1 and ing["linesCount"] == 2
    assert ing["hookCandidates"] == ["这是一个完整测试。"]
    assert [c["title"] for c in ing["titleCandidates"]] == ["测试"]
    ep_id = ing["item"]["episodeId"]
    assert not publisher.get_episode(conn, ep_id)["videoPath"]
    result = workflow.apply_decisions(conn, title="最终标题", cfg=cfg)
    assert result["item"]["motionLevel"] == "light"
    calls = []
    monkeypatch.setattr(events.BUS, "publish", lambda name, payload: calls.append(name))
    with pytest.raises(ValueError, match="平台文案未完成"):
        workflow.produce_package(conn, generate_covers=False, cfg=cfg)
    assert "package_ready" not in calls
    assert workflow.load_active_item(conn)["step"] == "produce"
    ep = publisher.get_episode(conn, ep_id)
    assert ep["publishJson"]["productionState"] == "failed"
    assert ep["publishJson"]["renderOptions"]["pause_s"] == 0.3
    assert not ep["publishJson"]["renderOptions"]["burn_subs"]
    out = Path(ep["videoPath"])
    assert out.is_file() and out != source and source.read_bytes() == before
    assert 1 < cutter.probe_video(out)["duration"] < 2.8
    assert publisher.check_mp4_faststart(out)["faststart"]
    prior = out.stat().st_mtime_ns
    done = workflow.produce_package(conn, generate_covers=False, localize_copy=False, cfg=cfg)
    assert done["item"]["step"] == "approve_publish" and done["episode"]["id"] == ep_id
    assert out.stat().st_mtime_ns == prior
    assert done["episode"]["publishJson"]["productionState"] == "ready"
    assert calls.count("package_ready") == 1


def test_external_file_requires_valid_new_export(tmp_path: Path, studio, monkeypatch):
    conn, cfg = studio
    raw = tmp_path / "talk.mp4"
    raw.write_bytes(b"test input")
    monkeypatch.setattr(cutter, "probe_video", lambda _p: {"width": 320, "height": 180, "duration": 3})
    item = workflow.ingest_video(conn, video_path=str(raw), skip_transcribe=True, cfg=cfg)["item"]
    workflow.apply_decisions(conn, title="本人确认", cfg=cfg)
    with pytest.raises(ValueError, match="转写"):
        workflow.produce_package(conn, cfg=cfg)
    with pytest.raises(ValueError, match="原片"):
        workflow.produce_package(conn, output_video_path=str(raw), cfg=cfg)
    assert workflow.load_active_item(conn)["step"] != "approve_publish"
    assert not publisher.get_episode(conn, item["episodeId"])["videoPath"]
    out = tmp_path / "external.mp4"
    out.write_bytes(b"test output")
    monkeypatch.setattr(
        production.covers, "generate_episode_covers", lambda *a, **kw: {"ok": True, "covers": {}}
    )
    with pytest.raises(ValueError, match="封面未完成"):
        workflow.produce_package(conn, output_video_path=str(out), cfg=cfg)
    assert workflow.load_active_item(conn)["step"] != "approve_publish"
    ep = publisher.get_episode(conn, item["episodeId"])
    assert ep["publishJson"]["productionState"] == "failed"
    assert Path(ep["videoPath"]) == out


def test_partial_copy_is_not_ready(studio, monkeypatch):
    conn, cfg = studio
    eid = production.reserve(conn, "测试文案")
    monkeypatch.setattr(
        publisher,
        "localize_episode_copy",
        lambda *a, **kw: {"ok": True, "localized": 1, "platforms": {"douyin": {"description": "只有一份"}}},
    )
    with pytest.raises(ValueError, match="请补齐"):
        production.package(conn, eid, headline="测试", generate_covers=False, localize_copy=True, cfg=cfg)
    row = conn.execute("SELECT publish_json FROM publish_episodes WHERE id=?", (eid,)).fetchone()
    assert json.loads(row["publish_json"])["productionState"] == "failed"
