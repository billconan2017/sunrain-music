// SPDX-License-Identifier: GPL-3.0-only
'use strict'
const $ = id => document.getElementById(id)
const narrow = matchMedia('(max-width:920px)')
const en = (localStorage.getItem('locale') || '').startsWith('en')
const tr = s => s.split('|')[Number(en)] || s.split('|')[0]
const text = (el,s) => { el.textContent = tr(s) }
const names = {title:'曲名|Title',artist:'歌手|Artist',album:'专辑|Album',albumArtist:'专辑歌手|Album artist',composer:'作曲|Composer',year:'年份|Year',track:'曲序|Track'}
const fields = Object.keys(names)
const tabs = {pending:'待审核|Pending',manual:'手工补录|Manual',approved:'已通过|Published',all:'全部|All'}
const labels = {broken:'疑似乱码|Encoding',missing:'缺曲名|Missing title',artist:'缺歌手|Missing artist',changed:'待确认|Verify',other:'资料待补|Incomplete',ok:'正常|Ready'}
const account = localStorage.getItem('userId')
let rows=[], visible=[], tab='pending', current, offset=0, locked=false, nextTimer, toast, blobURL
const limit=40
let snapshot={}
const node=(tag,cls,label)=>{
 const el=document.createElement(tag)
 if(cls)el.className=cls
 if(label!=null)el.textContent=label
 return el
}
const mmss=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0')
const tell=s=>{ $('message').textContent=s; $('toast').hidden=false; clearTimeout(toast); toast=setTimeout(()=>$('toast').hidden=true,5500) }
function leave(){
 if(window.parent===window)location.replace('listen.html')
 else window.parent.postMessage({type:'sunrain:close-admin'},location.origin)
}
if(window.parent!==window)$('listen').onclick=e=>{e.preventDefault();leave()}
window.addEventListener('storage',()=>{if(localStorage.getItem('userId')!==account || !localStorage.getItem('token'))leave()})
const api=(path,data,audio)=>request('/tracks'+path,data,audio)
async function request(path,data,audio=false){
 const token=localStorage.getItem('token')
 if(!token || account!==localStorage.getItem('userId')){leave();throw Error('Session changed')}
 const r=await fetch('/studio/api'+path,{method:data?'POST':'GET',headers:{'X-ND-Authorization':'Bearer '+token,'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined,cache:'no-store',mode:'same-origin',redirect:'error',referrerPolicy:'no-referrer',signal:path.startsWith('/batch')?AbortSignal.timeout(20000):undefined})
 if([401,403].includes(r.status)){ leave();throw Error('Access denied') }
 if(account!==localStorage.getItem('userId')||!localStorage.getItem('token')){leave();throw Error('Session changed')}
 const renewed=r.headers.get('X-ND-Authorization')
 if(r.ok && renewed && localStorage.getItem('token')===token)localStorage.setItem('token',renewed.replace(/^Bearer /i,''))
 if(r.ok && audio) return r.blob()
 const parsed=await r.json()
 if(!r.ok)throw Error(parsed.message || tr('请求未完成|Request failed'))
 return parsed
}

// Poll the small job record only. Never rebuild the editor during a batch.
let batch, batchTimer, batchEpoch=0, sending=false, reconnecting=false, reading=false
const busy=()=>['indexing','running','cancelling'].includes(batch?.status)
const changed=()=>rows.some(r=>r.manual.size || r.picked)
const canStart=()=>snapshot.inplace===true && !snapshot.indexing && !snapshot.dedupPending &&
 !busy() && !!batch && !sending && !reconnecting && !reading && !locked
const phaseNames={
 indexing:'正在检查曲库|Checking library',
 match:'第一阶段 · 识别待审曲目|Step 1 · Identifying pending tracks',
 enrich:'第二阶段 · 补齐缺失资料|Step 2 · Filling missing metadata',
 cancelling:'正在取消，等待当前操作完成|Cancelling after the current operation',
 done:'已完成|Complete', failed:'任务失败|Failed', cancelled:'已取消|Cancelled',
}
const phase=j=>j?.status==='running'?(j.phase==='enrich'?'enrich':'match'):j?.status
function drawBatch(){
 const active=busy()
 const ours=batch?.pendingAuto===true && batch.status!=='idle'
 $('bulk').hidden=snapshot.inplace!==true && !ours
 $('bulk').classList.toggle('active',active)
 $('batchStart').hidden=active || snapshot.inplace!==true
 $('batchStart').disabled=!canStart()
 $('batchStop').hidden=!active||!ours
 $('batchStop').disabled=sending || batch?.status==='cancelling'
 $('batchRefresh').hidden=!ours
 $('batchRefresh').disabled=reading||locked
 $('approve').disabled=$('reject').disabled=active||sending||reading
 const bar=$('batchProgress')
 bar.hidden=$('batchStats').hidden=!ours
 $('batchTrack').hidden=true
 let state='只自动处理高置信结果，执行前请确认已备份原曲。|Only high-confidence matches are saved. Back up your originals first.'
 if(ours){
  const {total=0,processed=0,recognized=0,covers=0,lyrics=0,errors=0,current=''}=batch
  bar.max=total||1
  if(total||!active)bar.value=processed
  else bar.removeAttribute('value')
  state=phaseNames[phase(batch)]||'处理中|Working'
  if(total)state=tr(state)+'  ·  '+processed+' / '+total
  if(!active)state=tr(state)+tr('。请刷新列表核对结果。|. Refresh the list to check results.')
  $('batchStats').textContent=[
   tr('已识别|Identified')+' '+recognized, tr('封面|Covers')+' '+covers,
   tr('歌词|Lyrics')+' '+lyrics,tr('错误|Errors')+' '+errors,
  ].join('  ·  ')
  if(active && current && !/[\\/?#=]/.test(current)){
    $('batchTrack').textContent=tr('当前曲目 · |Current track · ')+String(current).slice(0,100)
    $('batchTrack').hidden=false
  }
 }else if(active)state='整理页有任务进行中，请稍候。|Another job is running in Studio.'
 else if(snapshot.indexing||snapshot.dedupPending)state='扫描和声音比对完成后可执行。|Wait for scanning and audio comparison to finish.'
 if(reconnecting)state='暂时无法读取进度，稍后自动重试。|Progress unavailable. Retrying shortly.'
 else if(sending)state='正在提交，请稍候…|Submitting…'
 text($('batchState'),state)
}
async function updateBatch(action='poll'){
 const write=action!=='poll'
 if(sending || action==='start' && !canStart() ||
    action==='cancel' && (!busy()||!batch.pendingAuto||batch.status==='cancelling'))return
 clearTimeout(batchTimer)
 const epoch=++batchEpoch
 sending=write
 if(write)drawBatch()
 try{
  const options=action==='start'
    ? {scope:'全部',inplace:true,onlyMissing:true,tags:true,cover:true,lyrics:true,dryRun:false,pendingAuto:true}
    : action==='cancel'?{}:undefined
  const result=await request(action==='cancel'?'/batch/cancel':'/batch',options)
  if(epoch!==batchEpoch)return
  const previous=batch
  batch=result
  reconnecting=false
  if(batch.pendingAuto && previous && phase(previous)!==phase(batch) && phaseNames[phase(batch)])
    tell(tr(phaseNames[phase(batch)]))
 }catch{
  if(epoch!==batchEpoch)return
  reconnecting=true
  if(write)tell(tr('操作未确认，请核对任务状态后重试。|Request unconfirmed. Check job status before retrying.'))
 }finally{
  if(epoch===batchEpoch){
   sending=false
   drawBatch()
   if(busy()||reconnecting)batchTimer=setTimeout(updateBatch,reconnecting?6000:2500)
  }
 }
}
$('batchStart').onclick=()=>{if(canStart())$('batchDialog').showModal()}
$('batchBack').onclick=()=>$('batchDialog').close()
$('batchForm').onsubmit=e=>{
 e.preventDefault()
 $('batchDialog').close()
 if(canStart())updateBatch('start')
}
$('batchStop').onclick=()=>updateBatch('cancel')
$('batchRefresh').onclick=()=>refresh(true)
function category(r){
 const p=r.reviewIssues || {}
 if(Object.values(p).some(x=>x==='garbled'||x==='invalid'))return 'broken'
 if(p.title)return 'missing'
 if(p.artist)return 'artist'
 if(r.reviewStatus!=='approved')return 'changed'
 return r.cover && r.lyrics && r.album?'ok':'other'
}
function prepare(r){
 r.original=r.reviewOriginal||Object.fromEntries(fields.map(k=>[k,r[k]||'']))
 r.values=Object.fromEntries(fields.map(k=>[k,r[k]||r['predicted'+k[0].toUpperCase()+k.slice(1)]||'']))
 r.manual=new Set()
 r.group=category(r)
 r.file=r.path.split('/').pop()
 r.order=parseInt(r.id.slice(0,4),16)%8
 return r
}
function draw(){
 const count={pending:0,manual:0,approved:0,all:rows.length}
 for(const r of rows)count[r.reviewStatus]++
 $('progress').max=rows.length||1
 $('progress').value=count.approved
 $('done').textContent=count.approved+' / '+rows.length
 $('tabs').replaceChildren()
 for(const [key,title] of Object.entries(tabs)){
  const b=node('button','',tr(title))
  b.append(node('span','',count[key]))
  b.setAttribute('aria-pressed',String(tab===key))
  b.onclick=()=>{if(!locked){tab=key;offset=0;draw()}}
  $('tabs').append(b)
 }
 const q=$('query').value.trim().toLowerCase(), kind=$('filter').value
 visible=rows.filter(r=>(tab==='all'||tab===r.reviewStatus) && (!kind || r.group===kind ||
  kind==='noLyrics'&&!r.lyrics||kind==='noCover'&&!r.cover) &&
  (!q || [r.path,...Object.values(r.original),...Object.values(r.values)].join(' ').toLowerCase().includes(q)))
 if(offset>=visible.length)offset=Math.floor(Math.max(0,visible.length-1)/limit)*limit
 const part=visible.slice(offset,offset+limit)
 $('list').replaceChildren()
 $('empty').hidden=!!part.length
 $('before').disabled=offset===0
 $('after').disabled=offset+limit>=visible.length
 $('summary').textContent=(part.length?offset+1:0)+'–'+(offset+part.length)+' / '+visible.length+tr(' 首| tracks')
 part.forEach((r,i)=>{
  const b=node('button','line song')
  b.id='row-'+r.id
  const tune=node('span','tune'),info=node('span')
  tune.innerHTML=artwork(r.order)
  info.append(node('strong','',r.title||r.file),node('small','',r.artist||tr('歌手待补录|Artist needed')))
  tune.append(info)
  const mark=tab==='all'?tabs[r.reviewStatus]:labels[r.group]
  b.append(node('span','num',offset+i+1),tune,node('span','issue v'+(r.group==='broken'?1:0)+' '+(r.published?'passed':''),tr(mark)),node('span','duration',mmss(r.duration)))
  b.onclick=()=>{if(!locked){show(r);if(narrow.matches){document.body.classList.add('inspecting');window.scrollTo(0,0)}}}
  $('list').append(b)
 })
 show(part.includes(current)?current:part[0])
}
function stopPreview(){
 const el=$('preview')
 el.pause();el.removeAttribute('src');el.load();el.hidden=true
 if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null}
}
function matrix(r,edit){
 $('fields').replaceChildren()
 for(const k of fields){
  const wrap=node('div','matrix field')
  const name=node('label','',tr(names[k]))
  const input=node('input')
  name.htmlFor=input.id='edit-'+k
  input.value=r.values[k]||''
  input.readOnly=!edit
  input.required=['title','artist'].includes(k)
  input.maxLength=512
  input.placeholder=tr(edit?'手工补录|Enter value':'未填写|Unknown')
  const old=r.original[k]||''
  const src=node('div','source')
  src.append(node('span',old?'':'absent',old||'—'))
  src.title=old
  function update(){
   input.className=r.manual.has(k)?'manual':input.value!==old?'different':''
  }
  input.oninput=()=>{r.values[k]=input.value;r.manual.add(k);update()}
  if(edit&&old){
   const use=node('button','','→')
   use.type='button';use.title=tr('使用原值|Use original')
   use.onclick=()=>{input.value=old;input.oninput()}
   src.append(use)
  }
  update()
  wrap.append(name,src,input)
  $('fields').append(wrap)
 }
}
function show(r){
 stopPreview()
 current=r
 $('inspector').hidden=!r
 $('placeholder').hidden=!!r
 const idx=visible.indexOf(r)
 $('position').textContent=(idx+1)+' / '+visible.length
 $('prev').disabled=idx<1
 $('next').disabled=!r||idx+1>=visible.length
 if(!r)return
 for(const b of $('list').children)b.setAttribute('aria-current',String(b.id==='row-'+r.id))
 $('choices').hidden=true
 $('art').innerHTML=artwork(r.order)
 const edit=!r.published,manual=r.reviewStatus==='manual'
 $('track').textContent=r.title||r.file
 $('artist').textContent=r.artist||tr('待确认歌手|Artist needed')
 $('file').textContent=[r.path,mmss(r.duration),r.kbps+' kbps'].join('  ·  ')
 $('badge').textContent=tr(tabs[r.reviewStatus])+' · '+tr(labels[r.group])
 $('badge').className=r.published?'passed':manual?'returned':'pending'
 text($('confidence'),manual?'请手工补录|Manual input':r.published?'已发布|Published':'核对版本与歌手|Check version')
 $('edition').textContent=[r.cover?tr('有封面|Art'):tr('缺封面|No art'),r.lyrics?tr('有歌词|Lyrics'):tr('缺歌词|No lyrics')].join(' / ')
 $('rematch').hidden=manual||!edit
 $('reject').hidden=manual
 $('approve').hidden=!edit
 text($('approve'),manual?'保存并送审|Submit for review':'确认并入库|Approve')
 text($('reject'),r.published?'撤回并补录|Withdraw':'退回补录|Return')
 $('reason').hidden=!r.reviewReason
 $('reason').textContent=r.reviewReason||''
 text($('tip'),!edit?'修改已通过的歌曲请进入整理页。|Edit published tracks in Studio.':manual?'手填后先送审，复核通过才公开。|Resubmit first. Approval is still required.':'浅绿为候选，浅黄为手改。只有确认后才写入，曲名和歌手必填。|Green marks suggestions, yellow marks manual edits. Confirm title and artist before publishing.')
 matrix(r,edit)
}
const inks = [
  ['#f2e3bd','#ee8859','#86a394','#28695e','#103e3c'],
  ['#f5ccc1','#fff0d6','#ce7a72','#813f51','#462c49'],
  ['#e9d7b6','#ef692e','#d3964f','#a0462a','#5a362a'],
  ['#c1d8e3','#fff4de','#7295ab','#405a78','#1c3448'],
  ['#f3e4bf','#ef9970','#9aafc1','#525583','#36324e'],
  ['#e4e3cb','#fdf3e2','#c6b665','#918139','#424f38'],
  ['#b6dad6','#f8f1d2','#72a9a6','#286575','#1c3b50'],
  ['#d9ceeb','#ffd9a5','#aa91be','#705974','#48374e'],
]
function artwork(id) {
  const [paper,sun,far,near,base] = inks[id]
  const x = [65,31,52,38,64,37,47,61][id]
  const y = 32 + (id % 3) * 7
  const radius = 17 + (id % 4) * 3
  const hills = [
    'M0 51 17 42 27 47 38 40 56 50 76 43 100 51V100H0Z',
    'M0 31Q43 69 100 44V100H0Z',
    'M0 67 31 43 46 54 66 33 100 50V100H0Z',
    'M0 51Q22 24 52 50T100 56V100H0Z',
  ]
  const water = Array.from({length: 13}, (_, n) => {
    const start = (n * 31 + id * 5) % 82
    return '<path d="M' + start + ' ' + (66 + n * 2.3) + 'h' + (5 + n * 1.6) + '"/>'
  }).join('')
  return `<svg viewBox="0 0 100 100" aria-hidden="true">
    <path fill="${paper}" d="M0 0H100V100H0Z"/>
    <circle cx="${x}" cy="${y}" r="${radius}" fill="${sun}"/>
    <path fill="${far}" d="${hills[id % 4]}"/>
    <path fill="${near}" d="M0 ${51+id}Q38 ${53+id*2} 58 55T100 ${32+id*3}V100H0Z"/>
    <path fill="${base}" d="M0 62H100V100H0Z"/>
    <path fill="${far}" opacity=".48" d="M0 62H100V72Q49 63 0 83Z"/>
    <g stroke="${paper}" stroke-width=".58" opacity=".66">${water}</g>
    <path fill="none" stroke="${base}" d="M14 22q4-2 7 2 3-4 7-4m-6-5q3-1 5 2 2-3 5-3"/>
  </svg>`
}
function step(delta){
 if(locked)return
 const n=visible.indexOf(current)+delta
 if(!visible[n])return
 if(n<offset||n>=offset+limit){offset=Math.floor(n/limit)*limit;draw()}
 show(visible[n]);$('row-'+current.id)?.scrollIntoView({block:'nearest'})
}
async function refresh(manual=false,afterSave=false){
 if(locked||reading)return
 if(manual && changed() && !window.confirm(tr('刷新会丢弃版本已变更曲目的未保存输入，继续吗？|Refreshing discards unsaved edits for tracks whose version has changed. Continue?')))return
 const editing=()=>!manual && !afterSave && snapshot.tracks &&
  (busy()||changed()||$('dialog').open||$('batchDialog').open)
 if(editing())return
 clearTimeout(nextTimer)
 nextTimer=undefined
 reading=true
 $('reset').disabled=true
 $('waiting').setAttribute('aria-busy','true')
 text($('waiting').firstElementChild,'正在读取曲目和审核记录，大型曲库可能需要一些时间。|Loading tracks and reviews. Large libraries may take a moment.')
 const overview=document.querySelector('.intro p')
 drawBatch()
 try{
  const result=await api('')
  if(result.indexing && !result.tracks.length){
   text(overview,'扫描曲库中，页面将自动刷新…|Scanning library…')
   nextTimer=setTimeout(refresh,6000);return
  }
  if(editing()){
   text(overview,'曲库已更新。请在完成编辑后刷新列表。|Library updated. Refresh after editing.')
   return
  }
  snapshot=result
  const dirty=new Map(rows.filter(r=>r.manual.size||r.picked).map(r=>[r.reviewVersion,r]))
  rows=result.tracks.map(r=>dirty.get(r.reviewVersion)||prepare(r))
  current=rows.find(r=>r.id===current?.id)
  $('waiting').hidden=true
  document.querySelector('.work').hidden=false
  overview.textContent=tr('未通过审核的歌曲不会发布。|Unapproved tracks stay private. ')+
   (result.inplace?tr('确认后直接写回原文件。|Approved edits update originals.'):tr('已启用副本模式。|Copy mode enabled.'))+
   (result.indexing||result.dedupPending?tr(' 扫描中…| Scanning…'):'')
  draw()
  if(result.indexing||result.dedupPending)nextTimer=setTimeout(refresh,9000)
 }catch{
  const failure='未能读取曲库，请点「刷新」重试。|Could not load the library. Select Refresh to retry.'
  text(overview,failure)
  text($('waiting').firstElementChild,failure)
  tell(tr(failure))
 }finally{
  $('waiting').setAttribute('aria-busy',String(!!nextTimer&&!snapshot.tracks))
  reading=false
  $('reset').disabled=false
  drawBatch()
 }
}
$('listenSample').onclick=async()=>{
 const r=current
 if(!r)return
 try{
  stopPreview()
  const wav=await api('/'+r.id+'/preview',null,true)
  if(r!==current)return
  blobURL=URL.createObjectURL(wav)
  $('preview').src=blobURL;$('preview').hidden=false
  await $('preview').play()
 }catch(e){if(r===current)tell(e.message)}
}
$('rematch').onclick=async()=>{
 const r=current
 if(!r||r.reviewStatus!=='pending')return
 $('rematch').disabled=true
 try{
  const {candidates}=await api('/'+r.id+'/candidates',{title:r.values.title,artist:r.values.artist})
  if(r!==current)return
  $('choices').hidden=true
  if(!candidates?.length){tell(tr('没有可信候选，请手工补录。|No candidates. Please enter the details manually.'));return}
  const pick=$('choices')
  pick.replaceChildren(new Option(tr('选择候选，仅填入表格|Select a suggestion to preview'),''))
  candidates.forEach((x,i)=>pick.add(new Option([x.title,x.artist,x.album,x.year,x.duration?mmss(x.duration):'',x.source].filter(Boolean).join(' · '),String(i))))
  pick.onchange=()=>{
   if(r!==current||!pick.value)return
   const x=candidates[Number(pick.value)]
   for(const k of fields)if(!r.manual.has(k)&&x[k])r.values[k]=String(x[k])
   r.picked=true
   matrix(r,true)
  }
  pick.hidden=false;pick.focus()
 }catch(e){tell(e.message)}finally{$('rematch').disabled=false}
}
let decision
function confirmAction(action){
 if(!current||locked||busy()||sending||reading)return
 const r=current
 const reject=action==='reject', manual=action==='resubmit'
 const edits={}
 if(!reject)for(const k of fields){
  const val=String(r.values[k]||'').trim()
  if(val && (val!==r.original[k]||manual&&['artist','title'].includes(k)))edits[k]=val
 }
 decision={r,action,edits}
 text($('dialog-title'),reject?'退回手工补录|Return for manual entry':manual?'保存补录信息|Save for review':'确认发布这首歌？|Publish this track?')
 $('dialog-description').textContent=(r.values.title||r.file)+'  ·  '+tr(reject?'撤回播放展示，保留源文件。|Hide the track and keep its source file.':manual?'只保存草稿，等待审核。|Save a draft without publishing.':snapshot.inplace?'核验后将直接更新原文件的标签。|Update original tags after verification.':'将保存整理后的副本。|Save a tagged copy.')
 $('reason-box').hidden=!reject
 $('reason-input').required=reject
 $('reason-input').value=''
 text($('commit'),reject?'确认退回|Return':manual?'提交审核|Resubmit':'确认发布|Publish')
 $('dialog').showModal()
}
$('review').onsubmit=e=>{e.preventDefault();confirmAction(current.reviewStatus==='manual'?'resubmit':'approve')}
$('reject').onclick=()=>confirmAction('reject')
$('cancel').onclick=()=>$('dialog').close()
$('confirm').onsubmit=async e=>{
 e.preventDefault()
 const {r,action,edits}=decision
 if(locked||r!==current)return
 const reason=$('reason-input').value.trim()
 if(action==='reject'&&!reason){$('reason-input').focus();return}
 const next=visible[visible.indexOf(r)+1]
 locked=true;$('commit').disabled=true
 try{
  await api('/'+r.id+'/review',{action,version:r.reviewVersion,fields:edits,reason,inplace:snapshot.inplace})
  $('dialog').close()
  tell(tr(action==='approve'?'审核已保存，播放库将在扫描后更新。|Approved. Playback updates after the next scan.':action==='resubmit'?'已移回待审列表。|Returned to pending.':'已退回手工补录。|Returned to manual entry.'))
  current=next;locked=false
  await refresh(false,true)
  if(!current)document.body.classList.remove('inspecting')
 }catch(e){$('dialog').close();tell(e.message)}finally{locked=false;$('commit').disabled=false}
}
$('filter').replaceChildren()
for(const [k,label] of Object.entries({'':'全部问题|All issues',...labels,noLyrics:'缺歌词|Missing lyrics',noCover:'缺封面|Missing art'})){
 $('filter').add(new Option(tr(label),k))
}
$('lang').onclick=()=>{localStorage.setItem('locale',en?'zh-Hans':'en');location.reload()}
$('dismiss').onclick=()=>$('toast').hidden=true
$('back').onclick=()=>{document.body.classList.remove('inspecting');$('row-'+current?.id)?.focus()}
$('query').oninput=$('filter').onchange=()=>{offset=0;draw()}
$('reset').onclick=()=>{refresh(true);updateBatch()}
$('clear').onclick=()=>{tab='all';$('query').value=$('filter').value='';offset=0;draw()}
$('before').onclick=()=>{offset=Math.max(0,offset-limit);draw()}
$('after').onclick=()=>{offset+=limit;draw()}
$('prev').onclick=()=>step(-1);$('next').onclick=()=>step(1)
if(en){
 document.documentElement.lang='en'
 document.title='Track review · Xibao Music'
 $('brand').textContent='Xibao Music'
 for(const [key,value] of Object.entries({lang:'中文',adminLabel:'Admin',listen:'Player',studio:'Studio',accounts:'Accounts',back:'List',reset:'Refresh',listenSample:'Preview audio',rematch:'Find matches',clear:'View all',cancel:'Cancel',placeholder:'Select a track',destination:'Candidate · editable',column:'Issue'}))$(key).textContent=value
 $('query').placeholder='Search titles, artists or files'
 document.querySelector('h1').textContent='Track review'
 document.querySelector('#detail h2').textContent='Details'
 document.querySelector('.progress p').firstChild.textContent='Published '
 document.querySelector('.intro p').textContent='Loading…'
 $('empty').querySelector('strong').textContent='No matching tracks'
 $('progress').setAttribute('aria-label','Published tracks')
 $('query').setAttribute('aria-label','Search tracks')
 $('filter').setAttribute('aria-label','Filter issues')
 $('batchName').textContent='Automatic matching'
 $('batchRefresh').textContent='Refresh list'
 $('batchStart').textContent='Identify pending tracks'
 $('batchStop').textContent='Cancel job'
 $('batchQuestion').textContent='Identify pending tracks?'
 $('batchPolicy').textContent='This checks pending tracks across the entire library, regardless of your filters. Only clear credits, audio fingerprints or unique matches qualify. Garbled tags and tracks returned for manual entry are skipped.'
 $('batchWarning').textContent='Verified high-confidence results are written to original files and published. The job then looks for missing tags, artwork and lyrics. Online searches send relevant metadata. Cancelling does not undo completed writes.'
 $('batchCommit').textContent='Update originals'
 $('batchBack').textContent='Go back'
 document.querySelector('.head span:nth-child(2)').textContent='Track / Artist'
 document.querySelector('.head span:last-child').textContent='Time'
 document.querySelector('.heading span:first-child').textContent='Field'
 document.querySelector('.heading span:nth-child(2)').textContent='Original'
 $('reason-box').firstChild.textContent='Reason'
}
$('inspector').hidden=true
updateBatch()
refresh()
