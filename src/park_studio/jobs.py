"""App-scoped persistent local work queue. Never replays a publish action."""

from contextvars import ContextVar
import json
import os
from pathlib import Path
import threading
import time
import uuid
from . import db

_replay = ContextVar("replay_job", default=None)
_AUTO = {"transcribe", "ai_plan", "proofread", "render_rough", "autopilot", "collect"}


def identity(path):
    if not path:
        return None
    p = Path(path).expanduser()
    try:
        st = p.stat()
        return [str(p.resolve()), st.st_size, st.st_mtime_ns]
    except OSError:
        return [str(p), None, None]


class Queue:
    def __init__(self, path):
        self.path = path
        self.conn = db.connect(path)
        self.lock = threading.RLock()
        self.media = threading.Lock()
        self.handlers = {}
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS durable_jobs (
          id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
          state TEXT NOT NULL, payload TEXT NOT NULL, logs TEXT NOT NULL, error TEXT DEFAULT '',
          result TEXT, started REAL NOT NULL, finished REAL DEFAULT 0, attempts INTEGER NOT NULL,
          owner INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS jobs_state ON durable_jobs(state,started);
        """)

    def _write(self, sql, params):
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur.rowcount

    def start(self, kind, title, fn, *, cut_id=None, request=None, source=None, extra=None):
        req = request.model_dump(exclude_unset=True) if request is not None else (extra or {})
        path = str(req.get("video_path") or source or "")
        payload = json.dumps(
            dict(cut_id=cut_id, request=req, path=path, identity=identity(path)), sort_keys=True
        )
        jid = _replay.get()
        with self.lock:
            if jid is None:
                old = self.conn.execute(
                    "SELECT id FROM durable_jobs WHERE kind=? AND state='running' AND payload=?",
                    (kind, payload),
                ).fetchone()
                if old:
                    return self.get(old[0])
                jid = uuid.uuid4().hex[:16]
                self._write(
                    "INSERT INTO durable_jobs(id,kind,title,state,payload,logs,started,attempts,owner) VALUES(?,?,?,'running',?,'[]',?,1,?)",
                    (jid, kind, title, payload, time.time(), os.getpid()),
                )
            else:
                self._write(
                    "UPDATE durable_jobs SET state='running',error='',finished=0,attempts=attempts+1,owner=? WHERE id=?",
                    (os.getpid(), jid),
                )

        def log(msg):
            with self.lock:
                prev = self.conn.execute("SELECT logs FROM durable_jobs WHERE id=?", (jid,)).fetchone()
                lines = json.loads(prev[0])[-99:] + [time.strftime("[%H:%M:%S] ") + str(msg)[:1200]]
                self._write(
                    "UPDATE durable_jobs SET logs=? WHERE id=?", (json.dumps(lines, ensure_ascii=False), jid)
                )

        def run():
            try:
                log("进入队列 · " + title)
                with self.media if kind != "collect" else threading.Lock():
                    if path and identity(path) != json.loads(payload)["identity"]:
                        raise ValueError("原片改变，请检查后重新选择")
                    result = fn(log)
                if isinstance(result, dict) and result.get("ok") is False:
                    raise ValueError(result.get("error") or "任务没有完成，请检查各项结果")
                self._write(
                    "UPDATE durable_jobs SET state='done',finished=?,result=? WHERE id=?",
                    (time.time(), json.dumps(result, ensure_ascii=False, default=str), jid),
                )
            except Exception as exc:
                log("失败 · " + str(exc))
                self._fail(jid, exc)

        threading.Thread(target=run, name="studio-" + kind, daemon=True).start()
        return self.get(jid)

    def _fail(self, jid, exc):
        self._write(
            "UPDATE durable_jobs SET state='failed',finished=?,error=? WHERE id=?",
            (time.time(), str(exc)[:1200], jid),
        )

    def get(self, jid, *, summary=False):
        r = self.conn.execute("SELECT * FROM durable_jobs WHERE id=?", (jid,)).fetchone()
        if not r:
            return None
        job = dict(
            id=jid,
            title=r["title"],
            kind=r["kind"],
            state=r["state"],
            startedAt=r["started"],
            finishedAt=r["finished"],
            error=r["error"],
            attempts=r["attempts"],
        )
        if job["kind"] == "collect" and r["result"]:
            job["partial"] = bool(json.loads(r["result"]).get("failed"))
        if not summary:
            job.update(logs=json.loads(r["logs"]), result=json.loads(r["result"] or "null"))
        return job

    def recent(self):
        return [
            self.get(r[0], summary=True)
            for r in self.conn.execute(
                "SELECT id FROM durable_jobs ORDER BY state='running' DESC,started DESC LIMIT 24"
            )
        ]

    def retry(self, jid):
        with self.lock:
            r = self.conn.execute("SELECT * FROM durable_jobs WHERE id=?", (jid,)).fetchone()
            if not r or r["state"] != "failed" or r["kind"] not in self.handlers:
                raise ValueError("任务不可重试")
            p = json.loads(r["payload"])
            if p["identity"] and p["identity"] != identity(p["path"]):
                raise ValueError("原片已移动或修改，请重新导入")
            if p["cut_id"]:
                current = self.conn.execute(
                    "SELECT source_file FROM cut_projects WHERE id=?", (p["cut_id"],)
                ).fetchone()
                if not current or (current[0] and p["identity"] and identity(current[0]) != p["identity"]):
                    raise ValueError("剪辑工程已切换，不能覆盖新的原片")
            token = _replay.set(jid)
            try:
                return self.handlers[r["kind"]](p["cut_id"], p["request"])["job"]
            except Exception as exc:
                self._fail(jid, exc)
                raise ValueError(str(exc)) from exc
            finally:
                _replay.reset(token)

    def recover(self):
        for r in self.conn.execute(
            "SELECT id,kind,owner,attempts FROM durable_jobs WHERE state='running'"
        ).fetchall():
            try:
                os.kill(r["owner"], 0)
            except ProcessLookupError:
                pass
            else:
                continue
            self._fail(r["id"], "服务中断。确认原片与项目后可重试。")
            if r["kind"] in _AUTO and r["attempts"] < 3:
                try:
                    self.retry(r["id"])
                except ValueError:
                    pass
