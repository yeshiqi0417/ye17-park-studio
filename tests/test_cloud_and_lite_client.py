import base64
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from park_studio import app, cloud_server, lite_client


def _make_synthetic_video(out_path: Path) -> bool:
    ff = lite_client.find_ffmpeg()
    if not ff:
        return False
    cmd = [
        ff,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=duration=2.5:size=640x360:rate=25",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2.5",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        "-y",
        str(out_path),
    ]
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return cp.returncode == 0 and out_path.is_file()


def test_cloud_saas_auth_partner_credits_and_sync(tmp_path, monkeypatch):
    monkeypatch.setenv("PARK_STUDIO_CLOUD_DB", str(tmp_path / "cloud.db"))
    cloud_app = cloud_server.create_cloud_app(db_path=tmp_path / "cloud.db")
    c = TestClient(cloud_app)

    # 1) Create a white-label channel partner
    p = c.post(
        "/cloud/api/partners",
        json={
            "code": "VIP88",
            "name": "老友渠道合伙人",
            "brandName": "老友 AI 创作台",
            "brandTagline": "云端 AI + 本地极速剪片",
            "splitPct": 50,
            "bonusCredits": 80,
        },
    )
    assert p.status_code == 200
    assert p.json()["partner"]["code"] == "VIP88"

    # 2) Branding reflects partner white-label
    br = c.get("/cloud/api/branding?partner=VIP88").json()
    assert br["brandName"] == "老友 AI 创作台"
    assert br["partnerBonusCredits"] == 80

    # 3) Register user with partner code -> 100 + 80 = 180 starter credits
    reg = c.post(
        "/cloud/api/auth/register",
        json={"email": "creator@example.com", "password": "secret123", "displayName": "小李", "partnerCode": "VIP88"},
    )
    assert reg.status_code == 200
    token = reg.json()["token"]
    assert reg.json()["user"]["credits"] == 180
    headers = {"Authorization": f"Bearer {token}"}

    # 4) Login works & invalid password rejected
    assert c.post("/cloud/api/auth/login", json={"email": "creator@example.com", "password": "wrong"}).status_code == 401
    assert c.post("/cloud/api/auth/login", json={"email": "creator@example.com", "password": "secret123"}).status_code == 200

    # 5) Upgrade to lifetime -> adds 600 credits + counts toward partner revenue split
    up = c.post("/cloud/api/billing/upgrade", json={"plan": "lifetime"}, headers=headers)
    assert up.status_code == 200
    assert up.json()["user"]["plan"] == "lifetime"
    assert up.json()["user"]["credits"] == 780

    stats = c.get("/cloud/api/partners/VIP88/stats").json()
    assert stats["referredUsers"] == 1
    assert stats["paidLifetime"] == 1
    assert stats["estimatedGrossRmb"] == 238
    assert stats["partnerShareRmb"] == 119.0

    # 6) Cloud metadata sync works without uploading raw video
    saved = c.post(
        "/cloud/api/projects",
        json={"id": "prj_demo", "title": "第一条口播", "status": "packaged", "payload": {"step": 4}},
        headers=headers,
    )
    assert saved.status_code == 200
    listed = c.get("/cloud/api/projects", headers=headers).json()
    assert listed["projects"][0]["id"] == "prj_demo"


