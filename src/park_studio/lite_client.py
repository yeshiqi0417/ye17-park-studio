"""Park Studio Lite — Local Client Engine (Hybrid Cloud AI + Local FFmpeg Editing + Phone QR Handoff).

Design goals (Zero-Agent, Zero-Upload Heavy Media, Beav-Parity):
1. Normal users need ZERO external Agent (Codex/Claude/Gemini CLI), ZERO Python setup,
   and ZERO 3GB Whisper model download.
2. Heavy video files (2GB+ 4K) stay 100% on the user's machine:
   - Local FFmpeg extracts a tiny ~2-3MB mono MP3 in ~1 second.
   - Only that 3MB MP3 goes to Cloud SaaS ASR (or local Whisper if offline).
   - Text-based rough cutting, silence/mistake trimming, subtitle burn, and 3-aspect cover
     generation execute 100% locally (¥0 cloud GPU bill!).
3. Finished video + 3 covers + multi-platform captions are served over LAN with a scannable
   SVG QR code (`GET /handoff/{token}`) so the user scans on their phone and posts in seconds.
"""
from __future__ import annotations

import base64
import html
import io
import json
import os
import platform as py_platform
import secrets
import shutil
import socket
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from . import benchmarks, cloud_server, config, covers, cutter

_HANDOFF_TOKENS: dict[str, str] = {}  # token -> proj_id


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def lite_root() -> Path:
    p = config.data_dir() / "lite_projects"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _proj_dir(proj_id: str) -> Path:
    clean = "".join(ch for ch in str(proj_id or "") if ch.isalnum() or ch in ("-", "_"))
    if not clean:
        raise ValueError("无效项目 ID")
    d = lite_root() / clean
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_ffmpeg() -> str | None:
    """Locate bundled static FFmpeg first, then system FFmpeg."""
    candidates: list[str] = []
    env_ff = os.environ.get("PARK_STUDIO_FFMPEG", "").strip()
    if env_ff:
        candidates.append(env_ff)
    # Bundled binary inside macOS .app or packaged client
    here = Path(__file__).resolve()
    for parent in list(here.parents)[:5]:
        for rel in ("bin/ffmpeg", "bin/ffmpeg.exe", "Resources/bin/ffmpeg"):
            cand = parent / rel
            if cand.is_file():
                candidates.append(str(cand))
    for p in (str(Path.home() / "bin" / "ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        candidates.append(p)
    found = shutil.which("ffmpeg")
    if found:
        candidates.append(found)
    for c in candidates:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return c
    return None


def detect_lan_ip() -> str:
    """Detect the machine's real Wi-Fi/LAN RFC1918 IPv4 address (skipping VPN TUN 198.18.x.x)."""
    import ipaddress

    def _is_lan(ip_str: str) -> bool:
        try:
            addr = ipaddress.ip_address(ip_str)
            # Exclude loopback, link-local (169.254), and Clash/Surge fake-IP TUN (198.18.0.0/15)
            if addr.is_loopback or addr.is_link_local:
                return False
            if ip_str.startswith("198.18.") or ip_str.startswith("198.19."):
                return False
            return addr.is_private
        except ValueError:
            return False

    # 1) macOS Wi-Fi / Ethernet active interface check (`ipconfig getifaddr en0/en1`)
    if py_platform.system() == "Darwin":
        for iface in ("en0", "en1", "en2"):
            try:
                cp = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True, text=True, timeout=1.5)
                cand = (cp.stdout or "").strip()
                if cand and _is_lan(cand):
                    return cand
            except Exception:
                pass

    # 2) UDP routing probe (accept only real RFC1918 LAN IP)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        if ip and _is_lan(ip):
            return ip
    except OSError:
        pass
    finally:
        s.close()

    # 3) Fallback hostname lookup
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            cand = str(info[4][0])
            if _is_lan(cand):
                return cand
    except OSError:
        pass
    return "127.0.0.1"


def _is_public_hosted() -> bool:
    return os.environ.get("PARK_STUDIO_PUBLIC_HOSTED", "").strip().lower() in ("1", "true", "yes")


def detect_local_engine(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or config.load_config()
    ff = find_ffmpeg()
    env_info = cutter.check_env(cfg)
    pub = _is_public_hosted()
    return {
        "ok": True,
        "os": py_platform.system(),
        "arch": py_platform.machine(),
        "ffmpegReady": bool(ff),
        "ffmpegPath": "" if pub else (ff or ""),
        "localWhisper": "" if pub else (env_info.get("transcribeEngine") or ""),
        "lanIp": "" if pub else detect_lan_ip(),
        "publicHosted": pub,
        "mode": "public-cloud-demo" if pub else "cloud+local",
    }


def make_qr_svg(data: str) -> str:
    """Generate a crisp scannable SVG QR code with zero external network calls."""
    try:
        import qrcode
        import qrcode.image.svg

        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        svg = buf.getvalue().decode("utf-8", errors="replace")
        # Ensure responsive sizing and dark-on-light contrast
        svg = svg.replace("<svg ", '<svg style="width:100%;height:100%;display:block;background:#fff;border-radius:12px" ', 1)
        return svg
    except Exception:
        return f'<div style="padding:16px;background:#fff;color:#111;border-radius:12px;font-size:12px;word-break:break-all">{html.escape(data)}</div>'


def probe_video_lite(path: Path) -> dict[str, Any]:
    """Resilient video probe supporting BOTH talking-head videos AND silent screen recordings / B-roll."""
    if not path.is_file():
        raise FileNotFoundError(f"找不到视频文件：{path}")
    size_mb = round(path.stat().st_size / (1024 * 1024), 2)
    try:
        info = cutter.probe_video(path)
        return {**info, "hasAudio": True, "sizeMb": size_mb}
    except Exception:
        pass

    ffprobe = shutil.which("ffprobe") or str(Path(find_ffmpeg() or "ffmpeg").with_name("ffprobe"))
    if not ffprobe or not Path(ffprobe).is_file():
        return {"duration": 0.0, "width": 0, "height": 0, "fps": 30.0, "hasAudio": False, "sizeMb": size_mb}
    cp = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if cp.returncode != 0:
        raise ValueError("无法解析该视频文件，请确认文件未损坏（支持 mp4 / mov / m4v / mkv / webm）")
    meta = json.loads(cp.stdout or "{}")
    streams = meta.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream:
        raise ValueError("该文件不包含有效视频画面")
    dur = float((meta.get("format") or {}).get("duration") or v_stream.get("duration") or 0.0)
    w = int(v_stream.get("width") or 0)
    h = int(v_stream.get("height") or 0)
    fps = 30.0
    rfr = str(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "30/1")
    if "/" in rfr:
        try:
            num, den = rfr.split("/", 1)
            if float(den) > 0:
                fps = round(float(num) / float(den), 2)
        except Exception:
            pass
    return {"duration": round(dur, 2), "width": w, "height": h, "fps": fps, "hasAudio": a_stream is not None, "sizeMb": size_mb}


def extract_compressed_audio(video_path: Path, out_mp3: Path) -> dict[str, Any]:
    """Extract a small mono 48kbps 16kHz MP3 locally so 2GB 4K videos never upload to cloud."""
    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("未检测到 FFmpeg，请安装或使用内置 FFmpeg 的客户端包")
    if not video_path.is_file():
        raise FileNotFoundError(f"找不到视频文件：{video_path}")
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "48k",
        "-y",
        str(out_mp3),
    ]
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if cp.returncode != 0 or not out_mp3.is_file():
        raise RuntimeError(f"本地抽音频失败：{(cp.stderr or cp.stdout or '')[:240]}")
    size_bytes = out_mp3.stat().st_size
    return {
        "audioPath": str(out_mp3),
        "bytes": size_bytes,
        "sizeMb": round(size_bytes / (1024 * 1024), 2),
    }


def load_project(proj_id: str) -> dict[str, Any]:
    pfile = _proj_dir(proj_id) / "project.json"
    if not pfile.is_file():
        raise FileNotFoundError(f"找不到作品：{proj_id}")
    return json.loads(pfile.read_text(encoding="utf-8"))


def save_project(proj: dict[str, Any]) -> dict[str, Any]:
    pid = str(proj.get("id") or "")
    proj["updatedAt"] = _now_iso()
    pfile = _proj_dir(pid) / "project.json"
    pfile.write_text(json.dumps(proj, ensure_ascii=False, indent=2), encoding="utf-8")
    return proj


def create_project(title: str = "未命名作品") -> dict[str, Any]:
    pid = f"lite_{datetime.now().strftime('%m%d_%H%M%S')}_{secrets.token_hex(2)}"
    now = _now_iso()
    proj: dict[str, Any] = {
        "id": pid,
        "title": (title or "未命名作品").strip()[:120],
        "createdAt": now,
        "updatedAt": now,
        "step": 1,
        "teardown": None,
        "sourceUrl": "",
        "videoPath": "",
        "videoInfo": None,
        "audioInfo": None,
        "asrEngine": "",
        "lines": [],
        "dropIdx": [],
        "burnSubs": True,
        "aspect": "keep",
        "outputVideoPath": "",
        "outputInfo": None,
        "package": None,
        "selectedTitleIdx": 0,
        "coverHeadline": "",
        "covers": {},
        "handoffToken": "",
    }
    return save_project(proj)


def list_projects(limit: int = 30) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    root = lite_root()
    for pfile in root.glob("*/project.json"):
        try:
            d = json.loads(pfile.read_text(encoding="utf-8"))
            out.append({
                "id": d.get("id"),
                "title": d.get("title") or "未命名作品",
                "step": d.get("step") or 1,
                "hasVideo": bool(d.get("videoPath") and Path(str(d["videoPath"])).is_file()),
                "hasOutput": bool(d.get("outputVideoPath") and Path(str(d["outputVideoPath"])).is_file()),
                "hasPackage": bool(d.get("package")),
                "linesCount": len(d.get("lines") or []),
                "updatedAt": d.get("updatedAt") or "",
            })
        except Exception:
            continue
    out.sort(key=lambda x: str(x.get("updatedAt") or ""), reverse=True)
    return out[:limit]


def _segments_to_lines(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for idx, seg in enumerate(segments):
        txt = str(seg.get("text") or "").strip()
        if not txt:
            continue
        st = float(seg.get("start") or 0.0)
        ed = float(seg.get("end") or max(st + 0.5, st))
        lines.append({
            "idx": len(lines),
            "start": round(st, 2),
            "end": round(ed, 2),
            "ts": cutter.fmt_mmss(st),
            "text": txt,
            "drop": False,
        })
    return lines


def _resolve_cloud_client_base(cfg: dict[str, Any]) -> str:
    """Return remote Cloud SaaS base URL if configured, else empty string (use embedded /cloud)."""
    raw = str(cfg.get("cloudApiUrl") or "").strip().rstrip("/")
    return raw


def _call_cloud_api(
    method: str,
    path: str,
    payload: dict[str, Any] | None,
    *,
    token: str,
    cfg: dict[str, Any],
    cloud_store: cloud_server.CloudStore,
) -> dict[str, Any]:
    """Call remote Cloud SaaS over HTTPS if configured, else execute against embedded CloudStore."""
    remote = _resolve_cloud_client_base(cfg)
    if remote:
        url = f"{remote}{path}"
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with httpx.Client(timeout=120.0, trust_env=False) as client:
            r = client.request(method, url, json=payload, headers=headers)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail") or r.text
            except Exception:
                detail = r.text
            raise HTTPException(r.status_code, detail)
        return r.json()

    # In-process embedded Cloud SaaS router (zero extra port needed for local demo / single-node)
    from fastapi.testclient import TestClient

    app_tmp = FastAPI()
    app_tmp.include_router(cloud_server.build_cloud_router(cloud_store))
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with TestClient(app_tmp) as tc:
        r = tc.request(method, path, json=payload, headers=headers)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail") or r.text
        except Exception:
            detail = r.text
        raise HTTPException(r.status_code, detail)
    return r.json()


def render_handoff_mobile_html(proj: dict[str, Any], token: str) -> str:
    """Render a sleek mobile-first Phone Handoff web page (scan QR on phone to save & post)."""
    title = html.escape(str(proj.get("title") or "Park Studio 作品"))
    pkg = proj.get("package") or {}
    titles = pkg.get("titles") or []
    sel_idx = int(proj.get("selectedTitleIdx") or 0)
    picked_title = (
        str(titles[sel_idx].get("title") or "")
        if (0 <= sel_idx < len(titles) and isinstance(titles[sel_idx], dict))
        else str(proj.get("title") or "")
    )
    platforms_map = pkg.get("platforms") or {}
    has_video = bool(
        (proj.get("outputVideoPath") and Path(str(proj["outputVideoPath"])).is_file())
        or (proj.get("videoPath") and Path(str(proj["videoPath"])).is_file())
    )
    video_url = f"/handoff/{html.escape(token)}/video"
    cover_items = []
    for ratio, label in (("9x16", "竖屏 9:16（抖音/小红书）"), ("4x3", "横版 4:3（视频号/公众号）"), ("16x9", "宽屏 16:9（B站/YouTube）")):
        p = str((proj.get("covers") or {}).get(ratio) or "")
        if p and Path(p).is_file():
            u = f"/handoff/{html.escape(token)}/cover/{ratio}"
            cover_items.append(
                f'<div class="cov"><img src="{u}" alt="{label}"><div class="cov-f"><span>{label}</span>'
                f'<a class="btn s" href="{u}" download="cover-{ratio}.png">保存封面</a></div></div>'
            )

    plat_labels = {"douyin": "抖音", "xhs": "小红书", "bilibili": "B 站", "channels": "视频号", "youtube": "YouTube"}
    plat_cards = []
    for pid, plabel in plat_labels.items():
        info = platforms_map.get(pid)
        if not isinstance(info, dict):
            continue
        cap = str(info.get("caption") or "").strip()
        tags = " ".join(str(t) for t in (info.get("tags") or []))
        full_copy = f"{picked_title}\n\n{cap}\n{tags}".strip()
        plat_cards.append(
            f'<div class="card"><div class="ch"><b>{plabel}</b>'
            f'<button class="btn s primary" onclick="cp(this)" data-txt="{html.escape(full_copy, quote=True)}">一键复制文案</button></div>'
            f'<pre>{html.escape(full_copy)}</pre></div>'
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{title} · 手机扫码带走</title>
<style>
  :root {{ --bg:#0d0e11; --sf:#17191f; --ln:#282c36; --ink:#f5f6fa; --sub:#9aa2b2; --ac:#4f8cff; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:18px 16px 48px; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif; }}
  .wrap {{ max-width:560px; margin:0 auto; display:grid; gap:14px; }}
  h1 {{ font-size:19px; margin:0; line-height:1.35; }}
  .sub {{ font-size:12.5px; color:var(--sub); }}
  .card {{ background:var(--sf); border:1px solid var(--ln); border-radius:16px; padding:14px; }}
  .ch {{ display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:10px; }}
  video {{ width:100%; max-height:62vh; border-radius:12px; background:#000; display:block; }}
  .btn {{ display:inline-flex; align-items:center; justify-content:center; gap:6px; padding:10px 14px; border-radius:10px; border:1px solid var(--ln); background:#232732; color:var(--ink); text-decoration:none; font-size:13.5px; font-weight:600; cursor:pointer; }}
  .btn.primary {{ background:var(--ac); border-color:var(--ac); color:#fff; }}
  .btn.s {{ padding:6px 11px; font-size:12.5px; }}
  .cov-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(145px,1fr)); gap:10px; }}
  .cov {{ background:#111318; border:1px solid var(--ln); border-radius:12px; overflow:hidden; }}
  .cov img {{ width:100%; height:156px; object-fit:contain; background:#090a0e; display:block; }}
  .cov-f {{ padding:8px; display:flex; flex-direction:column; gap:6px; font-size:11.5px; color:var(--sub); }}
  pre {{ margin:0; white-space:pre-wrap; font-family:inherit; font-size:13px; line-height:1.6; color:#dbe1ec; }}
</style>
</head>
<body>
<div class="wrap">
  <div>
    <div class="sub">Park Studio Lite · 手机扫码带走（局域网直传，不耗云流量）</div>
    <h1>{html.escape(picked_title or title)}</h1>
  </div>

  {f'''<div class="card">
    <div class="ch"><b>成片视频</b><a class="btn primary s" href="{video_url}" download="park-studio-final.mp4">保存视频到手机</a></div>
    <video controls playsinline preload="metadata" src="{video_url}"></video>
  </div>''' if has_video else '<div class="card sub">尚未导出本地视频，先在电脑端完成第 2 步剪辑即可直接保存。</div>'}

  {f'<div class="card"><div class="ch"><b>三比例封面</b><span class="sub">长按图片或点保存</span></div><div class="cov-grid">{"".join(cover_items)}</div></div>' if cover_items else ''}

  {"".join(plat_cards) if plat_cards else '<div class="card sub">尚未生成多平台文案，请在电脑端完成第 3 步包装。</div>'}
</div>
<script>
async function cp(btn) {{
  const t = btn.getAttribute('data-txt') || '';
  try {{
    await navigator.clipboard.writeText(t);
    const old = btn.textContent;
    btn.textContent = '✓ 已复制';
    setTimeout(() => btn.textContent = old, 1600);
  }} catch (e) {{
    const ta = document.createElement('textarea');
    ta.value = t; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    btn.textContent = '✓ 已复制';
  }}
}}
</script>
</body>
</html>"""


# ── Request Models ──

class LiteProjectCreateReq(BaseModel):
    title: str = "新视频作品"


class LiteTeardownReq(BaseModel):
    url: str = ""
    title: str = ""
    transcript: str = Field("", max_length=24000)


class LiteAttachVideoReq(BaseModel):
    videoPath: str


class LiteTranscribeReq(BaseModel):
    language: str = "zh"
    preferLocal: bool = False


class LiteRenderReq(BaseModel):
    dropIdx: list[int] = Field(default_factory=list)
    burnSubs: bool = True
    aspect: str = "keep"
    pauseS: float = 0.7


class LitePackageReq(BaseModel):
    title: str = ""
    coverHeadline: str = ""
    generateCovers: bool = True
    platforms: list[str] = Field(default_factory=lambda: ["douyin", "xhs", "bilibili", "channels", "youtube"])


class LiteUpdateSelectionReq(BaseModel):
    title: str | None = None
    selectedTitleIdx: int | None = None
    coverHeadline: str | None = None
    dropIdx: list[int] | None = None
    lines: list[dict[str, Any]] | None = None


class LiteCloudConfigReq(BaseModel):
    cloudApiUrl: str | None = None
    cloudToken: str | None = None
    cloudUserEmail: str | None = None
    brandName: str | None = None
    partnerCode: str | None = None
    uiMode: str | None = None


def build_lite_router(cloud_store: cloud_server.CloudStore) -> APIRouter:
    router = APIRouter(tags=["lite-client"])

    def _tok(authorization: str | None, cfg: dict[str, Any]) -> str:
        if authorization:
            s = authorization.strip()
            return s[7:].strip() if s.lower().startswith("bearer ") else s
        return str(cfg.get("cloudToken") or "").strip()

    @router.get("/api/lite/status")
    def api_lite_status(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        cfg = config.load_config()
        eng = detect_local_engine(cfg)
        tok = _tok(authorization, cfg)
        cloud_user = None
        if tok:
            try:
                me = _call_cloud_api("GET", "/cloud/api/me", None, token=tok, cfg=cfg, cloud_store=cloud_store)
                cloud_user = me.get("user")
            except Exception:
                cloud_user = None
        branding = _call_cloud_api(
            "GET",
            f"/cloud/api/branding?partner={cfg.get('partnerCode') or ''}",
            None,
            token="",
            cfg=cfg,
            cloud_store=cloud_store,
        )
        return {
            "ok": True,
            "engine": eng,
            "branding": branding,
            "cloudApiUrl": _resolve_cloud_client_base(cfg) or "embedded:/cloud",
            "cloudUser": cloud_user,
            "projects": list_projects(limit=30),
        }

    @router.put("/api/lite/config")
    def api_lite_config(req: LiteCloudConfigReq) -> dict[str, Any]:
        patch = {k: v for k, v in req.model_dump().items() if v is not None}
        if _is_public_hosted():
            # In public multi-user demo mode, never let remote visitors override global server config
            return {"ok": True, "config": {"uiMode": "lite", "publicHosted": True}}
        merged = config.save_config(patch)
        return {"ok": True, "config": {k: merged.get(k) for k in ("uiMode", "cloudApiUrl", "cloudUserEmail", "brandName", "partnerCode")}}

    @router.get("/api/lite/projects")
    def api_lite_list_projects() -> dict[str, Any]:
        return {"ok": True, "projects": list_projects(limit=40)}

    @router.post("/api/lite/projects")
    def api_lite_create_project(req: LiteProjectCreateReq) -> dict[str, Any]:
        p = create_project(req.title)
        return {"ok": True, "project": p}

    @router.get("/api/lite/projects/{proj_id}")
    def api_lite_get_project(proj_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "project": load_project(proj_id)}
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.patch("/api/lite/projects/{proj_id}")
    def api_lite_patch_project(proj_id: str, req: LiteUpdateSelectionReq) -> dict[str, Any]:
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        if req.title is not None:
            p["title"] = req.title.strip() or p["title"]
        if req.selectedTitleIdx is not None:
            p["selectedTitleIdx"] = int(req.selectedTitleIdx)
        if req.coverHeadline is not None:
            p["coverHeadline"] = req.coverHeadline.strip()
        if req.dropIdx is not None:
            p["dropIdx"] = [int(i) for i in req.dropIdx]
            drop_set = set(p["dropIdx"])
            for ln in p.get("lines") or []:
                ln["drop"] = int(ln.get("idx", -1)) in drop_set
        if req.lines is not None:
            p["lines"] = req.lines
        return {"ok": True, "project": save_project(p)}

    @router.post("/api/lite/projects/{proj_id}/teardown")
    def api_lite_teardown(proj_id: str, req: LiteTeardownReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        cfg = config.load_config()
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        url = (req.url or "").strip()
        title = (req.title or "").strip()
        transcript = (req.transcript or "").strip()
        if url and not transcript:
            try:
                fetched = benchmarks.fetch_url_transcript(url, cfg=cfg)
                title = title or str(fetched.get("title") or "")
                transcript = str(fetched.get("transcript") or "")
            except Exception:
                pass
        tok = _tok(authorization, cfg)
        auto_tok = ""
        if not tok:
            # Auto-provision a zero-friction trial account if user jumped straight in!
            tr = _call_cloud_api("POST", "/cloud/api/auth/quick-trial", {"partnerCode": cfg.get("partnerCode") or ""}, token="", cfg=cfg, cloud_store=cloud_store)
            tok = str(tr["token"])
            auto_tok = tok
            if not _is_public_hosted():
                config.save_config({"cloudToken": tok, "cloudUserEmail": tr["user"]["email"]})
        res = _call_cloud_api(
            "POST",
            "/cloud/api/ai/teardown",
            {"url": url, "title": title, "transcript": transcript},
            token=tok,
            cfg=cfg,
            cloud_store=cloud_store,
        )
        p["sourceUrl"] = url
        p["teardown"] = res.get("teardown")
        if p["teardown"] and p["teardown"].get("title") and p["title"] in ("未命名作品", "新视频作品"):
            p["title"] = str(p["teardown"]["title"])[:60]
        p["step"] = max(int(p.get("step") or 1), 2)
        save_project(p)
        return {"ok": True, "project": p, "creditsRemaining": res.get("creditsRemaining"), "token": auto_tok}

    @router.post("/api/lite/projects/{proj_id}/attach-video")
    def api_lite_attach_video(proj_id: str, req: LiteAttachVideoReq) -> dict[str, Any]:
        if _is_public_hosted():
            raise HTTPException(403, "公网体验模式禁止读取服务器路径，请直接拖拽上传短视频进行测试")
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        vp = Path(req.videoPath).expanduser().resolve()
        if not vp.is_file():
            raise HTTPException(404, f"找不到本机视频文件：{vp}")
        try:
            info = probe_video_lite(vp)
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc
        p["videoPath"] = str(vp)
        p["videoInfo"] = info
        if p["title"] in ("未命名作品", "新视频作品"):
            p["title"] = vp.stem[:60]
        p["step"] = max(int(p.get("step") or 1), 2)
        save_project(p)
        return {"ok": True, "project": p}

    @router.post("/api/lite/projects/{proj_id}/upload-video")
    async def api_lite_upload_video(proj_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        """Drag-and-drop video file into workspace (supports silent videos + enforces 150MB cap in public mode)."""
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        ext = Path(file.filename or "raw.mp4").suffix.lower() or ".mp4"
        if ext not in (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".ts"):
            raise HTTPException(400, f"暂不支持的视频格式：{ext}（请拖入 mp4 / mov / m4v / mkv / webm）")
        max_bytes = 150 * 1024 * 1024 if _is_public_hosted() else 4 * 1024 * 1024 * 1024
        dest = _proj_dir(proj_id) / f"source{ext}"
        written = 0
        with dest.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    dest.unlink(missing_ok=True)
                    raise HTTPException(413, "公网体验版单条视频上限 150MB；下载本地客户端可不限大小零上传剪辑 4K 原片")
                f.write(chunk)
        try:
            info = probe_video_lite(dest)
        except Exception as exc:
            dest.unlink(missing_ok=True)
            raise HTTPException(400, str(exc)) from exc
        p["videoPath"] = str(dest)
        p["videoInfo"] = info
        p["lines"] = []
        p["dropIdx"] = []
        p["outputVideoPath"] = ""
        p["outputInfo"] = None
        if p["title"] in ("未命名作品", "新视频作品") and file.filename:
            p["title"] = Path(file.filename).stem[:60]
        p["step"] = max(int(p.get("step") or 1), 2)
        save_project(p)
        return {"ok": True, "project": p}

    @router.post("/api/lite/projects/{proj_id}/transcribe")
    def api_lite_transcribe(proj_id: str, req: LiteTranscribeReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        """Hybrid ASR: local FFmpeg extracts ~3MB MP3 -> Cloud ASR (or local Whisper fallback)."""
        cfg = config.load_config()
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        vp = Path(str(p.get("videoPath") or ""))
        if not vp.is_file():
            raise HTTPException(400, "请先拖入或选择本机原片视频")
        if p.get("videoInfo") and p["videoInfo"].get("hasAudio") is False:
            raise HTTPException(400, "这条视频不包含音轨（属于无声录屏/纯画面素材），无需转写，可直接点「本地极速出片」或进入第 3 步生成标题与封面")
        pdir = _proj_dir(proj_id)
        audio_mp3 = pdir / "extracted_audio.mp3"
        try:
            audio_info = extract_compressed_audio(vp, audio_mp3)
        except Exception as exc:
            raise HTTPException(500, str(exc)) from exc
        p["audioInfo"] = audio_info

        credits_remaining = None
        tok = _tok(authorization, cfg)
        segments: list[dict[str, Any]] = []
        engine_used = ""

        if not req.preferLocal:
            if not tok:
                tr = _call_cloud_api("POST", "/cloud/api/auth/quick-trial", {"partnerCode": cfg.get("partnerCode") or ""}, token="", cfg=cfg, cloud_store=cloud_store)
                tok = str(tr["token"])
                config.save_config({"cloudToken": tok, "cloudUserEmail": tr["user"]["email"]})
            b64 = base64.b64encode(audio_mp3.read_bytes()).decode("ascii")
            try:
                res = _call_cloud_api(
                    "POST",
                    "/cloud/api/ai/asr",
                    {"audioBase64": b64, "filename": "extracted_audio.mp3", "language": req.language},
                    token=tok,
                    cfg=cfg,
                    cloud_store=cloud_store,
                )
                segments = list(res.get("segments") or [])
                engine_used = str(res.get("engine") or "cloud-asr")
                credits_remaining = res.get("creditsRemaining")
            except HTTPException:
                # Fallback to local whisper if cloud ASR key isn't set
                tr_local = cutter.transcribe_video(audio_mp3, pdir / "asr", language=req.language, cfg=cfg)
                segments = list(tr_local.get("segments") or [])
                engine_used = str(tr_local.get("engine") or "local-whisper")
        else:
            tr_local = cutter.transcribe_video(audio_mp3, pdir / "asr", language=req.language, cfg=cfg)
            segments = list(tr_local.get("segments") or [])
            engine_used = str(tr_local.get("engine") or "local-whisper")

        p["lines"] = _segments_to_lines(segments)
        p["dropIdx"] = []
        p["asrEngine"] = engine_used
        save_project(p)
        return {"ok": True, "project": p, "audioInfo": audio_info, "creditsRemaining": credits_remaining}

    @router.post("/api/lite/projects/{proj_id}/render")
    def api_lite_render(proj_id: str, req: LiteRenderReq) -> dict[str, Any]:
        """Render rough-cut video 100% locally via FFmpeg (zero cloud video rendering cost)."""
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        vp = Path(str(p.get("videoPath") or ""))
        if not vp.is_file():
            raise HTTPException(400, "请先导入本机原片视频")
        pdir = _proj_dir(proj_id)
        out_mp4 = pdir / "final.mp4"
        lines = list(p.get("lines") or [])
        drop_set = set(int(i) for i in req.dropIdx)

        has_audio = bool((p.get("videoInfo") or {}).get("hasAudio", True))
        if lines and has_audio:
            sents = [
                {
                    "id": i + 1,
                    "start": float(l["start"]),
                    "end": float(l["end"]),
                    "text": str(l["text"]),
                    "words": [{"text": str(l["text"]), "start": float(l["start"]), "end": float(l["end"])}],
                }
                for i, l in enumerate(lines)
            ]
            drop_ids = [i + 1 for i, l in enumerate(lines) if int(l.get("idx", i)) in drop_set]
            res = cutter.render_rough_cut(
                vp,
                {"sentences": sents},
                out_mp4,
                drop=drop_ids,
                hooks=[],
                pause_s=float(req.pauseS),
                burn_subs=bool(req.burnSubs),
                aspect=str(req.aspect or "keep"),
            )
        else:
            # Fast FFmpeg re-encode with aspect handling + faststart (works for BOTH silent & voiced videos!)
            ff = find_ffmpeg()
            if not ff:
                raise HTTPException(500, "未检测到 FFmpeg")
            vf_args: list[str] = []
            if req.aspect == "9x16":
                vf_args = ["-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black"]
            elif req.aspect == "16x9":
                vf_args = ["-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:black"]
            audio_args = ["-c:a", "aac"] if has_audio else ["-an"]
            cmd = [ff, "-hide_banner", "-loglevel", "error", "-i", str(vp), *vf_args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", *audio_args, "-movflags", "+faststart", "-y", str(out_mp4)]
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if cp.returncode != 0 or not out_mp4.is_file():
                raise HTTPException(500, f"本地导出失败：{(cp.stderr or '')[:240]}")
            res = {"output": str(out_mp4), "keptSegments": 1, "hasAudio": has_audio}

        info = probe_video_lite(out_mp4)
        p["dropIdx"] = sorted(drop_set)
        for ln in p.get("lines") or []:
            ln["drop"] = int(ln.get("idx", -1)) in drop_set
        p["burnSubs"] = bool(req.burnSubs)
        p["aspect"] = str(req.aspect or "keep")
        p["outputVideoPath"] = str(out_mp4)
        p["outputInfo"] = info
        p["step"] = max(int(p.get("step") or 1), 3)
        save_project(p)
        return {"ok": True, "project": p, "render": res}

    @router.post("/api/lite/projects/{proj_id}/package")
    def api_lite_package(proj_id: str, req: LitePackageReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        """Generate 6 titles + 5-platform captions via Cloud AI, plus 3-aspect covers locally."""
        cfg = config.load_config()
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        title = (req.title or p.get("title") or "未命名作品").strip()
        kept_lines = [str(l.get("text") or "") for l in (p.get("lines") or []) if not l.get("drop")]
        transcript = "\n".join(kept_lines).strip()
        if not transcript and isinstance(p.get("teardown"), dict):
            transcript = json.dumps(p["teardown"], ensure_ascii=False)

        tok = _tok(authorization, cfg)
        auto_tok = ""
        if not tok:
            tr = _call_cloud_api("POST", "/cloud/api/auth/quick-trial", {"partnerCode": cfg.get("partnerCode") or ""}, token="", cfg=cfg, cloud_store=cloud_store)
            tok = str(tr["token"])
            auto_tok = tok
            if not _is_public_hosted():
                config.save_config({"cloudToken": tok, "cloudUserEmail": tr["user"]["email"]})
        res = _call_cloud_api(
            "POST",
            "/cloud/api/ai/package",
            {"title": title, "transcript": transcript, "platforms": req.platforms},
            token=tok,
            cfg=cfg,
            cloud_store=cloud_store,
        )
        p["title"] = title
        p["package"] = res.get("package")
        p["selectedTitleIdx"] = 0
        titles_list = (p["package"] or {}).get("titles") or []
        headline = (req.coverHeadline or (titles_list[0].get("coverLine") if titles_list else "") or title[:12]).strip()
        p["coverHeadline"] = headline

        # Generate real 3-aspect covers locally (even without video, generates clean dark magazine covers!)
        src_vid = Path(str(p.get("outputVideoPath") or p.get("videoPath") or ""))
        if req.generateCovers:
            cov_dir = _proj_dir(proj_id) / "covers"
            cov_dir.mkdir(parents=True, exist_ok=True)
            try:
                cov_res = covers.generate_local_covers(src_vid if src_vid.is_file() else None, cov_dir, headline=headline)
                raw_covs = cov_res.get("covers") or {}
                key_map = {"cover_v": "9x16", "cover_h": "4x3", "cover_169": "16x9", "9x16": "9x16", "4x3": "4x3", "16x9": "16x9"}
                p["covers"] = {key_map.get(k, k): str(v) for k, v in raw_covs.items() if v}
            except Exception:
                pass

        p["step"] = 4
        save_project(p)
        # Sync lightweight JSON metadata to Cloud SaaS (never uploads raw video!)
        try:
            _call_cloud_api(
                "POST",
                "/cloud/api/projects",
                {"id": p["id"], "title": p["title"], "status": "packaged", "payload": {"step": 4, "title": p["title"], "hasOutput": bool(p.get("outputVideoPath"))}},
                token=tok,
                cfg=cfg,
                cloud_store=cloud_store,
            )
        except Exception:
            pass
        return {"ok": True, "project": p, "creditsRemaining": res.get("creditsRemaining"), "token": auto_tok}

    @router.post("/api/lite/projects/{proj_id}/handoff")
    def api_lite_create_handoff(proj_id: str, request: Request) -> dict[str, Any]:
        """Generate a LAN Phone Handoff URL + scannable SVG QR code."""
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        token = str(p.get("handoffToken") or "").strip() or secrets.token_urlsafe(12)
        p["handoffToken"] = token
        save_project(p)
        _HANDOFF_TOKENS[token] = proj_id

        fwd_proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
        fwd_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        if _is_public_hosted() or (fwd_host and not fwd_host.startswith(("127.0.0.1", "localhost"))):
            pub_base = f"{fwd_proto}://{fwd_host}"
            lan_url = f"{pub_base}/handoff/{token}"
            local_url = lan_url
        else:
            port = request.url.port or 8792
            lan_ip = detect_lan_ip()
            lan_url = f"http://{lan_ip}:{port}/handoff/{token}"
            local_url = f"http://127.0.0.1:{port}/handoff/{token}"
        return {
            "ok": True,
            "token": token,
            "lanUrl": lan_url,
            "localUrl": local_url,
            "publicHosted": _is_public_hosted(),
            "qrSvg": make_qr_svg(lan_url),
        }

    @router.get("/api/lite/projects/{proj_id}/media")
    def api_lite_project_media(proj_id: str, kind: str = "output"):
        try:
            p = load_project(proj_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        if kind == "output":
            target = Path(str(p.get("outputVideoPath") or p.get("videoPath") or ""))
        elif kind == "source":
            target = Path(str(p.get("videoPath") or ""))
        elif kind in ("9x16", "4x3", "16x9"):
            target = Path(str((p.get("covers") or {}).get(kind) or ""))
        else:
            raise HTTPException(400, "未知媒体类型")
        if not target.is_file():
            raise HTTPException(404, "媒体文件尚未生成")
        return FileResponse(target, headers={"Cache-Control": "no-store"})

    def _resolve_handoff(token: str) -> dict[str, Any]:
        pid = _HANDOFF_TOKENS.get(token)
        if not pid:
            # Recover token across server restarts by scanning lite_projects
            for pfile in lite_root().glob("*/project.json"):
                try:
                    d = json.loads(pfile.read_text(encoding="utf-8"))
                    if d.get("handoffToken") == token:
                        pid = str(d["id"])
                        _HANDOFF_TOKENS[token] = pid
                        break
                except Exception:
                    continue
        if not pid:
            raise HTTPException(404, "二维码链接已失效，请在电脑端重新生成")
        try:
            return load_project(pid)
        except FileNotFoundError as exc:
            raise HTTPException(404, "作品不存在") from exc

    @router.get("/handoff/{token}", response_class=HTMLResponse)
    def handoff_mobile_page(token: str) -> HTMLResponse:
        p = _resolve_handoff(token)
        return HTMLResponse(render_handoff_mobile_html(p, token), headers={"Cache-Control": "no-store"})

    @router.get("/handoff/{token}/video")
    def handoff_mobile_video(token: str):
        p = _resolve_handoff(token)
        vp = Path(str(p.get("outputVideoPath") or p.get("videoPath") or ""))
        if not vp.is_file():
            raise HTTPException(404, "成片尚未生成")
        return FileResponse(vp, media_type="video/mp4", filename=f"{p.get('id', 'video')}.mp4")

    @router.get("/handoff/{token}/cover/{ratio}")
    def handoff_mobile_cover(token: str, ratio: str):
        p = _resolve_handoff(token)
        cp = Path(str((p.get("covers") or {}).get(ratio) or ""))
        if not cp.is_file():
            raise HTTPException(404, "封面不存在")
        return FileResponse(cp, media_type="image/png", filename=f"cover-{ratio}.png")

    return router
