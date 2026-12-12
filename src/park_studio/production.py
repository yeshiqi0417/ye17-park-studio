"""Shared media output and packaging for interactive cuts, Autopilot and MCP."""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

from . import covers, cutter, db, platforms, projects, publisher

# Avoid reserving two episodes for the same job in parallel request handlers.
_reserve_lock = threading.Lock()
_MEDIA_NAME = "视频（抖音、视频号、小红书、B站、YouTube）.mp4"


def plan_for(source: Path, cfg: dict, log: Callable | None = None) -> dict:
    transcript = cutter.transcribe_video(source, cfg=cfg, log=log)
    # The ASR engine returns segments. Imported transcripts may already be plans.
    return transcript if transcript.get("sentences") else cutter.build_plan_from_transcript(transcript)


def check_output(output: Path, source: Path) -> dict:
    if not output.is_file() or output.stat().st_size == 0:
        raise ValueError("成片文件不存在或为空，请重新渲染。")
    if output.resolve() == source.resolve() or (source.is_file() and output.samefile(source)):
        raise ValueError("不能用原片代替成片，请渲染或选择已导出的成片。")
    try:
        info = cutter.probe_video(output)
    except Exception as exc:
        raise ValueError(f"成片验证失败：{exc}") from exc
    duration = float(info.get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0 or min(info["width"], info["height"]) <= 0:
        raise ValueError("成片时长或画面尺寸无效，请重新导出。")
    return info


def reserve(conn: sqlite3.Connection, title: str, *, key: str = "", description: str = "") -> int:
    """Reserve a publishing slot without ever putting raw footage in video_path."""
    with _reserve_lock:
        if key:
            row = conn.execute("SELECT id FROM publish_episodes WHERE campaign=?", (key,)).fetchone()
            if row:
                return int(row["id"])
        ts = db.now_iso()
        num = int(conn.execute("SELECT COALESCE(MAX(episode),40)+1 FROM publish_episodes").fetchone()[0])
        pj = {
            "episode": num,
            "title": title,
            "description": description,
            "tags": [],
            "platforms": {},
            "productionState": "editing",
        }
        cur = conn.execute(
            """INSERT INTO publish_episodes(episode,nick,title,campaign,publish_json,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?)""",
            (num, title[:24], title, key or f"ep{num}", json.dumps(pj, ensure_ascii=False), ts, ts),
        )
        ep_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO publish_tasks(episode_id,platform,detail,updated_at) VALUES (?,?,?,?)",
            [(ep_id, pid, "待完成制作", ts) for pid in platforms.PLAT_ORDER],
        )
        conn.commit()
        return ep_id


def state(conn: sqlite3.Connection, ep_id: int, status: str, error: str = "") -> None:
    if status == "ready":
        ep = publisher.get_episode(conn, ep_id)
        publisher.pack_episode(
            conn,
            ep_id,
            publish_json={
                **ep["publishJson"],
                "productionState": "ready",
                "productionError": "",
            },
        )
        return
    conn.execute(
        """UPDATE publish_episodes SET publish_json=json_set(publish_json,
           '$.productionState', ?, '$.productionError', ?), updated_at=? WHERE id=?""",
        (status, error[:320], db.now_iso(), ep_id),
    )
    conn.commit()


def ensure_editable(conn: sqlite3.Connection, ep_id: int) -> dict:
    ep = publisher.get_episode(conn, ep_id)
    if not ep:
        raise ValueError("当前发布期次已移除，请重新导入。")
    if (
        ep.get("archived")
        or conn.execute(
            "SELECT 1 FROM publish_tasks WHERE episode_id=? AND state IN ('published','posted','done','verified','uncertain','submitting','scheduled')",
            (ep_id,),
        ).fetchone()
    ):
        raise ValueError("这一期已发布或归档，要制作新版请新建一期。")
    return ep