def test_lite_end_to_end_local_edit_covers_and_phone_qr_handoff(tmp_path, monkeypatch):
    monkeypatch.delenv("PARK_STUDIO_DEMO", raising=False)
    monkeypatch.setenv("PARK_STUDIO_CLOUD_DB", str(tmp_path / "cloud.db"))
    # Avoid calling live external LLM during deterministic unit tests
    monkeypatch.setattr(cloud_server, "_run_cloud_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline-test")))

    client = TestClient(app.create_app(tmp_path / "studio.db"))

    # Lite HTML page & status load cleanly
    assert client.get("/lite").status_code == 200
    st = client.get("/api/lite/status").json()
    assert st["ok"] is True
    assert st["engine"]["mode"] == "cloud+local"

    # 1) Create Lite project & run Step 1 teardown (auto-provisions free trial credits!)
    proj = client.post("/api/lite/projects", json={"title": "新视频作品"}).json()["project"]
    pid = proj["id"]
    td = client.post(
        f"/api/lite/projects/{pid}/teardown",
        json={"transcript": "为什么 90% 的创作者剪视频花 3 小时？其实本地 FFmpeg 加云端 AI 3 分钟就能搞定。"},
    )
    assert td.status_code == 200
    assert len(td.json()["project"]["teardown"]["angles"]) == 3
    assert td.json()["creditsRemaining"] == 95  # 100 - 5

    # 2) Upload a real synthetic MP4 locally & verify FFmpeg audio extraction + local rough-cut render
    raw_mp4 = tmp_path / "sample.mp4"
    if _make_synthetic_video(raw_mp4):
        with raw_mp4.open("rb") as f:
            up = client.post(f"/api/lite/projects/{pid}/upload-video", files={"file": ("sample.mp4", f, "video/mp4")})
        assert up.status_code == 200
        assert up.json()["project"]["videoInfo"]["duration"] > 1.5

        # Extract tiny compressed MP3 locally (2GB video never uploads to cloud!)
        mp3_out = tmp_path / "extracted.mp3"
        aud = lite_client.extract_compressed_audio(raw_mp4, mp3_out)
        assert aud["bytes"] > 500
        assert mp3_out.is_file()

        # Patch transcript lines & render rough cut locally via FFmpeg
        client.patch(
            f"/api/lite/projects/{pid}",
            json={
                "lines": [
                    {"idx": 0, "start": 0.0, "end": 1.1, "ts": "00:00", "text": "第一句保留内容", "drop": False},
                    {"idx": 1, "start": 1.1, "end": 2.2, "ts": "00:01", "text": "第二句口误删掉", "drop": True},
                ]
            },
        )
        rnd = client.post(f"/api/lite/projects/{pid}/render", json={"dropIdx": [1], "burnSubs": False, "aspect": "keep"})
        assert rnd.status_code == 200
        out_path = Path(rnd.json()["project"]["outputVideoPath"])
        assert out_path.is_file() and out_path.stat().st_size > 1000

    # 3) Step 3: Package 6 titles + 5-platform captions + local 3-aspect covers
    pkg = client.post(
        f"/api/lite/projects/{pid}/package",
        json={"title": "3 分钟本地剪辑实测", "coverHeadline": "3分钟本地剪辑", "generateCovers": True},
    )
    assert pkg.status_code == 200
    p_data = pkg.json()["project"]
    assert len(p_data["package"]["titles"]) == 6
    assert "douyin" in p_data["package"]["platforms"]
    assert "xhs" in p_data["package"]["platforms"]

    # 4) Step 4: Phone QR Handoff SVG + mobile HTML + media endpoints
    ho = client.post(f"/api/lite/projects/{pid}/handoff").json()
    assert ho["ok"] is True
    assert "<svg" in ho["qrSvg"]
    tok = ho["token"]

    mob = client.get(f"/handoff/{tok}")
    assert mob.status_code == 200
    assert "一键复制文案" in mob.text
    if raw_mp4.is_file():
        assert client.get(f"/handoff/{tok}/video").status_code == 200
        if (p_data.get("covers") or {}).get("9x16"):
            assert client.get(f"/handoff/{tok}/cover/9x16").status_code == 200

    # 5) Silent video (no audio track, e.g. screen recording) must upload and render cleanly without 500
    ff = lite_client.find_ffmpeg()
    if ff:
        silent_mp4 = tmp_path / "silent.mp4"
        cp = subprocess.run(
            [ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=duration=1.5:size=320x240:rate=25", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(silent_mp4)],
            capture_output=True, text=True, timeout=20,
        )
        assert cp.returncode == 0
        p2 = client.post("/api/lite/projects", json={"title": "无声录屏"}).json()["project"]
        with silent_mp4.open("rb") as f:
            up2 = client.post(f"/api/lite/projects/{p2['id']}/upload-video", files={"file": ("silent.mp4", f, "video/mp4")})
        assert up2.status_code == 200
        assert up2.json()["project"]["videoInfo"]["hasAudio"] is False
        rnd2 = client.post(f"/api/lite/projects/{p2['id']}/render", json={"dropIdx": [], "burnSubs": False, "aspect": "9x16"})
        assert rnd2.status_code == 200
        assert Path(rnd2.json()["project"]["outputVideoPath"]).is_file()
