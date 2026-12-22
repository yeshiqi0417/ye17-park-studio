/* Park Studio Lite — Zero-Agent 4-Step Creator Client (Cloud SaaS + Local FFmpeg) */
(function () {
  'use strict';

  const S = {
    step: 1,
    engine: null,
    branding: null,
    cloudUser: null,
    cloudApiUrl: '',
    projects: [],
    proj: null,
    handoff: null,
    activePlat: 'douyin',
    busy: '',
  };

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function toast(msg, kind = '') {
    const root = document.getElementById('liteToasts');
    if (!root) return;
    const el = document.createElement('div');
    el.className = `lt-toast ${kind}`;
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => el.remove(), 3200);
  }

  async function api(method, url, body) {
    const opts = { method, headers: {} };
    try {
      const tok = localStorage.getItem('ps:cloudToken') || '';
      if (tok) opts.headers['Authorization'] = `Bearer ${tok}`;
    } catch (_) {}
    if (body instanceof FormData) {
      opts.body = body;
    } else if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const r = await fetch(url, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || data.error || `HTTP ${r.status}`);
    if (data && data.token) {
      try { localStorage.setItem('ps:cloudToken', data.token); } catch (_) {}
    }
    return data;
  }

  async function boot() {
    renderLoading('正在连接本机剪辑引擎与云端服务…');
    try {
      const st = await api('GET', '/api/lite/status');
      S.engine = st.engine;
      S.branding = st.branding;
      S.cloudUser = st.cloudUser;
      S.cloudApiUrl = st.cloudApiUrl;
      S.projects = st.projects || [];
      if (S.branding?.brandName) document.title = `${S.branding.brandName} · 云端 AI + 本地极速剪辑`;
      if (S.projects.length) {
        const loaded = await api('GET', `/api/lite/projects/${encodeURIComponent(S.projects[0].id)}`);
        S.proj = loaded.project;
        S.step = Math.min(4, Math.max(1, Number(S.proj.step || 1)));
      } else {
        const created = await api('POST', '/api/lite/projects', { title: '我的第一条视频' });
        S.proj = created.project;
        S.projects = [{ id: S.proj.id, title: S.proj.title, step: 1 }];
      }
      render();
      if (S.step === 4 && S.proj) generateHandoff();
    } catch (err) {
      renderLoading(`启动失败：${err.message}`);
    }
  }

  function renderLoading(msg) {
    const el = document.getElementById('liteApp');
    if (el) el.innerHTML = `<div class="lt-main"><div class="lt-card" style="text-align:center;padding:48px">${esc(msg)}</div></div>`;
  }

  async function refreshStatus() {
    const st = await api('GET', '/api/lite/status');
    S.engine = st.engine;
    S.branding = st.branding;
    S.cloudUser = st.cloudUser;
    S.projects = st.projects || [];
  }

  async function switchProject(id) {
    const res = await api('GET', `/api/lite/projects/${encodeURIComponent(id)}`);
    S.proj = res.project;
    S.handoff = null;
    S.step = Math.min(4, Math.max(1, Number(S.proj.step || 1)));
    render();
  }

  async function createNewProject() {
    const res = await api('POST', '/api/lite/projects', { title: '新视频作品' });
    S.proj = res.project;
    S.handoff = null;
    S.step = 1;
    await refreshStatus();
    render();
    toast('已新建空白作品', 'good');
  }

  function stepDone(n) {
    const p = S.proj || {};
    if (n === 1) return !!p.teardown;
    if (n === 2) return !!p.outputVideoPath;
    if (n === 3) return !!p.package;
    if (n === 4) return !!p.handoffToken;
    return false;
  }

  function renderStep1() {
    const p = S.proj || {};
    const td = p.teardown;
    return `
      <section class="lt-card lt-hero">
        <div class="lt-between">
          <div>
            <div class="lt-pill accent" style="margin-bottom:8px">第 1 步 · 零 Agent 门槛 · 云端 AI 拆爆款</div>
            <h1 class="lt-h1">粘贴 1 条爆款链接或文字，10 秒拆出能直接拍的切口</h1>
            <p class="lt-sub">不需要装 Claude / Codex / Python。你只负责选角度开口拍，不想拆爆款也可以直接跳过进入本地剪辑。</p>
          </div>
          <button class="lt-btn" id="btnSkipToCut">已拍好原片 → 直接剪辑 ›</button>
        </div>
        <div class="lt-stack" style="margin-top:16px">
          <div class="lt-row">
            <input class="lt-input lt-grow" id="tdUrl" value="${esc(p.sourceUrl || '')}" placeholder="粘贴抖音 / 小红书 / B站 / YouTube 爆款链接（选填）">
            <button class="lt-btn primary" id="btnRunTeardown" ${S.busy ? 'disabled' : ''}>${S.busy === 'teardown' ? '云端 AI 拆解中…' : '✨ 一键拆爆款（5 点）'}</button>
          </div>
          <textarea class="lt-textarea" id="tdText" rows="3" placeholder="或者直接粘贴爆款文案 / 你的灵感笔记（粘贴文字无需联网抓取，100% 稳定）"></textarea>
        </div>
      </section>

      ${td ? `
      <section class="lt-card lt-stack">
        <div class="lt-between">
          <div>
            <span class="lt-pill good">✓ 拆解完成</span>
            <h2 style="margin:8px 0 0;font-size:18px">${esc(td.title || p.title)}</h2>
          </div>
          <button class="lt-btn primary" id="btnNextFromTd">选定切口 → 进入第 2 步本地剪辑 ›</button>
        </div>
        <div class="lt-grid2">
          <div style="padding:14px;border-radius:12px;background:var(--sunk);border:1px solid var(--line-soft)">
            <div class="lt-pill accent" style="margin-bottom:6px">前 3 秒黄金钩子</div>
            <div style="font-size:13.5px;line-height:1.65">${esc(td.hook || '')}</div>
          </div>
          <div style="padding:14px;border-radius:12px;background:var(--sunk);border:1px solid var(--line-soft)">
            <div class="lt-pill warn" style="margin-bottom:6px">为什么这条能爆</div>
            <div style="font-size:13.5px;line-height:1.65">${esc(Array.isArray(td.whyHit) ? td.whyHit.join('；') : (td.whyHit || ''))}</div>
          </div>
        </div>
        <div>
          <div style="font-size:12.5px;color:var(--ink-3);margin-bottom:8px">节奏骨架</div>
          <div class="lt-stack" style="gap:6px">
            ${(td.structure || []).map((s, i) => `<div style="padding:8px 12px;border-radius:9px;background:var(--sunk);font-size:13px"><b class="lt-mono" style="color:var(--accent);margin-right:8px">0${i + 1}</b>${esc(s)}</div>`).join('')}
          </div>
        </div>
        <div>
          <div style="font-size:12.5px;color:var(--ink-3);margin-bottom:8px">点任意 1 个切口直接设为本期主题并去剪辑：</div>
          <div class="lt-grid3">
            ${(td.angles || []).map((a, i) => `<div class="lt-title-card" data-pick-angle="${i}">
              <div class="lt-pill accent" style="margin-bottom:6px">切口 ${i + 1}</div>
              <div style="font-size:13.5px;line-height:1.55;font-weight:600">${esc(a)}</div>
            </div>`).join('')}
          </div>
        </div>
      </section>` : ''}
    `;
  }

  function renderStep2() {
    const p = S.proj || {};
    const hasSrc = !!p.videoPath;
    const hasOut = !!p.outputVideoPath;
    const info = p.videoInfo || {};
    const outInfo = p.outputInfo || {};
    const lines = p.lines || [];
    const droppedCnt = lines.filter(l => l.drop).length;

    return `
      <section class="lt-card lt-hero">
        <div class="lt-between">
          <div>
            <div class="lt-pill good" style="margin-bottom:8px">第 2 步 · 云端转写 + 本地 FFmpeg 剪辑（原片永不上传）</div>
            <h1 class="lt-h1">拖入原片 → 删文字就是剪视频 → 本机秒出成片</h1>
            <p class="lt-sub">2GB 4K 视频全程留在你电脑硬盘；本机 FFmpeg 仅抽出 ~2MB 压缩音频发给云端转写，最终粗剪与烧字幕全部在本机硬件完成（零云端算力费）。</p>
          </div>
          <span class="lt-pill ${S.engine?.ffmpegReady ? 'good' : 'warn'}"><span class="lt-dot"></span>${S.engine?.ffmpegReady ? '本机 FFmpeg 就绪' : '未检测到 FFmpeg'}</span>
        </div>
      </section>

      ${!hasSrc ? `
      <section class="lt-card">
        <div class="lt-dropzone" id="dropZone">
          <div style="font-size:32px;margin-bottom:8px">🎬</div>
          <div style="font-size:16px;font-weight:720;margin-bottom:6px">${S.busy === 'upload' ? `正在导入视频… ${S.uploadPct || 0}%` : '拖拽原片视频到这里，或点击选择视频文件'}</div>
          <div class="lt-sub">${S.engine?.publicHosted ? '支持 .mp4 / .mov / .m4v / .mkv / .webm（含无声录屏 · 公测版单条上限 150MB）' : '支持 .mp4 / .mov / .m4v / .mkv / .webm（含无声录屏 · 仅保存在本机，绝不上传云端）'}</div>
          ${S.busy === 'upload' ? `<div style="max-width:340px;margin:14px auto 0;height:6px;border-radius:99px;background:var(--line);overflow:hidden"><div id="uploadProgBar" style="height:100%;width:${S.uploadPct || 5}%;background:var(--accent);transition:width .15s"></div></div>` : ''}
          <input type="file" id="fileInput" accept=".mp4,.mov,.m4v,.mkv,.webm,.avi,.ts,video/*" style="display:none">
        </div>
        ${S.engine?.publicHosted ? '' : `<div class="lt-row" style="margin-top:14px">
          <input class="lt-input lt-grow lt-mono" id="localPathInput" placeholder="或者直接粘贴本机视频绝对路径（零拷贝直接引用，适合 4K 大原片）">
          <button class="lt-btn" id="btnAttachPath" ${S.busy ? 'disabled' : ''}>零拷贝导入路径</button>
        </div>`}
      </section>` : `
      <div class="lt-grid2">
        <section class="lt-card lt-stack">
          <div class="lt-between">
            <b>${hasOut ? '已导出成片预览（本地）' : '原片预览（本地）'}</b>
            <div class="lt-row">
              <button class="lt-btn s" id="btnReplaceVideo">换原片</button>
              <input type="file" id="fileInput" accept=".mp4,.mov,.m4v,.mkv,.webm" style="display:none">
            </div>
          </div>
          <video class="lt-video" controls playsinline src="/api/lite/projects/${encodeURIComponent(p.id)}/media?kind=${hasOut ? 'output' : 'source'}&t=${Date.now()}"></video>
          <div class="lt-row">
            <span class="lt-pill lt-mono">${info.width || '—'}×${info.height || '—'}</span>
            <span class="lt-pill lt-mono">原片 ${info.duration ? Number(info.duration).toFixed(1) + 's' : '—'}${info.sizeMb ? ` · ${info.sizeMb} MB` : ''}</span>
            ${info.hasAudio === false ? '<span class="lt-pill warn">无音轨（纯画面/录屏）</span>' : ''}
            ${p.audioInfo ? `<span class="lt-pill good lt-mono">已抽音频 ${p.audioInfo.sizeMb} MB</span>` : ''}
            ${hasOut ? `<span class="lt-pill accent lt-mono">成片 ${outInfo.duration ? Number(outInfo.duration).toFixed(1) + 's' : '就绪'}</span>` : ''}
          </div>
          <div class="lt-row" style="padding-top:6px;border-top:1px solid var(--line-soft)">
            <label class="lt-row" style="gap:6px;font-size:13px;cursor:pointer">
              <input type="checkbox" id="chkBurnSubs" ${p.burnSubs !== false ? 'checked' : ''} style="accent-color:var(--accent)">
              <span>烧录字幕</span>
            </label>
            <select class="lt-select" id="selAspect" style="width:auto;padding:6px 10px;font-size:12.5px">
              <option value="keep" ${(p.aspect || 'keep') === 'keep' ? 'selected' : ''}>保持原比例</option>
              <option value="9x16" ${p.aspect === '9x16' ? 'selected' : ''}>9:16 竖屏（抖音/小红书）</option>
              <option value="16x9" ${p.aspect === '16x9' ? 'selected' : ''}>16:9 横屏（B站/YouTube）</option>
            </select>
            <span class="lt-grow"></span>
            <button class="lt-btn primary" id="btnRenderLocal" ${S.busy ? 'disabled' : ''}>${S.busy === 'render' ? '本机 FFmpeg 渲染中…' : '🎬 本地极速出片（¥0）'}</button>
          </div>
          ${hasOut ? `<button class="lt-btn primary" id="btnGoStep3" style="width:100%">成片已就绪 → 第 3 步：一键生成标题与封面 ›</button>` : ''}
        </section>

        <section class="lt-card lt-stack">
          <div class="lt-between">
            <div>
              <b>文字剪辑台（点击句子 = 删除片段）</b>
              <div class="lt-sub" style="font-size:12px">${lines.length ? `共 ${lines.length} 句 · 已标删 ${droppedCnt} 句 · 引擎：${esc(p.asrEngine || 'cloud')}` : '点右侧按钮，本地抽出 ~2MB 音频送云端秒出逐字稿'}</div>
            </div>
            <button class="lt-btn primary s" id="btnTranscribe" ${S.busy ? 'disabled' : ''}>${S.busy === 'transcribe' ? '抽音频转写中…' : (lines.length ? '重新转写' : '🎙 抽音频并转写（5 点）')}</button>
          </div>
          ${lines.length ? `
            <div class="lt-lines">
              ${lines.map(l => `<div class="lt-line ${l.drop ? 'dropped' : ''}" data-tog-line="${l.idx}">
                <span class="lt-ts">${esc(l.ts)}</span>
                <span class="lt-grow" style="font-size:13.5px;line-height:1.55">${esc(l.text)}</span>
                <span class="lt-pill" style="font-size:11px">${l.drop ? '恢复' : '删'}</span>
              </div>`).join('')}
            </div>` : `
            <div style="padding:42px 18px;text-align:center;border-radius:12px;background:var(--sunk);color:var(--ink-3);font-size:13px;line-height:1.7">
              点击上方 <b>「🎙 抽音频并转写」</b> 后，每句口播都会带时间戳显示在这里。<br>
              点掉口误、停顿和废话，再点「本地极速出片」，FFmpeg 会在几秒内在本机剪出干净成片。<br><br>
              （也可以跳过转写，直接点左下角「本地极速出片」快速封装带 faststart 的成片）
            </div>`}
        </section>
      </div>`}
    `;
  }

  function renderStep3() {
    const p = S.proj || {};
    const pkg = p.package;
    const titles = pkg?.titles || [];
    const selIdx = Number(p.selectedTitleIdx || 0);
    const plats = pkg?.platforms || {};
    const covs = p.covers || {};
    const platNames = { douyin: '抖音', xhs: '小红书', bilibili: 'B 站', channels: '视频号', youtube: 'YouTube' };

    const curPlat = plats[S.activePlat] || plats.douyin || null;
    const pickedTitle = (titles[selIdx]?.title) || p.title || '';
    const fullCopy = curPlat ? `${pickedTitle}\n\n${curPlat.caption || ''}\n${(curPlat.tags || []).join(' ')}`.trim() : '';

    return `
      <section class="lt-card lt-hero">
        <div class="lt-between">
          <div>
            <div class="lt-pill accent" style="margin-bottom:8px">第 3 步 · 云端 AI 包装 + 本地三比例封面</div>
            <h1 class="lt-h1">6 选 1 爆款标题 + 3 比例封面 + 5 平台适配文案</h1>
            <p class="lt-sub">自动基于你的口播内容生成多角度标题与各平台文案，并从本地成片抽帧生成 9:16 / 4:3 / 16:9 封面。</p>
          </div>
          <button class="lt-btn primary" id="btnGenPkg" ${S.busy ? 'disabled' : ''}>${S.busy === 'package' ? '生成包装中…' : '✨ 一键生成标题/封面/文案（3 点）'}</button>
        </div>
        <div class="lt-grid2" style="margin-top:14px">
          <div>
            <label class="lt-sub" style="font-size:12px;display:block;margin-bottom:4px">作品主题 / 核心标题</label>
            <input class="lt-input" id="pkgTitleIn" value="${esc(p.title || '')}" placeholder="输入你这期视频的核心主题">
          </div>
          <div>
            <label class="lt-sub" style="font-size:12px;display:block;margin-bottom:4px">封面大字一句话（留空由 AI 自动提炼）</label>
            <input class="lt-input" id="pkgCoverIn" value="${esc(p.coverHeadline || '')}" placeholder="例如：3 分钟本地极速剪片">
          </div>
        </div>
      </section>

      ${pkg ? `
      <section class="lt-card lt-stack">
        <div class="lt-between">
          <b>1. 选 1 个主标题（点击切换）</b>
          <button class="lt-btn primary s" id="btnGoStep4">进入第 4 步：手机扫码带走 ›</button>
        </div>
        <div class="lt-grid3">
          ${titles.map((t, i) => `<div class="lt-title-card ${i === selIdx ? 'on' : ''}" data-pick-title="${i}">
            <div class="lt-between" style="margin-bottom:6px">
              <span class="lt-pill accent">${esc(t.angle || `备选 ${i + 1}`)}</span>
              ${i === selIdx ? '<span class="lt-pill good">✓ 已选</span>' : ''}
            </div>
            <div style="font-size:14px;font-weight:700;line-height:1.45">${esc(t.title || '')}</div>
            ${t.coverLine ? `<div class="lt-sub" style="font-size:12px;margin-top:5px">封面字：${esc(t.coverLine)}</div>` : ''}
          </div>`).join('')}
        </div>
      </section>

      ${Object.keys(covs).length ? `
      <section class="lt-card lt-stack">
        <b>2. 本机生成的三比例封面</b>
        <div class="lt-grid3">
          ${[['9x16', '竖屏 9:16 · 抖音 / 小红书'], ['4x3', '横版 4:3 · 视频号 / 公众号'], ['16x9', '宽屏 16:9 · B站 / YouTube']].filter(([k]) => covs[k]).map(([k, lbl]) => `
            <div class="lt-cover-card">
              <img src="/api/lite/projects/${encodeURIComponent(p.id)}/media?kind=${k}&t=${Date.now()}" alt="${lbl}">
              <div class="lt-between" style="padding:10px 12px">
                <span style="font-size:12px;color:var(--ink-2)">${lbl}</span>
                <a class="lt-btn s" href="/api/lite/projects/${encodeURIComponent(p.id)}/media?kind=${k}" download="cover-${k}.png">下载</a>
              </div>
            </div>`).join('')}
        </div>
      </section>` : ''}

      <section class="lt-card lt-stack">
        <div class="lt-between">
          <b>3. 五平台适配文案与标签</b>
          <div class="lt-row">
            ${Object.entries(platNames).map(([k, lbl]) => `<button class="lt-btn s ${S.activePlat === k ? 'primary' : ''}" data-plat="${k}">${lbl}</button>`).join('')}
          </div>
        </div>
        <pre class="lt-copy-pre">${esc(fullCopy)}</pre>
        <div class="lt-row">
          <button class="lt-btn primary" id="btnCopyPlat">一键复制「${platNames[S.activePlat] || '当前平台'}」文案</button>
          <span class="lt-grow"></span>
          <button class="lt-btn" id="btnGoStep4B">下一步：生成手机扫码发布包 ›</button>
        </div>
      </section>` : ''}
    `;
  }

  function renderStep4() {
    const p = S.proj || {};
    const ho = S.handoff;
    const covs = p.covers || {};
    return `
      <section class="lt-card lt-hero">
        <div class="lt-between">
          <div>
            <div class="lt-pill good" style="margin-bottom:8px">第 4 步 · Phone Handoff · 零封号风险</div>
            <h1 class="lt-h1">手机扫一下，直接带走成片、封面和各平台文案</h1>
            <p class="lt-sub">无需在电脑折腾 12 平台浏览器扫码保活或冒自动发布封号风险。手机连同一 Wi-Fi 扫码，3 秒存视频、复制文案直接发抖音/小红书！</p>
          </div>
          <button class="lt-btn primary" id="btnGenHandoff" ${S.busy ? 'disabled' : ''}>${ho ? '↻ 刷新手机二维码' : '📱 生成手机扫码发布包'}</button>
        </div>
      </section>

      <div class="lt-grid2">
        <section class="lt-card lt-stack">
          <b>手机扫码接收（局域网直传 · 不耗云流量）</b>
          ${ho ? `
            <div class="lt-row" style="align-items:flex-start;gap:18px">
              <div class="lt-qr-box">${ho.qrSvg}</div>
              <div class="lt-stack lt-grow">
                <div class="lt-pill good"><span class="lt-dot"></span>二维码已就绪</div>
                <div style="font-size:13.5px;line-height:1.65;color:var(--ink-2)">
                  ${ho.publicHosted
                    ? '1. 手机微信或相机直接扫描左侧二维码（支持 4G/5G/Wi-Fi）；<br>2. 在手机页面一键保存视频、保存三比例封面；<br>3. 一键复制各平台文案直接发布到抖音/小红书！'
                    : '1. 确保手机和这台电脑在同一个 Wi-Fi；<br>2. 手机相机或微信扫描左侧二维码；<br>3. 在手机页面一键保存视频、保存封面、复制各平台文案直接发布！'}
                </div>
                <div class="lt-mono" style="font-size:11.5px;color:var(--ink-3);word-break:break-all">${esc(ho.lanUrl)}</div>
                <div class="lt-row">
                  <a class="lt-btn primary s" href="${esc(ho.localUrl)}" target="_blank" rel="noopener">在本机预览手机接收页 ↗</a>
                  <button class="lt-btn s" id="btnCopyLanUrl">复制局域网链接</button>
                </div>
              </div>
            </div>` : `
            <div style="padding:36px 18px;text-align:center;border-radius:12px;background:var(--sunk);color:var(--ink-3);font-size:13.5px">
              点击右上角 <b>「📱 生成手机扫码发布包」</b>，立刻生成本机局域网二维码。
            </div>`}
        </section>

        <section class="lt-card lt-stack">
          <b>电脑端直接下载交付包</b>
          <div class="lt-stack">
            ${(p.outputVideoPath || p.videoPath) ? `<a class="lt-btn primary" href="/api/lite/projects/${encodeURIComponent(p.id)}/media?kind=output" download="${esc(p.id)}-final.mp4">⬇ 下载本地成片 MP4</a>` : '<div class="lt-pill warn">尚未导出成片（可回第 2 步生成）</div>'}
            <div class="lt-row">
              ${['9x16', '4x3', '16x9'].filter(k => covs[k]).map(k => `<a class="lt-btn s" href="/api/lite/projects/${encodeURIComponent(p.id)}/media?kind=${k}" download="cover-${k}.png">⬇ 封面 ${k}</a>`).join('') || '<span class="lt-sub" style="font-size:12.5px">回第 3 步可自动生成三比例封面</span>'}
            </div>
            <div style="padding:12px 14px;border-radius:12px;background:var(--sunk);font-size:12.5px;color:var(--ink-2);line-height:1.65">
              <b>想解锁全自动矩阵、对标每日追踪、CEO 闭环与评论区真老板雷达？</b><br>
              随时点右上角 <a href="/" style="color:var(--accent)">「专业版 ↗」</a>，你的本地数据 100% 保留。
            </div>
          </div>
        </section>
      </div>
    `;
  }

  function openAccountModal(defaultTab = 'account') {
    const root = document.getElementById('liteModalRoot');
    if (!root) return;
    let tab = defaultTab;

    const draw = () => {
      const u = S.cloudUser;
      const plans = S.branding?.plans || [];
      let body = '';
      if (tab === 'account') {
        body = u ? `
          <div class="lt-stack">
            <div class="lt-between" style="padding:14px 16px;border-radius:14px;background:var(--sunk);border:1px solid var(--line-soft)">
              <div>
                <div style="font-weight:750;font-size:15px">${esc(u.display_name || u.email)}</div>
                <div class="lt-sub" style="font-size:12px">${esc(u.email)} · 套餐：<b>${esc(u.plan)}</b>${u.partner_code ? ` · 渠道码 ${esc(u.partner_code)}` : ''}</div>
              </div>
              <div style="text-align:right">
                <div style="font-size:24px;font-weight:800;color:var(--accent)" class="lt-mono">${u.credits}</div>
                <div class="lt-sub" style="font-size:11px">剩余云端 AI 点数</div>
              </div>
            </div>
            <div class="lt-row">
              <button class="lt-btn primary" id="mGoPlans">升级买断版 / 充值点数</button>
              <button class="lt-btn" id="mLogout">退出当前账号</button>
            </div>
          </div>` : `
          <div class="lt-stack">
            <div style="padding:14px 16px;border-radius:14px;background:var(--accent-soft);border:1px solid color-mix(in srgb, var(--accent) 40%, transparent)">
              <div style="font-weight:700;margin-bottom:4px">零门槛体验（无需填 API Key、无需装任何 Agent）</div>
              <div class="lt-sub" style="font-size:12.5px;margin-bottom:10px">点击下方按钮立即领取 100 云端 AI 点数（填渠道合伙人邀请码如 <code class="lt-mono">PARK</code> 额外送 50 点）。</div>
              <div class="lt-row">
                <input class="lt-input lt-grow" id="mPartnerCode" value="${esc(S.branding?.partnerCode || '')}" placeholder="渠道邀请码（选填，例如 PARK）">
                <button class="lt-btn primary" id="mQuickTrial">⚡ 免费一键体验</button>
              </div>
            </div>
            <div style="border-top:1px solid var(--line-soft);padding-top:12px" class="lt-stack">
              <b style="font-size:13.5px">或用邮箱注册 / 登录（多设备同步云端项目）</b>
              <input class="lt-input" id="mEmail" type="email" placeholder="邮箱地址">
              <input class="lt-input" id="mPass" type="password" placeholder="密码（至少 6 位）">
              <div class="lt-row">
                <button class="lt-btn primary" id="mRegister">注册新账号</button>
                <button class="lt-btn" id="mLogin">已有账号登录</button>
              </div>
            </div>
          </div>`;
      } else if (tab === 'plans') {
        body = `
          <div class="lt-sub">云端 AI 按点数计费（拆爆款 5 点 · 云转写 5 点 · 包装 3 点），本地 FFmpeg 剪辑永久免费。</div>
          <div class="lt-plans">
            ${plans.map(pl => `
              <div class="lt-plan ${u?.plan === pl.id ? 'cur' : ''}">
                <b>${esc(pl.name)}</b>
                <div style="font-size:22px;font-weight:800">¥${pl.priceRmb} <span style="font-size:11.5px;font-weight:500;color:var(--ink-3)">${esc(pl.billing)}</span></div>
                <ul style="margin:4px 0;padding-left:16px;font-size:12px;color:var(--ink-2);line-height:1.55">
                  ${(pl.highlights || []).map(h => `<li>${esc(h)}</li>`).join('')}
                </ul>
                <span class="lt-grow"></span>
                <button class="lt-btn ${pl.id === 'lifetime' ? 'primary' : ''} s" data-upgrade="${esc(pl.id)}">${u?.plan === pl.id ? '当前套餐' : (pl.priceRmb === 0 ? '免费体验' : '激活此套餐（演示）')}</button>
              </div>`).join('')}
          </div>`;
      } else {
        body = `
          <div class="lt-stack">
            <div class="lt-sub">将此本地剪辑客户端连接到你部署的云端 SaaS 服务器，或配置渠道合伙人白标品牌名。</div>
            <div>
              <label class="lt-sub" style="font-size:12px">云端 SaaS 地址（留空使用本机内置演示云）</label>
              <input class="lt-input lt-mono" id="mCloudUrl" value="${esc(S.cloudApiUrl === 'embedded:/cloud' ? '' : S.cloudApiUrl)}" placeholder="https://api.your-domain.com">
            </div>
            <div>
              <label class="lt-sub" style="font-size:12px">白标品牌名（OEM 定制）</label>
              <input class="lt-input" id="mBrandName" value="${esc(S.branding?.brandName || 'Park Studio Lite')}">
            </div>
            <button class="lt-btn primary" id="mSaveCloudCfg">保存云端与白标配置</button>
          </div>`;
      }

      root.innerHTML = `<div class="lt-modal-bg" id="mBg">
        <div class="lt-modal" onclick="event.stopPropagation()">
          <div class="lt-between" style="margin-bottom:14px">
            <div class="lt-row">
              <button class="lt-btn s ${tab === 'account' ? 'primary' : ''}" data-mtab="account">云端账号</button>
              <button class="lt-btn s ${tab === 'plans' ? 'primary' : ''}" data-mtab="plans">套餐与额度</button>
              <button class="lt-btn s ${tab === 'cloud' ? 'primary' : ''}" data-mtab="cloud">云端 / 白标</button>
            </div>
            <button class="lt-btn s ghost" id="mClose">关闭 ✕</button>
          </div>
          ${body}
        </div>
      </div>`;

      root.querySelector('#mBg').onclick = () => { root.innerHTML = ''; };
      root.querySelector('#mClose').onclick = () => { root.innerHTML = ''; };
      root.querySelectorAll('[data-mtab]').forEach(b => b.onclick = () => { tab = b.dataset.mtab; draw(); });

      root.querySelector('#mGoPlans')?.addEventListener('click', () => { tab = 'plans'; draw(); });
      root.querySelector('#mLogout')?.addEventListener('click', async () => {
        try { localStorage.removeItem('ps:cloudToken'); } catch (_) {}
        await api('PUT', '/api/lite/config', { cloudToken: '', cloudUserEmail: '' });
        S.cloudUser = null;
        root.innerHTML = '';
        render();
        toast('已退出云端账号');
      });
      root.querySelector('#mQuickTrial')?.addEventListener('click', async () => {
        const partnerCode = root.querySelector('#mPartnerCode')?.value.trim() || '';
        const res = await api('POST', '/cloud/api/auth/quick-trial', { partnerCode });
        try { localStorage.setItem('ps:cloudToken', res.token); } catch (_) {}
        await api('PUT', '/api/lite/config', { cloudToken: res.token, cloudUserEmail: res.user.email, partnerCode });
        await refreshStatus();
        root.innerHTML = '';
        render();
        toast(`已领取 ${res.user.credits} 点免费云端 AI 额度 ✓`, 'good');
      });
      const doAuth = async kind => {
        const email = root.querySelector('#mEmail').value.trim();
        const password = root.querySelector('#mPass').value;
        const partnerCode = root.querySelector('#mPartnerCode')?.value.trim() || '';
        try {
          const res = await api('POST', `/cloud/api/auth/${kind}`, { email, password, partnerCode });
          try { localStorage.setItem('ps:cloudToken', res.token); } catch (_) {}
          await api('PUT', '/api/lite/config', { cloudToken: res.token, cloudUserEmail: res.user.email, partnerCode });
          await refreshStatus();
          root.innerHTML = '';
          render();
          toast(`${kind === 'register' ? '注册' : '登录'}成功，当前剩余 ${res.user.credits} 点 ✓`, 'good');
        } catch (err) { toast(err.message, 'warn'); }
      };
      root.querySelector('#mRegister')?.addEventListener('click', () => doAuth('register'));
      root.querySelector('#mLogin')?.addEventListener('click', () => doAuth('login'));

      root.querySelectorAll('[data-upgrade]').forEach(b => b.onclick = async () => {
        const plan = b.dataset.upgrade;
        try {
          if (!S.cloudUser) {
            const tr = await api('POST', '/cloud/api/auth/quick-trial', {});
            await api('PUT', '/api/lite/config', { cloudToken: tr.token, cloudUserEmail: tr.user.email });
            S.cloudUser = tr.user;
          }
          const st = await api('GET', '/api/lite/status');
          const tok = st.cloudUser?.api_token || '';
          const r = await fetch('/cloud/api/billing/upgrade', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${tok}` },
            body: JSON.stringify({ plan }),
          });
          const data = await r.json();
          if (!r.ok) throw new Error(data.detail || '升级失败');
          await refreshStatus();
          draw();
          render();
          toast(`已切换至「${plan}」套餐，当前点数 ${data.user.credits} ✓`, 'good');
        } catch (err) { toast(err.message, 'warn'); }
      });

      root.querySelector('#mSaveCloudCfg')?.addEventListener('click', async () => {
        const cloudApiUrl = root.querySelector('#mCloudUrl').value.trim();
        const brandName = root.querySelector('#mBrandName').value.trim() || 'Park Studio Lite';
        await api('PUT', '/api/lite/config', { cloudApiUrl, brandName });
        await refreshStatus();
        root.innerHTML = '';
        render();
        toast('云端与白标配置已保存 ✓', 'good');
      });
    };
    draw();
  }

  function render() {
    const app = document.getElementById('liteApp');
    if (!app) return;
    const brand = S.branding?.brandName || 'Park Studio Lite';
    const steps = [
      [1, '拆爆款'],
      [2, '本地剪辑'],
      [3, '标题与封面'],
      [4, '扫码发手机'],
    ];

    app.innerHTML = `
      <header class="lt-top">
        <div class="lt-brand">
          <div class="lt-logo">${esc(brand.slice(0, 1).toUpperCase())}</div>
          <span class="lt-brand-name">${esc(brand)}</span>
          <select class="lt-proj-sel" id="projSel">
            ${S.projects.map(x => `<option value="${esc(x.id)}" ${x.id === S.proj?.id ? 'selected' : ''}>${esc(String(x.title || '').slice(0, 20))}</option>`).join('')}
          </select>
          <button class="lt-btn s" id="btnNewProj" title="新建空白作品">+ 新建</button>
        </div>

        <nav class="lt-steps" aria-label="4 步创作流程">
          ${steps.map(([n, lbl]) => `
            <button class="lt-step-btn ${S.step === n ? 'on' : ''} ${stepDone(n) ? 'done' : ''}" data-step="${n}">
              <span class="lt-step-num">${stepDone(n) && S.step !== n ? '✓' : n}</span>
              <span>${lbl}</span>
            </button>`).join('')}
        </nav>

        <div class="lt-right">
          <button class="lt-btn s ${S.cloudUser ? '' : 'primary'}" id="btnAccount">
            ${S.cloudUser ? `⚡ ${S.cloudUser.credits} 点 · ${esc(S.cloudUser.display_name || '已登录')}` : '登录 / 领 100 点'}
          </button>
          <button class="lt-btn s ghost" id="btnTheme" title="切换深浅主题">◐</button>
          ${S.engine?.publicHosted ? '<span class="lt-pill good"><span class="lt-dot"></span>公测体验版</span>' : '<a class="lt-btn s ghost" href="/" title="切换到完整专业工作台">专业版 ↗</a>'}
        </div>
      </header>

      <main class="lt-main">
        ${S.step === 1 ? renderStep1() : S.step === 2 ? renderStep2() : S.step === 3 ? renderStep3() : renderStep4()}
      </main>
    `;

    bindEvents();
  }

  async function uploadVideoFile(file) {
    if (!file || !S.proj) return;
    S.busy = 'upload';
    S.uploadPct = 2;
    render();
    toast(`正在导入视频：${file.name}…`);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open('POST', `/api/lite/projects/${encodeURIComponent(S.proj.id)}/upload-video`);
        try {
          const tok = localStorage.getItem('ps:cloudToken') || '';
          if (tok) xhr.setRequestHeader('Authorization', `Bearer ${tok}`);
        } catch (_) {}
        xhr.upload.onprogress = ev => {
          if (ev.lengthComputable && ev.total > 0) {
            S.uploadPct = Math.max(2, Math.min(98, Math.round((ev.loaded / ev.total) * 100)));
            const bar = document.getElementById('uploadProgBar');
            if (bar) bar.style.width = `${S.uploadPct}%`;
          }
        };
        xhr.onload = () => {
          let data = {};
          try { data = JSON.parse(xhr.responseText || '{}'); } catch (_) {}
          if (xhr.status >= 200 && xhr.status < 300) resolve(data);
          else reject(new Error(data.detail || data.error || `上传失败 (HTTP ${xhr.status})`));
        };
        xhr.onerror = () => reject(new Error('网络中断，视频上传失败'));
        xhr.send(fd);
      });
      S.proj = res.project;
      await refreshStatus();
      toast(S.proj.videoInfo?.hasAudio === false ? '无声视频已导入 ✓（可直接裁剪比例导出或做封面）' : '原片已导入 ✓', 'good');
    } catch (err) {
      toast(err.message, 'warn');
    } finally {
      S.busy = '';
      S.uploadPct = 0;
      render();
    }
  }

  function bindEvents() {
    const q = sel => document.querySelector(sel);
    q('#projSel')?.addEventListener('change', e => switchProject(e.target.value));
    q('#btnNewProj')?.addEventListener('click', createNewProject);
    q('#btnAccount')?.addEventListener('click', () => openAccountModal('account'));
    q('#btnTheme')?.addEventListener('click', () => {
      const cur = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = cur;
      try { localStorage.setItem('ps:theme', cur); } catch (_) {}
    });
    document.querySelectorAll('[data-step]').forEach(b => b.onclick = () => {
      S.step = Number(b.dataset.step);
      render();
      if (S.step === 4 && !S.handoff && S.proj) generateHandoff();
    });

    // Step 1
    q('#btnSkipToCut')?.addEventListener('click', () => { S.step = 2; render(); });
    q('#btnNextFromTd')?.addEventListener('click', () => { S.step = 2; render(); });
    q('#btnRunTeardown')?.addEventListener('click', async () => {
      const url = q('#tdUrl')?.value.trim() || '';
      const transcript = q('#tdText')?.value.trim() || '';
      if (!url && !transcript) return toast('请先粘贴链接或爆款文字', 'warn');
      S.busy = 'teardown';
      render();
      try {
        const res = await api('POST', `/api/lite/projects/${encodeURIComponent(S.proj.id)}/teardown`, { url, transcript });
        S.proj = res.project;
        await refreshStatus();
        toast('爆款拆解完成 ✓', 'good');
      } catch (err) { toast(err.message, 'warn'); }
      finally { S.busy = ''; render(); }
    });
    document.querySelectorAll('[data-pick-angle]').forEach(el => el.onclick = async () => {
      const angle = (S.proj?.teardown?.angles || [])[Number(el.dataset.pickAngle)] || '';
      if (angle) {
        const res = await api('PATCH', `/api/lite/projects/${encodeURIComponent(S.proj.id)}`, { title: angle.slice(0, 48) });
        S.proj = res.project;
        await refreshStatus();
      }
      S.step = 2;
      render();
      toast('已套用该切口，拖入原片即可开始本地剪辑 ✓', 'good');
    });

    // Step 2
    const dz = q('#dropZone');
    const fi = q('#fileInput');
    if (dz && fi) {
      dz.onclick = () => fi.click();
      dz.ondragover = e => { e.preventDefault(); dz.classList.add('over'); };
      dz.ondragleave = () => dz.classList.remove('over');
      dz.ondrop = e => { e.preventDefault(); dz.classList.remove('over'); uploadVideoFile(e.dataTransfer.files?.[0]); };
    }
    q('#btnReplaceVideo')?.addEventListener('click', () => fi?.click());
    fi?.addEventListener('change', e => uploadVideoFile(e.target.files?.[0]));
    q('#btnAttachPath')?.addEventListener('click', async () => {
      const videoPath = q('#localPathInput')?.value.trim() || '';
      if (!videoPath) return toast('请填写本机视频绝对路径', 'warn');
      try {
        const res = await api('POST', `/api/lite/projects/${encodeURIComponent(S.proj.id)}/attach-video`, { videoPath });
        S.proj = res.project;
        await refreshStatus();
        render();
        toast('原片已零拷贝接入本机剪辑台 ✓', 'good');
      } catch (err) { toast(err.message, 'warn'); }
    });
    q('#btnTranscribe')?.addEventListener('click', async () => {
      S.busy = 'transcribe';
      render();
      try {
        const res = await api('POST', `/api/lite/projects/${encodeURIComponent(S.proj.id)}/transcribe`, { language: 'zh' });
        S.proj = res.project;
        await refreshStatus();
        toast(`转写完成（仅上传 ${res.audioInfo?.sizeMb || '<3'} MB 音频） ✓`, 'good');
      } catch (err) { toast(err.message, 'warn'); }
      finally { S.busy = ''; render(); }
    });
    document.querySelectorAll('[data-tog-line]').forEach(el => el.onclick = async () => {
      const idx = Number(el.dataset.togLine);
      const ln = (S.proj.lines || []).find(x => x.idx === idx);
      if (!ln) return;
      ln.drop = !ln.drop;
      const dropIdx = S.proj.lines.filter(x => x.drop).map(x => x.idx);
      S.proj.dropIdx = dropIdx;
      render();
      api('PATCH', `/api/lite/projects/${encodeURIComponent(S.proj.id)}`, { dropIdx }).catch(() => {});
    });
    q('#btnRenderLocal')?.addEventListener('click', async () => {
      const burnSubs = !!q('#chkBurnSubs')?.checked;
      const aspect = q('#selAspect')?.value || 'keep';
      const dropIdx = (S.proj.lines || []).filter(x => x.drop).map(x => x.idx);
      S.busy = 'render';
      render();
      try {
        const res = await api('POST', `/api/lite/projects/${encodeURIComponent(S.proj.id)}/render`, { dropIdx, burnSubs, aspect });
        S.proj = res.project;
        await refreshStatus();
        toast('本地 FFmpeg 成片渲染完成 ✓', 'good');
      } catch (err) { toast(err.message, 'warn'); }
      finally { S.busy = ''; render(); }
    });
    q('#btnGoStep3')?.addEventListener('click', () => { S.step = 3; render(); });

    // Step 3
    q('#btnGenPkg')?.addEventListener('click', async () => {
      const title = q('#pkgTitleIn')?.value.trim() || S.proj.title;
      const coverHeadline = q('#pkgCoverIn')?.value.trim() || '';
      S.busy = 'package';
      render();
      try {
        const res = await api('POST', `/api/lite/projects/${encodeURIComponent(S.proj.id)}/package`, { title, coverHeadline, generateCovers: true });
        S.proj = res.project;
        await refreshStatus();
        toast('6 选 1 标题、封面与多平台文案已生成 ✓', 'good');
      } catch (err) { toast(err.message, 'warn'); }
      finally { S.busy = ''; render(); }
    });
    document.querySelectorAll('[data-pick-title]').forEach(el => el.onclick = async () => {
      const idx = Number(el.dataset.pickTitle);
      const res = await api('PATCH', `/api/lite/projects/${encodeURIComponent(S.proj.id)}`, { selectedTitleIdx: idx });
      S.proj = res.project;
      render();
    });
    document.querySelectorAll('[data-plat]').forEach(b => b.onclick = () => { S.activePlat = b.dataset.plat; render(); });
    q('#btnCopyPlat')?.addEventListener('click', async () => {
      const txt = q('.lt-copy-pre')?.textContent || '';
      try { await navigator.clipboard.writeText(txt); toast('文案已复制到剪贴板 ✓', 'good'); }
      catch { toast('复制失败，请手动选中复制', 'warn'); }
    });
    q('#btnGoStep4')?.addEventListener('click', () => { S.step = 4; render(); generateHandoff(); });
    q('#btnGoStep4B')?.addEventListener('click', () => { S.step = 4; render(); generateHandoff(); });

    // Step 4
    q('#btnGenHandoff')?.addEventListener('click', generateHandoff);
    q('#btnCopyLanUrl')?.addEventListener('click', async () => {
      if (!S.handoff?.lanUrl) return;
      try { await navigator.clipboard.writeText(S.handoff.lanUrl); toast('局域网链接已复制 ✓', 'good'); }
      catch { toast('复制失败', 'warn'); }
    });
  }

  async function generateHandoff() {
    if (!S.proj) return;
    S.busy = 'handoff';
    render();
    try {
      S.handoff = await api('POST', `/api/lite/projects/${encodeURIComponent(S.proj.id)}/handoff`, {});
      S.proj.handoffToken = S.handoff.token;
    } catch (err) { toast(err.message, 'warn'); }
    finally { S.busy = ''; render(); }
  }

  boot();
})();
