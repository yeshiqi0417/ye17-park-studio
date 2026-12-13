/* Park's Straightforward 120-Minute Cockpit (#today) + CEO / Loop Designer Command Center (#ceo / #wendy) */
(() => {
  'use strict';
  const PS = window.PS, e = PS.esc;
  const platforms = { douyin: '抖音', xhs: '小红书', channels: '视频号', bilibili: 'B 站', youtube: 'YouTube', wechat: '公众号', x: 'X', instagram: 'Instagram', threads: 'Threads', tiktok: 'TikTok', linkedin: 'LinkedIn', meta: 'Meta' };
  const platform = p => e(platforms[p] || p);
  const warn = x => PS.toast(x.message || String(x), 'warn');
  const post = (url, data) => PS.api('POST', url, data);
  const button = (name, key, kind = '') => `<button type="button" class="btn ${kind}" data-act="${e(key)}">${e(name)}</button>`;
  const row = (label, control) => `<label class="wd-input"><span>${e(label)}</span>${control}</label>`;
  const input = (key, value = '', max = 200) => `<input name="${key}" required maxlength="${max}" value="${e(value)}">`;
  const number = (key, value, max = 120, min = 0) => `<input name="${key}" type="number" required min="${min}" max="${max}" step="any" value="${e(value)}">`;
  const area = (key, value = '', mandatory = false) => `<textarea rows="3" maxlength="3000" name="${key}" ${mandatory ? 'required' : ''}>${e(value)}</textarea>`;
  const options = (list, value) => list.map(x => `<option ${value === x ? 'selected' : ''}>${e(x)}</option>`).join('');
  const select = (key, list, value) => `<select name="${key}">${options(list, value)}</select>`;

  function editor(title, body, save, cta = '保存') {
    PS.modal({
      title,
      body: `<form class="wd-form">${body}<p class="wd-error" role="alert"></p><div class="wd-actions"><button class="btn primary" type="submit">${cta}</button><button type="button" data-close class="btn ghost">取消</button></div></form>`,
      onOpen(root, close) {
        const f = root.querySelector('form');
        f.onsubmit = async ev => {
          ev.preventDefault();
          const submit = f.querySelector('[type=submit]');
          submit.disabled = true;
          try { await save(Object.fromEntries(new FormData(f))); close(); PS.route(); }
          catch (x) { f.querySelector('[role=alert]').textContent = x.message; submit.disabled = false; }
        };
      },
    });
  }

  const done = t => ['done', 'skip'].includes(t.state);
  const current = p => p.tasks.find(t => t.state === 'running') || p.tasks.find(t => !done(t));

  function fmtVal(s) {
    if (s.isMoney) return '¥' + Number(s.value || 0).toLocaleString('zh-CN');
    const n = Number(s.value || 0);
    if (n >= 10000) return (n / 10000).toFixed(1).replace(/\.0$/, '') + '万';
    return n.toLocaleString('zh-CN');
  }

  function renderChainOfEvals(ceo, compact = false) {
    const ev = ceo?.chainOfEvals;
    if (!ev || !Array.isArray(ev.stages)) return '';
    const hrefMap = { L1: '#review', L2: '#ops', L3: '#ops', L4: '#business' };
    const cards = ev.stages.map(s => {
      const cls = s.status === 'warn' ? 'is-warn' : (s.status === 'good' ? 'is-good' : '');
      return `<a class="eval-card ${cls}" href="${hrefMap[s.id] || '#ceo'}">
        <div class="eval-top"><span>${e(s.name)}</span><span class="eval-step">${e(s.id)}</span></div>
        <div class="eval-val">${e(fmtVal(s))}</div>
        <div class="eval-sub" title="${e(s.proxy)}">${e(s.sub)}</div>
      </a>`;
    }).join('');
    const bn = ev.bottleneck || {};
    const bnHref = bn.stage === 'L3' || bn.stage === 'L2' ? '#ops' : (bn.stage === 'L4' ? '#business' : '#source');
    const bnBtn = bn.stage === 'L3' ? '去自动获客看真老板 ›' : (bn.stage === 'L4' ? '看经营与收款 ›' : '去处理断点 ›');
    return `
      <section class="eval-strip" aria-label="Chain of Evals">${cards}</section>
      ${bn.title ? `<div class="eval-bottleneck">
        <div>
          <b>🎯 CEO 当前断点定位 · ${e(bn.title)}</b>
          ${compact ? '' : `<div class="sub">${e(bn.detail || '')}</div>`}
        </div>
        <a class="btn primary s" href="${bnHref}">${bnBtn}</a>
      </div>` : ''}`;
  }

  function primaryCtaLabel(t) {
    if (!t) return '进入工作区 ›';
    if (t.resourceReview) return '比较外部资源方案 ›';
    if (t.noteId) return '查看 CEO 记录 ›';
    const byKey = {
      follow: '去自动获客查评论与真老板 ›',
      approve: '打开成片并审片确认 ›',
      idea: '立即进入选题写稿 ›',
      record: '导入原片开始自动粗剪 ›',
      people: '打开真老板与客户跟进 ›',
      review: '记录今日结果给 CEO ›',
    };
    const byAct = {
      '#ops': '去自动获客处理真老板 ›',
      '#business': '进入经营与客户跟进 ›',
      '#wendy/resources': '比较外部资源方案 ›',
      '#ceo/resources': '比较外部资源方案 ›',
      '#pool': '进入选题与写稿 ›',
      '#cut/import': '导入原片自动粗剪 ›',
    };
    return byKey[t.key] || byAct[t.action] || '立即开始这件事 ›';
  }

  function handoffText(t) {
    const map = {
      follow: '你确认真实反馈并标记后，CEO 自动更新作品归因与明日选题。',
      approve: '你确认发布后，CEO 接手 1/3/7 天回执核实与评论捞人。',
      idea: '你定下核心观点和初稿后，CEO 接手钩子打磨与后续拍剪排期。',
      record: '原片导入后，AI 自动完成离线转写、删口误、3 比例封面与 12 平台填表。',
      people: '你深聊完记 3 行痛点反馈，CEO 自动更新客户漏斗与下一期痛点选题。',
      review: '你记下今天结论后，CEO 沉淀日志并排好明天 120 分钟清单。',
    };
    return map[t?.key] || '你只需完成属于人的判断与表达，剩余流程与数据复盘由 CEO 接管。';
  }

  function todayView(d, ceo) {
    const p = d.plan, t = current(p), tasks = p.tasks;
    const finished = tasks.filter(x => x.state === 'done').length;
    const running = t?.state === 'running';
    const index = tasks.indexOf(t);
    const quota = Math.max(0, Math.ceil(p.remaining / 60));
    const timeline = tasks.filter(x => x.state !== 'skip').map(x => `<i class="${x === t ? 'current' : done(x) ? 'done' : ''}" style="flex:${x.minutes}"></i>`).join('');
    const label = new Date(p.day + 'T12:00:00+08:00').toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long', timeZone: 'Asia/Singapore' });
    const busy = d.jobs.filter(j => j.state === 'running').length;

    // Exclude current hero task from upcoming queue so there is ZERO duplication
    const otherTasks = tasks.map((x, i) => ({ x, i })).filter(({ x }) => x !== t);
    const list = otherTasks.map(({ x, i }) => `
      <div class="wd-line ${done(x) ? 'finished' : ''}">
        <span class="wd-dot">${x.state === 'done' ? '✓' : x.state === 'skip' ? '–' : String(i + 1).padStart(2, '0')}</span>
        <div class="wd-expand">
          <strong>${e(x.title)}</strong>
          ${x.note ? `<div class="wd-small">${e(x.note)}</div>` : ''}
        </div>
        <span class="wd-small">${x.state === 'skip' ? '已跳过' : done(x) ? '已用 ' + Math.ceil(x.seconds / 60) + ' 分钟' : x.minutes + ' 分钟'}</span>
        ${done(x) ? button('重开', 'reopen:' + i, 's ghost') : button('调整', 'edit:' + i, 's ghost')}
      </div>`).join('');

    return `
      <div class="wd-top">
        <div class="wd-week"><span class="wd-sun">✦</span>${e(label)} · 固定节奏 120 分钟</div>
        <div class="wd-budget-pill">今日剩余 <b id="wd-remain">${quota}</b> / ${p.budget} 分钟</div>
      </div>
      <div class="wd-track" aria-label="今日安排进度">${timeline}</div>

      ${renderChainOfEvals(ceo, false)}

      <section class="wd-focus">
        ${t ? `
          <div class="wd-meta"><i></i> ${running ? '正在执行' : p.remaining ? '现在唯一要做的事' : '今日 120 分钟已到'} · 第 ${index + 1} / ${tasks.length} 步 · 预计 ${t.minutes} 分钟</div>
          <h1>${e(t.title)}</h1>
          <p>${e(t.detail)}</p>
          <div class="wd-handoff"><b>做完后 CEO 接手：</b><span>${e(handoffText(t))}</span></div>
          <div class="wd-actions">
            ${button(primaryCtaLabel(t), 'start_go:' + index, 'primary')}
            ${button('完成并记结果', 'done:' + index)}
            ${running ? button('暂停', 'pause:' + index, 'ghost') : ''}
            ${button('跳过', 'skip:' + index, 'ghost')}
            ${button('调整', 'edit:' + index, 'ghost')}
            ${running ? `<span class="wd-timer-chip" id="wdTimerChip">● 00:00</span>` : ''}
          </div>
        ` : `
          <div class="wd-meta"><i></i> 今日已完成 ${finished} 项</div>
          <h1>今天收工，守住休息红线。</h1>
          <p>今天共投入 ${Math.ceil(p.seconds / 60)} 分钟。给明天的 CEO 留一句真实观察，剩下交给后台自动巡检。</p>
          <div class="wd-actions">
            ${button('留一句复盘给 CEO', 'next', 'primary')}
            <a class="btn" href="#ceo">查看 CEO 宪章与日志 ↗</a>
          </div>
        `}
      </section>

      ${otherTasks.length ? `
        <div class="wd-caption">
          <span>其余安排（不含当前任务）</span>
          <span class="wd-small">已完成 ${finished} / ${tasks.length}</span>
        </div>
        <section class="wd-list">${list}</section>
      ` : ''}

      <aside class="wd-footer">
        <a href="#ceo"><b>CEO · Loop Designer</b>　${e(p.reason)} ↗</a>
        ${busy ? `<a href="#ceo/jobs">后台运行中 · ${busy} ›</a>` : `<a href="#ceo/resources">三类资源调度 ›</a>`}
      </aside>`;
  }

  function receiptView(d) {
    const r = d.receipts;
    return `<div class="wd-actions">${button('登记已发', 'confirm', 's')}${button('同步平台作品', 'sync', 's')}${button(d.dailyCollection ? '每日同步 · 开' : '每日同步 · 关', 'auto', 's ghost')}</div>
      ${r.items.map((i, k) => `<div class="wd-line">
        <div class="wd-expand"><strong>第 ${e(i.episode)} 期 · ${platform(i.platform)}</strong><div class="wd-small">${e(i.publishedAt.slice(0, 10))}　${e(i.title)}</div>
          ${i.status === 'verified' ? `<div class="wd-small">${i.views == null ? '未提供播放量' : i.views.toLocaleString() + ' 播放'}　·　${i.likes ?? '—'} 赞${i.comments != null ? '　·　' + i.comments + ' 评论' : ''}　${i.url ? `<a href="${e(i.url)}" target="_blank" rel="noopener noreferrer">原作品 ↗</a>` : ''}</div>` : ''}</div>
        <span class="wd-small">${i.status === 'verified' ? '平台已核实' : i.source === 'creator' ? '本人确认 · 待核实' : '已记录 · 待核实'}</span>
        ${i.status === 'verified' ? '' : button('核对作品', 'match:' + k, 's')}</div>`).join('') || '<p>还没有发布记录。只有本人确认或平台回执才会出现在这里。</p>'}
      <details><summary>各平台采集状态</summary><div style="margin-top:8px"><a href="#settings">检查登录状态 ↗</a></div>${r.freshness.map(f => `<div class="wd-line">
        <div class="wd-expand">${platform(f.platform)}　${e(f.syncStatus === 'partial' ? '只取得部分数据' : ({ fresh: '已更新', failed: '采集失败', stale: '已过期', missing: '尚未采集', empty: '未采到作品' })[f.status])}
        <div class="wd-small">上次成功　${e(f.lastSuccessAt || '暂无')}${f.error ? '　' + e(f.error) : ''}</div></div></div>`).join('')}</details>`;
  }

  function jobsView(jobs) {
    return jobs.map((x, i) => `<div class="wd-line"><div class="wd-expand">${e(x.title)}<div class="wd-small">${e(new Date(x.startedAt * 1000).toLocaleString('zh-CN'))}　·　第 ${x.attempts} 次${x.error ? '　' + e(x.error) : ''}</div></div>
      ${button(({ running: '进行中', done: (x.partial ? '部分完成' : '已完成'), failed: '失败' })[x.state] + ' · 日志', 'logs:' + i, 's ghost')}
      ${x.state === 'failed' ? button('重试', 'retry:' + i, 's') : ''}</div>`).join('') || '<p>暂无本机制作或采集任务。</p>';
  }

  const fields = { pause_s: '停顿秒数', burn_subs: '口播字幕', aspect: '画面比例', motion_level: '动效强度' };
  const disp = v => ({ 'true': '烧字幕', 'false': '不烧字幕', '16x9': '16:9', keep: '原比例', light: '轻', medium: '中', heavy: '重' })[String(v)] || String(v);
  function prefView(p) {
    return Object.keys(fields).map(k => `<div class="wd-line"><div class="wd-expand">${fields[k]}<div class="wd-small">${p.source[k] === 'learned' ? '最近两条原片选择一致' : p.source[k] === 'manual' ? '手动固定' : p.examples[k]?.length ? '已记录，等待一致的选择' : '跟随工作台'}</div></div>
      ${button(disp(p.values[k] ?? '自动') + '　⌄', 'pref:' + k, 's')}</div>`).join('');
  }

  function renderInlineMd(raw) {
    return e(raw || '')
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1 ↗</a>')
      .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<span class="ceo-md-ref" title="$2">$1</span>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`]+)`/g, '<code>$1</code>');
  }

  function renderMd(md) {
    const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const ln = lines[i];
      const s = ln.trim();
      if (!s) { i++; continue; }
      if (/^---+$/.test(s)) { out.push('<hr>'); i++; continue; }
      if (s.startsWith('### ')) { out.push(`<h3>${renderInlineMd(s.slice(4))}</h3>`); i++; continue; }
      if (s.startsWith('## ')) { out.push(`<h2>${renderInlineMd(s.slice(3))}</h2>`); i++; continue; }
      if (s.startsWith('# ')) { out.push(`<h1>${renderInlineMd(s.slice(2))}</h1>`); i++; continue; }
      if (s.startsWith('> ')) {
        const bq = [];
        while (i < lines.length && lines[i].trim().startsWith('> ')) {
          bq.push(renderInlineMd(lines[i].trim().slice(2)));
          i++;
        }
        out.push(`<blockquote>${bq.join('<br>')}</blockquote>`);
        continue;
      }
      // GFM pipe table
      if (s.startsWith('|') && s.endsWith('|') && i + 1 < lines.length && /^\|[\s:|\-]+\|$/.test(lines[i + 1].trim())) {
        const headers = s.slice(1, -1).split('|').map(c => `<th>${renderInlineMd(c.trim())}</th>`).join('');
        i += 2;
        const rows = [];
        while (i < lines.length) {
          const rln = lines[i].trim();
          if (!(rln.startsWith('|') && rln.endsWith('|'))) break;
          const cells = rln.slice(1, -1).split('|').map(c => `<td>${renderInlineMd(c.trim())}</td>`).join('');
          rows.push(`<tr>${cells}</tr>`);
          i++;
        }
        out.push(`<div class="ceo-md-table-wrap"><table><thead><tr>${headers}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`);
        continue;
      }
      // Bullet list
      if (s.startsWith('- ') || s.startsWith('* ')) {
        const items = [];
        while (i < lines.length && (lines[i].trim().startsWith('- ') || lines[i].trim().startsWith('* '))) {
          items.push(`<li>${renderInlineMd(lines[i].trim().slice(2))}</li>`);
          i++;
        }
        out.push(`<ul>${items.join('')}</ul>`);
        continue;
      }
      // Normal paragraph
      const para = [];
      while (i < lines.length) {
        const cl = lines[i].trim();
        if (!cl || cl.startsWith('#') || cl.startsWith('> ') || cl.startsWith('- ') || cl.startsWith('* ') || /^---+$/.test(cl) || (cl.startsWith('|') && cl.endsWith('|'))) break;
        para.push(renderInlineMd(cl));
        i++;
      }
      if (para.length) out.push(`<p>${para.join('<br>')}</p>`);
    }
    return `<div class="ceo-md">${out.join('')}</div>`;
  }

  function ceoView(d, ceo, sub) {
    const tabs = {
      charter: '正本与闭环',
      resources: '外部资源试做',
      notes: '经营记录',
      receipts: '发布回执',
      jobs: '后台任务',
      style: '剪辑偏好',
    };
    if (!Object.hasOwn(tabs, sub)) sub = 'charter';
    const nav = Object.keys(tabs).map(k => `<a href="#ceo/${k}" class="${sub === k ? 'current' : ''}">${tabs[k]}</a>`).join('');

    const wendyDoc = ceo?.wendyDoc || {};
    const loopDoc = ceo?.loopDesignDoc || {};
    const sources = ceo?.sources || {};
    const cc = ceo?.coreConflict || {};

    let body = '';
    if (sub === 'charter') {
      const conflictBox = cc.title ? `
        <div class="eval-bottleneck" style="margin-bottom:18px;padding:15px 17px;border-width:1.5px">
          <div style="flex:1">
            <div style="font-size:11.5px;font-weight:700;letter-spacing:.04em;color:var(--accent);text-transform:uppercase;margin-bottom:4px">🔥 Tackle One Core Conflict at a Time · 当下唯一核心矛盾</div>
            ${cc.fromWendy ? `<div style="font-size:13.5px;font-weight:650;color:var(--ink);margin-bottom:6px">${e(cc.fromWendy)}</div>` : ''}
            <div style="font-size:14px;font-weight:760;color:var(--warn);margin-bottom:3px">本机实测断点（${e(cc.currentStage)}）：${e(cc.title)}</div>
            <div class="wd-small">${e(cc.detail)}</div>
          </div>
          ${cc.currentStage === 'L3' ? '<a class="btn primary s" href="#ops">去自动获客破冰 →</a>' : ''}
        </div>` : '';

      const principles = loopDoc.principles || [];
      const principlesHtml = principles.length
        ? `<div class="ceo-principles-grid">${principles.map(p => `
            <article class="ceo-principle-card">
              <h4>${e(p.heading)}</h4>
              ${renderMd(p.body)}
            </article>`).join('')}</div>`
        : `<div class="ceo-ssot-card">${renderMd(loopDoc.markdown || '')}</div>`;

      const logsHtml = (ceo?.logs || []).map(lg => `
        <div class="ceo-log-item">
          <div class="ceo-log-head">
            <span class="mono">${e(lg.log_date)}</span>
            ${lg.slot_time ? `<span>· ${e(lg.slot_time)}</span>` : ''}
            <span class="pill" style="font-size:10.5px;padding:1px 7px">${e(lg.category)}</span>
            <span class="pill accent" style="font-size:10.5px;padding:1px 7px">${e(lg.version)}</span>
          </div>
          <div class="ceo-log-title">${e(lg.title)}</div>
          ${lg.summary_md ? `<div class="ceo-log-body">${renderMd(lg.summary_md)}</div>` : ''}
        </div>`).join('') || '<p>暂无 CEO 产出沉淀记录。</p>';

      body = `
        ${conflictBox}

        <div style="margin-bottom:20px">
          <div class="wd-top" style="margin-bottom:8px">
            <h3 style="margin:0;font-size:15px">1. 实时经营数据 · Chain of Evals（Park Studio SQLite）</h3>
            <span class="wd-small">经营数据留在 Park Studio，不混入 Park OS</span>
          </div>
          ${renderChainOfEvals(ceo, false)}
        </div>

        <div style="margin-bottom:22px">
          <div class="wd-top" style="margin-bottom:8px">
            <h3 style="margin:0;font-size:15px">2. Wendy 角色与职责正本（实时读取 Wendy.md）</h3>
            <span class="wd-small mono">${e(wendyDoc.path || '未配置 parkOsDir')}${wendyDoc.updatedAt ? ` · 修改于 ${e(wendyDoc.updatedAt)}` : ''}</span>
          </div>
          <div class="ceo-ssot-card">${renderMd(wendyDoc.markdown || '')}</div>
        </div>

        <div style="margin-bottom:22px">
          <div class="wd-top" style="margin-bottom:8px">
            <h3 style="margin:0;font-size:15px">3. 共享闭环原则正本（实时读取 Loop Design.md · ${principles.length} 条原则）</h3>
            <span class="wd-small mono">${e(loopDoc.path || '未配置 parkOsDir')}${loopDoc.updatedAt ? ` · 修改于 ${e(loopDoc.updatedAt)}` : ''}</span>
          </div>
          ${principlesHtml}
        </div>

        <div>
          <div class="wd-top" style="margin-bottom:8px">
            <h3 style="margin:0;font-size:15px">4. Park Studio 经营沉淀日志（Accumulated Outputs · 本机 SQLite）</h3>
            ${button('+ 记录 CEO 决策 / 复盘沉淀', 'ceo_log', 'primary s')}
          </div>
          ${logsHtml}
        </div>`;
    }

    if (sub === 'resources') {
      body = `
        <div class="wd-actions">${button('+ 添加外部资源方案', 'option', 'primary')}</div>
        <p>遵循 Loop Design · Resource Scheduling：先写清结果、验收标准、时间与预算，再比较 AI、Park（120 分钟）与外部资源。这里只记试做与 ROI，绝不擅自付款或外发。</p>
        ${d.resources.map((r, i) => `<article class="wd-resource"><div class="wd-line"><div class="wd-expand"><small class="wd-meta">${e(r.stage)}</small><h3>${e(r.need)}</h3></div>${button('编辑', 'option:' + i, 's')}</div><b>${e(r.provider)}</b><p>${e(r.outcome)}</p>
        <div class="wd-summary">${r.cost ? '每月估算 ¥' + r.cost.toLocaleString() : '成本待核'}　·　${r.hours ? '每月节省 ' + r.hours + ' 小时' : '节省时间待测'}${r.perHour && r.cost ? '　·　每节省一小时 ¥' + r.perHour : ''}</div>
        <p class="wd-small">${e(r.recommendation)}</p>
        ${r.result ? `<p>试做结果　${e(r.result)}</p>` : ''}</article>`).join('') || '<p>暂无外部资源方案，点击上方按钮登记第一条试跑评估。</p>'}`;
    }
    if (sub === 'notes') {
      body = `
        <div class="wd-actions">${button('记录原话或判断', 'note', 'primary')}${button('安排下一步', 'next')}<a class="btn ghost s" href="#business">查看经营结果 ↗</a></div>
        <p>把今天的决定和依据留在这里。下一步会自动进入下一份 120 分钟日程，直到你完成它。</p>
        ${d.notes.map(n => `<div class="wd-line"><div class="wd-expand"><div class="wd-small">${e(n.day)}　${e(n.kind)}${n.state === 'done' ? ' · 已完成' : ''}</div><div class="wd-copy">${e(n.body)}</div></div></div>`).join('')}
        <details><summary>最近 7 个工作日</summary>${d.history.map(p => `<div class="wd-line"><div class="wd-expand">${p.day} · ${Math.ceil(p.seconds / 60)} 分钟 <div class="wd-small">${e(p.goal)}　完成 ${p.tasks.filter(x => x.state === 'done').length} 项</div></div></div>`).join('') || '<p>还没有历史计划。</p>'}</details>`;
    }
    if (sub === 'receipts') body = receiptView(d);
    if (sub === 'jobs') body = `<div class="wd-actions">${button('更新列表', 'reload', 's')}${button('导入原片', 'ingest', 's')}</div>${jobsView(d.jobs)}`;
    if (sub === 'style') body = `<p>同一选项在两条不同原片上连续改成相同值，会成为下一条的默认值。手动设置优先，单次制作仍可覆盖。</p>${prefView(d.preferences)}<div class="wd-small">${e(d.preferences.voice || '选定 3 条不同作品的标题后，开始学习标题长度与语气。')}</div><br>${button('重置偏好', 'reset', 's ghost')}`;

    const obj = ceo?.objective || {};
    const ssotOk = ceo?.sourceMode === 'live_ssot';
    return `
      <section class="ceo-hero">
        <div class="wd-top" style="margin-bottom:6px">
          <div class="ceo-kicker">● ${e(wendyDoc.title || 'Wendy · Park Studio CEO')} · ${ssotOk ? 'SINGLE SOURCE OF TRUTH' : '未配置正本'}</div>
          <div class="wd-actions">
            ${button('↻ 重读正本', 'reload', 's ghost')}
            <a class="btn s ghost" href="#settings">正本路径设置</a>
          </div>
        </div>
        <h2 style="margin:6px 0 6px;font-size:clamp(20px,2.2vw,26px);letter-spacing:-.02em;line-height:1.35">${e(obj.ultimate || d.plan.goal)}</h2>
        ${obj.evalSummary ? `<div class="wd-small">${e(obj.evalSummary)}</div>` : ''}
        ${obj.mantra ? `<div class="ceo-mantra">Loop Design：${e(obj.mantra)}</div>` : ''}
        <div class="ceo-ssot-strip">
          <span class="ceo-ssot-chip ${sources.wendy?.exists ? 'live' : ''}">Wendy 正本 <code>${e(sources.wendy?.exists ? 'Wendy.md' : '未找到')}</code></span>
          <span class="ceo-ssot-chip ${sources.loopDesign?.exists ? 'live' : ''}">经营原则 <code>${e(sources.loopDesign?.exists ? 'Loop Design.md' : '未找到')}</code></span>
          <span class="ceo-ssot-chip ${sources.parkOs?.exists ? 'live' : ''}">Park OS <code>${e(sources.parkOs?.exists ? 'Park OS.md' : '未找到')}</code></span>
          <span class="ceo-ssot-chip ${sources.originalOutput?.exists ? 'live' : ''}">Original Output</span>
          <span class="ceo-ssot-chip ${sources.transcript?.exists ? 'live' : ''}">Transcript</span>
          <span style="margin-left:auto">修改 <code>Wendy.md</code> 或 <code>Loop Design.md</code> 后刷新即生效</span>
        </div>
      </section>
      <nav class="wd-tabs">${nav}</nav>
      <div class="wd-body">${body}</div>`;
  }

  async function openTaskWorkspace(t, d) {
    if (t.resourceReview) { location.hash = '#ceo/resources'; return; }
    if (t.noteId) { location.hash = '#ceo/notes'; return; }
    if (t.action === '#ops' || t.key === 'follow') { location.hash = '#ops'; return; }
    if (PS.initialSync) await PS.initialSync;
    if (t.episodeId) PS.setActivePubEp(t.episodeId);
    if (t.key === 'record' && t.action === '#cut/import') return PS.openAutopilot();
    location.hash = (t.action || '#today').replace(/^#wendy/, '#ceo');
  }

  async function act(code, d) {
    const [key, id] = code.split(':'), p = d.plan, t = p.tasks[+id];
    const task = (actionName, data = {}) => post('/api/today/tasks', { day: p.day, key: t.key, action: actionName, ...data });

    if (key === 'start_go') {
      if (t && t.state !== 'running' && p.remaining > 0) {
        try { await task('start'); } catch (_) {}
      }
      return openTaskWorkspace(t, d);
    }
    if (key === 'go') return openTaskWorkspace(t, d);
    if (key === 'ingest') return PS.openAutopilot();
    if (key === 'edit') return editor('调整安排', row('要做什么', input('title', t.title, 160)) + row('计划分钟', number('minutes', t.minutes, 120, 1)), v => task('edit', { ...v, minutes: +v.minutes }));
    if (key === 'done' || key === 'skip') return editor(key === 'done' ? '记录结果' : '跳过任务', row('实际投入分钟', number('used', Math.ceil(t.seconds / 60), 1440)) + row(key === 'done' ? '留下结果或一句反馈（可选）' : '为什么跳过', area('note', '', key === 'skip')), v => task(key, { ...v, used: +v.used }), key === 'done' ? '完成任务' : '确认跳过');
    if (['start', 'pause', 'reopen'].includes(key)) await task(key);
    if (key === 'note' || key === 'next') return editor('留给 CEO (Wendy)', row('记录类型', select('kind', ['原话', '判断', '结果', '反馈', '下一步'], key === 'next' ? '下一步' : '原话')) + row('内容', area('body', '', true)), v => post('/api/wendy/notes', v));
    if (key === 'ceo_log') {
      return editor('记录 CEO 产出沉淀日志',
        row('标题（做了什么判断 / 验收了什么结果）', input('title', '', 160)) +
        row('分类', select('category', ['decision', 'growth', 'audit', 'release', 'charter'], 'decision')) +
        row('时段标签（如 14:30 Session 02）', input('slotTime', '手动沉淀', 40)) +
        row('详细结论与证据', area('summaryMd', '', true)),
        v => post('/api/ceo/logs', v),
        '写入永久日志'
      );
    }
    if (key === 'option') {
      const r = d.resources[id] || {};
      return editor('外部资源方案（Clarity First）', row('要解决什么', input('need', r.need)) + row('找谁或通过什么渠道', input('provider', r.provider, 180)) + row('交付与验收标准', area('outcome', r.outcome, true)) + row('月成本（元，0 表示待核）', number('cost', r.cost || 0, 1e8)) + row('预计每月节省本人小时（0 表示待测）', number('hours', r.hours || 0, 744)) + row('进度', select('stage', ['候选', '待寻找', '试做', '采用', '搁置'], r.stage)) + row('试做结果', area('result', r.result)), v => post('/api/wendy/resources', { ...v, cost: +v.cost, hours: +v.hours, id: r.id }));
    }
    if (key === 'reset') return editor('重置偏好', '清除已记录的剪辑和标题偏好。已制作的作品不会改变。', () => post('/api/preferences', { reset: true }), '确认重置');
    if (key === 'pref') {
      const values = d.preferences.options[id], labels = values.map(disp);
      return editor(fields[id], row('默认值', select('v', ['自动学习', ...labels], disp(d.preferences.values[id]))), v => post('/api/preferences', v.v === '自动学习' ? { auto: id } : { [id]: values[labels.indexOf(v.v)] }));
    }
    if (key === 'confirm') {
      if (!d.episodes.length) return PS.toast('先导入一份成片', 'warn');
      return editor('登记已发布的作品', row('成片', `<select name="episode_id">${d.episodes.map(x => `<option value="${x.id}">第 ${e(x.episode)} 期　${e(x.title)}</option>`).join('')}</select>`) + row('平台', `<select name="platform">${Object.keys(platforms).map(k => `<option value="${k}">${platform(k)}</option>`).join('')}</select>`) + row('实际发布日期', `<input required type="date" name="published_at" max="${p.day}" value="${p.day}">`) + row('作品链接（可后补）', '<input type="url" name="url">'), v => post('/api/receipts', v), '确认已发布');
    }
    if (key === 'match') {
      const i = d.receipts.items[id];
      return editor('核对 · ' + platform(i.platform), `<div>${e(i.title)}</div>` + row('选择真实平台作品', `<select name="work_id"><option value="">暂不关联，补充链接</option>${i.candidates.map(x => `<option value="${e(x.workId)}">${e(x.publishedAt)} · ${e(x.title)}</option>`).join('')}</select>`) + row('或填写真实链接，等待采集核验', `<input name="url" type="url" value="${e(i.url)}">`), v => {
        if (!v.work_id && !v.url) throw Error('请选择作品或填写链接');
        return post('/api/receipts', { ...v, episode_id: i.episodeId, platform: i.platform, published_at: i.publishedAt });
      });
    }
    if (key === 'sync' || key === 'retry') {
      await post(key === 'sync' ? '/api/today/collect' : '/api/today/jobs/' + d.jobs[id].id + '/retry', {});
      PS.toast('已加入本机后台任务', 'good');
      location.hash = '#ceo/jobs';
    }
    if (key === 'auto') await PS.api('PUT', '/api/settings', { dailyCollection: !d.dailyCollection });
    if (key === 'logs') {
      const j = await PS.api('GET', '/api/cut/jobs/' + d.jobs[id].id);
      return PS.modal({ title: j.title, body: '<div class="wd-copy">' + e(j.logs.join('\n')) + '</div>' });
    }
    PS.route();
  }

  async function show(view, sub) {
    clearInterval(PS.dayTimer);
    const here = location.hash;
    const main = PS.shell(view, [], '<div class="wd-root" data-no-i18n aria-busy="true">正在读取本机经营数据…</div>');
    const root = main.querySelector('.wd-root');
    try {
      const [d, ceo] = await Promise.all([
        PS.api('GET', '/api/today'),
        PS.api('GET', '/api/ceo').catch(() => null),
      ]);
      if (!root.isConnected || here !== location.hash) return;
      PS.editPrefs = d.preferences.values;
      const p = d.plan, t = current(p);
      root.setAttribute('aria-busy', 'false');
      root.innerHTML = view === 'today' ? todayView(d, ceo) : ceoView(d, ceo, sub || (view === 'wendy' ? 'notes' : 'charter'));
      root.onclick = async ev => {
        const b = ev.target.closest('[data-act]');
        if (!b || b.disabled) return;
        b.disabled = true;
        try { await act(b.dataset.act, d); } catch (x) { warn(x); } finally { b.disabled = false; }
      };
      if (view === 'today' && t?.state === 'running') {
        const chip = root.querySelector('#wdTimerChip'), rem = root.querySelector('#wd-remain');
        const tick = () => {
          const sec = Math.max(0, Math.floor(Date.now() / 1000 - t.started)), s = t.elapsed + sec;
          if (chip) chip.textContent = '● 已投入 ' + Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
          if (rem) rem.textContent = Math.max(0, Math.ceil((p.budget * 60 - p.seconds + t.seconds - s) / 60));
        };
        tick();
        PS.dayTimer = setInterval(tick, 1000);
      }
      if ((view === 'ceo' || view === 'wendy') && sub === 'jobs' && d.jobs.some(x => x.state === 'running')) {
        PS.dayTimer = setInterval(async () => {
          if (!root.isConnected || document.querySelector('.modal-bg')) return;
          try {
            d.jobs = await PS.api('GET', '/api/today/jobs');
            if (root.isConnected) root.innerHTML = ceoView(d, ceo, sub);
            if (!d.jobs.some(x => x.state === 'running')) clearInterval(PS.dayTimer);
          } catch (x) { clearInterval(PS.dayTimer); }
        }, 3000);
      }
    } catch (x) {
      root.textContent = '载入失败 · ' + x.message;
      root.appendChild(Object.assign(document.createElement('button'), { textContent: '重新加载', className: 'btn', onclick: PS.route }));
    }
  }

  PS.pages.today = () => show('today');
  PS.pages.ceo = sub => show('ceo', sub);
  PS.pages.wendy = sub => show('ceo', sub || 'notes');
})();
