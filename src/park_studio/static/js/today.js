/* Park's daily view. Timers and notes are persisted by the server. */
(() => {
  'use strict';
  const PS=window.PS, e=PS.esc;
  const platforms={douyin:'抖音',xhs:'小红书',channels:'视频号',bilibili:'B 站',youtube:'YouTube',wechat:'公众号',x:'X',instagram:'Instagram',threads:'Threads',tiktok:'TikTok',linkedin:'LinkedIn',meta:'Meta'};
  const platform=p=>e(platforms[p]||p);
  const warn=x=>PS.toast(x.message||String(x),'warn');
  const post=(url,data)=>PS.api('POST',url,data);
  const button=(name,key,kind='')=>`<button type="button" class="btn ${kind}" data-act="${e(key)}">${e(name)}</button>`;
  const row=(label,control)=>`<label class="wd-input"><span>${e(label)}</span>${control}</label>`;
  const input=(key,value='',max=200)=>`<input name="${key}" required maxlength="${max}" value="${e(value)}">`;
  const number=(key,value,max=120,min=0)=>`<input name="${key}" type="number" required min="${min}" max="${max}" step="any" value="${e(value)}">`;
  const area=(key,value='',mandatory=false)=>`<textarea rows="3" maxlength="3000" name="${key}" ${mandatory?'required':''}>${e(value)}</textarea>`;
  const options=(list,value)=>list.map(x=>`<option ${value===x?'selected':''}>${e(x)}</option>`).join('');
  const select=(key,list,value)=>`<select name="${key}">${options(list,value)}</select>`;
  const metadata=(label,title)=>`<div class="wd-meta">${label}</div><h2>${e(title)}</h2>`;
  function editor(title,body,save,cta='保存') {
    PS.modal({title,body:`<form class="wd-form">${body}<p class="wd-error" role="alert"></p><div class="wd-actions"><button class="btn primary" type="submit">${cta}</button><button type="button" data-close class="btn ghost">取消</button></div></form>`,
      onOpen(root,close){
        const f=root.querySelector('form');
        f.onsubmit=async ev=>{
          ev.preventDefault();
          const submit=f.querySelector('[type=submit]');submit.disabled=true;
          try{await save(Object.fromEntries(new FormData(f)));close();PS.route();}
          catch(x){f.querySelector('[role=alert]').textContent=x.message;submit.disabled=false;}
        };
      }});
  }

  const done=t=>['done','skip'].includes(t.state);
  const current=p=>p.tasks.find(t=>t.state==='running')||p.tasks.find(t=>!done(t));
  const brief=p=>p.reason;
  function todayView(d){
    const p=d.plan,t=current(p), tasks=p.tasks;
    const finished=tasks.filter(t=>t.state==='done').length;
    const running=t?.state==='running';
    const index=tasks.indexOf(t);
    const list=tasks.map((x,i)=>`
      <div class="wd-line ${done(x)?'finished':''} ${t===x?'active':''}">
        <span class="wd-dot">${x.state==='done'?'✓':x.state==='skip'?'–':String(i+1).padStart(2,'0')}</span>
        <div class="wd-expand"><strong>${e(x.title)}</strong>
         ${x.note?`<div class="wd-small">${e(x.note)}</div>`:''}</div>
        <span class="wd-small">${x.state==='skip'?'已跳过':done(x)?'已用 '+Math.ceil(x.seconds/60):x.minutes} ${x.state==='skip'?'':'分钟'}</span>
        ${done(x)?button('重开','reopen:'+i,'s ghost'):button('调整','edit:'+i,'s ghost')}
      </div>`).join('');
    const quota=Math.max(0,Math.ceil(p.remaining/60));
    const timeline=tasks.filter(x=>x.state!=='skip').map(x=>`<i class="${x===t?'current':done(x)?'done':''}" style="flex:${x.minutes}"></i>`).join('');
    const label=new Date(p.day+'T12:00:00+08:00').toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long',timeZone:'Asia/Singapore'});
    const busy=d.jobs.filter(j=>j.state==='running').length;
    return `<div class="wd-top"><div class="wd-week"><span class="wd-sun">✳</span>${e(label)}</div><div class="wd-small">还剩 <b id="wd-remain">${quota}</b> / ${p.budget} 分钟</div></div>
      <div class="wd-track" aria-label="今日安排">${timeline}</div>
      <section class="wd-focus">
        ${t?`<div class="wd-meta"><i></i> ${running?'正在进行':p.remaining?'现在做':'今日时间已用完'}　${index+1} / ${tasks.length}　·　${t.minutes} 分钟</div>
          <h1>${e(t.title)}</h1>
          <p>${e(t.detail)}</p>
          <div class="wd-actions">
           ${running?button('暂停  ·  00:00','pause:'+index,'primary timer'):p.remaining?button(t.state==='paused'?'继续计时':'开始计时','start:'+index,'primary'):''}
           ${button('完成','done:'+index)}
           ${button('跳过','skip:'+index,'ghost')}
           ${button(t.resourceReview?'看资源':t.noteId?'看记录':({follow:'查评论',approve:'审片',idea:'写稿',record:'导入原片',people:'看客户',review:'记反馈'})[t.key]||({'#ops':'看评论','#business':'看客户','#wendy/resources':'比较方案','#pool':'写稿','#cut/import':'导入原片'})[t.action]||'进入工作区','go:'+index,'ghost link-action')}
          </div>`:`<div class="wd-meta"><i></i> 今天完成了 ${finished} 项</div><h1>今天收工。</h1><p>已投入 ${Math.ceil(p.seconds/60)} 分钟。给明天的自己留一个决定。</p>${button('记下下一步','next','primary')}`}
      </section>
      <div class="wd-caption"><span>今天的安排</span><span class="wd-small">${finished} 项完成</span></div>
      <section class="wd-list">${list}</section>
      <aside class="wd-footer"><a href="#wendy"><b>Wendy</b>　${e(brief(p))}  ↗</a>
        ${busy?`<a href="#wendy/jobs">后台运行中 · ${busy}</a>`:''}</aside>`;
  }
  function receiptView(d){
    const r=d.receipts;
    return `<div class="wd-actions">${button('登记已发','confirm','s')}${button('同步平台作品','sync','s')}${button(d.dailyCollection?'每日同步 · 开':'每日同步 · 关','auto','s ghost')}</div>
      ${r.items.map((i,k)=>`<div class="wd-line">
        <div class="wd-expand"><strong>第 ${e(i.episode)} 期 · ${platform(i.platform)}</strong><div class="wd-small">${e(i.publishedAt.slice(0,10))}　${e(i.title)}</div>
          ${i.status==='verified'?`<div class="wd-small">${i.views==null?'未提供播放量':i.views.toLocaleString()+' 播放'}　·　${i.likes??'—'} 赞${i.comments!=null?'　·　'+i.comments+' 评论':''}　${i.url?`<a href="${e(i.url)}" target="_blank" rel="noopener noreferrer">原作品 ↗</a>`:''}</div>`:''}</div>
        <span class="wd-small">${i.status==='verified'?'平台已核实':i.source==='creator'?'本人确认 · 待核实':'已记录 · 待核实'}</span>
        ${i.status==='verified'?'':button('核对作品','match:'+k,'s')}</div>`).join('')||'<p>还没有发布记录。只有本人确认或平台回执才会出现在这里。</p>'}
      <details><summary>各平台采集状态</summary><a href="#settings">检查登录状态 ↗</a>${r.freshness.map(f=>`<div class="wd-line">
        <div class="wd-expand">${platform(f.platform)}　${e(f.syncStatus==='partial'?'只取得部分数据':({fresh:'已更新',failed:'采集失败',stale:'已过期',missing:'尚未采集',empty:'未采到作品'})[f.status])}
        <div class="wd-small">上次成功　${e(f.lastSuccessAt||'暂无')}${f.error?'　'+e(f.error):''}</div></div></div>`).join('')}</details>`;
  }
  function jobsView(jobs){
    return jobs.map((x,i)=>`<div class="wd-line"><div class="wd-expand">${e(x.title)}<div class="wd-small">${e(new Date(x.startedAt*1000).toLocaleString('zh-CN'))}　·　第 ${x.attempts} 次${x.error?'　'+e(x.error):''}</div></div>
      ${button(({running:'进行中',done:(x.partial?'部分完成':'已完成'),failed:'失败'})[x.state]+' · 日志','logs:'+i,'s ghost')}
      ${x.state==='failed'?button('重试','retry:'+i,'s'):''}</div>`).join('')||'<p>暂无本机制作或采集任务。</p>';
  }
  const fields={pause_s:'停顿秒数',burn_subs:'口播字幕',aspect:'画面比例',motion_level:'动效强度'};
  const disp=v=>({'true':'烧字幕','false':'不烧字幕','16x9':'16:9',keep:'原比例',light:'轻',medium:'中',heavy:'重'})[String(v)]||String(v);
  function prefView(p){
    return Object.keys(fields).map(k=>`<div class="wd-line"><div class="wd-expand">${fields[k]}<div class="wd-small">${p.source[k]==='learned'?'最近两条原片选择一致':p.source[k]==='manual'?'手动固定':p.examples[k]?.length?'已记录，等待一致的选择':'跟随工作台'}</div></div>
      ${button(disp(p.values[k]??'自动')+'　⌄','pref:'+k,'s')}</div>`).join('');
  }
  function wendy(d,sub) {
    const tabs={notes:'经营记录',resources:'资源调度',receipts:'发布回执',jobs:'后台任务',style:'剪辑偏好'};
    if(!Object.hasOwn(tabs,sub)) sub='notes';
    const nav=Object.keys(tabs).map(k=>`<a href="#wendy/${k}" class="${sub===k?'current':''}">${tabs[k]}</a>`).join('');
    let body;
    if(sub==='notes')body=`
      <div class="wd-actions">${button('记录原话或判断','note','primary')}${button('安排下一步','next')}<a href="#business">查看经营结果 ↗</a></div>
      <p>把今天的决定和依据留在这里。下一步会进入下一份日程，直到你完成它。</p>
      ${d.notes.map(n=>`<div class="wd-line"><div class="wd-expand"><div class="wd-small">${e(n.day)}　${e(n.kind)}${n.state==='done'?' · 已完成':''}</div><div class="wd-copy">${e(n.body)}</div></div></div>`).join('')}
      <details><summary>最近 7 个工作日</summary>${d.history.map(p=>`<div class="wd-line"><div class="wd-expand">${p.day} · ${Math.ceil(p.seconds/60)} 分钟 <div class="wd-small">${e(p.goal)}　完成 ${p.tasks.filter(x=>x.state==='done').length} 项</div></div></div>`).join('')||'<p>还没有历史计划。</p>'}</details>`;
    if(sub==='resources')body=`${button('添加资源方案','option','primary')}<p>先写清验收结果，再比较自己做、用 AI、找团队或从外部寻找。这里只记方案，不付款、不联系对方。</p>
      ${d.resources.map((r,i)=>`<article class="wd-resource"><div class="wd-line"><div class="wd-expand"><small class="wd-meta">${e(r.stage)}</small><h3>${e(r.need)}</h3></div>${button('编辑','option:'+i,'s')}</div><b>${e(r.provider)}</b><p>${e(r.outcome)}</p>
      <div class="wd-summary">${r.cost?'每月估算 ¥'+r.cost.toLocaleString():'成本待核'}　·　${r.hours?'每月节省 '+r.hours+' 小时':'节省时间待测'}${r.perHour&&r.cost?'　·　每节省一小时 ¥'+r.perHour:''}</div>
      <p class="wd-small">${e(r.recommendation)}</p>
      ${r.result?`<p>试做结果　${e(r.result)}</p>`:''}</article>`).join('')}`;
    if(sub==='receipts') body=receiptView(d);
    if(sub==='jobs')body=`<div class="wd-actions">${button('更新列表','reload','s')}${button('导入原片','ingest','s')}</div>${jobsView(d.jobs)}`;
    if(sub==='style')body=`<p>同一选项在两条不同原片上连续改成相同值，会成为下一条的默认值。手动设置优先，单次制作仍可覆盖。</p>${prefView(d.preferences)}<div class="wd-small">${e(d.preferences.voice||"选定 3 条不同作品的标题后，开始学习标题长度与语气。")}</div><br>${button("重置偏好","reset","s ghost")}`;
    return `<div class="wd-header">${metadata('Wendy　/　'+d.plan.day,d.plan.goal)}<p>${e(d.plan.reason)}</p></div><nav class="wd-tabs">${nav}</nav><div class="wd-body">${body}</div>`;
  }
  async function act(code,d){
    const [key,id]=code.split(':'),p=d.plan,t=p.tasks[+id];
    const task=data=>post('/api/today/tasks',{day:p.day,key:t.key,action:key,...data});
    if(key==='go'){
      if(t.openComments || (t.action==='#ops' && d.receipts.items.some(x=>x.platform==='douyin' && x.comments))){
        await post('/api/ops/comments/open-creator',{});
        PS.toast('在专用 Chrome 中查看评论。回来点完成，可记录对方原话。','good');return;
      }
      if(PS.initialSync)await PS.initialSync;
      if(t.episodeId)PS.setActivePubEp(t.episodeId);
      if(t.key==='record' && t.action==='#cut/import')return PS.openAutopilot();
      location.hash=t.action;return;
    }
    if(key==='ingest')return PS.openAutopilot();
    if(key==='edit')return editor('调整安排',row('要做什么',input('title',t.title,160))+row('计划分钟',number('minutes',t.minutes,120,1)),v=>task({...v,minutes:+v.minutes}));
    if(key==='done'||key==='skip')return editor(key==='done'?'记录结果':'跳过任务',row('实际投入分钟',number('used',Math.ceil(t.seconds/60),1440))+row(key==='done'?'留下结果或一句反馈（可选）':'为什么跳过',area('note','',key==='skip')),v=>task({...v,used:+v.used}),key==='done'?'完成任务':'确认跳过');
    if(['start','pause','reopen'].includes(key))await task({});
    if(key==='note'||key==='next')return editor('留给 Wendy',row('记录类型',select('kind',['原话','判断','结果','反馈','下一步'],key==='next'?'下一步':'原话'))+row('内容',area('body','',true)),v=>post('/api/wendy/notes',v));
    if(key==='option'){
      const r=d.resources[id]||{};
      return editor('资源方案',row('要解决什么',input('need',r.need))+row('找谁或通过什么渠道',input('provider',r.provider,180))+row('交付与验收标准',area('outcome',r.outcome,true))+row('月成本（元，0 表示待核）',number('cost',r.cost||0,1e8))+row('预计每月节省本人小时（0 表示待测）',number('hours',r.hours||0,744))+row('进度',select('stage',['候选','待寻找','试做','采用','搁置'],r.stage))+row('试做结果',area('result',r.result)),v=>post('/api/wendy/resources',{...v,cost:+v.cost,hours:+v.hours,id:r.id}));
    }
    if(key==='reset')return editor('重置偏好','清除已记录的剪辑和标题偏好。已制作的作品不会改变。',()=>post('/api/preferences',{reset:true}),'确认重置');
    if(key==='pref'){
      const values=d.preferences.options[id],labels=values.map(disp);
      return editor(fields[id],row('默认值',select('v',['自动学习',...labels],disp(d.preferences.values[id]))),v=>post('/api/preferences',v.v==='自动学习'?{auto:id}:{[id]:values[labels.indexOf(v.v)]}));
    }
    if(key==='confirm'){
      if(!d.episodes.length)return PS.toast('先导入一份成片','warn');
      return editor('登记已发布的作品',row('成片',`<select name="episode_id">${d.episodes.map(x=>`<option value="${x.id}">第 ${e(x.episode)} 期　${e(x.title)}</option>`).join('')}</select>`)+row('平台',`<select name="platform">${Object.keys(platforms).map(k=>`<option value="${k}">${platform(k)}</option>`).join('')}</select>`)+row('实际发布日期',`<input required type="date" name="published_at" max="${p.day}" value="${p.day}">`)+row('作品链接（可后补）','<input type="url" name="url">'),v=>post('/api/receipts',v),'确认已发布');
    }
    if(key==='match'){
      const i=d.receipts.items[id];
      return editor('核对 · '+platform(i.platform),`<div>${e(i.title)}</div>`+row('选择真实平台作品',`<select name="work_id"><option value="">暂不关联，补充链接</option>${i.candidates.map(x=>`<option value="${e(x.workId)}">${e(x.publishedAt)} · ${e(x.title)}</option>`).join('')}</select>`)+row('或填写真实链接，等待采集核验',`<input name="url" type="url" value="${e(i.url)}">`),v=>{
        if(!v.work_id&&!v.url)throw Error('请选择作品或填写链接');
        return post('/api/receipts',{...v,episode_id:i.episodeId,platform:i.platform,published_at:i.publishedAt});
      });
    }
    if(key==='sync'||key==='retry'){
      await post(key==='sync'?'/api/today/collect':'/api/today/jobs/'+d.jobs[id].id+'/retry',{});
      PS.toast('已加入本机后台任务','good');location.hash='#wendy/jobs';
    }
    if(key==='auto')await PS.api('PUT','/api/settings',{dailyCollection:!d.dailyCollection});
    if(key==='logs'){
      const j=await PS.api('GET','/api/cut/jobs/'+d.jobs[id].id);
      return PS.modal({title:j.title,body:'<div class="wd-copy">'+e(j.logs.join('\n'))+'</div>'});
    }
    PS.route();
  }
  async function show(view,sub){
    clearInterval(PS.dayTimer);
    const here=location.hash;
    const main=PS.shell(view,[], '<div class="wd-root" data-no-i18n aria-busy="true">正在读取本机记录…</div>');
    const root=main.querySelector('.wd-root');
    try{
      const d=await PS.api('GET','/api/today');
      if(!root.isConnected||here!==location.hash)return;
      PS.editPrefs=d.preferences.values;
      const p=d.plan,t=current(p);
      root.setAttribute('aria-busy','false');
      root.innerHTML=view==='today'?todayView(d):wendy(d,sub);
      root.onclick=async ev=>{
        const b=ev.target.closest('[data-act]');if(!b||b.disabled)return;
        b.disabled=true;
        try{await act(b.dataset.act,d);}catch(x){warn(x);}finally{b.disabled=false;}
      };
      if(view==='today' && t?.state!=='running' && d.jobs.some(j=>j.state==='running')){
        PS.dayTimer=setInterval(async()=>{
          if(!root.isConnected || document.querySelector('.modal-bg'))return;
          try{
            const jobs=await PS.api('GET','/api/today/jobs');
            if(root.isConnected && !jobs.some(j=>j.state==='running'))PS.route();
          }catch(x){clearInterval(PS.dayTimer);}
        },5000);
      }
      if(view==='today'&&t?.state==='running'){
        const timer=root.querySelector('.timer'),rem=root.querySelector('#wd-remain');
        const tick=()=>{
          const sec=Math.max(0,Math.floor(Date.now()/1000-t.started)),s=t.elapsed+sec;
          timer.textContent='暂停  ·  '+Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
          rem.textContent=Math.max(0,Math.ceil((p.budget*60-p.seconds+t.seconds-s)/60));
          if(rem.textContent==='0')root.querySelector('h1').textContent='两小时已到，记录结果后收工。';
        };
        tick();PS.dayTimer=setInterval(tick,1000);
      }
      if(view==='wendy'&&sub==='jobs'&&d.jobs.some(x=>x.state==='running')){
        PS.dayTimer=setInterval(async()=>{
          if(!root.isConnected||document.querySelector('.modal-bg'))return;
          try{
            d.jobs=await PS.api('GET','/api/today/jobs');
            if(root.isConnected)root.innerHTML=wendy(d,sub);
            if(!d.jobs.some(x=>x.state==='running'))clearInterval(PS.dayTimer);
          }catch(x){warn(x);clearInterval(PS.dayTimer);}
        },3000);
      }
    }catch(x){root.textContent='载入失败 · '+x.message;root.appendChild(Object.assign(document.createElement('button'),{textContent:'重新加载',className:'btn',onclick:PS.route}));}
  }
  PS.pages.today=()=>show('today');
  PS.pages.wendy=sub=>show('wendy',sub);
})();
