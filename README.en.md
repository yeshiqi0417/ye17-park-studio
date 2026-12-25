<div align="center">

# Park Studio

[简体中文](README.md) · **English**

> *"You record one 10-minute talking-head video, then burn 2 hours cutting pauses, designing covers, rewriting captions, and pasting into a dozen dashboards — now hand the entire production line to a local Agent that respects your creative voice."*

[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-local-009688.svg)](https://fastapi.tiangolo.com)
[![MCP Server](https://img.shields.io/badge/MCP-20%20Tools%20%2B%20SSE-6e40c9.svg)](#agent-first--mcp-live-canvas)
[![macOS App](https://img.shields.io/badge/macOS-WKWebView%20DMG-111111.svg)](https://github.com/zinan92/park-studio/releases/latest)
[![Tests](https://img.shields.io/badge/tests-103%20passed-22a06b.svg)](#testing)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**0.8.0 · Park Studio Lite (Cloud SaaS + Local Client) & CEO Operating Loop**

- **New [Park Studio Lite (`/lite`)](http://127.0.0.1:8792/lite)** — zero-Agent 4-step workflow for everyday creators (live public demo: [`https://xuanti.park-ai-intel.com/lite`](https://xuanti.park-ai-intel.com/lite)):
  - **Hybrid Cloud AI + Local FFmpeg Editing**: Heavy 4K raw videos stay 100% on the user's disk; local FFmpeg extracts a tiny ~2–3MB MP3 for cloud ASR (supporting both talking-head and silent screen recordings), while rough cutting, subtitle burning, and 3-ratio cover rendering run locally with ¥0 cloud GPU cost.
  - **4 Steps + Phone QR Handoff**: `1 Viral Teardown → 2 Local Cut → 3 Titles & Covers → 4 Phone QR Handoff` (`/handoff/{token}` mobile receiver page for 1-tap video/cover save & caption copy).
  - **Standalone Cloud SaaS & White-Label Partners**: Run `park-studio cloud --with-lite --host 0.0.0.0 --port 8793` for accounts, credit ledgers, partner referral revenue splits, and OEM white-labeling; package clients with [`scripts/build-lite-client.sh`](scripts/build-lite-client.sh) (macOS) and [`scripts/install-lite.ps1`](scripts/install-lite.ps1) (Windows).
- **CEO (Loop Designer) Cockpit & Live SSoT** ([`#ceo`](http://127.0.0.1:8792/#ceo)): Reads authoritative `Wendy.md` & `Loop Design.md` directly from disk with live 4-stage SQLite Chain of Evals, bottleneck diagnosis, `studio_get_ceo_context` MCP tool, and read-only Comment + Profile Bio Boss Radar ([`#ops`](http://127.0.0.1:8792/#ops)).
- **Root-Level Deployment Modes (`full` / `content` / `ops` — Built for Dual-Machine Split)**:
  - `park-studio serve --mode full` — Complete Creator OS (`http://127.0.0.1:8792/`)
  - `park-studio serve --mode content` — Content-Only studio (`/content`: Topics, Cut, Covers, Publish, Review — zero DM/ops clutter)
  - `park-studio serve --mode ops` — OPS-Only inbox (`/ops`: disables raw-video watching and simplifies navigation to `Overview | Xiaohongshu | Douyin | WeChat Channels | X`; defaults strictly to comments & DMs that require your reply, with 1-click **Expand All** when you have spare time)
- **Built-in Park AI Daily RSS Feed (Zero-Obsidian Out of the Box)**: Automatically subscribes to [`https://park-ai-intel.com/newsletter/feed.xml`](https://park-ai-intel.com/newsletter/feed.xml) with local caching (15-min TTL + offline fallback) and seamless local-first merge — users without Obsidian still get full daily AI briefs, deep-reads, money/growth highlights, and 1-click `+ Add to Topics`.
- **0.7.0 Daily 120-Minute Focus Plan & Business Ledger** ([`#today`](http://127.0.0.1:8792/#today) / [`#business`](http://127.0.0.1:8792/#business)): Timer-tracked daily focus, external resource trial ROI tracking, verified publish receipts, idempotent payment attribution, and resumable local jobs. Set `PARK_STUDIO_DEMO=1` only for an isolated demo.

[Official Site & Live Demo](https://xuanti.park-ai-intel.com/en/) · [Lite Public Demo](https://xuanti.park-ai-intel.com/lite) · [Agent-First & MCP](#agent-first--mcp-live-canvas) · [Screenshots](#screenshots) · [Quick Start](#quick-start) · [Architecture](#architecture) · [Safety Boundaries](#safety-boundaries) · [API Reference](#api-reference) · [For AI Agents](#for-ai-agents)

</div>

---

> [!NOTE]
> **Ye Shiqi fork `ye17-park-studio`**: this repository is a fork of [zinan92/park-studio](https://github.com/zinan92/park-studio), adapted for the Ye Shiqi (ye17) brand and workflow. `main` mirrors upstream only; all local changes live on the `ye17` branch. Run `sync-upstream.bat` in the repo root to pull upstream updates. The upstream README below is kept as-is.

---

<p align="center"><img src="docs/screenshots/hero.jpg" alt="Park Studio Command Hub & 6 Workbenches" width="920"></p>
<p align="center"><sub>Park Studio: Local FastAPI + SQLite + Standard MCP Server + SSE Live Canvas — use directly from <code>http://127.0.0.1:8792</code> in your browser or via the lightweight macOS Swift shell.</sub></p>

```text
in   Read-only Obsidian Vault + Viral Benchmark Notes + Raw .mp4/.mov or .srt + Local AI CLI / External MCP Agent
out  Single-Item SOP State + 3-Ratio Covers + 6 Motive Titles + -16 LUFS faststart MP4 + Localized 12-Platform Drafts + Real SQLite Reach Analytics

fail ffmpeg / mlx-whisper missing       -> Cut Workbench health pills turn red with exact local install commands
fail Never-connected platform           -> Calmly shown as "Unconnected" (zero red alarm noise); alerts fire ONLY when a connected account drops
fail Video upload box not found         -> Strict read-back gate marks Failed with screenshot & retry (zero fake success)
fail No published works collected yet   -> Strict zero-fake-data empty states with 1-click Sync button
```

Adapters: `mcp (stdio · 20 tools)` · `sse (/api/events)` · `cloud-saas (/cloud/api + /lite)` · `phone-handoff (/handoff/{token})` · `douyin-open-cli` · `editroom (MCP bridge :47920)` · `proactive-watcher` · `gemini-api` · `agy` · `claude` · `codex` · `mlx-whisper` · `faster-whisper` · `chrome-cdp (:9333)`

---

## Agent-First + MCP Live Canvas

Most creators don't want to memorize another complex dashboard. Park Studio ships a **zero-dependency standard MCP Server** (JSON-RPC 2.0 over stdio) paired with an **SSE Live Canvas (`GET /api/events`)**:

- **Chat with your Agent, watch your dashboard update live**: Connect **Antigravity, Claude Code, Codex, or Cursor** to Park Studio. Drive your production line via conversation while your open `http://127.0.0.1:8792` browser tab live-refreshes to preview the 6 titles, 3 covers, and pre-filled drafts in real time.
- **Explicit Human vs. Agent Boundaries (enforced in the SOP Engine & MCP instructions)**:
  - **Human owns soul & judgment**: Topic & script writing (**Agent never ghostwrites first drafts**), filming, 3-second Hook approval, picking 1 of 6 title candidates (or writing your own), choosing motion intensity (`light / medium / heavy` only — no per-shot micromanagement), 1-sentence cover idea, and per-platform final publish approval.
  - **Agent drives the workflow & 80% post-production**: Tracks Weekly Output KPI & 30-day Reach goal, offline transcription & retake cutting, A/B-roll planning, 3-second Hook suggestions, 6 motive title candidates, 3-ratio cover generation, per-platform `ZH → EN` copy & visual cards, isolated Chrome draft auto-fill, and post-publish reach tracking.
- **1-command install into your Agent client**:

```bash
park-studio mcp install antigravity   # ~/.gemini/antigravity/mcp_config.json
park-studio mcp install claude        # ~/.claude.json
park-studio mcp install codex         # ~/.codex/config.toml
park-studio mcp config                # print JSON / TOML snippets
```

---

## Core Design

1. **Goal-Driven Command Center (*Where We Intend To Go* vs *Where I Am Now*)**:
   - **Focus Item Card**: Strictly centers on **1 active product** moving through 6 factory stations (`Script → Shoot → Cut → Package → Publish → Review`), with a dedicated **Pipeline & Recycle Bin** view (`#pipeline`) supporting restore and permanent **Clean Slate** purge (never resurrects demo seeds on restart).
   - **Goal & Reach KPI Card**: Configurable **Weekly Output KPI** (default `3 / week`) + **30-Day Cross-Platform Reach Goal** (default `1,000,000` views) with an automatic reverse-math formula based on your real average views per episode.
   - **Data Trends**: Platform follower composition bar + switchable **Episode Reach (Views)** / **Diverging Daily Gain & Loss** / **Cumulative Followers** chart.
   - **12 Opt-In Platforms**: YouTube, X, TikTok, Instagram, Threads, LinkedIn, Meta Business Suite, Douyin, Xiaohongshu, Bilibili, WeChat Channels, and WeChat OA — pick only what you use, with calm "Unconnected" styling for platforms you haven't linked yet.
2. **3 Declarative SOP Templates**: `talk_video` (talking-head flagship), `screen_or_broll` (screen recording / B-roll), and `text_card` (short posts / English visual cards).

---

## Screenshots

All screenshots are generated in an isolated temp workspace via [`scripts/capture-readme-screenshots.sh`](scripts/capture-readme-screenshots.sh) with zero private paths or cookies.

| | |
|---|---|
| ![Dailies & Benchmarks](docs/screenshots/01-source.jpg) | ![Topic Pool & Script Editor](docs/screenshots/01-topics.jpg) |
| **Topics, Money/Growth Highlights & Smart Benchmarks**: Read-only Obsidian AI dailies with pinned **💰 Money & Growth Highlights**, smart creator resolver (profile, share text, or single video → author), exact Douyin snowflake publish dates, and automatic daily incremental transcribe + AI teardown. | **Draft & Audit**: Clean separation between Drafts and Finalized-Ready-to-Shoot scripts with fullscreen teleprompter & 3-Way Audit. |
| ![Dual-Mode Cut Workbench](docs/screenshots/02-cut.jpg) | ![12-Platform CDP Auto-Fill](docs/screenshots/03-publish.jpg) |
| **Dual-Mode Cut (Zero-Jianying Rough Cut)**: `mlx-whisper` offline transcription → retake/pause removal + full-transcript Hook picker (contiguous multi-line merge, skips opening 30s) + **AI subtitle typo proofread** → `-16 LUFS` burned ASS captions + optional `16:9` aspect pad + English `.srt`; or Motion Spec Table via independent Cut Agent. | **Studio Covers & Publish Pack**: 6 motive titles (auto-syncing localized titles & `final/上传/文案.txt`), **Studio Cover Workshop (macOS Vision face scoring + PiP webcam auto-crop + Codex `image_gen` 3:4/4:3 + 16:9 blurred widen, with 1s local fallback)**, inline per-platform copy editor / 1-click copy / default hashtag presets, inline video preview, and selective logged-in CDP batch fill. |
| ![Operations Funnel & AI Avatar](docs/screenshots/08-ops.jpg) | ![System & Platform Health](docs/screenshots/06-settings.jpg) |
| **Operations & AI Avatar**: Per-video conversion funnel (Keep vs. Revisit), comment lead radar & demand clusters, and Douyin official AI Avatar console (3 hosted scenes + v2 persona). | **System & MCP Setup**: 12 opt-in platforms, Douyin CLI QR login, 1-click MCP installer for Antigravity / Claude Code / Codex, Cookie export/import, and `ZH / EN` bilingual UI with tactile micro-interactions. |

---

## Architecture

```text
┌──────────────────────────────┐     ┌───────────────────────────────────────────────┐
│ External Agents (MCP Client) │     │ Park Studio Core (FastAPI + SQLite :8792)     │
│ • Antigravity / Claude /     │────▶│  • workflow.py  SOP Engine + 3 Templates      │
│   Codex / Cursor (stdio MCP) │     │  • events.py    SSE Live Canvas EventBus      │
└──────────────────────────────┘     │  • cutter.py    mlx-whisper + ffmpeg          │
                                     │  • covers.py    3-Ratio Covers + EN Cards     │
┌──────────────────────────────┐     │  • publisher.py 12 Opt-In CDP Draft Fillers   │
│ Read-Only Local Inputs       │────▶│  • metrics.py   Live Reach/Retention & KPIs   │
│ • Obsidian Vault & Dailies   │     └──────────────────────┬────────────────────────┘
│ • Raw .mp4/.mov / .srt       │                            │
└──────────────────────────────┘            ┌───────────────┼───────────────┐
                                            ▼               ▼               ▼
                                 ┌──────────────────┐ ┌───────────┐ ┌───────────────┐
                                 │ Browser :8792 or │ │ Standard  │ │ Isolated      │
                                 │ macOS Swift App  │ │ final/    │ │ Chrome (:9333)│
                                 │ (SSE Live Sync)  │ │ Package   │ │ Fill-Only     │
                                 └──────────────────┘ └───────────┘ └───────────────┘
```

---

## Quick Start

### Option A: Local Source Install + Root Modes (`full` / `content` / `ops`)

```bash
git clone https://github.com/zinan92/park-studio.git
cd park-studio
bash scripts/install.sh

# Run full OS or split across two machines (also supports PARK_STUDIO_MODE=full|content|ops):
park-studio serve --mode full      # Full Creator OS (default)
park-studio serve --mode content   # Content Only (/content: filming, cutting, covers, publishing)
park-studio serve --mode ops       # OPS Only (/ops: 4-platform comments & DMs aggregate inbox)

# Verify dependencies & register MCP into your Agent client
park-studio doctor
park-studio mcp install antigravity   # or: claude / codex / cursor
```

Open `http://127.0.0.1:8792/` in your browser (click **`EN`** in the top bar for English). On macOS, you can enable the silent `launchd` background daemon (`com.parkstudio.server`) from **System** so `localhost:8792` and MCP stay online automatically at login without keeping a desktop window open.

### Option B: macOS Desktop DMG (Universal Binary)

Download `Park-Studio.dmg` from [Releases](https://github.com/zinan92/park-studio/releases/latest) (or run `bash scripts/build-macos-app.sh` locally), drag **Park Studio.app** to Applications, and launch.

### Option C: Park Studio Lite (Cloud SaaS + Local Client)

```bash
# Local 4-step Lite client with Phone QR Handoff
park-studio serve --host 0.0.0.0 --port 8792   # open http://127.0.0.1:8792/lite

# Standalone Cloud SaaS server (auth, credits, white-label partners, public /lite)
park-studio cloud --with-lite --host 0.0.0.0 --port 8793

# White-label macOS client build (bundles FFmpeg, boots into /lite)
BRAND_NAME="Park Studio Lite" PARTNER_CODE="PARK" bash scripts/build-lite-client.sh
```

### Cross-Mac Cookie Migration

```bash
park-studio cookies export ~/Desktop/park-cookies.json   # old Mac (chmod 600)
park-studio cookies import ~/Downloads/park-cookies.json # new Mac
```

---

## Safety Boundaries

- **Creator owns the voice**: SOP & MCP instructions strictly forbid ghostwriting first drafts or picking topics behind your back.
- **Human-in-the-loop publishing**: Draft auto-fill always stops before clicking final Publish with pre-submit screenshots — you review and approve each platform yourself.
- **Strictly read-only Obsidian access**: Never modifies, renames, or deletes vault files.
- **Isolated browser profile**: Runs in `~/.park-studio/chrome-profile` (`:9333`), completely separate from your daily browser.
- **100% local data**: Configs, SQLite DB, cookies, and `launchd` plist (`0600`) stay strictly on your machine.

---

## API Reference

Default local endpoint: `http://127.0.0.1:8792`

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Health check, Obsidian mount status & detected local AI engines |
| `GET` | `/api/bootstrap` | Load config, goals/KPIs, pipeline, SOP item, 12 platforms & analytics |
| `GET` | `/api/events` | **SSE Live Canvas stream** for real-time Agent → UI updates |
| `GET` | `/api/workflow/status` | Active SOP item, Weekly KPI, 30-day Reach & `nextForAgent` guidance |
| `POST` | `/api/workflow/start` | Register creator's own topic & script into the active pipeline |
| `POST` | `/api/workflow/ingest-video` | Ingest raw `.mp4/.mov` → transcribe, A/B-roll plan, 3s Hook ideas & 6 motive titles |
| `POST` | `/api/workflow/decide` | Apply human decisions (title, Hook, `light/medium/heavy` motion, cover idea) |
| `POST` | `/api/workflow/produce` | Produce package — hands off to Editroom MCP (`editSpec`) when online for medium/heavy edits, or generates 3-ratio covers & copy directly |
| `POST` | `/api/workflow/sync-editroom-export` | Sync Editroom GUI exported `.mp4` back into the active episode and finish covers & localization |
| `POST` | `/api/workflow/prepare-publish` | Run Official Platform CLI preflight / concurrent Chrome CDP batch fill (resume checkpoints, streaming cover wait & DOM safety guards) |
| `POST` | `/api/cut/{id}/proofread` · `/api/cut/{id}/render` | AI ASR typo-only subtitle proofread & rough-cut render (contiguous Hook merge + optional `16:9` pad) |
| `POST/PATCH` | `/api/publish/{id}/generate-covers` · `/api/publish/{id}/platform-copy` | Studio (`Vision + Codex image_gen`) / 1s local 3-ratio covers, inline platform copy edit, default hashtag presets & auto `文案.txt` export |
| `POST` | `/api/system/open-folder` | Reveal `final/上传/` package folder in macOS Finder / Linux file manager |
| `GET` / `POST` | `/api/ceo` · `/api/ceo/logs` | Live SSoT reader (`Wendy.md` / `Loop Design.md`), 4-stage Chain of Evals & CEO decision log |
| `GET` / `POST` | `/lite` · `/api/lite/*` · `/handoff/{token}` | 4-step local FFmpeg Lite client, silent/voiced video render, local 3-ratio covers & Phone QR Handoff |
| `GET` / `POST` | `/cloud/api/*` | Standalone Cloud SaaS (auth, credit ledger, white-label partners, Cloud AI teardown/ASR/packaging) |
| `GET` / `POST` | `/api/cli-adapters` · `/api/ops/overview` · `/api/ops/avatar` | Capability-routed official CLI, conversion funnel, Comment+Bio Boss Radar & Douyin AI Avatar console |
| `POST` | `/api/benchmarks/accounts/resolve` · `/api/benchmarks/auto-teardown` | Resolve author from profile/video URL, decode true Douyin publish timestamps & auto-transcribe/teardown new videos (7d delta) |
| `GET` / `POST` | `/api/inbox` · `/api/proactive/scan` | Background watcher & daily benchmark sync / viral signal scanner with quiet hours |
| `GET` / `POST` | `/api/editroom/status` · `/api/editroom/install-mcp` | Probe local Editroom MCP (`:47920`) or install Editroom MCP config |
| `GET` / `POST` | `/api/pipeline` · `/api/lifecycle/purge` | View active pipeline & recycle bin; restore or permanently purge for Clean Slate |
| `GET` / `POST` | `/api/mcp/config` · `/api/mcp/install` | Print MCP config or install into Antigravity / Claude Code / Codex |

---

## Testing

```bash
PYTHONPATH=src python3 -m pytest -v
# ==================== 100 passed ====================
```

---

## For AI Agents

Connect via standard **MCP (stdio)** — zero extra dependencies required:

```json
{
  "mcpServers": {
    "park-studio": {
      "command": "python3",
      "args": ["-m", "park_studio.mcp_server"],
      "env": {
        "PARK_STUDIO_URL": "http://127.0.0.1:8792"
      }
    }
  }
}
```

```yaml
name: park-studio
version: 0.8.0
protocol: mcp-stdio-jsonrpc-2.0 + http-rest + sse
api_base_url: http://127.0.0.1:8792
live_events: GET /api/events
mcp_tools:
  - studio_get_status
  - studio_list_workflows
  - studio_start_item
  - studio_ingest_video
  - studio_apply_decisions
  - studio_produce_package
  - studio_sync_editroom_export
  - studio_prepare_publish
  - studio_commit_cli_publish
  - studio_mark_published
  - studio_archive_item
  - studio_collect_metrics
  - studio_get_inbox
  - studio_scan_proactive
  - studio_cli_adapters_status
  - studio_get_ceo_context
  - studio_daily_brief
  - studio_plan_day
  - studio_record_learning
  - studio_resource_option
install_command: bash scripts/install.sh && park-studio mcp install antigravity
start_command: PYTHONPATH=src python3 -m park_studio.server serve --host 127.0.0.1 --port 8792
health_check: GET /api/health
```

---

## License

[MIT](LICENSE)
