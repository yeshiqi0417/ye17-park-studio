"""Park Studio Cloud SaaS Server (Auth, Credits, White-Label, Cloud ASR/AI Proxy, Metadata Sync).

Architecture: "Cloud SaaS + Local Client" (Beav-grade hybrid model)
- Cloud owns: user accounts, partner referral & revenue attribution, credit metering,
  white-label branding, lightweight JSON project sync, and Cloud AI/ASR APIs (so normal
  users NEVER have to install Python, Whisper, Codex, Claude Code, or buy API keys).
- Local Client owns: heavy raw video files (2GB+ 4K stays 100% local), FFmpeg 3MB MP3
  audio extraction, text-based rough-cut & subtitle rendering (¥0 cloud GPU bill!),
  and LAN QR Phone Handoff.

Can run standalone (`park-studio cloud --host 0.0.0.0 --port 8793`) OR mounted under
`/cloud` inside the local Park Studio server for instant local end-to-end demo & testing.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import ai, config, cutter

CREDIT_COSTS: dict[str, int] = {
    "teardown": 5,
    "asr": 5,
    "package": 3,
    "cover": 5,
}

DEFAULT_PLANS: list[dict[str, Any]] = [
    {
        "id": "free",
        "name": "免费体验版",
        "priceRmb": 0,
        "billing": "免费",
        "credits": 100,
        "highlights": ["注册即送 100 云端 AI 点数", "本地 FFmpeg 无限次极速粗剪", "支持手机扫码一键带走成片"],
    },
    {
        "id": "lifetime",
        "name": "个人买断版",
        "priceRmb": 238,
        "billing": "一次性买断",
        "credits": 600,
        "highlights": ["含 600 云端 AI 点数 + 后续充值 6 折", "无限项目空间 & 支持接入自有 API", "Mac + Windows 双端永久更新"],
    },
    {
        "id": "team",
        "name": "团队协作版",
        "priceRmb": 599,
        "billing": "/ 年（3 席位）",
        "credits": 2500,
        "highlights": ["3 个创作者席位共享对标与成片包", "白标品牌定制 & 专属客服支持", "企业私有化部署优先通道"],
    },
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _cloud_db_path() -> Path:
    env = os.environ.get("PARK_STUDIO_CLOUD_DB", "").strip()
    if env:
        p = Path(env).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    return config.data_dir() / "cloud.db"


def _hash_password(password: str, salt: str | None = None) -> str:
    s = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 120_000)
    return f"{s}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    if "$" not in stored:
        return False
    s, expected = stored.split("$", 1)
    actual = _hash_password(password, salt=s).split("$", 1)[1]
    return hmac.compare_digest(actual, expected)


class CloudStore:
    """Thread-safe SQLite store for Cloud SaaS users, credits, partners, and synced metadata."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.path = db_path or _cloud_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS cloud_partners (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    brand_name TEXT NOT NULL DEFAULT '',
                    brand_tagline TEXT NOT NULL DEFAULT '',
                    split_pct INTEGER NOT NULL DEFAULT 50,
                    bonus_credits INTEGER NOT NULL DEFAULT 50,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cloud_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL,
                    plan TEXT NOT NULL DEFAULT 'free',
                    credits INTEGER NOT NULL DEFAULT 100,
                    partner_code TEXT NOT NULL DEFAULT '',
                    api_token TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    last_login_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cloud_credits_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    delta INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cloud_projects (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_cloud_proj_user ON cloud_projects(user_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_cloud_ledger_user ON cloud_credits_ledger(user_id, id DESC);
                """
            )
            # Ensure a default partner code exists for clean demos
            self._conn.execute(
                """
                INSERT OR IGNORE INTO cloud_partners(code, name, brand_name, brand_tagline, split_pct, bonus_credits, created_at)
                VALUES ('PARK', 'Park Official', 'Park Studio Lite', '云端 AI + 本地极速剪辑 · 3 分钟出成片', 50, 50, ?)
                """,
                (_now_iso(),),
            )
            self._conn.commit()

    def get_partner(self, code: str) -> dict[str, Any] | None:
        c = (code or "").strip().upper()
        if not c:
            return None
        with self._lock:
            row = self._conn.execute("SELECT * FROM cloud_partners WHERE code=?", (c,)).fetchone()
            return dict(row) if row else None

    def upsert_partner(
        self,
        *,
        code: str,
        name: str,
        brand_name: str = "",
        brand_tagline: str = "",
        split_pct: int = 50,
        bonus_credits: int = 50,
    ) -> dict[str, Any]:
        c = re.sub(r"[^A-Z0-9_-]", "", (code or "").strip().upper())
        if not c:
            raise ValueError("合伙人邀请码不能为空（仅支持字母/数字）")
        now = _now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO cloud_partners(code, name, brand_name, brand_tagline, split_pct, bonus_credits, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    name=excluded.name,
                    brand_name=excluded.brand_name,
                    brand_tagline=excluded.brand_tagline,
                    split_pct=excluded.split_pct,
                    bonus_credits=excluded.bonus_credits
                """,
                (c, name.strip() or c, brand_name.strip(), brand_tagline.strip(), max(0, min(90, int(split_pct))), max(0, int(bonus_credits)), now),
            )
            self._conn.commit()
            return self.get_partner(c) or {}

    def register_user(
        self,
        *,
        email: str,
        password: str,
        display_name: str = "",
        partner_code: str = "",
    ) -> dict[str, Any]:
        em = (email or "").strip().lower()
        if not em or "@" not in em:
            raise ValueError("请输入有效邮箱地址")
        if len(password or "") < 6:
            raise ValueError("密码至少 6 位")
        pcode = (partner_code or "").strip().upper()
        partner = self.get_partner(pcode) if pcode else None
        starter = 100 + (int(partner["bonus_credits"]) if partner else 0)
        token = f"psk_{secrets.token_urlsafe(28)}"
        now = _now_iso()
        with self._lock:
            exists = self._conn.execute("SELECT id FROM cloud_users WHERE email=?", (em,)).fetchone()
            if exists:
                raise ValueError("该邮箱已注册，请直接登录")
            cur = self._conn.execute(
                """
                INSERT INTO cloud_users(email, display_name, password_hash, plan, credits, partner_code, api_token, created_at, last_login_at)
                VALUES (?, ?, ?, 'free', ?, ?, ?, ?, ?)
                """,
                (em, (display_name or em.split("@")[0]).strip(), _hash_password(password), starter, partner["code"] if partner else "", token, now, now),
            )
            uid = int(cur.lastrowid)
            self._conn.execute(
                "INSERT INTO cloud_credits_ledger(user_id, delta, action, meta_json, created_at) VALUES (?, ?, 'signup_bonus', ?, ?)",
                (uid, starter, json.dumps({"partnerCode": partner["code"] if partner else ""}, ensure_ascii=False), now),
            )
            self._conn.commit()
            return self.get_user_by_id(uid)  # type: ignore[return-value]

    def login_user(self, *, email: str, password: str) -> dict[str, Any]:
        em = (email or "").strip().lower()
        with self._lock:
            row = self._conn.execute("SELECT * FROM cloud_users WHERE email=?", (em,)).fetchone()
            if not row or not _verify_password(password or "", str(row["password_hash"])):
                raise ValueError("邮箱或密码错误")
            now = _now_iso()
            self._conn.execute("UPDATE cloud_users SET last_login_at=? WHERE id=?", (now, row["id"]))
            self._conn.commit()
            return self.get_user_by_id(int(row["id"]))  # type: ignore[return-value]

    def quick_trial(self, *, display_name: str = "创作者", partner_code: str = "") -> dict[str, Any]:
        """Zero-friction 1-click trial account so normal users start editing in 3 seconds."""
        rnd = secrets.token_hex(4)
        return self.register_user(
            email=f"trial-{rnd}@parkstudio.local",
            password=secrets.token_urlsafe(12),
            display_name=(display_name or "体验创作者").strip(),
            partner_code=partner_code,
        )

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, email, display_name, plan, credits, partner_code, api_token, created_at, last_login_at FROM cloud_users WHERE id=?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_token(self, token: str) -> dict[str, Any] | None:
        tok = (token or "").strip()
        if tok.lower().startswith("bearer "):
            tok = tok[7:].strip()
        if not tok:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT id, email, display_name, plan, credits, partner_code, api_token, created_at, last_login_at FROM cloud_users WHERE api_token=?",
                (tok,),
            ).fetchone()
            return dict(row) if row else None

    def charge_credits(self, user_id: int, action: str, cost: int | None = None, meta: dict[str, Any] | None = None) -> int:
        amount = int(CREDIT_COSTS.get(action, 1) if cost is None else cost)
        with self._lock:
            row = self._conn.execute("SELECT credits, plan FROM cloud_users WHERE id=?", (user_id,)).fetchone()
            if not row:
                raise KeyError("用户不存在")
            # Lifetime & team users get 40% discount on official cloud AI credits (Beav-parity)
            if str(row["plan"]) in ("lifetime", "team") and amount > 1:
                amount = max(1, int(round(amount * 0.6)))
            cur_credits = int(row["credits"])
            if cur_credits < amount:
                raise PermissionError(f"云端 AI 点数不足（需要 {amount} 点，剩余 {cur_credits} 点）")
            nxt = cur_credits - amount
            self._conn.execute("UPDATE cloud_users SET credits=? WHERE id=?", (nxt, user_id))
            self._conn.execute(
                "INSERT INTO cloud_credits_ledger(user_id, delta, action, meta_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, -amount, action, json.dumps(meta or {}, ensure_ascii=False), _now_iso()),
            )
            self._conn.commit()
            return nxt

    def upgrade_plan(self, user_id: int, plan: str, add_credits: int = 0) -> dict[str, Any]:
        plan_map = {p["id"]: p for p in DEFAULT_PLANS}
        if plan not in plan_map:
            raise ValueError(f"未知套餐：{plan}")
        bonus = int(add_credits or plan_map[plan]["credits"])
        now = _now_iso()
        with self._lock:
            self._conn.execute("UPDATE cloud_users SET plan=?, credits=credits+? WHERE id=?", (plan, bonus, user_id))
            self._conn.execute(
                "INSERT INTO cloud_credits_ledger(user_id, delta, action, meta_json, created_at) VALUES (?, ?, 'license_upgrade', ?, ?)",
                (user_id, bonus, json.dumps({"plan": plan, "priceRmb": plan_map[plan]["priceRmb"]}, ensure_ascii=False), now),
            )
            self._conn.commit()
            return self.get_user_by_id(user_id)  # type: ignore[return-value]

    def list_ledger(self, user_id: int, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, delta, action, meta_json, created_at FROM cloud_credits_ledger WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, max(1, min(100, int(limit)))),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["meta"] = json.loads(d.pop("meta_json") or "{}")
                except Exception:
                    d["meta"] = {}
                out.append(d)
            return out

    def upsert_project(self, user_id: int, proj_id: str, title: str, status: str, payload: dict[str, Any]) -> dict[str, Any]:
        pid = (proj_id or "").strip() or f"prj_{secrets.token_hex(6)}"
        now = _now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO cloud_projects(id, user_id, title, status, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    status=excluded.status,
                    payload_json=excluded.payload_json,
                    updated_at=excluded.updated_at
                WHERE cloud_projects.user_id=excluded.user_id
                """,
                (pid, user_id, (title or "未命名作品").strip()[:120], (status or "draft").strip(), json.dumps(payload or {}, ensure_ascii=False), now),
            )
            self._conn.commit()
            return {"id": pid, "title": (title or "未命名作品").strip()[:120], "status": status, "payload": payload, "updatedAt": now}

    def list_projects(self, user_id: int, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, title, status, payload_json, updated_at FROM cloud_projects WHERE user_id=? ORDER BY updated_at DESC LIMIT ?",
                (user_id, max(1, min(100, int(limit)))),
            ).fetchall()
            out = []
            for r in rows:
                try:
                    payload = json.loads(r["payload_json"] or "{}")
                except Exception:
                    payload = {}
                out.append({"id": r["id"], "title": r["title"], "status": r["status"], "payload": payload, "updatedAt": r["updated_at"]})
            return out

    def partner_stats(self, code: str) -> dict[str, Any]:
        c = (code or "").strip().upper()
        partner = self.get_partner(c)
        if not partner:
            raise KeyError(f"未找到渠道合伙人：{c}")
        with self._lock:
            u_row = self._conn.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN plan='lifetime' THEN 1 ELSE 0 END) AS lifetime_cnt,
                       SUM(CASE WHEN plan='team' THEN 1 ELSE 0 END) AS team_cnt
                FROM cloud_users WHERE partner_code=?
                """,
                (c,),
            ).fetchone()
            total = int(u_row["total"] or 0)
            lt = int(u_row["lifetime_cnt"] or 0)
            tm = int(u_row["team_cnt"] or 0)
            gross_rmb = lt * 238 + tm * 599
            split_pct = int(partner.get("split_pct") or 50)
            return {
                "partner": partner,
                "referredUsers": total,
                "paidLifetime": lt,
                "paidTeam": tm,
                "estimatedGrossRmb": gross_rmb,
                "partnerShareRmb": round(gross_rmb * split_pct / 100.0, 2),
            }


