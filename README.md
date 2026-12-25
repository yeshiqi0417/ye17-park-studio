<div align="center">

# Park Studio

**简体中文** · [English](README.en.md)

> *「你拍一条 10 分钟口播，结果花 2 小时剪停顿、出封面、改文案、在十几个平台后台重复传视频——现在把它交给一个懂你流程的本地 Agent 团队。」*

[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-local-009688.svg)](https://fastapi.tiangolo.com)
[![MCP Server](https://img.shields.io/badge/MCP-20%20Tools%20%2B%20SSE-6e40c9.svg)](#agent-first--mcp-实时联动)
[![macOS App](https://img.shields.io/badge/macOS-WKWebView%20DMG-111111.svg)](https://github.com/zinan92/park-studio/releases/latest)
[![Tests](https://img.shields.io/badge/tests-103%20passed-22a06b.svg)](#验证与测试)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**0.8.0 · Park Studio Lite（云 SaaS + 本地 Client）+ CEO 经营闭环**

- **全新 [简洁版 Lite (`/lite`)](http://127.0.0.1:8792/lite)**（面向无 Agent 门槛的普通创作者 · 线上体验：[`https://xuanti.park-ai-intel.com/lite`](https://xuanti.park-ai-intel.com/lite)）：
  - **「云端 AI + 本地极速剪辑」混合架构**：大体积原片（2GB+ 4K）全程留在用户电脑本地，由本机 `ffmpeg` 仅抽出 ~2–3MB 压缩音频送云端转写（支持口播与无声录屏），粗剪、删口误、烧字幕与三比例封面 100% 本机完成（云端视频算力成本 ¥0）。
  - **4 步出片**：`1 拆爆款` → `2 本地剪辑` → `3 标题与封面` → `4 扫码发手机`（`GET /handoff/{token}` 局域网/公网二维码手机接收页，一键保存成片、三比例封面与复制五平台文案，零自动发布封号风险）。
  - **独立云端 SaaS 与白标能力**：`park-studio cloud --with-lite --host 0.0.0.0 --port 8793` 一键启动云端账号、点数账本、渠道合伙人邀请码分成与白标定制；配套 macOS 白标打包脚本 [`scripts/build-lite-client.sh`](scripts/build-lite-client.sh) 与 Windows 一键安装脚本 [`scripts/install-lite.ps1`](scripts/install-lite.ps1)。
- **CEO（Loop Designer）驾驶舱与唯一正本（SSoT）**（[`#ceo`](http://127.0.0.1:8792/#ceo)）：右上角常驻 `CEO` 入口，零缓存实时读取外部 `Wendy.md` 与 `Loop Design.md` 唯一正本（配置 `parkOsDir` / `originalOutputDir` / `transcriptDir`），联动本机 SQLite 实时 4 阶 **Chain of Evals** 自动定位唯一核心矛盾；新增 MCP 工具 `studio_get_ceo_context`。
- **自动获客 · 评论区真老板雷达**（[`#ops`](http://127.0.0.1:8792/#ops)）：只读 CDP 扫描抖音创作者中心评论并同步抓取评论者主页简介与 IP，按 **Who（主页简介 70%）× Signal（评论意向 30%）** 双维分级 `S 真老板 / A 专业 IP / B 中间人 / C 普通口令`（严禁自动群回评论）。
- **Root 级三模式部署（`full` / `content` / `ops` · 支持双机分工）**：
  - `park-studio serve --mode full`（完整中控：`http://127.0.0.1:8792/`）
  - `park-studio serve --mode content`（纯内容机：`http://127.0.0.1:8792/content` — 聚焦选题、剪辑、封面与发布，零运营干扰）
  - `park-studio serve --mode ops`（纯运营机：`http://127.0.0.1:8792/ops` — 自动关闭原片监听，顶部收敛为 `总览 | 小红书 | 抖音 | 视频号 | X`，默认只推**必须回复的私信与高意向评论**，有空时一键**展开全部留言与私信**）
- **内置 Park 每日 AI 情报 RSS 订阅（零 Obsidian 开箱即看）**：默认接入 [`https://park-ai-intel.com/newsletter/feed.xml`](https://park-ai-intel.com/newsletter/feed.xml) 并本地缓存（15 分钟刷新、断网回退旧缓存），本地有 Obsidian 日报时自动优先本地、缺失期次自动用 RSS 补齐，完整支持深读正文、搞钱与增长亮点置顶及一键加入选题。
- **0.7.0 每日 120 分钟专注工作台**（[`#today`](http://127.0.0.1:8792/#today) / [`#business`](http://127.0.0.1:8792/#business)）：单主焦点计时、外部资源试做 ROI 评估、发布回执三态核验、支付凭证防重入账、可恢复后台任务与自动剪辑/标题偏好学习。新安装默认零演示数据（仅 `PARK_STUDIO_DEMO=1` 开启演示）。

[官网与在线演示](https://xuanti.park-ai-intel.com/) · [简洁版 Lite 公测](https://xuanti.park-ai-intel.com/lite) · [Agent-First + MCP](#agent-first--mcp-实时联动) · [长什么样](#长什么样) · [核心理念](#核心理念) · [快速开始](#快速开始) · [架构](#架构) · [安全边界](#安全边界) · [API 参考](#api-参考) · [For AI Agents](#for-ai-agents)

</div>

---

> [!NOTE]
> **叶十七 fork 版 `ye17-park-studio`**：本仓库是 [zinan92/park-studio](https://github.com/zinan92/park-studio) 的 fork，由叶十七（ye17）做品牌化与个人工作流适配。`main` 分支只做上游镜像，本仓库的改动都在 `ye17` 分支；同步上游双击仓库根目录的 `sync-upstream.bat`。以下为上游原版 README，保留不改。

---

<p align="center"><img src="docs/screenshots/hero.jpg" alt="Park Studio 中控大屏与 6 大工作台首屏" width="920"></p>
<p align="center"><sub>Park Studio：原生本地 FastAPI + SQLite + 标准 MCP Server + SSE 实时联动看板，支持直接从浏览器 <code>localhost:8792</code> 或 macOS 原生桌面壳使用。</sub></p>

```text
in   Obsidian 日报/笔记(只读) + 对标爆款目录 + 原片 .mp4/.mov 或剪映 .srt + 本地 AI 引擎 / 外部 MCP Agent
out  单条 Item 流水线状态 + 3 比例封面 + 6 动机标题 + -16 LUFS faststart 成片 + 12 平台按需草稿 + 全网实测触达/留存复盘

fail 未安装 ffmpeg / mlx-whisper        → 剪辑台顶部体检胶囊标红并给出本机安装命令，不静默崩溃
fail 从未登录的平台（如未接入的海外号）   → 安静标为「未接入」，不误报红框；仅在「已接入账号掉线」时弹出紧凑提醒
fail 本地 AI CLI 报错或偶发网络波动      → 自动 3 次退避重试并回退至 Antigravity CLI / GEMINI_API_KEY
fail 尚未采集任何已发作品               → 严格零假数据，大屏与复盘页如实显示空态与采数入口
```

Adapters: `mcp (stdio · 20 tools)` · `sse (/api/events)` · `cloud-saas (/cloud/api + /lite)` · `phone-handoff (/handoff/{token})` · `douyin-open-cli` · `editroom (MCP bridge :47920)` · `proactive-watcher` · `gemini-api` · `agy` · `claude` · `codex` · `mlx-whisper` · `faster-whisper` · `chrome-cdp (:9333)`

---

## Agent-First + MCP 实时联动

很多创作者不想学一套复杂后台怎么点来点去。Park Studio 内置了**零外部依赖的标准 MCP Server**（JSON-RPC 2.0 over stdio）与 **SSE 实时联动看板（Live Canvas）**：

- **你跟 Agent 对话，面板实时跟着变**：把 Park Studio 接到 **Antigravity / Claude Code / Codex / Cursor** 后，你可以直接用自然语言推进整条视频；Agent 每执行一步（接管原片、产出 6 标题、生成 3 比例封面、填好平台草稿），你开在旁边的 `http://127.0.0.1:8792` 窗口都会通过 `GET /api/events` **自动实时刷新并弹出预览**。
- **清晰的人机硬边界（内置在 SOP 状态机与 MCP 规则里）**：
  - **人守住核心竞争力与拍板**：选题与写稿（**Agent 绝不代写初稿**）、拍摄原片、前 3 秒 Hook 把关、6 选 1 标题（或自写）、动效档位（只选 `轻 / 中 / 重`，不用逐镜头挑）、封面一句话想法、逐平台最终 Approve 发布。
  - **Agent 驱动流程与 80% 后期包装**：盯紧每周 KPI 与 30 天触达目标、原片转写删口误、判口播/非口播与 A/B-roll 切点、出前 3 秒 Hook 建议与 6 动机标题、生成 3 比例封面、中英分平台文案适配、专用 Chrome 自动填表、发后静默采数。
- **一行命令一键接入本机 Agent**：

```bash
park-studio mcp install antigravity   # 写入 ~/.gemini/antigravity/mcp_config.json
park-studio mcp install claude        # 写入 ~/.claude.json
park-studio mcp install codex         # 写入 ~/.codex/config.toml
park-studio mcp config                # 查看标准 JSON / TOML 配置片段
```

> 也可直接在网页 `● 系统` → **「🤖 外部 Agent MCP 接入」** 点按钮一键写入，安全合并绝不覆盖已有其他 MCP 服务。

---

## 核心理念

### 1. 目标驱动中控（Where We Intend To Go vs Where I Am Now）
进入工作台中控可以查看三层数据：
- **顶部双主卡**：
  - **左卡「当前推进（唯一在制产品）」**：坚持一次专注推进 **1 条**内容，从写稿 → 开拍 → 剪辑 → 打包 → 发布一路打穿；已发完的自动进复盘，放弃的进 **「流水线 · 回收站」** 支持随时恢复或一键彻底清空（Clean Slate，重启绝不复活演示数据）。
  - **右卡「目标与进度」**：自定义 **每周发布 KPI**（默认 `3 条/周`，达标变绿、未达标标出距上次发布天数）+ **过去 30 天全平台触达目标**（默认 `100 万` 播放），自动用你实测的单期均播帮你算好倒推公式（*按当前单期均触达需发几条 / 若打到 10 万均播只需发几条*）。
- **中间「数据趋势」**：左侧看全平台总粉丝占比构成条，右侧一键切换 **每期触达（播放量）** / **每日涨掉粉（双向柱状图）** / **累计总粉丝**。
- **底部「各平台趋势」**：支持 **12 平台按需启用**（抖音、小红书、B 站、视频号、YouTube、X、公众号、TikTok、Instagram、Threads、LinkedIn、Meta），已接入平台同时展示真实粉丝与实测总播放，未接入平台安静显示「未接入」。

### 2. 工厂流水线 + 6 大极简工作台 + 3 套声明式 SOP 模板
专业模式保留 6 个工作台，单条内容在写稿 / 审稿 / 剪辑 / 打包 / 发布顶部共用统一 6 工位进度条：

```text
[ 中控（总览 · 流水线/回收站） | 选题（日报/对标 · 选题与写稿） | 剪辑（剪辑工作台 · 视觉素材库） | 发布（标题封面 · 一键填表） | 运营（转化漏斗 · 评论雷达 · AI 分身） | 复盘（同龄/抖音深度分析） ]
```

内置 3 套数据驱动 SOP：`talk_video`（口播视频主流程）、`screen_or_broll`（非口播/录屏混剪）、`text_card`（纯图文/英文短帖）；全站配备毛玻璃自定义下拉组件、顶部流光活动条、右下角实时任务计时胶囊与可静音 Web Audio 点击微交互反馈。

---

## 长什么样

所有截图均由仓库内置的脱敏脚本 [`scripts/capture-readme-screenshots.sh`](scripts/capture-readme-screenshots.sh) 在隔离临时目录实跑生成，零个人路径或账号隐私。

### 01 · 选题（日报 · 对标爆款 · 选题与写稿）

| | |
|---|---|
| ![找日报与对标](docs/screenshots/01-source.jpg) | ![选题池与写稿骨架](docs/screenshots/01-topics.jpg) |
| **输入（in）**：只读挂载本地 Obsidian AI 日报（自动置顶 **💰 搞钱与增长亮点**，仅提炼变现金额与粉丝/播放/用户增长数据）与对标爆款库（支持贴主页/口令/单条视频反查作者、抖音雪花 ID 还原真实发布时间、历史归档 + 每日增量自动转写与 AI 拆解），一键 `+ 加入选题`。 | **推进**：明确区分「草稿中」与「已定稿 · 待开拍」，支持全屏提词器、本机 AI 钩子与三路审稿。 |

### 02 · 剪辑（双模式本地剪辑台）与 发布（12 平台按需半自动填表）

| | |
|---|---|
| ![双模式本地剪辑台](docs/screenshots/02-cut.jpg) | ![12 平台自研 CDP 自动填表](docs/screenshots/03-publish.jpg) |
| **双模式剪辑（零剪映精剪）**：默认「一键粗剪」（`mlx-whisper` 离线转写 → 删口误/压停顿/全片 AI 挑连续 Hook 且避开前 30s 开场 → **AI 错别字校对** → `-16 LUFS` 烧字幕 + 可选 `16:9` 适配 + 英文 `.srt`）；切「高级动效」支持轻/中/重档位与独立剪辑 Agent 排镜头表；内置 2,656 款紧凑缩略图视觉素材库（含 124 款视频模板悬停预览）。 | **输出（out）**：6 动机备选标题（选定后自动同步各中文平台标题与 `final/上传/文案.txt`）+ **棚拍级封面工坊（macOS Vision 挑高分生动帧 + Codex `image_gen` 3:4/4:3 + 16:9 自动垫边，保留 1 秒本地版兜底）** + 分平台文案**在线编辑 / 一键复制 / 固定默认话题预设** + 内置成片播放器 + 按已登录平台勾选批量填表。 |

### 03 · 运营转化闭环（漏斗 · 评论雷达 · 抖音 AI 分身）与 诚实复盘

| | |
|---|---|
| ![运营转化漏斗与抖音 AI 分身](docs/screenshots/08-ops.jpg) | ![复盘与数据洞察](docs/screenshots/04-review-empty.jpg) |
| **运营闭环**：按高意向潜客与转化率（Keep vs. Revisit）评估单条作品、评论区统计需求聚类与内联 `钩/干/问` 切换、兼容 `douyin-open-cli v1.0.11` 创作者中心回评流，以及官方托管 **抖音 AI 分身控制台**（三大端内场景独立开关 + 3 阶转化人设）。 | **零假数据与深度复盘**：尚未采集时如实空态；采集后自动做跨平台单期归并（支持手动合并/拆分）、抖音 2s 留存 / 5s 完播 / 均看 / 封面点击 / 单条涨粉体检与可视化高管周报。 |

### 04 · Obsidian 知识库与系统总览（12 平台体检 + MCP 一键接入）

| | |
|---|---|
| ![Obsidian 三栏知识库](docs/screenshots/05-kb.jpg) | ![系统总览与平台体检](docs/screenshots/06-settings.jpg) |
| **知识库**：3 栏只读视图直观展示挂载的 Obsidian 文件夹，按文件夹控制 AI 参考范围。 | **系统台**：一屏看清守护进程、Obsidian 挂载、专用 Chrome `:9333`、12 平台开关、抖音 CLI 扫码登录、全局/剪辑 Agent 拆分与 **MCP 一键接入（Antigravity / Claude Code / Codex）**。 |

<p align="center"><img src="docs/screenshots/07-dashboard-full.jpg" alt="中控大屏完整视图预览" width="920"></p>
<p align="center"><sub>中控大屏完整视图：顶部「当前推进 + 目标进度 KPI」，中间「数据趋势（每期触达 / 涨掉粉 / 总粉丝）」，底部 12 平台实测卡片。</sub></p>

---

## 架构

```text
┌──────────────────────────────┐     ┌───────────────────────────────────────────────┐
│ 外部 Agent (MCP Client)       │     │ Park Studio 本地核心 (FastAPI + SQLite :8792)  │
│ • Antigravity / Claude /     │────▶│  • workflow.py  SOP 状态机 + 3 套流程模板      │
│   Codex / Cursor (stdio MCP) │     │  • events.py    SSE Live Canvas 实时事件总线   │
└──────────────────────────────┘     │  • cutter.py    mlx-whisper + ffmpeg 粗剪/动效 │
                                     │  • covers.py    3 比例封面 + 英文杂志图文卡    │
┌──────────────────────────────┐     │  • publisher.py 12 平台按需 CDP 严格填表       │
│ 本地只读输入                  │────▶│  • metrics.py   粉丝/触达/留存采集与每周 KPI   │
│ • Obsidian 日报/知识库/对标   │     └──────────────────────┬────────────────────────┘
│ • 原片 .mp4/.mov / .srt      │                            │
└──────────────────────────────┘            ┌───────────────┼───────────────┐
                                            ▼               ▼               ▼
                                 ┌──────────────────┐ ┌───────────┐ ┌───────────────┐
                                 │ 浏览器 localhost │ │ 统一工程  │ │ 专用 Chrome   │
                                 │ 或 macOS 原生壳  │ │ final/上传│ │ CDP (:9333)   │
                                 │ (SSE 实时联动)   │ │ 成片+封面 │ │ 隔离 Profile  │
                                 └──────────────────┘ └───────────┘ └───────────────┘
```

---

## 快速开始

### 方式 A：一行源码安装 + 三模式按需启动（Full / Content Only / OPS Only）

```bash
git clone https://github.com/zinan92/park-studio.git
cd park-studio
bash scripts/install.sh

# 或按电脑分工选择 Root 级部署模式（也支持环境变量 PARK_STUDIO_MODE=full|content|ops）：
park-studio serve --mode full      # 完整模式（默认：内容生产 + 运营闭环）
park-studio serve --mode content   # 纯内容模式（/content：拍片、剪辑、封面、发布）
park-studio serve --mode ops       # 纯运营模式（/ops：小红书/抖音/视频号/X 评论与私信聚合收件箱）
```

启动后浏览器打开 `http://127.0.0.1:8792/` 即可使用。想让它**开机后台静默常驻**（不用开桌面 App 壳子，`localhost:8792` 和 MCP 永远在线）：

```bash
# 1. 环境体检
park-studio doctor

# 2. 注册 MCP 到你的外部 Agent（三选一或全装）
park-studio mcp install antigravity
park-studio mcp install claude
park-studio mcp install codex
```

在网页 `● 系统` 点 **「生成 macOS 开机自启」**（或在 Python 调用 `daemon.install_launchd(port=8792, load=True)`），会自动生成 600 权限的 `~/Library/LaunchAgents/com.parkstudio.server.plist` 并完整继承 `PATH` 与环境变量。

### 方式 B：下载 macOS 原生桌面安装包（Universal 双架构 DMG）

从 [Releases](https://github.com/zinan92/park-studio/releases/latest) 下载 `Park-Studio.dmg`（纯原生 Swift `WKWebView` 壳 + 内嵌后端，需本机已装 Python 3.11+），拖入「应用程序」双击打开；或源码目录运行 `bash scripts/build-macos-app.sh` 本地打包。

### 方式 C：交给你的 Coding Agent 自动安装

把 [`agent-install.md`](agent-install.md) 或下面这句话直接发给 Antigravity / Claude Code / Codex / Cursor：

```text
请帮我把 https://github.com/zinan92/park-studio 克隆到本地，用 venv 执行 pip install -e .，跑一遍 `park-studio doctor` 检查依赖，在 http://127.0.0.1:8792 启动服务，并运行 `park-studio mcp install` 接入我的 MCP 配置。
```

### 方式 D：启动「云 SaaS + 本地 Client」极简版（Lite / 手机扫码带走）

```bash
# 1. 本地打开 4 步极简版（自带内置演示云 + 本机 FFmpeg 剪辑）
park-studio serve --host 0.0.0.0 --port 8792
# 浏览器打开 http://127.0.0.1:8792/lite

# 2. 独立部署公网云端 SaaS 服务（支持账号、点数、白标合伙人 & 公测 /lite）
park-studio cloud --with-lite --host 0.0.0.0 --port 8793

# 3. 打包白标 macOS 本地客户端（内嵌 FFmpeg，默认启动 /lite）
BRAND_NAME="Park Studio Lite" PARTNER_CODE="PARK" bash scripts/build-lite-client.sh
# Windows 用户可直接运行 PowerShell：scripts/install-lite.ps1
```

### 跨电脑迁移登录态与数据（无需全平台重新扫码）

```bash
# 旧电脑导出（已解密 Cookies，600 权限）
park-studio cookies export ~/Desktop/park-cookies.json

# 新电脑导入 + 复制 ~/.park-studio/studio.db
park-studio cookies import ~/Downloads/park-cookies.json
```

---

## 功能一览

| 模块 | 核心能力 | 交付产物 |
|---|---|---|
| **中控 & 后台巡检引擎** | 唯一在制焦点卡、每周发布 KPI（默认 3 条/周）+ 30 天触达目标倒推公式、静默后台巡检（原片监听目录 `~/Movies/ParkStudio/Inbox`、每日对标同步与近 7 天新片自动转写拆解、24h/72h 爆款信号、静默护栏 `17:30–11:00`）与 **流水线 · 回收站** | 目标进度盘、Clean Slate 回收站、实时活动进度胶囊 |
| **简洁版 Lite & 云端 SaaS** | 面向普通用户的零 Agent 4 步工作流（`1 拆爆款 → 2 本地 FFmpeg 剪辑（含无声录屏）→ 3 6 标题+3 比例本地封面+5 平台文案 → 4 二维码手机带走`），配套独立云端鉴权/点数/白标合伙人分成服务与 Mac/Win 打包脚本 | `/lite` 客户端、`/handoff/{token}` 手机页、云端 SaaS API |
| **CEO 驾驶舱 & SSoT 正本** | 右上角常驻 `CEO`（`#ceo`）实时直读外部 `Wendy.md` 与 `Loop Design.md` 正本、实时 4 阶 Chain of Evals 断点定位、三类资源试做与永久产出沉淀日志 | 唯一核心矛盾诊断、经营沉淀日志、`studio_get_ceo_context` |
| **Agent MCP & SSE** | **20 个标准 MCP Tools**（零额外依赖 stdio）、3 套 SOP 模板、严格人机硬边界、`GET /api/events` SSE 面板实时联动 | 外部 Agent 直接驱动整条流程，面板边聊边预览 |
| **选题 · 搞钱亮点 · 自动对标** | Obsidian AI 日报（自动置顶 **💰 搞钱与增长亮点**，只抽变现金额与涨粉/播放/用户增长数字）、智能对标解析（主页/口令/单条视频反查作者 + 对标/老师分类 + 抖音雪花 ID 还原真实发布时间 + 历史归档 & 每日增量自动转写拆解）、2,656 款紧凑视觉素材库与三路审稿 | 选题卡片、口播定稿、原地拆解+逐字稿、标准工程目录 |
| **双模式剪辑 + Editroom 桥接** | 一键粗剪（`mlx-whisper` / `faster-whisper` 转写 → 删口误/压停顿/全片最多 600 句 AI 挑连续合并 Hook → **AI 字幕错别字校对** → `-16 LUFS` 渲染 + 可选 `16:9` 无裁切适配 + 英文 `.srt`）、**最后阶段可选直连 Editroom MCP（`:47920`）装配多轨时间轴供 GUI 微调并回流成片** | `faststart` 成片 `.mp4` + 帧对齐 `editSpec` + `worktable.json` |
| **棚拍封面工坊 + 12 平台打包与发布** | **macOS Vision (`face_quality.swift`) 自动挑高分人像帧（含录屏小窗自动裁切）+ `word_breaks.swift` 智能断行 + Codex `image_gen` 棚拍 3:4/4:3 并垫 16:9**；选标题自动同步各平台并落盘 `final/上传/文案.txt`；分平台文案支持在线编辑、一键复制与默认固定话题预设；**`PlatformCLIAdapter`（`douyin-open-cli v1.0.11`）+ 按勾选已登录平台并发 CDP 填表** | 棚拍级 3 比例封面、`文案.txt`、英文图文卡、`publish.json`、提交前存档图 |
| **运营转化闭环 & 抖音 AI 分身** | 单条作品转化效率榜（Keep vs. Revisit）、评论区高意向与需求聚类雷达（内联 `钩/干/问` 切换 + 创作者中心回评流）、官方托管 **抖音 AI 分身控制台**（AI 聊天 / 私信 / 评论区 `@` 触发三大场景独立开关 + 3 阶转化人设） | 高意向线索池、需求聚类看板、AI 分身在线配置 |
| **全网真实复盘** | 抖音（CLI + CDP 混合合并，含 2s 留存 / 5s 完播 / 均看 / 封面点击 / 单条涨粉）、小红书、B 站、视频号、YouTube、X、公众号、LinkedIn 等真实采数；手动合并/拆分期次；可视化高管周报；`中 / EN` 双语界面 + 全站微交互与点击音效 | 同龄复盘表、留存散点图、可复制高管周报 |

---

## 安全边界

- **内容灵魂归人**：SOP 与 MCP 规则明确约束 Agent 绝不代写初稿、不替人拍板最终标题与发布。
- **国内 4 家平台绝不代点最终发布**：抖音、小红书、B 站、视频号严格停在「视频已传、标题文案与话题已填、已截提交前存档图」，必须由创作者亲自核对并点击 Approve/发布。
- **Obsidian 笔记库严格只读**：绝不修改、重命名或删除你的任何笔记。
- **不碰你的日常浏览器**：多平台自动化运行在独立目录 `~/.park-studio/chrome-profile`（CDP `:9333`）。
- **开源仓库零个人隐私**：个人配置、数据库、Cookie 与 `launchd` plist（`600` 权限）全部留在你本机。

---

## API 参考

本地服务默认监听 `http://127.0.0.1:8792`：

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/health` | 健康检查（含数据目录、Obsidian 与本地 AI 引擎探测） |
| `GET` | `/api/bootstrap` | 一次性加载配置、KPI、流水线、SOP 状态、12 平台与全量复盘 |
| `GET` | `/api/events` | **SSE Live Canvas 实时事件流**（MCP / API 写操作实时推送到前端） |
| `GET` | `/api/workflow/status` | 获取当前唯一在制项、SOP 工位、每周 KPI、30 天触达与 `nextForAgent` 指令 |
| `POST` | `/api/workflow/start` | 登记用户自己写好的选题与稿子，建立唯一在制 Item |
| `POST` | `/api/workflow/ingest-video` | 接管录好的原片 → 转写 + 判口播/A-B roll + 前 3 秒 Hook 建议 + 6 动机标题 |
| `POST` | `/api/workflow/decide` | 录入人类拍板（标题、Hook、`light/medium/heavy` 动效档位、封面想法） |
| `POST` | `/api/workflow/produce` | 按拍板出片（Editroom 在线且中/重动效时交棒多轨时间轴，否则直出封面与全平台文案） |
| `POST` | `/api/workflow/sync-editroom-export` | 回流 Editroom GUI 微调导出的成片路径，自动续跑封面与文案打包 |
| `POST` | `/api/workflow/prepare-publish` | 统一触发官方 CLI 预检 / 专用 Chrome 并行填表（带断点续传、流式等封面与防误触保护） |
| `POST` | `/api/cut/{id}/proofread` · `/api/cut/{id}/render` | 烧字幕前 AI 错别字校对（只改错字不改原话）与一键粗剪渲染（支持连续合并 Hook 与 `16:9` 适配） |
| `POST/PATCH` | `/api/publish/{id}/generate-covers` · `/api/publish/{id}/platform-copy` | 棚拍级（Vision + Codex `image_gen`）/ 本地 1 秒 3 比例封面，以及单平台文案在线编辑、保存默认话题并自动落盘 `文案.txt` |
| `POST` | `/api/system/open-folder` | 在本地访达/文件管理器中一键打开 `final/上传/` 打包目录 |
| `GET/POST` | `/api/cli-adapters` · `/api/cli-adapters/{pid}/login-begin` | 查看各平台官方 CLI 能力路由状态（`douyin-open-cli v1.0.11`）与内联二维码扫码登录 |
| `GET/POST` | `/api/ceo` · `/api/ceo/logs` | 实时读取 `Wendy.md` / `Loop Design.md` 正本、计算 4 阶 Chain of Evals 与沉淀 CEO 决策日志 |
| `POST` | `/api/ops/comments/scan-cdp` | 只读扫描抖音创作者中心评论与评论者主页简介，自动双维分级 `S/A/B/C` 商机 |
| `GET/POST` | `/lite` · `/api/lite/*` · `/handoff/{token}` | Park Studio Lite 极简 4 步本地剪辑引擎、无声/有声视频导入导出、本地封面与二维码手机接收页 |
| `GET/POST` | `/cloud/api/*` | 独立云端 SaaS 服务（注册/登录/一键体验、点数账本、白标合伙人分成统计、云端拆爆款/ASR/包装） |
| `GET/POST` | `/api/ops/overview` · `/api/ops/avatar` · `/api/ops/comments/*` | 运营转化漏斗、评论区真老板雷达与需求聚类、抖音官方 AI 分身控制台 |
| `POST` | `/api/benchmarks/accounts/resolve` · `/api/benchmarks/auto-teardown` | 智能解析主页/口令/单条视频反查作者，以及按真实发布日触发近 7 天新片自动转写与 AI 拆解 |
| `GET/POST` | `/api/inbox` · `/api/proactive/scan` | 后台主动巡检（原片监听、每日对标同步+自动拆解、24h/72h 爆款信号）与提醒队列 |
| `GET/POST` | `/api/editroom/status` · `/api/editroom/install-mcp` | 探测本机 Editroom 在线状态或一键写入 Editroom MCP 配置 |
| `GET` | `/api/pipeline` | 获取进行中流水线 + 统一回收站/已归档列表 |
| `POST` | `/api/lifecycle/archive` | 归档已发作品进复盘，或移出放弃项进回收站 |
| `POST` | `/api/lifecycle/purge` | 彻底清空回收站单条或全部（Clean Slate，绝不影响复盘真实作品数据） |
| `GET/POST` | `/api/mcp/config` · `/api/mcp/install` | 获取 MCP 配置片段或一键写入 Antigravity / Claude Code / Codex |
| `POST` | `/api/collect/followers` · `/api/collect/metrics` | 采集已启用平台真实粉丝与作品播放/留存数据 |

---

## 项目结构

```text
park-studio/
├── src/park_studio/
│   ├── app.py            # FastAPI 主路由（SSE / SOP / MCP / Lite / Cloud / 剪辑 / 发布 / 复盘）
│   ├── cloud_server.py   # 独立云端 SaaS（账号、点数账本、白标合伙人分成、云端 AI / 3MB 音频 ASR）
│   ├── lite_client.py    # 面向普通用户的 4 步极简本地剪辑引擎 + 局域网/公网二维码 Phone Handoff
│   ├── ceo_loop.py       # CEO (Loop Designer) SSoT 正本直读引擎（Wendy.md / Loop Design.md）与 Chain of Evals
│   ├── today.py          # 每日 120 分钟专注计划、计时器、外部资源试做与经营记录
│   ├── business.py       # 客户来源归因、咨询与支付凭证防重实收总账
│   ├── receipts.py       # 本人确认 / 平台作品核实 / 归档三态发布回执
│   ├── workflow.py       # 统一 SOP 状态机与 3 套声明式流程模板
│   ├── mcp_server.py     # 标准 MCP Server（JSON-RPC 2.0 over stdio · 20 Tools + 一键安装）
│   ├── events.py         # 线程安全 SSE Live Canvas 事件总线
│   ├── editroom.py       # Editroom MCP 最后阶段桥接、在线探测与帧对齐 editSpec 编译
│   ├── platform_cli.py   # 统一官方平台 CLI 能力路由层（适配 douyin-open-cli v1.0.11 → CDP 自动回退）
│   ├── operations.py     # 运营转化漏斗、评论高意向与需求聚类雷达、抖音官方 AI 分身控制台
│   ├── proactive.py      # 后台巡检引擎（原片监听、每日对标增量自动转写拆解、24h/72h 爆款信号、静默时段）
│   ├── daemon.py         # macOS launchd 开机后台常驻守护（继承 PATH 与环境变量）
│   ├── ai.py             # 多后端 AI 引擎（Gemini API 自动重试 / agy / Claude / Codex / API）
│   ├── cutter.py         # 双模式本地剪辑引擎 + 后台任务队列 + 自动落盘
│   ├── covers.py         # 棚拍级封面工坊（Vision 挑帧 + Codex image_gen + 16:9 垫边）+ 本地极速封面 + 英文图文卡
│   ├── native/           # macOS 原生 Swift 工具（face_quality.swift 人脸打分 / word_breaks.swift 中文分词）
│   ├── videocut.py       # 停顿/重来/语气词分析、连续 Hook 合并、16:9 适配与 ffmpeg 滤镜图 + ASS 字幕
│   ├── cdp.py            # 100% MIT 自研 Chrome DevTools Protocol 客户端 + Cookie 导出/导入
│   ├── publisher.py      # 官方 CLI + 12 平台并发 CDP 发布引擎（断点续传、流式等封面、安全守卫）
│   ├── metrics.py        # 官方 CLI + CDP 混合合并的作品触达、留存采集与每周 KPI 计算
│   ├── benchmarks.py     # 智能对标解析、雪花 ID 真实发布日还原、每日增量自动转写与 7 角度拆解
│   ├── materials.py      # 开箱内置 2,656 款全量视觉素材库 + bundled_catalog/ 预览图与视频样片（支持自定义目录覆盖）
│   ├── vault.py          # Obsidian 只读扫描、AI 日报 💰 搞钱与增长亮点提取与知识库检索
│   └── static/           # 原生零构建前端（玻璃态下拉、实时活动进度胶囊、Web Audio 交互音效 + SSE）
├── desktop/macos/        # 原生 Swift WKWebView 桌面壳源码
├── scripts/              # 安装脚本、DMG 打包、白标 Lite 客户端打包（Mac/Win）、官网部署与截图脚本
└── tests/                # 100 项自动化测试
```

---

## 验证与测试

仓库自带 **[100 项自动化测试](tests/)**（覆盖 20 个 MCP 工具协议、Cloud SaaS 鉴权/点数/合伙人分成、Park Studio Lite 真实 FFmpeg 有声与无声视频本地渲染 + 3 比例封面 + 手机扫码 Handoff、CEO SSoT 正本热重载与评论区真老板双维分层、SOP 状态机与 SSE 广播、并发发布与防误触守卫、以及 AI 日报搞钱增长亮点与对标自动拆解）：

```bash
PYTHONPATH=src python3 -m pytest -v
# ==================== 100 passed ====================
```

---

## For AI Agents

Park Studio 原生支持 **MCP（Model Context Protocol）**，推荐外部 Agent 优先通过 MCP 接入，而不是手拼 HTTP 请求：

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

### Capability Contract

```yaml
name: park-studio
version: 0.8.0
protocol: mcp-stdio-jsonrpc-2.0 + http-rest + sse
api_base_url: http://127.0.0.1:8792
live_events: GET /api/events
capability:
  summary: Agent-First Local Creator OS uniting Weekly KPI & 30d Reach Tracking, SOP State Machine (3 templates), Dual-Mode Local Video Cutting, 3-Ratio Covers & ZH->EN Localization, 12-Platform Opt-In CDP Draft Auto-Fill, and Real Cross-Platform Analytics.
  human_boundaries:
    - "NEVER invent topics or write first-draft scripts for the creator — script & shooting belong to the human."
    - "Motion intensity is chosen only as light / medium / heavy — never ask the human to pick per-shot effects."
    - "Always provide 6 motive-based title candidates for the human to pick 1 (or write their own) and ask for 1-sentence cover_input."
    - "Always stop before final publish — every platform requires human approval."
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

---

<div align="center">

*写稿与表达归你，后期、包装、多平台分发与触达追踪交给本地 Agent — 原片与经营记录保存在本机，外部 AI 服务按配置处理输入。*

</div>
