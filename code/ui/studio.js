// SPDX-License-Identifier: GPL-3.0-only
// The admin console owns only its root. All writes use the shared authenticated API.
const icons = {
  users: 'M15 20v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M16 3a4 4 0 0 1 0 8M18 14q4 1 4 6',
  play: 'M8 5v14l11-7z',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  pause: 'M8 6v12M16 6v12M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0',
  note: 'M9 17V5l12-2v12M9 17a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0M21 15a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0',
  inbox: 'M3 12 6 4h12l3 8v7H3zM3 12h5l2 3h4l2-3h5',
  lyric: 'M3 5h17M3 10h12M3 15h8M20 11v7a3 3 0 1 1-3-3h3',
  tag: 'M3 3h9l10 10-9 9L3 12zM9 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0',
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l4 2',
  x: 'M5 5l14 14M19 5 5 19', down: 'M5 9l7 7 7-7',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  undo: 'M9 4 3 10l6 6M3 10h12a6 6 0 0 1 6 6v3',
  next: 'M9 5l7 7-7 7', prev: 'M15 5l-7 7 7 7', arrow: 'M6 18 18 6M7 6h11v11',
  check: 'M4 12l5 5L20 6', refresh: 'M3 11a9 9 0 0 1 15-6l3 4M21 3v6h-6M21 13a9 9 0 0 1-15 6l-3-4M3 21v-6h6'
}
const icon = name => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+icons[name]+'"/></svg>'
const esc = value => String(value??'').replace(/[&<>"']/g, c => '&#'+c.charCodeAt(0)+';')
const fields = {title:'曲名',artist:'歌手',album:'专辑',composer:'作曲',language:'语种',year:'年份',genre:'风格',form:'形态',tags:'场景与版本标签（顿号分隔）'}
const groups = {pending:'待审核',prefix:'数字开头的署名冲突',unresolved:'其他待审核',published:'已入库',language:'语种待核实',year:'年份待核实',genre:'风格待核实',inferred:'推断分类',short:'短曲目待检查',suspect:'可疑流派标签',reported:'歌词反馈',online:'候选歌词待核实',missing:'联网未匹配',lyrics:'已有歌词',rejected:'已驳回',all:'全部记录'}
const labels = {pending:'待审核',rejected:'已驳回',published:'已入库'}
const lyric = {synced:'同步歌词',static:'静态歌词',none:'暂无歌词',review:'歌词待核对'}
const actions = {accept_numeric:'批量确认数字署名',accept:'通过入库',reject:'驳回',reopen:'重新送审',edit:'保存修改',hide_lyrics:'隐藏歌词',verify_lyrics:'确认歌词',reindex:'重建检索',undo:'撤销批次',confirm_candidate:'发布歌词',dismiss_candidate:'放弃候选',approve_cover:'批准封面'}
const choices = {
  language:['中文','普通话','粤语','闽南语','英语','日语','韩语','法语','德语','西班牙语','多语种','无语言内容'],
  genre:['红色经典','军旅','民歌','流行','摇滚','民乐','儿歌','戏曲','影视原声','纯音乐','电子','其他'],
  year:Array.from({length:new Date().getFullYear()-1899},(_,i)=>String(new Date().getFullYear()-i))
}
const clock = seconds => [Math.floor(seconds/60),Math.floor(seconds%60)].map(n=>String(n).padStart(2,'0')).join(':')
const describeInferred = item => (item.inferred||[]).map(k=>k==='tags'?'标签':fields[k]).filter(Boolean).join('、')
const bulkActions = {pending:['accept','reject'],prefix:['accept','reject'],unresolved:['accept','reject'],rejected:['reopen']}
const uid = () => [...crypto.getRandomValues(new Uint8Array(16))].map(n=>n.toString(16).padStart(2,'0')).join('')
const date = value => new Date(value*1000).toLocaleString('zh-CN',{hour12:false})
const btn = (name,label,type='') => '<button type="button" class="st-btn '+type+'" data-action="'+name+'">'+label+'</button>'

export function mount(root,{api,refresh,toast,accounts,trackId,play,pausePlayback}){
  const host = document.createElement('div')
  host.className='studio'
  root.replaceChildren(host)
  const find = id => host.querySelector('[data-st="'+id+'"]')
  const query = name => host.querySelector(name)
  let released=false, seq=0, section='pending', q='', page=1, rows=[], sel=new Set(), focused=null, current=null, busy=false, detailSeq=0
  host.innerHTML=`
    <div class="st-top">
      <div><h1>曲库管理</h1><span class="st-faint">仅修改曲库记录，音乐原件只读</span></div>
      <div class="st-tools">
        ${btn('accounts',icon('users')+'账号管理')}</div>
    </div>
    <div class="st-progress">
      <section class="st-scan" data-st="scan" aria-label="本地刮削进度" hidden></section>
      <section class="st-scan" data-st="network" aria-label="联网刮削进度" hidden>
        <header><strong>联网刮削</strong><span data-st="phase"></span>${btn('toggleOnline','暂停联网')}</header>
        <div><span>已检查</span><progress data-st="progress" aria-label="联网检查进度"></progress><b data-st="checked"></b></div>
        <footer data-st="stats"></footer><small class="st-privacy" data-st="lyricSources"></small><small class="st-privacy">按曲目信息查询歌词和封面。不发送音频、文件名、路径或账号凭据。</small><p class="st-attention" data-st="warning" hidden></p>
      </section>
    </div>
    <div class="st-metrics" data-st="metrics"></div>
    <div class="st-tabs">
      <button type="button" data-action="library" aria-pressed="true">${icon('inbox')}审核工作台</button>
      <button type="button" data-action="online" aria-pressed="false">歌词候选 <span data-st="lyric-count"></span></button>
      <button type="button" data-action="covers" aria-pressed="false">封面候选 <span data-st="cover-count"></span></button>
      <button type="button" data-action="history" aria-pressed="false">${icon('history')}操作记录</button>
    </div>
    <section class="st-pane">
      <div class="st-filters" data-st="filters">
        <div class="st-options"><select aria-label="审核分组" data-st="state"></select>${icon('down')}</div>
        <form class="st-search" data-st="search">${icon('search')}<input type="search" placeholder="搜索歌曲、歌手或文件名" aria-label="搜索歌曲、歌手或文件名" maxlength="180"/></form>
        ${btn('sync',icon('refresh')+'刷新')}
      </div>
      <div data-st="about" class="st-about"></div>
      <div data-st="selection" class="st-selected" hidden></div>
      <div data-st="content" aria-live="polite"></div>
      <div class="st-pager" data-st="pager"></div>
    </section>
    <dialog class="st-dialog" aria-labelledby="st-title" data-st="dialog"></dialog>
  `
  let scanTimer,scanSeq=0,enabled=false,toggling=false
  const toggle=query('[data-action="toggleOnline"]')
  function showNetwork(o,n){
    find('network').hidden=!o
    if(!o)return
    enabled=!!o.enabled
    toggle.disabled=toggling
    toggle.textContent=enabled?'暂停联网':'继续联网'
    find('phase').textContent=o.phase||(enabled?'运行中':'已暂停')
    const total=Number(o.checked||0)+Number(o.pending||0)
    find('progress').max=total||1
    find('progress').value=o.checked||0
    find('checked').textContent=n(o.checked)+' / '+n(total)
    find('stats').textContent='待查询 '+n(Math.max(0,o.pending-o.retry))+'　重试 '+n(o.retry)+'　已补歌词 '+n(o.lyrics)+'　已补封面 '+n(o.covers)+'　跳过 '+n(o.skipped)
    const sources=o.lyric_auto_by_source||{}
    find('lyricSources').textContent='歌词自动采用 · 网易云音乐 '+n(sources['网易云音乐']||0)+'　LRCLIB '+n(sources.LRCLIB||0)+'　待核对 '+n(o.lyric_review||0)+'　未匹配 '+n(o.lyric_missing||0)
    find('warning').hidden=!o.last_error
    find('warning').textContent=o.last_error?'上次异常 · '+o.last_error:''
    find('lyric-count').textContent=n(o.lyric_review)
    find('cover-count').textContent=n(o.cover_review)
  }
  async function toggleOnline(){
    if(toggling||released)return
    toggling=true;toggle.disabled=true
    const next=!enabled
    try{
      await api('/api/admin/online',{enabled:next})
      if(!released)toast(next?'已继续联网刮削':'已暂停联网刮削，本地任务不受影响')
    }catch(e){if(!released)toast(e.message||'联网设置未更新')}
    finally{toggling=false;if(!released)refreshScan()}
  }
  async function refreshScan(){
    clearTimeout(scanTimer)
    const ticket=++scanSeq
    const box=find('scan'),n=v=>Number(v||0).toLocaleString('zh-CN')
    try{
      const s=await api('/api/status')
      if(released||ticket!==scanSeq)return
      showNetwork(s.online,n)
      const win=s.window||{}, mins=Number(win.remaining_min||0)
      let forecast=''
      if(mins>0)forecast=mins<60?'约剩 '+Math.ceil(mins/5)*5+' 分钟':'约剩 '+Math.ceil(mins/30)/2+' 小时'
      const pace=win.heartbeat_ok===false&&!s.paused?'进度暂未更新':win.window_s&&s.done<s.files?
        '近 10 分钟读取 '+n(win.audio_per_min)+' 首/分'+(forecast?' · '+forecast+'，不含联网查询':''):''
      box.hidden=false
      box.innerHTML='<header><strong>'+esc(s.phase)+'</strong><span>本地刮削 · 内存 '+esc(s.ram)+'% / 90%</span></header>'+
        [['目录归类',s.classified],['标签与附件',s.done]].map(([label,num])=>'<div><span>'+label+'</span><progress max="'+Number(s.files||1)+'" value="'+Number(num||0)+'"></progress><b>'+n(num)+' / '+n(s.files)+'</b></div>').join('')+
        (pace?'<div class="st-rate">'+esc(pace)+'</div>':'')+
        '<footer>封面 '+n(s.covers)+'　同步歌词 '+n(s.synced)+'　静态歌词 '+n(s.static)+'　异常 '+n(s.errors)+'</footer>'+
        '<small class="st-privacy">深入读取会逐个打开文件，检查时长、音质、内嵌标签、封面和同名歌词。只读原件，结果存入曲库数据库。</small>'
    }catch{
      if(released||ticket!==scanSeq)return
      box.hidden=false;box.textContent='暂时无法读取整理进度'
      find('phase').textContent='状态更新失败';toggle.disabled=true
    }
    if(!released)scanTimer=setTimeout(refreshScan,16000)
  }
  refreshScan()
  const modal=find('dialog')
  let audio,timer
  function stopPreview(){
    clearTimeout(timer)
    if(!audio)return
    const old=audio
    audio=null
    old.pause()
    old.removeAttribute('src')
    old.load()
    const button=query('[data-action="preview"]')
    if(button)button.innerHTML=icon('play')+'试听 3 秒'
  }
  function listen(){
    if(audio){stopPreview();return}
    if(!current?.preview||!modal.open)return
    pausePlayback?.()
    const player=audio=new Audio()
    const button=query('[data-action="preview"]')
    button.innerHTML=icon('pause')+'停止试听'
    find('error').textContent=''
    const fail=()=>{
      if(audio!==player)return
      stopPreview()
      find('error').textContent='暂时无法试听，请检查文件和登录状态。'
    }
    player.addEventListener('error',fail)
    player.addEventListener('ended',()=>{if(audio===player)stopPreview()})
    player.addEventListener('playing',()=>{
      if(audio!==player)return
      clearTimeout(timer)
      timer=setTimeout(stopPreview,3000)
    },{once:true})
    player.addEventListener('timeupdate',()=>{if(audio===player&&player.currentTime>=3)stopPreview()})
    timer=setTimeout(fail,12000)
    player.src='/api/studio/preview/'+encodeURIComponent(current.id)
    player.play().catch(fail)
  }
  modal.addEventListener('close',stopPreview)
  document.addEventListener('sunrain:playback',stopPreview)
  function metrics(c){
    find('metrics').innerHTML=[
      ['published','note','已入库', c.all+' 条记录'],
      ['pending','inbox','待审核', c.prefix+' 条数字署名冲突'],
      ['inferred','tag','推断分类',c.short+' 首短曲目待检查'],
      ['lyrics','lyric','已有歌词', c.reported+' 条反馈 · '+c.online+' 条候选']
    ].map(([group,symbol,name,tip])=>`
      <button type="button" data-group="${group}" aria-pressed="${section===group}">
        <span>${icon(symbol)}${name}</span><b>${c[group]}</b>
        <small>${tip}</small>${icon('arrow')}
      </button>`).join('')
    find('state').innerHTML=Object.entries(groups).map(([v,n])=>
      '<option value="'+v+'" '+(section===v?'selected':'')+'>'+n+' · '+(c[v]??0)+'</option>').join('')
  }
  function selection(){
    const toggle=query('[data-check-all]')
    if(toggle){
      toggle.checked=rows.length>0&&sel.size===rows.length
      toggle.indeterminate=sel.size>0&&sel.size<rows.length
    }
    const actionsHere=[...(bulkActions[section]||[]),'reindex']
    find('selection').hidden=!sel.size
    find('selection').innerHTML='<strong>已选 '+sel.size+' 条</strong>'+btn('clear','取消选择','st-link')+
      actionsHere.map(a=>btn('many-'+a,actions[a],a==='accept'?'st-primary':'')).join('')
  }
  function clear(){
    sel.clear()
    host.querySelectorAll('[data-entry]').forEach(c=>c.checked=false)
    selection()
  }
  function draw(data){
    metrics(data.counts)
    rows=data.items
    const notes={
      pending:'逐条核对或按组处理。批量操作可在操作记录中撤销。',
      prefix:'数字可能属于署名。仅保留与文件名吻合的完整署名，不统一替换为某个歌手。',
      language:'缺少可靠的演唱语言。用试听和版本资料核实，文字所属语系不能证明演唱方言。',
      year:'年份证据不足。请核对当前版本的发行年，不要用下载或合集打包时间。',
      genre:'风格未能确定。核对后可选择合适的风格或保留空白。',
      inferred:'查看分类依据，确认后可手动锁定对应字段。',
      short:'时长较短，也可能是正常短曲。试听核对前不会视为损坏或移除。',
      suspect:'流派高度集中或像内部编号。仅将确认无误的值锁定，错误的值可以清空。',
      online:'候选歌词需核对录音版本与语种。',
      missing:'已查询，未找到足够可信的歌词或封面。不会替换现有内容。',
      rejected:'已从审核列表隐藏，仍可随时重新送审。',
      reported:'核对反馈后，可隐藏错配歌词或确认当前歌词。'
    }
    find('about').textContent=notes[section]||''
    if((section==='pending'||section==='prefix')&&data.counts.prefix){
      find('about').insertAdjacentHTML('beforeend',btn('numeric','预览全部数字署名 · '+data.counts.prefix,'st-batch'))
    }
    find('content').innerHTML=!rows.length?'<p class="st-empty">'+(q?'没有符合条件的记录':'这个分组暂时没有记录')+'</p>':`
      <div class="st-grid st-columns">
        <input type="checkbox" aria-label="选择本页全部" data-check-all/>
        <span>歌曲 / 歌手</span><span>文件名</span><span>核对信息</span><span>操作</span>
      </div>
      ${rows.map((r,i)=>{
        const summary=(r.inferred||[]).filter(k=>k!=='tags').map(k=>r[k]).filter(Boolean).join(' · ')
        const groupIssue={suspect:r.genre+' · 待核实',short:clock(r.duration)+' · 待检查',reported:'歌词反馈',inferred:(summary||describeInferred(r))+' · 推断',language:'语种待核实',year:'年份待核实',genre:'风格待核实'}
        const reason=r.state==='pending'?r.reason:r.state==='rejected'?r.comment:groupIssue[section]||(r.candidate?'候选歌词':lyric[r.lyrics]||labels[r.state])
        return `<div class="st-grid st-record">
          <input type="checkbox" aria-label="选择 ${esc(r.title)}" data-entry="${i}"/>
          <button type="button" data-detail="${i}" class="st-summary"><b>${esc(r.title||'缺少曲名')}</b><small>${esc(r.artist||'缺少歌手')}</small></button>
          <span class="st-filename" title="${esc(r.file)}">${esc(r.file)}</span>
          <span class="st-reason ${r.state==='pending'||section==='suspect'?'st-attention':''}">${esc(reason)}</span>
          <button type="button" data-detail="${i}" class="st-link">${r.state==='published'?'编辑':'核对'}${icon('next')}</button>
        </div>`
      }).join('')}`
    pager(data)
    selection()
  }
  function pager(data){
    const pages=Math.max(1,Math.ceil(data.total/data.limit))
    find('pager').innerHTML='<span>共 '+data.total+' 条</span>'+btn('prev',icon('prev')+'上一页')+
      '<span>'+page+' / '+pages+'</span>'+btn('next','下一页'+icon('next'))
    query('[data-action="prev"]').disabled=page===1
    query('[data-action="next"]').disabled=page>=pages
  }
  const coverPath=r=>'/api/admin/covers/'+encodeURIComponent(r.id)
  const coverImage=r=>coverPath(r)+'/'+encodeURIComponent(r.revision)
  const caption=(r,p='')=>[r[p+'title'],r[p+'artist'],r[p+'album']].filter(Boolean).join(' · ')||'信息不详'
  function drawCovers(data){
    rows=data.items
    find('cover-count').textContent=Number(data.total).toLocaleString('zh-CN')
    find('about').innerHTML='待审封面仅管理员可见。点开图片核对来源和专辑。'+btn('sync',icon('refresh')+'刷新','st-batch')
    find('content').innerHTML=rows.length?`<div class="st-covers">${rows.map((r,i)=>`
      <button type="button" data-cover="${i}" title="${esc(caption(r))}">
        <img alt="候选封面" loading="lazy" decoding="async" src="${esc(coverImage(r))}">
        <b>${esc(r.title)}</b><small>${esc(r.artist||'未知歌手')}</small><small>${esc(r.provider)} · 核对封面</small>
      </button>`).join('')}</div>`:'<p class="st-empty">暂无待审封面</p>'
    pager(data)
  }
  let cover
  function inspectCover(r){
    cover=r
    dialog('核对封面',`<img class="st-cover-preview" alt="候选封面" data-st="cover-preview">
      <div class="st-proof"><b>待审封面 · ${esc(r.provider)}</b>
      <span>本地曲目</span><p>${esc(caption(r))}</p>
      <span>匹配结果</span><p>${esc(caption(r,'match_'))}</p>
      ${r.reason?'<span>待审原因</span><p>'+esc(r.reason)+'</p>':''}</div>`,
      btn('dismiss','放弃候选','st-danger')+cancel+btn('approve','批准封面','st-primary'))
    const image=find('cover-preview'),approve=query('[data-action="approve"]'),error=find('error')
    approve.disabled=true
    image.onload=()=>{approve.disabled=false}
    image.onerror=()=>{error.textContent='图片加载失败，请刷新候选列表后重试。'}
    image.src=coverImage(r)
  }
  async function saveCover(action){
    if(!cover||busy||!modal.open)return
    const r=cover
    busy=true
    const controls=[...modal.querySelectorAll('button:not(:disabled)')]
    controls.forEach(b=>b.disabled=true)
    try{
      await api(coverPath(r),{action,revision:r.revision})
      if(released)return
      modal.close();cover=null
      toast(action==='approve'?'封面已发布':'已放弃候选封面')
      load('covers',page);refreshScan()
      if(action==='approve')refresh()
    }catch(e){
      if(released)return
      if(e.status===409||e.status===404){
        modal.close();cover=null
        toast('该候选已变更，已刷新列表');load('covers',page);refreshScan()
      }else find('error').textContent=e.message||'保存失败，请稍后重试'
    }finally{busy=false;controls.forEach(b=>b.disabled=false)}
  }
  function audit(data){
    find('about').textContent='撤销时会检查全部关联记录，存在后续修改的批次不会被覆盖。'
    find('content').innerHTML=data.items.map(i=>`
      <div class="st-audit">
        <div><b>${actions[i.action]||'审核'} · ${i.count} 条</b><small>${esc(i.actor)} · ${date(i.created)}</small></div>
        <div><span>${esc(i.title||'未命名')}${i.count>1?' 等':''}</span><small>${esc(i.note)}</small></div>
        ${i.undone_by?'<span>已撤销</span>':i.action==='undo'?'':btn('undo-'+i.batch,icon('undo')+'撤销')}
      </div>`).join('')||'<p class="st-empty">暂无操作记录</p>'
  }
  async function load(next,number=1){
    if(released)return
    const n=++seq
    clearTimeout(delay)
    ++detailSeq
    if(next!==section){q='';find('search').querySelector('input').value=''}
    section=next
    page=number
    clear()
    const past=section==='history',covers=section==='covers'
    find('filters').hidden=past||covers
    find('pager').hidden=past
    find('pager').replaceChildren()
    const tab=past||covers||section==='online'?section:'library'
    for(const b of host.querySelectorAll('.st-tabs button'))b.setAttribute('aria-pressed',b.dataset.action===tab)
    find('about').textContent=''
    find('content').innerHTML='<p class="st-empty">正在读取记录…</p>'
    try{
      if(covers){
        const d=await api('/api/admin/covers?'+new URLSearchParams({page,limit:12}))
        if(released||n!==seq)return
        if(!d.items.length&&page>1)return load('covers',Math.max(1,Math.min(page-1,Math.ceil(d.total/d.limit))))
        return drawCovers(d)
      }
      const [data,counts]=await Promise.all([api('/api/review'+(past?'/history':'?'+new URLSearchParams({state:section,page,q}))),past?api('/api/review?limit=1'):null])
      if(n!==seq||released)return
      if(past){metrics(counts.counts);audit(data)}
      else if(!data.items.length&&page>1)load(section,Math.max(1,Math.ceil(data.total/data.limit)))
      else draw(data)
    }catch(e){
      if(!released&&n===seq)find('content').innerHTML='<p class="st-empty">'+esc(e.message||'无法读取管理数据')+' '+btn('sync','重试')+'</p>'
    }
  }
  function dialog(title,content,footer,compact=false){
    stopPreview()
    modal.classList.toggle('st-compact',compact)
    modal.innerHTML=`<div class="st-dialog-wrap">
      <div class="st-dialog-head"><h2 id="st-title">${esc(title)}</h2><button type="button" data-action="close" aria-label="关闭">${icon('x')}</button></div>
      <div class="st-detail">${content}</div>
      <div class="st-error" data-st="error" role="alert"></div>
      <div class="st-dialog-buttons">${footer}</div>
    </div>`
    if(!modal.open)modal.showModal()
    modal.querySelector('.st-detail').scrollTop=0
  }
  const memo='<label class="st-note">审核说明<input maxlength="240" data-st="note" placeholder="驳回时必填，其他操作选填"/></label>'
  const cancel=btn('close','取消')
  function control(r,k,old){
    const defaults=k==='form'?r.forms:choices[k]
    const id='st-f-'+k
    if(!defaults)return `<input id="${id}" data-field="${k}" value="${esc(old)}" maxlength="220" placeholder="未填写"/>`
    const values=[...new Set([...(k==='form'?[]:['']),...defaults,old,r.suggestions?.[k]?.value].filter(v=>v!=null))]
    const options=values.map(v=>`<option value="${esc(v)}" ${String(v)===old?'selected':''}>${esc(v||'未填写')}</option>`).join('')
    return `<select id="${id}" data-field="${k}">${options}${k==='form'?'':'<option data-other value="">自行填写…</option>'}</select>`
  }
  function suggest(r,k,old){
    const hint=r.suggestions?.[k], inferred=(r.inferred||[]).includes(k)
    if(!hint?.value&&!inferred)return ''
    const value=hint?.value||old
    const same=String(value)===old
    const reason=hint?.reason||(inferred?'依据本地资料推断':'仅供核对')
    return `<div class="st-advice"><span>${same?'推断值':'建议'} · ${esc(value)}</span>
      <small>${esc(reason)}</small>
      <button type="button" class="st-link" data-suggest="${k}">${icon('check')}${same?'确认并锁定':'采用建议'}</button></div>`
  }
  function custom(select){
    const k=select.dataset.field, input=document.createElement('input')
    input.id=select.id;input.dataset.field=k;input.maxLength=k==='year'?4:100
    if(k==='year')input.inputMode='numeric'
    input.placeholder=k==='year'?'四位年份':'填写'+fields[k]
    input.value=current.fields[k]||''
    select.replaceWith(input)
    input.focus();input.select()
  }
  async function open(id){
    const n=++detailSeq
    try{
      const r=await api('/api/review/'+id)
      if(n!==detailSeq||released)return
      current=r
      const active=r.state==='published', rejected=r.state==='rejected'
      const editable=Object.entries(fields).map(([k,name])=>{
        const old=String(r.fields[k]||''), locked=r.locks.includes(k)
        const field=control(r,k,old)
        return `<div class="st-field ${k==='tags'?'st-tags':''}">
          <label for="st-f-${k}">${name}</label>${field}
          <button type="button" data-lock="${k}" aria-pressed="${locked}" aria-label="锁定${name}" title="锁定${name}">${icon('lock')}</button>
          ${suggest(r,k,old)}
        </div>`
      }).join('')
      let buttons=rejected?btn('single-reopen','重新送审','st-primary'):active?cancel+btn('single-edit','保存更改','st-primary'):
        btn('single-reject','驳回','st-danger')+btn('single-edit','保存草稿')+btn('single-accept','确认入库','st-primary')
      const proof=`<div class="st-proof">
        <b>${esc(r.reason||labels[r.state])}</b>
        ${r.preview?`<div class="st-listen">${btn('preview',icon('play')+'试听 3 秒')}<span>${clock(r.duration)}${r.short_flag?' · 时长较短':''}</span>${active&&play?btn('play','完整播放','st-link'):''}</div>`:''}
        <span>文件名</span><p>${esc(r.file)}</p>
        <span>上级目录</span><p>${esc(r.folder||'—')}</p>
        <span>原始记录</span><p>${esc([r.original.artist,r.original.title,r.original.album,r.original.genre].filter(Boolean).join(' · '))}</p>
        ${r.comment?'<span>上次说明</span><p>'+esc(r.comment)+'</p>':''}
      </div>`
      const lyricBox=r.candidate?`<div class="st-lyrics">
          <b>候选歌词 · 仅管理员可见</b>
          <p>请对照该录音核实文本与时间轴，并在上方填写演唱语种。发布时会同时锁定语种和歌词。</p>
          <div class="st-preview" data-st="preview">正在读取候选…</div>
          <div>${btn('single-dismiss_candidate','放弃候选')}${btn('single-confirm_candidate','确认语种并发布','st-primary')}</div>
        </div>`:active&&['synced','static'].includes(r.lyrics)?`
        <div class="st-lyrics">
          <b>${lyric[r.lyrics]} · ${esc(r.source||'本地')}${r.locks.includes('lyrics')?' · 已确认':''}</b>
          ${r.reports.map(t=>'<p>'+esc(t.note)+'</p>').join('')}
          <div>${btn('single-hide_lyrics','隐藏错配歌词')}${btn('single-verify_lyrics','歌词无误')}</div>
        </div>`:''
      dialog(rejected?'复核驳回记录':active?'编辑曲目':'核对入库资料',proof+
        (rejected?'':'<div class="st-fields">'+editable+'</div><p class="st-hint">可填写车载、青春回忆、纯音乐等标签。修改后自动锁定该字段。更改录音身份或版本会隐藏原歌词，防止串版。</p>')+
        lyricBox+memo,buttons)
      if(r.candidate){
        const preview=find('preview')
        const publish=query('[data-action="single-confirm_candidate"]')
        publish.disabled=true
        try{
          const c=await api('/api/candidate/'+id)
          if(c.id!==r.id||c.revision!==r.candidate_revision||!c.lines?.length)throw Error()
          preview.textContent=[c.provider,c.match_note].filter(Boolean).join(' · ')+'\n\n'+c.lines.map(line=>{
            const sec=Math.floor((line.start_ms||0)/1000)
            return (c.status==='synced'?String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0')+'   ':'')+line.text
          }).join('\n')
          r.ready=true
          publish.disabled=false
        }catch{preview.textContent='候选歌词当前无法读取，请重新打开核对。'}
      }
    }catch(e){if(!released)toast(e.message||'记录不可用')}
  }
  function groupAction(action,batch){
    const entries=rows.filter(t=>sel.has(t.id))
    if(!batch&&!entries.length)return
    focused={action,batch,entries}
    const message={
      accept:'每条记录都必须通过基础校验。任一条失败，整批都不会提交。',
      reject:'选中的记录将进入已驳回，可重新送审。',reopen:'选中记录将重新进入待审核。',
      reindex:'仅用已有资料重建检索词与歌手索引。不会扫描磁盘或修改标签。',
      undo:'整批恢复到操作前的状态。如有后续修改，将放弃整批撤销。'
    }[action]
    dialog(actions[action]+(batch?'':' · '+entries.length+' 条'),
      '<p>'+message+'</p>'+(batch?'':'<ul>'+entries.map(t=>'<li>'+esc(t.title)+' · '+esc(t.artist)+'</li>').join('')+'</ul>'+memo),
      cancel+btn('apply','确认'+actions[action],'st-primary'),true)
  }
  async function numeric(){
    const n=++detailSeq
    const version=seq
    try{
      const plan=await api('/api/review/numeric-preview')
      if(n!==detailSeq||version!==seq||released)return
      focused={action:'accept_numeric',digest:plan.preview_digest}
      const lead=`<div class="st-rule">
        <strong>符合 ${plan.count} 条</strong><span>跳过 ${plan.omitted.length} 条</span>
        <p>核对整个数字署名分组，包含其他页。仅在完整署名与曲名符合文件名时保留现有署名并入库。不会改写原文件或发布待核对歌词。</p>
        <p>请确认以下名称适合作为署名。文件名相符不能证明实际演唱者。若有疑问，可取消后逐条处理。</p></div>`
      const list=(rows,title)=>rows.length?`<h3>${title} · ${rows.length}</h3>${rows.map(item=>`<div class="st-check">
          <strong>${esc(item.artist)} · ${esc(item.title)}</strong><small>${esc(item.file)}</small>
          ${item.why?`<span>${esc(item.why)}</span>`:''}
        </div>`).join('')}`:''
      dialog('预览数字署名',lead+list(plan.omitted,'仍需人工核实')+list(plan.items,'确认后入库'),cancel+
        (plan.count?btn('apply','确认入库 '+plan.count+' 条','st-primary'):''))
    }catch(e){if(!released)toast(e.message||'无法读取预览')}
  }
  async function save(action){
    if(busy)return
    const note=find('note')?.value.trim()||''
    const body={note,request_id:uid()}
    const error=find('error')
    let url='/api/review/'
    if(action){
      const r=current
      url+=r.id+'/resolve'
      Object.assign(body,{action,revision:r.revision})
      if(action==='edit'||action==='accept'){
        body.patch={}
        for(const input of modal.querySelectorAll('[data-field]')){
          const k=input.dataset.field
          if(input.value.trim()!==String(r.fields[k]||''))body.patch[k]=input.value.trim()
        }
        body.locks=[...modal.querySelectorAll('[data-lock][aria-pressed=true]')].map(el=>el.dataset.lock)
      }else if(action.endsWith('_candidate')){
        if(action==='confirm_candidate'){
          if(!r.ready){error.textContent='无法核对候选，不能发布';return}
          const language=query('[data-field="language"]')
          if(!language.value.trim()){error.textContent='请先填写演唱语种';language.focus();return}
          if([...modal.querySelectorAll('[data-field]')].some(el=>el!==language&&el.value.trim()!==String(r.fields[el.dataset.field]||''))){
            error.textContent='只能同时确认语种，请先复核其他修改';return
          }
          body.language=language.value.trim()
        }
        Object.assign(body,{basis:r.basis,candidate_revision:r.candidate_revision})
      }else if(action.endsWith('_lyrics')){
        if([...modal.querySelectorAll('[data-field]')].some(el=>el.value.trim()!==String(r.fields[el.dataset.field]||''))){
          error.textContent='请先保存曲目修改，再处理歌词'
          return
        }
      }
    }else{
      action=focused.action
      if(focused.batch){url+='undo';body.batch=focused.batch}
      else if(action==='accept_numeric'){
        url+='bulk'
        body.action=action
        body.preview_digest=focused.digest
      }
      else{
        url+='bulk'
        body.action=action
        body.items=focused.entries.map(({id,revision})=>({id,revision}))
      }
    }
    if(action==='reject'&&!note){error.textContent='请填写驳回理由';find('note')?.focus();return}
    busy=true
    const buttons=[...modal.querySelectorAll('button')]
    buttons.forEach(b=>b.disabled=true)
    try{
      const data=await api(url,body)
      if(released)return
      modal.close()
      toast(actions[action]+'成功 · '+data.count+' 条')
      current=focused=null
      load(section,page)
      if(action.endsWith('_candidate'))refreshScan()
      refresh()
    }catch(e){
      if(!released)error.textContent=e.message||'操作失败，请刷新重试'
    }finally{busy=false;buttons.forEach(b=>b.disabled=false)}
  }
  function clicked(event){
    const b=event.target.closest('button')
    if(!b||busy)return
    const {group,action,detail,lock,suggest}=b.dataset
    if(b.dataset.cover!==undefined)return inspectCover(rows[b.dataset.cover])
    if(group)return load(group)
    if(detail!==undefined)return open(rows[detail].id)
    if(lock)return b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')!=='true')
    if(suggest){
      const input=query('[data-field="'+suggest+'"]')
      const value=current.suggestions?.[suggest]?.value||current.fields[suggest]
      if(value){
        input.value=value
        query('[data-lock="'+suggest+'"]').setAttribute('aria-pressed',true)
        b.innerHTML=icon('check')+'已选择，待保存'
      }
      return
    }
    if(!action)return
    switch(action){
      case 'toggleOnline':return toggleOnline()
      case 'online':case 'covers':return load(action)
      case 'approve':case 'dismiss':return saveCover(action)
      case 'accounts':return accounts()
      case 'preview':return listen()
      case 'numeric':return numeric()
      case 'play':modal.close();return play(current.id)
      case 'sync':refreshScan();return load(section,page)
      case 'prev':case 'next':
        load(section,page+(action==='next'?1:-1))
        query('.st-tabs').scrollIntoView({block:'start'});return
      case 'library':return load('pending')
      case 'history':return load('history')
      case 'close':return modal.close()
      case 'clear':return clear()
      case 'apply':return save()
    }
    if(action.startsWith('many-'))return groupAction(action.slice(5))
    if(action.startsWith('single-'))return save(action.slice(7))
    if(action.startsWith('undo-'))return groupAction('undo',action.slice(5))
  }
  host.addEventListener('click',clicked)
  modal.addEventListener('cancel',e=>{if(busy)e.preventDefault()})
  host.addEventListener('change',e=>{
    const el=e.target
    if(el===find('state'))return load(el.value)
    if(el.matches('select[data-field]')&&el.selectedOptions[0]?.hasAttribute('data-other'))return custom(el)
    if(el.hasAttribute('data-check-all')){
      if(!el.checked)return clear()
      rows.forEach(x=>sel.add(x.id))
      host.querySelectorAll('[data-entry]').forEach(c=>c.checked=true)
    }else if(el.hasAttribute('data-entry')){
      const id=rows[el.dataset.entry].id
      if(el.checked)sel.add(id)
      else sel.delete(id)
    }else return
    selection()
  })
  let delay
  function search(){
    clearTimeout(delay)
    q=find('search').querySelector('input').value.trim()
    load(section)
  }
  find('search').addEventListener('submit',e=>{e.preventDefault();search()})
  find('search').addEventListener('input',()=>{clearTimeout(delay);delay=setTimeout(search,320)})
  load(trackId?'published':'pending')
  if(trackId)open(trackId)
  return ()=>{released=true;clearTimeout(scanTimer);stopPreview();document.removeEventListener('sunrain:playback',stopPreview);clearTimeout(delay);if(modal.open)modal.close();host.remove()}
}
