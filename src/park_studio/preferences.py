"""Explicit choices override defaults. Learn only after two independent projects agree."""

import json
from . import db

OPTIONS = {
    "pause_s": [0.3, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5, 2.0],
    "aspect": ["keep", "16x9"],
    "motion_level": ["light", "medium", "heavy"],
    "burn_subs": [True, False],
}


def ensure_schema(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS edit_choices(
      id INTEGER PRIMARY KEY, asset TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
      updated TEXT NOT NULL, UNIQUE(asset,field));
    CREATE TABLE IF NOT EXISTS voice_choices(
      id INTEGER PRIMARY KEY, episode_id INTEGER UNIQUE, length INTEGER NOT NULL,
      question INTEGER NOT NULL, updated TEXT NOT NULL);
    """)


def observe(conn, asset, choices, *, manual=False):
    if not asset:
        return
    ensure_schema_if_needed(conn)
    rows = []
    for key, value in choices.items():
        if value is None or value == "":
            continue
        if key not in OPTIONS:
            raise ValueError("未知偏好")
        if key == "pause_s":
            if type(value) not in (int, float) or not 0 <= value <= 5:
                raise ValueError("停顿需在 0 到 5 秒之间")
        elif value not in OPTIONS[key] or type(value) is not type(OPTIONS[key][0]):
            raise ValueError("剪辑选项无效")
        rows.append(("@manual" if manual else str(asset), key, json.dumps(value), db.now_iso()))
    if rows:
        conn.executemany(
            "INSERT OR REPLACE INTO edit_choices(asset,field,value,updated) VALUES(?,?,?,?)", rows
        )
        conn.commit()


def ensure_schema_if_needed(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='edit_choices'").fetchone():
        ensure_schema(conn)


def snapshot(conn):
    ensure_schema_if_needed(conn)
    result, source, examples = {}, {}, {}
    for key in OPTIONS:
        override = conn.execute(
            "SELECT value FROM edit_choices WHERE field=? AND asset='@manual'", (key,)
        ).fetchone()
        recent = [
            json.loads(r[0])
            for r in conn.execute(
                "SELECT value FROM edit_choices WHERE field=? AND asset!='@manual' ORDER BY id DESC LIMIT 2",
                (key,),
            )
        ]
        if recent:
            examples[key] = recent
        if override:
            result[key] = json.loads(override[0])
            source[key] = "manual"
        elif len(recent) == 2 and recent[0] == recent[1]:
            result[key] = recent[0]
            source[key] = "learned"
    return dict(values=result, source=source, examples=examples, options=OPTIONS, voice=voice(conn))


def effective(conn):
    return snapshot(conn)["values"]


def record_title(conn, episode_id, title):
    """Keep style statistics only. Do not feed old titles or user data to a model."""
    ensure_schema_if_needed(conn)
    text = title.strip()
    if not text:
        return
    conn.execute(
        "INSERT OR REPLACE INTO voice_choices(episode_id,length,question,updated) VALUES(?,?,?,?)",
        (episode_id, len(text), int(text.endswith(("？", "?"))), db.now_iso()),
    )
    conn.commit()


def voice(conn):
    ensure_schema_if_needed(conn)
    rows = conn.execute("SELECT length,question FROM voice_choices ORDER BY id DESC LIMIT 6").fetchall()
    if len(rows) < 3:
        return ""
    n = len(rows)
    mid = sorted(x[0] for x in rows)[n // 2]
    question = sum(r[1] for r in rows)
    tendency = "，偏好问句" if question / n >= 0.75 else ("，偏好陈述句" if question / n <= 0.25 else "")
    return f"最近 {n} 次不同作品的标题选择中，长度中位数为 {mid} 字{tendency}。在平台限制内尽量沿用这种节奏。"