def _fingerprint(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def render(
    conn: sqlite3.Connection,
    *,
    source: Path,
    plan: dict,
    title: str,
    drop: list[int],
    hooks: list[int],
    pause_s: float,
    burn_subs: bool,
    aspect: str,
    cfg: dict,
    episode_id: int | None = None,
    log: Callable | None = None,
    package_next: bool = True,
) -> dict:
    """Re-use only an intact output for the exact same source, plan and edit decisions."""
    if not plan.get("sentences"):
        raise ValueError("尚无带时间戳的剪辑计划，请先转写或导入字幕。")
    source = source.expanduser().resolve()
    st = source.stat()
    origin = [str(source), st.st_size, st.st_mtime_ns]
    aspect = "16x9" if aspect in ("16:9", "16x9") else "keep"
    opts = dict(drop=drop, hooks=hooks, pause_s=pause_s, burn_subs=burn_subs, aspect=aspect)
    signature = _fingerprint([origin, plan["sentences"], opts])
    ep_id = episode_id or reserve(conn, title, key="render-" + _fingerprint([origin, title])[:32])
    ep = ensure_editable(conn, ep_id)
    pj = ep["publishJson"]
    if pj.get("renderKey") == signature and pj.get("folder"):
        existing = Path(ep["videoPath"])
        try:
            info = check_output(existing, source)
        except ValueError:
            pass  # The stored file disappeared or is damaged. Rebuild it.
        else:
            if log:
                log("同一版剪辑已校验通过，复用成片。")
            return {
                **info,
                "seconds": info["duration"],
                "file": str(existing),
                "videoPath": str(existing),
                "folder": pj["folder"],
                "publishEpisode": ep,
                "reused": True,
            }

    state(conn, ep_id, "editing")
    try:
        # Include the episode number before the truncation point. Never overwrite a
        # previous day's identically named project, or share a scratch output.
        folder = projects.scaffold_episode_dir(f"EP{ep['episode']}_{title}", cfg=cfg)
        dest = folder / "final" / "上传" / _MEDIA_NAME
        if dest.resolve() == source or (dest.exists() and dest.samefile(source)):
            raise ValueError("目标路径与原片重合，请更换工程目录。")
        with tempfile.TemporaryDirectory(dir=folder / "analysis") as scratch:
            draft = Path(scratch) / "render.mp4"
            result = cutter.render_rough_cut(source, plan, draft, log=log, **opts)
            measured = check_output(draft, source)
            planned = (result.get("summary") or {}).get("out_duration")
            if planned and abs(measured["duration"] - planned) > max(0.5, planned * 0.02):
                raise ValueError("成片时长与剪辑计划不符。")
            if (source.stat().st_size, source.stat().st_mtime_ns) != tuple(origin[1:]):
                raise ValueError("渲染期间原片已变化，请重新转写。")
            ensure_editable(conn, ep_id)
            os.replace(draft, dest)
        removed = set(drop)
        tr = "\n".join(ln["text"] for ln in plan["lines"] if ln["i"] not in removed)
        current = publisher.get_episode(conn, ep_id)["publishJson"]
        saved = publisher.pack_episode(
            conn,
            ep_id,
            video_path=str(dest),
            cover_v_path="",
            cover_h_path="",
            publish_json={
                **current,
                "folder": str(folder),
                "title": title,
                "transcript": tr[:6000],
                "description": current.get("description") or tr[:800] or title,
                "renderKey": signature,
                "renderOptions": opts,
                "productionError": "",
                "cover_169_path": "",
                "productionState": "packaging" if package_next else "rendered",
            },
        )
        return {
            **result,
            "file": str(dest),
            "name": dest.name,
            "videoPath": str(dest),
            "folder": str(folder),
            "publishEpisode": saved["episode"],
        }
    except Exception as exc:
        state(conn, ep_id, "failed", str(exc))
        raise ValueError(f"EP{ep['episode']} 渲染失败：{exc}") from exc


def package(
    conn: sqlite3.Connection,
    ep_id: int,
    *,
    headline: str,
    generate_covers: bool,
    localize_copy: bool,
    cfg: dict,
) -> tuple[dict, dict]:
    ep = ensure_editable(conn, ep_id)
    state(conn, ep_id, "packaging")
    cov, loc = {}, {}
    stage = "封面"
    try:
        if generate_covers:
            cov = covers.generate_episode_covers(conn, ep_id, mode="local", headline=headline, cfg=cfg)
            if not cov.get("ok"):
                raise ValueError(cov.get("error") or "生成失败")
            files = cov.get("covers") or {}
            for key in ("cover_v", "cover_h", "cover_169"):
                path = Path(files.get(key) or "")
                if not path.is_file() or not path.stat().st_size:
                    raise ValueError(f"缺少 {key} 文件")
        if localize_copy:
            stage = "平台文案"
            enabled = [k for k, v in platforms.get_platform_status_map(conn).items() if not v["disabled"]]
            loc = publisher.localize_episode_copy(conn, ep_id, cfg=cfg)
            if not loc.get("ok") or not loc.get("localized"):
                raise ValueError(loc.get("error") or "没有生成文案")
            by_platform = loc.get("platforms") or {}
            missing = [pid for pid in enabled if not (by_platform.get(pid) or {}).get("description")]
            if missing or int(loc["localized"]) < len(enabled):
                raise ValueError(
                    f"仅完成 {loc['localized']}/{len(enabled)} 个平台，请补齐 {'、'.join(missing)}"
                )
        state(conn, ep_id, "ready")
        return cov, loc
    except Exception as exc:
        msg = f"EP{ep['episode']} {stage}未完成：{exc}"
        state(conn, ep_id, "failed", msg)
        raise ValueError(msg) from exc