def _extract_json_block(text: str) -> dict[str, Any] | None:
    s = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", s)
    cand = m.group(1) if m else s
    try:
        obj = json.loads(cand)
        return obj if isinstance(obj, dict) else None
    except Exception:
        start, end = cand.find("{"), cand.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(cand[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def _run_cloud_llm(prompt: str, *, system: str = "") -> str:
    """Invoke cloud LLM using server env vars or fallback to local Park Studio AI config."""
    api_key = os.environ.get("CLOUD_AI_API_KEY", "").strip()
    base_url = os.environ.get("CLOUD_AI_BASE_URL", "").strip()
    model = os.environ.get("CLOUD_AI_MODEL", "").strip()
    if api_key and base_url:
        res = ai.run_prompt(
            prompt,
            system=system,
            cfg={"aiBackend": "api", "apiBaseUrl": base_url, "apiKey": api_key, "apiModel": model or "deepseek-chat"},
            timeout=60,
        )
        return str(res.get("text") or "")
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        res = ai.run_prompt(
            prompt,
            system=system,
            cfg={"aiBackend": "gemini-api", "aiModel": model or "gemini-2.5-flash"},
            timeout=60,
        )
        return str(res.get("text") or "")
    cfg = config.load_config()
    res = ai.run_prompt(prompt, system=system, cfg=cfg, timeout=60)
    return str(res.get("text") or "")


def _transcribe_audio_bytes_cloud(audio_bytes: bytes, filename: str = "audio.mp3", language: str = "zh") -> dict[str, Any]:
    """Transcribe a small (~2-3MB) compressed MP3 audio payload in the cloud.

    Priority:
    1. OpenAI-compatible Cloud Whisper API (`CLOUD_ASR_API_URL` + `CLOUD_ASR_API_KEY` or `OPENAI_API_KEY`)
    2. Local mlx-whisper / faster-whisper fallback (when running self-hosted / local cloud demo)
    3. Clean error if neither is configured (never fakes speech text!)
    """
    asr_key = (os.environ.get("CLOUD_ASR_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    asr_url = (os.environ.get("CLOUD_ASR_API_URL") or "https://api.openai.com/v1/audio/transcriptions").strip()
    asr_model = (os.environ.get("CLOUD_ASR_MODEL") or "whisper-1").strip()

    if asr_key:
        files = {"file": (filename or "audio.mp3", audio_bytes, "audio/mpeg")}
        data = {"model": asr_model, "response_format": "verbose_json", "language": language or "zh"}
        with httpx.Client(timeout=120.0) as client:
            r = client.post(asr_url, headers={"Authorization": f"Bearer {asr_key}"}, files=files, data=data)
            r.raise_for_status()
            payload = r.json()
        segs = []
        for s in payload.get("segments") or []:
            txt = str(s.get("text") or "").strip()
            if txt:
                segs.append({"start": round(float(s.get("start") or 0.0), 2), "end": round(float(s.get("end") or 0.0), 2), "text": txt})
        full_text = str(payload.get("text") or "\n".join(x["text"] for x in segs)).strip()
        return {"engine": f"cloud:{asr_model}", "segments": segs, "text": full_text}

    # Self-hosted / local-cloud demo fallback: use local whisper if available
    with tempfile.TemporaryDirectory(prefix="ps_cloud_asr_") as td:
        audio_path = Path(td) / (Path(filename).name or "audio.mp3")
        audio_path.write_bytes(audio_bytes)
        out_dir = Path(td) / "out"
        out_dir.mkdir()
        tr = cutter.transcribe_video(audio_path, out_dir, language=language or "zh")
        segs = [
            {"start": round(float(s.get("start") or 0.0), 2), "end": round(float(s.get("end") or 0.0), 2), "text": str(s.get("text") or "").strip()}
            for s in (tr.get("segments") or [])
            if str(s.get("text") or "").strip()
        ]
        return {
            "engine": str(tr.get("engine") or "local-whisper"),
            "segments": segs,
            "text": "\n".join(x["text"] for x in segs),
        }


# ── Pydantic Schemas ──

class RegisterReq(BaseModel):
    email: str
    password: str
    displayName: str = ""
    partnerCode: str = ""


class LoginReq(BaseModel):
    email: str
    password: str


class QuickTrialReq(BaseModel):
    displayName: str = "体验创作者"
    partnerCode: str = ""


class UpgradeReq(BaseModel):
    plan: str = "lifetime"
    addCredits: int = 0


class PartnerUpsertReq(BaseModel):
    code: str
    name: str
    brandName: str = ""
    brandTagline: str = ""
    splitPct: int = 50
    bonusCredits: int = 50


class CloudTeardownReq(BaseModel):
    url: str = ""
    title: str = ""
    transcript: str = Field("", max_length=24000)


class CloudAsrReq(BaseModel):
    audioBase64: str
    filename: str = "audio.mp3"
    language: str = "zh"


class CloudPackageReq(BaseModel):
    title: str = ""
    transcript: str = Field("", max_length=24000)
    platforms: list[str] = Field(default_factory=lambda: ["douyin", "xhs", "bilibili", "channels", "youtube"])


class CloudProjectReq(BaseModel):
    id: str = ""
    title: str = "未命名作品"
    status: str = "draft"
    payload: dict[str, Any] = Field(default_factory=dict)


def build_cloud_router(store: CloudStore) -> APIRouter:
    router = APIRouter(prefix="/cloud/api", tags=["cloud-saas"])

    def _require_user(authorization: str | None) -> dict[str, Any]:
        u = store.get_user_by_token(authorization or "")
        if not u:
            raise HTTPException(401, "请先登录云端账号（或点击「免费一键体验」）")
        return u

    @router.get("/health")
    def cloud_health() -> dict[str, Any]:
        return {"ok": True, "service": "park-studio-cloud-saas", "db": str(store.path), "creditCosts": CREDIT_COSTS}

    @router.get("/branding")
    def cloud_branding(partner: str = "") -> dict[str, Any]:
        cfg = config.load_config()
        p = store.get_partner(partner or str(cfg.get("partnerCode") or ""))
        return {
            "ok": True,
            "brandName": (p.get("brand_name") if p else "") or str(cfg.get("brandName") or "Park Studio Lite"),
            "brandTagline": (p.get("brand_tagline") if p else "") or str(cfg.get("brandTagline") or "云端 AI + 本地极速剪辑 · 3 分钟出成片"),
            "partnerCode": p["code"] if p else "",
            "partnerBonusCredits": int(p["bonus_credits"]) if p else 0,
            "plans": DEFAULT_PLANS,
            "creditCosts": CREDIT_COSTS,
        }

    @router.post("/auth/register")
    def cloud_register(req: RegisterReq) -> dict[str, Any]:
        try:
            u = store.register_user(
                email=req.email,
                password=req.password,
                display_name=req.displayName,
                partner_code=req.partnerCode,
            )
            return {"ok": True, "token": u["api_token"], "user": u}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/auth/login")
    def cloud_login(req: LoginReq) -> dict[str, Any]:
        try:
            u = store.login_user(email=req.email, password=req.password)
            return {"ok": True, "token": u["api_token"], "user": u}
        except ValueError as exc:
            raise HTTPException(401, str(exc)) from exc

    @router.post("/auth/quick-trial")
    def cloud_quick_trial(req: QuickTrialReq) -> dict[str, Any]:
        u = store.quick_trial(display_name=req.displayName, partner_code=req.partnerCode)
        return {"ok": True, "token": u["api_token"], "user": u}

    @router.get("/me")
    def cloud_me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        u = _require_user(authorization)
        return {
            "ok": True,
            "user": u,
            "ledger": store.list_ledger(int(u["id"]), limit=20),
            "projects": store.list_projects(int(u["id"]), limit=20),
        }

    @router.post("/billing/upgrade")
    def cloud_upgrade(req: UpgradeReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        u = _require_user(authorization)
        try:
            updated = store.upgrade_plan(int(u["id"]), req.plan, add_credits=req.addCredits)
            return {"ok": True, "user": updated}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/partners")
    def cloud_upsert_partner(req: PartnerUpsertReq) -> dict[str, Any]:
        try:
            p = store.upsert_partner(
                code=req.code,
                name=req.name,
                brand_name=req.brandName,
                brand_tagline=req.brandTagline,
                split_pct=req.splitPct,
                bonus_credits=req.bonusCredits,
            )
            return {"ok": True, "partner": p}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/partners/{code}/stats")
    def cloud_partner_stats(code: str) -> dict[str, Any]:
        try:
            return {"ok": True, **store.partner_stats(code)}
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.get("/projects")
    def cloud_list_projects(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        u = _require_user(authorization)
        return {"ok": True, "projects": store.list_projects(int(u["id"]))}

    @router.post("/projects")
    def cloud_save_project(req: CloudProjectReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        u = _require_user(authorization)
        proj = store.upsert_project(int(u["id"]), req.id, req.title, req.status, req.payload)
        return {"ok": True, "project": proj}

    @router.post("/ai/teardown")
    def cloud_ai_teardown(req: CloudTeardownReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        u = _require_user(authorization)
        source = (req.transcript or req.title or req.url).strip()
        if not source:
            raise HTTPException(400, "请先粘贴爆款视频链接或逐字稿文本")
        try:
            remaining = store.charge_credits(int(u["id"]), "teardown", meta={"url": req.url[:120], "title": req.title[:60]})
        except PermissionError as exc:
            raise HTTPException(402, str(exc)) from exc

        prompt = (
            "你是资深短视频内容操盘手。请针对下面这条爆款视频内容，输出严格 JSON（不要加多余解释）：\n"
            '{"title":"一句话概括主题","hook":"前3秒抓住注意力的钩子机制","whyHit":"为什么这条能爆（2-3点核心原因）",'
            '"structure":["开头：...","中段推进：...","结尾收口：..."],'
            '"angles":["我能拍的切口1（带建议开头句）","我能拍的切口2（带建议开头句）","我能拍的切口3（带建议开头句）"]}\n\n'
            f"标题：{req.title}\n链接：{req.url}\n内容/逐字稿：\n{req.transcript[:8000]}"
        )
        parsed: dict[str, Any] | None = None
        ai_warning = ""
        try:
            raw = _run_cloud_llm(prompt)
            parsed = _extract_json_block(raw)
        except Exception as exc:
            ai_warning = str(exc)[:140]

        if not parsed:
            snippet = (req.title or req.transcript[:60] or req.url).strip()
            parsed = {
                "title": snippet or "爆款结构拆解",
                "hook": "开场直接抛出反常识结论或具体数字结果，3 秒内锁定目标受众痛点。",
                "whyHit": "强对比情绪 + 具体可验证案例 + 明确行动指令（低理解门槛）。",
                "structure": [
                    "0–5s 黄金钩子：先给结果或反常识观点，不做自我介绍铺垫",
                    "5–45s 实证展开：用 1 个亲身案例或一笔账把逻辑讲透",
                    "45–60s 自然收口：给观众 1 个低门槛互动问题或资料出口",
                ],
                "angles": [
                    f"【亲身踩坑版】围绕「{snippet[:24]}」讲你最真实的一次翻车与修正",
                    f"【算账对比版】用具体时间/成本数字对比传统做法 vs AI 新工作流",
                    f"【反常识观点版】直接反驳行业里关于「{snippet[:20]}」最常见的一个误区",
                ],
            }
        return {"ok": True, "teardown": parsed, "creditsRemaining": remaining, "aiWarning": ai_warning}

    @router.post("/ai/asr")
    def cloud_ai_asr(req: CloudAsrReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        u = _require_user(authorization)
        try:
            raw_bytes = base64.b64decode(req.audioBase64.encode("ascii"), validate=True)
        except Exception as exc:
            raise HTTPException(400, f"音频 Base64 格式错误：{exc}") from exc
        if len(raw_bytes) == 0:
            raise HTTPException(400, "音频内容为空")
        if len(raw_bytes) > 25 * 1024 * 1024:
            raise HTTPException(413, "单次云端转写音频超过 25MB，请由本地客户端先压缩为 64k MP3")
        try:
            remaining = store.charge_credits(int(u["id"]), "asr", meta={"bytes": len(raw_bytes), "filename": req.filename[:60]})
        except PermissionError as exc:
            raise HTTPException(402, str(exc)) from exc
        try:
            tr = _transcribe_audio_bytes_cloud(raw_bytes, filename=req.filename, language=req.language)
        except Exception as exc:
            raise HTTPException(502, f"云端语音转写服务暂不可用：{exc}") from exc
        return {"ok": True, **tr, "creditsRemaining": remaining}

    @router.post("/ai/package")
    def cloud_ai_package(req: CloudPackageReq, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        u = _require_user(authorization)
        base_text = (req.transcript or req.title).strip()
        if not base_text:
            raise HTTPException(400, "请先提供视频标题或口播逐字稿")
        try:
            remaining = store.charge_credits(int(u["id"]), "package", meta={"title": req.title[:60], "platforms": req.platforms})
        except PermissionError as exc:
            raise HTTPException(402, str(exc)) from exc

        prompt = (
            "你是爆款短视频包装专家。请根据下面的口播内容，生成严格 JSON：\n"
            '{"titles":[{"angle":"反常识/痛点/数字/案例/对比/悬念","title":"<=24字爆款标题","coverLine":"<=12字封面大字"}],'
            '"platforms":{"douyin":{"caption":"抖音文案","tags":["#标签1","#标签2"]},'
            '"xhs":{"caption":"小红书种草/干货笔记正文","tags":["#标签1","#标签2"]},'
            '"bilibili":{"caption":"B站简介","tags":["标签1","标签2"]},'
            '"channels":{"caption":"视频号文案","tags":["#标签1","#标签2"]},'
            '"youtube":{"caption":"YouTube Description","tags":["tag1","tag2"]}}}\n'
            f"请生成 6 个不同角度的 titles。\n原标题：{req.title}\n口播内容：\n{req.transcript[:6000]}"
        )
        parsed: dict[str, Any] | None = None
        ai_warning = ""
        try:
            raw = _run_cloud_llm(prompt)
            parsed = _extract_json_block(raw)
        except Exception as exc:
            ai_warning = str(exc)[:140]

        if not parsed or not isinstance(parsed.get("titles"), list):
            core = (req.title or base_text[:18]).strip()
            parsed = {
                "titles": [
                    {"angle": "反常识", "title": f"别再盲目试错了：{core}的核心真相", "coverLine": core[:10]},
                    {"angle": "实测结果", "title": f"我亲手跑通了{core}，效率直接翻倍", "coverLine": "亲测有效"},
                    {"angle": "痛点直击", "title": f"为什么 90% 的人做{core}都卡在第一步？", "coverLine": "避开这3坑"},
                    {"angle": "算账对比", "title": f"省下 80% 时间的{core}全流程拆解", "coverLine": "省80%时间"},
                    {"angle": "极简指南", "title": f"普通人 3 分钟上手：{core}保姆级实操", "coverLine": "3分钟上手"},
                    {"angle": "悬念钩子", "title": f"做完{core}之后，我把原来的工具全删了", "coverLine": "直接重构"},
                ],
                "platforms": {
                    "douyin": {"caption": f"{core}｜把复杂流程压成 3 分钟实操，你平时卡在哪一步？评论区聊聊。", "tags": ["#AI工具", "#效率神器", "#自媒体干货"]},
                    "xhs": {"caption": f"终于把「{core}」跑通了！\n不用折腾复杂环境，本地剪辑+云端AI包装一步到位。\n需要的姐妹/朋友直接收藏，有问题评论区问我～", "tags": ["#AI提效", "#自媒体运营", "#视频剪辑"]},
                    "bilibili": {"caption": f"本期完整拆解：{core}。所有核心步骤与避坑点都放在视频里了，三连支持一下！", "tags": ["AI工作流", "效率工具", "口播剪辑"]},
                    "channels": {"caption": f"{core}：把精力留给最不可替代的表达，重复工作交给 AI。", "tags": ["#人工智能", "#一人公司", "#AI应用"]},
                    "youtube": {"caption": f"{core}\n\nFull practical walkthrough of the hybrid Cloud AI + Local Editing workflow.", "tags": ["AIWorkflow", "VideoEditing", "CreatorTools"]},
                },
            }
        return {"ok": True, "package": parsed, "creditsRemaining": remaining, "aiWarning": ai_warning}

    return router


def create_cloud_app(db_path: Path | None = None, *, with_lite: bool = False) -> FastAPI:
    """Create a standalone deployable Cloud SaaS FastAPI app (optionally with public Lite demo UI)."""
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    app = FastAPI(title="Park Studio Cloud SaaS", version="0.8.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    store = CloudStore(db_path=db_path)
    app.include_router(build_cloud_router(store))
    if with_lite:
        from . import lite_client

        app.include_router(lite_client.build_lite_router(store))
        static_dir = Path(__file__).resolve().parent / "static"
        app.mount("/css", StaticFiles(directory=str(static_dir / "css")), name="css")
        app.mount("/js", StaticFiles(directory=str(static_dir / "js")), name="js")
        app.mount("/img", StaticFiles(directory=str(static_dir / "img")), name="img")

        @app.get("/")
        @app.get("/lite")
        @app.get("/lite/")
        def public_lite_index():
            return FileResponse(static_dir / "lite.html", headers={"Cache-Control": "no-store"})

    return app
