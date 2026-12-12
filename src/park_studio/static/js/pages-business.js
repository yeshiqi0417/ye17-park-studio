/* Business / 本地经营账本 */
(function () {
  'use strict';
  const PS = window.PS;
  const esc = PS.esc;
  const money = cents => '¥' + (cents / 100).toLocaleString('zh-CN', { maximumFractionDigits: 2 });
  const label = item => item.platform ? esc(PS.PLATFORMS[item.platform]?.name || item.platform) : '未归因';
  const field = (name, input) => `<label class="biz-field"><span>${name}</span>${input}</label>`;
  const action = (id, name, title) => `<button type="button" data-kind="${name}" data-client="${id}" class="btn s">${title}</button>`;
  const dateField = day => field('实际发生日期', `<input name="day" type="date" max="${day}" value="${day}" required>`);
  let request = 0;

  function editor(title, fields, submit, save) {
    PS.modal({
      title,
      body: `<form class="biz-form">${fields}<div class="biz-error" role="alert"></div></form>`,
      foot: `<button type="button" class="btn" data-close>取消</button><button class="btn primary" data-submit>${submit}</button>`,
      onOpen(box, close) {
        const form = box.querySelector('form');
        const btn = box.querySelector('[data-submit]');
        const error = form.querySelector('.biz-error');
        btn.onclick = () => form.requestSubmit();
        form.onsubmit = async ev => {
          ev.preventDefault();
          if (btn.disabled) return;
          btn.disabled = true;
          error.textContent = '';
          try {
            await save(Object.fromEntries(new FormData(form)));
            try {
              PS.S.opsOverview = await PS.api('GET', '/api/ops/overview');
            } catch (_) { /* The ledger write succeeded independently. */ }
            close();
            PS.toast('记录已更新', 'good');
            if (location.hash.split('/')[0] === '#business') PS.pages.business(location.hash.split('/')[1]);
          } catch (e) {
            error.textContent = e.message || '未保存，请重试。';
            btn.disabled = false;
          }
        };
      }
    });
  }

  function openEditor(kind, id, data, paymentId) {
    const c = data.clients.find(row => row.id === id);
    const post = (path, body) => PS.api('POST', '/api/business/' + path, body);
    if (kind === 'client') {
      return editor('新增线索',
        field('客户称呼', '<input name="name" maxlength="100" placeholder="姓名或昵称" required>') +
        field('来源', '<input name="source" placeholder="如微信私信、朋友介绍" maxlength="150">') +
        field('下一步', '<input name="next_step" maxlength="200" placeholder="需要跟进的事情">'),
        '保存线索', async values => {
          const created = await PS.api('POST', '/api/clients', values);
          PS.S.clients = [created, ...(PS.S.clients || [])];
        });
    }
    if (!c) return;
    const who = ` · ${c.name}`;
    if (kind === 'origin') {
      if (!data.sources.length) return PS.toast('还没有可关联的作品，请先采集或确认发布。', 'warn');
      return editor('关联作品' + who,
        field('最初带来这位客户的作品', `<select name="choice" required data-ps-enhanced="1">
          <option value="">请选择来源</option>
          ${data.sources.map((s, i) => `<option value="${i}">${label(s)} · ${esc((s.day || '').slice(0,10))} · ${esc(s.title)}</option>`).join('')}
        </select>`) + '<p class="sub">每位客户只记一个主要来源。修改后，这位客户过往的咨询与收款会一起重新归因。</p>',
        '确认关联', ({choice}) => {
          const {platform, workId, episodeId} = data.sources[Number(choice)];
          return post('attribution', {clientId:id, platform, workId, episodeId});
        });
    }
    if (kind === 'consult') {
      return editor('记录咨询' + who, dateField(data.today) +
        field('对方原话', '<textarea name="need" rows="5" maxlength="2000" placeholder="客户希望解决什么具体问题？" required></textarea>'),
        '记录咨询', values => post('consultations', {clientId:id, ...values}));
    }
    if (kind === 'payment') {
      return editor('登记实收' + who, dateField(data.today) +
        field('到账金额（元）', '<input type="number" min="0.01" max="1000000000" step="0.01" name="amount" placeholder="0.00" required>') +
        field('凭证编号', '<input name="reference" maxlength="200" placeholder="可回查的订单号或收款凭证编号" required>') +
        '<p class="sub">请先核实到账。每张凭证限记一次，报价和口头承诺不计入。</p>',
        '确认已收款', ({day,amount,reference}) => post('payments', {clientId:id, day, cents:Math.round(Number(amount)*100), reference}));
    }
    if (kind === 'void') {
      const payment = data.payments.find(p => p.id === paymentId);
      return editor('作废登记' + who,
        `<p>扣除 ${money(payment.cents)}，凭证 ${esc(payment.reference)}。保留原记录，不会发起退款。</p>` +
        field('作废原因', '<input name="reason" placeholder="如重复登记" maxlength="300" required>'),
        '确认作废', values => post(`payments/${paymentId}/void`, values));
    }
  }

  function clientRow(c, data, selected) {
    const payments = data.payments.filter(p => p.clientId === c.id);
    const chats = data.consultations.filter(q => q.clientId === c.id);
    return `<details class="biz-client" ${c.id === selected ? 'open' : ''}>
      <summary>
        <span class="biz-who"><strong>${esc(c.name)}</strong><small>${esc(c.next || c.stage)}</small></span>
        <span class="biz-source">${c.platform ? label(c) + ' · ' + esc(c.sourceTitle) : esc(c.source || '来源待确认')}</span>
        <span class="biz-total">${c.consultations} 次咨询　${money(c.receivedCents)}</span>
      </summary>
      <div class="biz-client-body">
        <div class="biz-tools">${action(c.id,'origin',c.platform ? '更改来源' : '关联作品')}
          ${action(c.id,'consult','记录咨询')}${action(c.id,'payment','登记实收')}</div>
        ${c.note ? `<p class="sub">${esc(c.note)}</p>` : ''}
        ${chats.map(q=>`<p><small>${esc(q.day)}　咨询</small> ${esc(q.need)}</p>`).join('')}
        ${payments.map(p=>`<p><small>${esc(p.day)}　${p.voidedAt?'已作废':'实收'}</small> ${money(p.cents)} · ${esc(p.reference)}
          ${p.voidedAt ? ' · ' + esc(p.voidReason) : `<button class="btn ghost s" data-kind="void" data-client="${c.id}" data-payment="${p.id}">作废</button>`}</p>`).join('')}
      </div>
    </details>`;
  }

  PS.pages.business = async function (clientId) {
    const token = ++request;
    const main = PS.shell('business', [], '<div class="biz-root" data-no-i18n aria-busy="true">正在读取经营记录…</div>', 'mid');
    const root = main.querySelector('.biz-root');
    try {
      const data = await PS.api('GET','/api/business');
      if (token !== request || !root.isConnected) return;
      PS.S.clients = data.clients;
      const s = data.summary;
      root.innerHTML = `<div class="ph">
        <div><h1>经营</h1><p>从第一次咨询到实际收款，追溯客户从哪里来。</p></div>
        <div class="acts"><a class="btn" href="#clients">客户管理</a>
          <button class="btn primary" data-kind="client">${PS.icon('plus','sm')}新增线索</button></div>
        </div>
        <section class="card biz-summary">
          <div><small>本月实收</small><strong>${money(s.monthReceivedCents)}</strong></div>
          <div><small>累计实收</small><strong>${money(s.receivedCents)}</strong></div>
          <div><small>累计咨询</small><strong>${s.consultations} 次</strong></div>
          <div><small>已付费</small><strong>${s.paidClients} 人</strong></div>
        </section>
        ${data.candidates.length ? `<section class="card">
          <div class="card-h"><h3>值得核对的评论</h3><a href="#ops" class="sub">查看全部 →</a></div>
          <p class="sub">抖音有 ${s.inquiryCandidates} 条可能涉及咨询或合作，另有 ${s.materialRequests} 条求资料。请核实需求和跟进情况，评论不计入咨询。</p>
          ${data.candidates.slice(0,3).map((c,i) => `<div class="biz-candidate">
            <div><small>${c.commentTs ? esc(new Date(c.commentTs*1000).toLocaleDateString('zh-CN',{timeZone:'Asia/Singapore'})) : '日期待核对'}　@${esc(c.authorName)} · ${esc(c.workTitle)}</small>
              <p>${esc(c.text)}</p></div><button type="button" class="btn s" data-signal="${i}">记为线索</button>
          </div>`).join('')}
        </section>` : ''}
        <section class="card">
          <div class="card-h"><h3>客户记录</h3><a href="#ops" class="sub">查看评论 →</a></div>
          ${data.clients.length ? `<p class="sub">展开客户，关联作品、记录咨询或登记实收。${s.unattributed ? '还有 ' + s.unattributed + ' 条未关联作品。' : ''}</p>
              ${data.clients.map(c=>clientRow(c,data,Number(clientId))).join('')}` :
            '<div class="biz-empty"><b>还没有真实线索</b><p>从评论转入客户，或添加一位主动联系你的人。</p><button class="btn s" data-kind="client">录入第一条</button></div>'}
        </section>
        ${data.works.length ? `<section class="card">
          <div class="card-h"><h3>哪些作品带来了客户</h3></div>
          <div class="tbl-wrap"><table class="tbl"><thead><tr><th>来源</th><th class="n">线索</th><th class="n">咨询次数</th><th class="n">付费人数</th><th class="n">实收</th></tr></thead>
          <tbody>${data.works.map(w=>`<tr><td>${label(w)} · ${esc(w.title)}</td><td class="n">${w.clients}</td><td class="n">${w.consultations}</td><td class="n">${w.paidClients}</td><td class="n">${money(w.receivedCents)}</td></tr>`).join('')}</tbody>
          </table></div></section>` : ''}
        <p class="sub biz-foot">只统计本人已核实、登记了凭证的收款。${s.quarantined ? '已隔离 '+ s.quarantined +' 条历史演示客户。' : ''}</p>`;
      root.querySelector('details[open]')?.scrollIntoView({block:'nearest'});
      root.onclick = async event => {
        const signal = event.target.closest('button[data-signal]');
        if (signal) {
          signal.disabled = true;
          const {workId, commentId} = data.candidates[Number(signal.dataset.signal)];
          try {
            const result = await PS.api('POST','/api/ops/comments/to-client',{
              workId, commentId, nextStep:'核实需求，确认是否需要跟进'
            });
            PS.S.opsOverview = result.overview;
            location.hash = '#business/' + result.client.id;
          } catch (e) {
            signal.disabled = false;
            PS.toast(e.message || '未保存', 'warn');
          }
          return;
        }
        const b = event.target.closest('button[data-kind]');
        if (b) openEditor(b.dataset.kind, Number(b.dataset.client), data, Number(b.dataset.payment));
      };
    } catch (error) {
      root.textContent = '经营记录读取失败。' + error.message;
    } finally {
      root.removeAttribute('aria-busy');
    }
  };
})();
