// SPDX-License-Identifier: GPL-3.0-only
import {icon as I} from './icons.js'
import {sceneArt} from './scenes.js?v=113'
import {createDeck} from './deck.js?v=115'
import {mount} from './studio.js?v=117'
import {accounts,validPassword} from './accounts-ui.js?v=119'

const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)]
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const enc=encodeURIComponent
const iconBtn=(ico,title,action)=>`<button class="i-btn" data-act="${action}" aria-label="${title}" title="${title}">${I(ico,18)}</button>`
const brandName='曦宝 Music · Xibao Music'
const brand=`<svg width="36" height="36" viewBox="0 0 38 38" fill="none" aria-hidden="true"><g stroke="currentColor" stroke-width="3.6" stroke-linecap="round"><path d="M4 20a15 15 0 1130 0M9 20a10 10 0 1120 0M14 20a5 5 0 1110 0M6 26h26M12 32h14"/></g></svg><span>曦宝 Music<small lang="en">Xibao Music</small></span>`
all('.logo').forEach(n=>n.innerHTML=brand)
$('#posterArt').innerHTML=sceneArt('daily')
for(const [s,n] of Object.entries({'#menu':'Menu','#back':'ChevronLeft','#forward':'ChevronRight','.finder span':'Search'}))$(s).innerHTML=I(n)
const shell=$('#shell'), screen=$('#screen'),auth=$('#auth'), sheet=$('#sheet'), input=$('#query')
const scenes={red:'经典红歌',military:'军旅歌曲',running:'跑步健身',classic:'经典老歌',pop:'流行精选',era70:'70 年代',era80:'80 年代',era90:'90 年代',era00:'00 年代',era10:'10 年代',era20:'20 年代',youth:'青春校园',instrumental:'轻音乐 / 纯音乐',soundtrack:'影视原声',acg:'ACG / 游戏原声',anime:'动漫歌曲',folk:'民乐 / 古风',folkpop:'民谣',rock:'摇滚',rap:'说唱 / 嘻哈',jazz:'爵士 / 蓝调',opera:'戏曲 / 戏腔',hokkien:'闽南语',kids:'儿歌童谣',dance:'电子 / DJ',car:'车载音乐',synced:'同步歌词',recent:'新歌 / 新入库',short:'短曲',featured:'封面与歌词',daily:'日常听歌',love:'情歌',sad:'伤感 / 失恋',farewell:'离别 / 送别',homesick:'思乡 / 乡愁',family:'亲情 / 父母',friendship:'友情 / 兄弟',inspirational:'励志 / 奋斗',memory:'怀旧 / 回忆',festival:'节日 / 喜庆',square:'广场舞',sleep:'助眠 / 放松',study:'学习 / 专注',hktw:'港台金曲',taiwan:'台湾金曲',mainland:'内地流行',post90:'90 后回忆',network:'网络歌手',duet:'合唱 / 对唱'}
const homeSceneOrder=['classic','era90','era80','era00','era10','pop','hktw','taiwan','mainland','post90','network','love','sad','memory','inspirational','friendship','family','homesick','farewell','youth','rock','folkpop','rap','jazz','folk','opera','anime','acg','instrumental','soundtrack','hokkien','kids','dance','square','car','running','sleep','study','festival','red','military']
const topicScene={'经典红歌':'red','军歌':'military','军旅歌曲':'military','跑步音乐':'running'}
let sceneCounts={}
let matchTimer=0
const titles={songs:'全部歌曲',explore:'分类浏览',artists:'歌手',artist:'歌手',albums:'专辑',video:'MV 视频',likes:'我喜欢',recent:'最近播放',studio:'曲库管理'}
const dims={source:'曲库目录',version:'版本',lang:'语种',decade:'标注年代',genre:'风格',tag:'标签',filter:'歌词'}
const navs={songs:'Music4',explore:'LayoutGrid',artists:'Mic2',albums:'Disc3',video:'TvMinimalPlay',likes:'Heart',recent:'History',studio:'Settings2'}
const labels={synced:'同步歌词',static:'静态歌词',none:'暂无歌词',review:'未确认'}
const roles={个人:'歌手',团体:'团体',作曲:'作曲',演奏:'演奏'}
const lang={zh:'中文',cmn:'普通话',yue:'粤语',ja:'日语',ko:'韩语',en:'英语',zxx:'无语言内容',fr:'法语',de:'德语',es:'西班牙语'}
let account,deck,dispose,session=0,renderNo=0,searchTimer,toastTimer,mode='login',page='',qs,active='',mine={},playing=false,last='',now='',tracks=[],facets={},visible=[],pageSize=60,total=0
const cacheScroll=new Map()
// A small in-memory cache belongs only to the active login. A pending read
// and a freshly rendered page can share work, never across account changes.
const catalogCache=new Map(),catalogRequests=new Map()
function clearCatalog(){
 catalogCache.clear()
 catalogRequests.clear()
}
function cachedCatalog(path){
 const entry=catalogCache.get(path)
 return entry&&entry.until>performance.now()?entry.data:null
}
function catalogData(path,ttl=12000){
 const item=cachedCatalog(path)
 if(item)return Promise.resolve(item)
 if(catalogRequests.has(path))return catalogRequests.get(path)
 const promise=api(path).then(data=>{
  if(catalogRequests.get(path)===promise){
   catalogCache.delete(path)
   catalogCache.set(path,{data,until:performance.now()+ttl})
   if(catalogCache.size>12)catalogCache.delete(catalogCache.keys().next().value)
  }
  return data
 }).finally(()=>{
  if(catalogRequests.get(path)===promise)catalogRequests.delete(path)
 })
 catalogRequests.set(path,promise)
 return promise
}
let queuePage=1,queuePages=1,queuePlan=null
function pageNumber(){
 const value=Number(qs.get('p'))
 return Number.isSafeInteger(value)&&value>0?value:1
}
// Page personal lists by their ordered IDs. Never request an unfiltered queue for an empty list.
async function fetchPage(plan,number){
 const p=new URLSearchParams(plan.query)
 const ids=plan.ids?.slice((number-1)*pageSize,number*pageSize)
 if(ids&&!ids.length)return {tracks:[],total:plan.ids.length,has_more:false}
 if(ids)p.set('ids',ids.join(','))
 p.set('page',ids?'1':String(number));p.set('limit',String(pageSize))
 const path='/api/queue?'+p
 const shared=!ids&&!p.has('favorite')&&!p.has('q')&&!p.has('id')
 const data=await (shared?catalogData(path):api(path))
 // The player enriches its current track. Do not let those changes, or an
 // old favorite flag, leak back to a subsequent view of the same page.
 const result=shared?{...data,tracks:data.tracks.map(t=>({...t,favorite:isFavorite(t)}))}:data
 if(ids){
  result.total=plan.ids.length
  result.has_more=number*pageSize<result.total
 }
 if(plan.mix)result.tracks=variety(result.tracks)
 return result
}
function playPage(index=0,shuffle=false){
 if(!tracks.length)return
 if(enjoy.on)enjoyStop()
 const plan=queuePlan
 const pages=[]
 if(plan){
  for(let i=queuePage+1;i<=queuePages;i++)pages.push(i)
  if(shuffle){
   for(let i=1;i<queuePage;i++)pages.push(i)
   for(let i=pages.length-1;i>0;i--){
    const j=Math.floor(Math.random()*(i+1))
    ;[pages[i],pages[j]]=[pages[j],pages[i]]
   }
  }
 }
 deck.play(tracks,index,shuffle,pages.length?{...plan,pages}:null)
}
function songPager(){
 if(queuePages<2)return ''
 return `<div class="pages song-pages">
 <button class="sub-btn" data-act="prev" ${queuePage<=1?'disabled':''}>上一页</button>
 <form id="songPage"><input aria-label="跳转页码" type="number" min="1" max="${queuePages}" required value="${queuePage}"> / ${queuePages} <button class="link">跳转</button></form>
 <button class="sub-btn" data-act="morePage" ${queuePage>=queuePages?'disabled':''}>下一页</button></div>`
}
const bus='BroadcastChannel' in window?new BroadcastChannel('sr-library-065'):null
bus?.addEventListener('message',()=>{if(account)reset('账号状态已变更，请重新登录')})
function toast(text){
 const node=$('#snack');node.textContent=text;node.hidden=false
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>node.hidden=true,3000)
}
// 全站氛围背景：跟随当前封面走。外观中心：6 套主题 + 5 种强调色 + 氛围光开关，全部本地持久化。
const themes=[['night','炭黑'],['warm','暖夜'],['mist','雾蓝'],['forest','松绿'],['plum','绛紫'],['rose','玫夜']]
const themeSwatch={night:['#0e0f13','#a5edcb'],warm:['#15100f','#ffc794'],mist:['#0b1016','#a6d9e8'],forest:['#0c120f','#9fe0b8'],plum:['#120e16','#d3b3ff'],rose:['#150f12','#ffb1c8']}
const accents=[['auto','随主题'],['mint','薄荷'],['amber','暖橙'],['sky','天蓝'],['violet','薰紫'],['rose','玫粉']]
const accentVars={mint:['#a5edcb','#233c34'],amber:['#ffc794','#3f2a1e'],sky:['#9fd8ff','#1c3140'],violet:['#c9b3ff','#2c2348'],rose:['#ffadc6','#43242f']}
const stored=(k,d)=>{try{return localStorage.getItem(k)??d}catch(e){return d}}
const save=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}
let ambientOn=stored('sr-ambient','1')!=='0'
function paintThemePanel(){
 const p=$('#themePanel');if(!p)return
 const cur=document.documentElement.dataset.theme||'night'
 const ac=stored('sr-accent','auto')
 p.querySelectorAll('[data-theme]').forEach(b=>b.classList.toggle('on',b.dataset.theme===cur))
 p.querySelectorAll('[data-accent]').forEach(b=>b.classList.toggle('on',b.dataset.accent===ac))
 const t=$('#ambToggle');if(t)t.checked=ambientOn
}
function applyAccent(name){
 const root=document.documentElement
 if(!name||name==='auto'||!accentVars[name]){
  root.style.removeProperty('--mint');root.style.removeProperty('--tint')
 }else{
  const [m,t]=accentVars[name]
  root.style.setProperty('--mint',m);root.style.setProperty('--tint',t)
 }
 save('sr-accent',name||'auto');paintThemePanel()
}
function applyTheme(name){
 const ok=themes.some(t=>t[0]===name)?name:'night'
 document.documentElement.dataset.theme=ok
 save('sr-theme',ok)
 applyAccent(stored('sr-accent','auto'))
 const b=$('#themeBtn')
 if(b)b.title='外观中心 · '+(themes.find(t=>t[0]===ok)?.[1]||ok)
}
function toggleAmbient(on){
 ambientOn=!!on;save('sr-ambient',ambientOn?'1':'0');paintThemePanel()
 const g=$('#ambGlow')
 if(!ambientOn){g?.classList.remove('on');return}
 if(now){const t=tracks.find(x=>x.id===now);if(t?.cover)ambient(now)}
}
function openThemePanel(anchor){
 let p=$('#themePanel')
 if(p){p.hidden=!p.hidden;return}
 p=document.createElement('div');p.id='themePanel';p.className='tp-pop';p.setAttribute('role','dialog');p.setAttribute('aria-label','外观设置')
 p.innerHTML=`<div class="tp-title">主题</div>
  <div class="tp-row">${themes.map(([k,n])=>`<button type="button" data-theme="${k}" title="${n}"><i style="background:linear-gradient(135deg,${themeSwatch[k][0]} 55%,${themeSwatch[k][1]}"></i><span>${n}</span></button>`).join('')}</div>
  <div class="tp-title">强调色</div>
  <div class="tp-row tp-acc">${accents.map(([k,n])=>`<button type="button" data-accent="${k}" title="${n}"><i class="${k==='auto'?'tp-auto':''}" style="${accentVars[k]?`background:${accentVars[k][0]}`:''}"></i><span>${n}</span></button>`).join('')}</div>
  <label class="tp-switch"><input type="checkbox" id="ambToggle"><span>封面氛围光（播放时背景跟随封面）</span></label>`
 document.body.appendChild(p)
 const r=anchor.getBoundingClientRect()
 p.style.top=Math.min(r.bottom+8,window.innerHeight-320)+'px'
 p.style.right=Math.max(16,window.innerWidth-r.right)+'px'
 p.addEventListener('click',e=>e.stopPropagation())
 p.querySelectorAll('[data-theme]').forEach(b=>b.onclick=()=>{applyTheme(b.dataset.theme);toast('主题：'+(themes.find(t=>t[0]===b.dataset.theme)?.[1]||''))})
 p.querySelectorAll('[data-accent]').forEach(b=>b.onclick=()=>{applyAccent(b.dataset.accent);toast('强调色：'+(accents.find(a=>a[0]===b.dataset.accent)?.[1]||''))})
 $('#ambToggle').onchange=e=>toggleAmbient(e.target.checked)
 paintThemePanel()
 setTimeout(()=>document.addEventListener('mousedown',function close(ev){
  if(!p.hidden&&!p.contains(ev.target)&&ev.target!==anchor&&!anchor.contains(ev.target)){p.hidden=true}
 }),0)
}
function ambient(id,tone){
 let g=$('#ambGlow')
 if(!ambientOn){if(g)g.classList.remove('on');return}
 if(!g&&!id)return
 if(!g){
  g=document.createElement('div');g.id='ambGlow';g.setAttribute('aria-hidden','true')
  document.body.prepend(g)
 }
 if(tone!=null)document.documentElement.style.setProperty('--amb-tone',String(tone))
 if(!id){g.classList.remove('on');g.style.backgroundImage='none';return}
 g.style.backgroundImage=`url("/api/cover/${enc(id)}")`
 g.classList.add('on')
}
// 随享模式：对应 Fung-song Plus 的 Daily Enjoy —— 后端 /api/enjoy 出队列，前端只负责续杯。
let enjoy={on:false,loading:false,left:0,history:[],last:''}
const enjoySeed=()=>{const d=new Date();return d.toISOString().slice(0,10)+'-'+Math.floor(d.getTime()/1800000)}
async function enjoyFetch(count){
 const p=new URLSearchParams({count:String(count||36),seed:enjoySeed(),exclude:enjoy.history.slice(-120).join(',')})
 if(qs.get('genre'))p.set('genre',qs.get('genre'))
 const d=await api('/api/enjoy?'+p)
 return d.items||[]
}
function enjoyPaint(){
 const box=$('#enjoyCard')
 $('#enjoyBtn')?.classList.toggle('on',enjoy.on)
 if(!box)return
 box.classList.toggle('on',enjoy.on)
 const st=box.querySelector('p'),bt=box.querySelector('[data-act=enjoyStart]'),off=box.querySelector('[data-act=enjoyOff]')
 if(st)st.textContent=enjoy.on?`随享中 · 队列里还有 ${Math.max(enjoy.left,0)} 首，播完自动续`:'从本地曲库里按封面、时长、同步歌词打分挑歌，不用挑也能一直连着听。'
 if(bt)bt.textContent=enjoy.on?'换一批好歌':'开启随享模式'
 if(off)off.hidden=!enjoy.on
}
async function enjoyStart(fresh){
 if(enjoy.loading)return
 enjoy.loading=true
 try{
  const items=await enjoyFetch(36)
  if(!items.length){toast('这个筛选条件下没有可随享的歌');return}
  enjoy.on=true;enjoy.left=items.length;enjoy.history=[items[0].id];enjoy.last=items[0].id
  deck.play(items,0)
  toast(fresh?'换了一批 · '+items.length+' 首':'随享模式已开启 · '+items.length+' 首')
  enjoyPaint()
 }catch(e){toast(e.message||'随享队列没取到')}
 finally{enjoy.loading=false}
}
function enjoyStop(){enjoy.on=false;enjoy.left=0;toast('已退出随享模式');enjoyPaint()}
async function enjoyRefill(){
 if(!enjoy.on||enjoy.loading)return
 enjoy.loading=true
 try{
  const items=await enjoyFetch(24)
  const n=deck.extend(items)
  if(n){enjoy.left+=n;enjoyPaint()}
 }catch(e){/* 续杯失败不打断播放，下一首再试 */}
 finally{enjoy.loading=false}
}
async function api(path,body,signal){
 if(path==='/api/feedback')path='/api/review/report'
 const id=session
 // Bound only read-only browsing requests. A stalled response should never
 // hold the navigation or an in-flight catalog cache entry indefinitely.
 const read=!body&&/^\/api\/(?:explore|facets|queue)(?:\?|$)/.test(path)
 const controller=read?new AbortController():null
 const cancel=()=>controller.abort()
 const timeout=read?setTimeout(cancel,12000):null
 if(read)signal?.addEventListener('abort',cancel,{once:true})
 let r,d
 try{
  r=await fetch(path,{cache:'no-store',signal:controller?.signal,headers:{...(account?{'X-Sunrain-User':enc(account.user)}:{}),...(body?{'Content-Type':'application/json'}:{})},...(body?{method:'POST',body:JSON.stringify(body)}:{})})
  d=await r.json().catch(err=>{if(controller?.signal.aborted)throw err;return {}})
 }catch(error){
  if(controller?.signal.aborted&&!signal?.aborted)throw new Error('曲库响应超时，请重新加载。')
  throw error
 }finally{
  clearTimeout(timeout)
  if(read)signal?.removeEventListener('abort',cancel)
 }
 if(id!==session)throw new Error('账号状态已变更')
 if(!r.ok){
  const msg=d.message||d.error||({400:'请检查填写内容',401:'账号或密码有误',403:'当前账号没有此操作权限',404:'未找到这条记录',409:'数据已变化，请刷新后重试',429:'尝试次数过多，请稍后再试'})[r.status]||'曲库暂时不可用'
  if(account&&r.status===401)reset('登录已过期，请重新登录')
  throw Object.assign(new Error(msg),{status:r.status})
 }
 if(body&&(path.startsWith('/api/admin/')||path.startsWith('/api/review/')))clearCatalog()
 return d
}
function switchLogin(newMode){
 mode=newMode
 const signup=mode==='join'
 const password=$('#password'),repeat=$('#confirmPassword')
 password.value=repeat.value=''
 password.autocomplete='current-password'
 if(signup)password.autocomplete='new-password'
 password.placeholder=signup?'设置 6 至 128 位密码':'输入密码'
 password.maxLength=signup?256:320
 $('#confirmPw').hidden=repeat.disabled=!signup
 repeat.required=signup
 $('#signin h1').textContent=signup?'申请听众账号':'登录音乐库'
 $('#loginButton').textContent=signup?'提交申请':'登录'
 $('#apply').textContent=signup?'返回登录':'申请听众账号'
 $('#message').textContent=signup?'管理员通过申请后，用这里设置的密码登录。':''
}
function reset(msg=''){
 clearCatalog();screen.inert=false
 ++session;++renderNo;clearTimeout(searchTimer);dispose?.();dispose=null;deck?.destroy();deck=null
 clearTimeout(matchTimer);$('#matchBtn')?.remove();$('#themePanel')?.setAttribute('hidden','')
 enjoy={on:false,loading:false,left:0,history:[],last:''};homeCtx={};cacheScroll.clear()
 document.title=brandName;ambient(null)
 all('dialog[open]').forEach(el=>el.close());sheet.replaceChildren();$('#deck').replaceChildren()
 tracks=[];visible=[];mine={};sceneCounts={};facets={};last=now=active='';playing=false;account=null
 screen.replaceChildren();input.value='';shell.hidden=true;auth.hidden=false;$('#password').value=''
 switchLogin('login');$('#message').textContent=msg
}
$('#apply').onclick=()=>switchLogin(mode==='join'?'login':'join')
$('#signin').onsubmit=async e=>{
 e.preventDefault();const button=$('#loginButton');if(button.disabled)return
 button.disabled=$('#apply').disabled=true;$('#message').textContent=''
 try{
  const username=$('#username').value.trim()
  if(mode==='join'){
   const password=$('#password').value
   if(!validPassword(password)){
    $('#message').textContent='密码须为 6 至 128 个可打印字符，首尾不留空格。'
    $('#password').focus();return
   }
   if(password!==$('#confirmPassword').value){
    $('#message').textContent='两次输入的密码不一致。'
    $('#confirmPassword').focus();return
   }
   const d=await api('/api/register',{username,password})
   switchLogin('login');$('#message').textContent=d.message||'申请已提交。管理员通过后，请用自己设置的密码登录。';return
  }
  const who=await api('/api/login',{username,password:$('#password').value})
  $('#password').value='';bus?.postMessage('login')
  await enter(who)
 }catch(err){$('#message').textContent=err.message}
 finally{button.disabled=$('#apply').disabled=false}
}
async function enter(who){
 clearCatalog()
 ++session;account=who
 let saved='night'
 try{saved=localStorage.getItem('sr-theme')||'night'}catch(e){}
 applyTheme(saved)
 if(!$('#themeBtn')){
  const btn=document.createElement('button')
  btn.id='themeBtn';btn.className='i-btn';btn.type='button';btn.setAttribute('aria-label','外观设置')
  btn.innerHTML=I('Sun',17)
  btn.title='外观中心'
  btn.onclick=e=>{e.stopPropagation();openThemePanel(btn)}
  $('#userBtn').before(btn)
 }
 if(who.admin&&!$('#matchBtn')){
  const mb=document.createElement('button')
  mb.id='matchBtn';mb.className='enjoy-pill';mb.type='button';mb.title='优先刮削最多 500 首未处理曲目的本地标签、封面和歌词'
  mb.setAttribute('aria-label','本地刮削')
  const idleMatch=()=>{mb.disabled=false;mb.innerHTML=I('AudioLines',16)+'<span>本地刮削</span>'}
  idleMatch()
  const pollMatch=async()=>{
   clearTimeout(matchTimer)
   try{
    const j=await api('/api/admin/automatch/job')
    if(j.running){
     mb.disabled=true
     mb.innerHTML=I('AudioLines',16)+`<span>${j.processed}/${j.total||'?'} · 写入 ${j.applied}</span>`
     matchTimer=setTimeout(pollMatch,1200)
     return
    }
    idleMatch()
    toast(j.message||'本地刮削已完成')
    if(j.applied||j.last?.applied){clearCatalog();if(page!=='studio')render(true)}
   }catch(e){idleMatch();toast(e.message||'刮削进度获取失败')}
  }
  mb.onclick=async()=>{
   if(mb.disabled)return
   mb.disabled=true;mb.innerHTML=I('AudioLines',16)+'<span>正在刮削…</span>'
   try{
    try{await api('/api/admin/automatch/start',{limit:500,mode:'local'})}
    catch(e){if(e.status!==409)throw e}
    pollMatch()
   }catch(e){idleMatch();toast(e.message||'刮削任务启动失败')}
  }
  $('#themeBtn').before(mb)
 }
 if(!$('#enjoyBtn')){
  const pill=document.createElement('button')
  pill.id='enjoyBtn';pill.className='enjoy-pill';pill.type='button';pill.title='随享模式：不用挑歌，连着听'
  pill.innerHTML=I('Sparkles',15)+'<span>随享</span>'
  pill.setAttribute('aria-label','随享模式')
  pill.onclick=()=>enjoyStart(enjoy.on)
  $('#themeBtn').before(pill)
 }
 mine=await api('/api/mine')
 enjoyPaint()
 auth.hidden=true;shell.hidden=false
 $('#userBtn').innerHTML=`<b>${escape(who.user[0].toUpperCase())}</b><span>${escape(who.user)}</span>${I('ChevronDown',15)}`
 deck=createDeck($('#deck'),{api,user:who.user,toast,favorite,isFavorite,detail,fetchPage,prepared,artist:name=>goto('artist',{name}),onChange:(track,on)=>{
   now=track?.id||'';playing=on;mark()
   if(track?.cover)ambient(track.id)
   if(on&&track?.kind==='audio'&&now!==last){
    last=now;mine.recent=[now,...mine.recent.filter(id=>id!==now)].slice(0,200)
    api('/api/mine',{action:'played',id:now}).catch(()=>{})
    if(enjoy.on&&now!==enjoy.last){
     enjoy.last=now;enjoy.history.push(now);enjoy.left=Math.max(0,enjoy.left-1)
     if(enjoy.left<=8)enjoyRefill();else enjoyPaint()
    }
   }
 }})
 const enteringDeck=deck
 await render()
 if(deck===enteringDeck)enteringDeck.restore()
}
function prepared(t){
 if(t.cover)ambient(t.id)
 const i=tracks.findIndex(x=>x.id===t.id)
 if(i<0)return
 Object.assign(tracks[i],t)
 const el=all('#songs .song').find(x=>x.dataset.id===t.id)
 if(!el)return
 el.outerHTML=row(tracks[i],i+(queuePage-1)*pageSize)
 mark()
}
const isFavorite=t=>!!t&&mine.favorites?.includes(t.id)
async function favorite(t){
 if(t.kind!=='audio')return
 const adding=!isFavorite(t)
 mine=await api('/api/mine',{action:'favorite',id:t.id,enabled:adding})
 nav();deck.refresh();mark()
 if(page==='likes')render(true)
 toast(adding?'已加入我喜欢':'已取消喜欢')
}
function mark(){
 all('.song').forEach(el=>{
   const id=el.dataset.id,sel=now===id
   el.classList.toggle('current',sel);el.classList.toggle('playing',sel&&playing)
   const fav=el.querySelector('.fav');if(fav){
    const ok=mine.favorites.includes(id)
    fav.classList.toggle('saved',ok);fav.setAttribute('aria-pressed',String(ok));fav.title=ok?'取消喜欢':'喜欢'
   }
 })
}
const navItem=(k,name=titles[k],hash=k)=>`<a href="#${hash}" class="${(page==='artist'?'artists':page)===k&&(k!=='list'||hash===location.hash.slice(1))?'here':''}">${I(navs[k]||'ListMusic')}<span>${escape(name)}</span>${k==='likes'?'<small>'+mine.favorites.length+'</small>':''}</a>`
function nav(){
 $('#nav').innerHTML=`<h3>音乐库</h3>${['songs','explore','artists','albums','video'].map(k=>navItem(k)).join('')}<h3>我的音乐</h3>${navItem('likes')}${navItem('recent')}
 <h3>我的歌单${iconBtn('Plus','新建歌单','create')}</h3>${mine.lists.map(l=>navItem('list',l.name,'list?id='+l.id)).join('')||'<button class="list-add" data-act="create">'+I('ListPlus',18)+'新建歌单</button>'}`
 $('#sideFoot').innerHTML=account.admin?navItem('studio'):''
 $('#mobileNav').innerHTML=['songs','explore','artists','likes','video',account.admin?'studio':'recent'].map(k=>navItem(k,({songs:'歌曲',explore:'分类',video:'MV',likes:'喜欢',studio:'管理',recent:'最近'})[k])).join('')
}
function toggleSide(open){shell.classList.toggle('open-side',open);$('#veil').hidden=!open}
$('#menu').onclick=()=>toggleSide(true);$('#veil').onclick=()=>toggleSide(false)
$('#side').onclick=e=>{if(e.target.closest('a,button'))toggleSide(false);if(e.target.closest('[data-act=create]'))listAdd()}
$('#back').onclick=()=>history.back();$('#forward').onclick=()=>history.forward()
function goto(k,values={},replace=false){
 const p=new URLSearchParams(values)
 const hash='#'+k+(p.size?'?'+p:'')
 if(hash===location.hash){scrollTo(0,0);return}
 if(active)cacheScroll.set(active,scrollY)
 if(replace)history.replaceState({},'',hash)
 else history.pushState({},'',hash)
 render()
}
function change(k,v){
 const p=new URLSearchParams(qs);p.delete('p')
 if(v==null||v==='')p.delete(k);else p.set(k,v)
 goto(page,p)
}
// Use the same router for navigation links and buttons. Avoid jumping to the #songs element.
shell.addEventListener('click',e=>{
 const link=e.target.closest('a[href^="#"]')
 if(!link||e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey)return
 const [key,params]=link.hash.slice(1).split('?')
 if(!Object.hasOwn(titles,key)&&key!=='list')return
 e.preventDefault()
 goto(key,params||'')
})
window.addEventListener('popstate',()=>{if(account&&active!==location.hash){cacheScroll.set(active,scrollY);render(true)}})
history.scrollRestoration='manual'
input.oninput=()=>{
 clearTimeout(searchTimer)
 searchTimer=setTimeout(()=>{
  const val=input.value.trim()
  const toSongs=page==='explore'||page==='artist'
  const p=new URLSearchParams(toSongs?'':qs)
  p.delete('p')
  if(val)p.set('q',val);else p.delete('q')
  goto(toSongs?'songs':page,p,!toSongs)
 },250)
}
function popup(html,handler,size=''){
 sheet.className=size
 sheet.innerHTML=iconBtn('X','关闭','close')+html
 if(!sheet.open)sheet.showModal()
 sheet.onclick=e=>{
  const target=e.target.closest('[data-act]');const a=target?.dataset.act
  if(a==='close'||(e.target===sheet&&e.clientX<sheet.getBoundingClientRect().left))return sheet.close()
  if(target)Promise.resolve(handler(a,target)).catch(err=>toast(err.message))
 }
}
function signedOut(message=''){
 history.replaceState({},'','#songs')
 bus?.postMessage('logout')
 reset(message)
}
function openAccounts(direct=false){
 if(!account?.admin)return
 sheet.close()
 const user=account.user
 accounts({api,toast,user,direct,onPasswordChanged(){
  signedOut('密码已修改，请使用新密码重新登录。')
  $('#username').value=user
  $('#password').focus()
 }})
}
$('#userBtn').onclick=()=>popup(`<h2>${escape(account.user)}</h2><p>${account.admin?'管理员':'听众'}</p>
 ${account.admin?`<button class="choice" data-act="manage">${I('UserRoundCog')}账号管理</button>
 <button class="choice" data-act="password">${I('LockKeyhole')}修改密码</button>`:''}
 <button class="choice" data-act="exit">${I('LogOut')}退出登录</button>`,async a=>{
 if(a==='manage')openAccounts()
 if(a==='password')openAccounts(true)
 if(a==='exit'){await api('/api/logout',{});signedOut()}
})
function listAdd(t){
 const entries=t?mine.lists.map(l=>`<button class="choice" data-act="${l.id}">${I('ListMusic')}${escape(l.name)} ${l.ids.includes(t.id)?' ✓':''}</button>`).join(''):''
 popup(`<h2>${t?'添加到歌单':'新建歌单'}</h2>${entries}<form id="nameList"><input placeholder="输入新歌单名称" maxlength="48" required><button class="main-btn">${t?'创建并添加':'创建'}</button></form>`,
 a=>updateList('add',t,+a))
 $('#nameList').onsubmit=e=>{e.preventDefault();updateList('new',t,null,$('#nameList input').value.trim()).catch(err=>toast(err.message))}
}
async function updateList(action,t,list,name){
 mine=await api('/api/mine',{action,id:t?.id,list,name})
 sheet.close();nav()
 if(page==='list')render(true)
 toast(action==='remove'?'已从歌单移除':t?'已加入歌单':'歌单已创建')
}
const duration=n=>[...(n>=3600?[Math.floor(n/3600)]:[]),Math.floor(n/60)%60,Math.floor(n)%60].map((x,i)=>i?String(x).padStart(2,'0'):x).join(':')
const art=(id,alt='')=>`<span class="album-art">${I('Disc3',23)}${id?`<img loading="lazy" decoding="async" src="/api/cover/${enc(id)}" alt="${escape(alt)}">`:''}</span>`
document.addEventListener('error',e=>{if(e.target.matches?.('.album-art img'))e.target.remove()},true)
const versions=t=>t.version_count>1?`<button class="versions" data-act="detail">${t.version_count} ${t.versions_verified?'版':'条同名'}</button>`:''
// Keep the original title and album in the detail view even when the collector
// exported "单曲 - Title" for every track. Never invent album information.
const albumKey=name=>String(name||'').normalize('NFKC').trim().toLowerCase().replace(/^单曲\s*[-–—:]\s*/,'')
// Artist credits can be "A / B", "A、B feat. C", or a long ensemble name.
// Use a short monogram and keep the complete credit next to it.
function artistCore(name){
 let s=String(name||'').normalize('NFKC').trim()
 s=s.split(/\s*(?:&|、|;|；|\/|\+|，|,|\s+(?:feat\.?|ft\.?|with)\s+)/i)[0]||s
 s=s.replace(/[（(][^）)]*[）)]/g,'').trim()
 const stripped=s.replace(/(?:交响乐团|演唱组合|合唱团|演唱组|艺术团|乐团|乐队)$/,'').trim()
 if([...stripped].length>=2)s=stripped
 return s
}
function artistMonogram(name){
 const s=artistCore(name)
 const words=s.split(/\s+/)
 if(words.length>=2&&words.every(w=>/^[A-Za-z0-9.&'-]+$/.test(w)))
  return words.slice(0,2).map(w=>w[0]).join('').toUpperCase()
 return ([...s][0]||'?').toUpperCase()
}
function recordingFormat(t,detail=false){
 const fmt=t.format?.toUpperCase()||''
 const rate=Math.round(Number(t.bitrate_kbps))
 if(!(rate>0&&Number.isFinite(rate)))return fmt
 return `${fmt} ${t.bitrate_estimated?'约 ':''}${rate}${detail?' kbps':'k'}`
}
function lyricBadge(t){
 if(t.instrumental)return `<span class="lyr inst" title="轻音乐/器乐，通常没有人声歌词">${I('Disc3',12)}器乐</span>`
 const s=t.lyric_status
 if(!['synced','static'].includes(s))return ''
 return `<span class="lyr ${s}" aria-label="${labels[s]}" title="${labels[s]}">${s==='synced'?I('AudioLines',13)+'同步':'静态'}</span>`
}
function row(t,i){
 const a=t.kind==='audio',album=t.album&&albumKey(t.album)!==albumKey(t.title)
 const short=t.short_flag?'<span class="short-track" title="时长较短，可能是节选或片段">短曲</span>':''
 const vers=(t.version||[]).filter(v=>v&&v!=='常规版本').map(v=>`<span class="ver" title="演绎版本：${escape(v)}">${escape(v)}</span>`).join('')
 const fmt=a?`<span class="fmt" title="${escape(recordingFormat(t,true))}${t.bitrate_estimated?'（估算）':''}">${escape(recordingFormat(t))}</span>`:`<span class="fmt" title="${t.format==='avi'?'老式 AVI 可能需要兼容播放器':'原格式播放，支持情况取决于设备编码能力'}">${escape((t.format||'视频').toUpperCase())}</span>`
 return `<div class="song" data-id="${t.id}">
 <button data-act="play" class="rowplay" aria-label="播放 ${escape(t.title)}"><small>${String(i+1).padStart(2,'0')}</small>${I('Play',15,true)}<em><i></i><i></i><i></i></em></button>
 <div class="song-info"><button class="thumb" data-act="play" aria-label="播放 ${escape(t.title)}">${art(t.cover?t.id:null)}</button>
 <div><div class="song-name"><button data-act="play" title="${escape(t.title)}">${escape(t.title)}</button>${versions(t)}${vers}${short}</div>
 <div class="byline"><button class="author" title="${escape(t.artist||'')}" data-act="artist">${escape(t.artist||'未知歌手')}</button>${a?lyricBadge(t):''}${fmt}</div></div></div>
 ${!a?`<span class="album-link">${escape(t.source||t.form||'MV')}</span>`:album?`<button class="album-link" title="${escape(t.album)}" data-act="album">${escape(t.album)}</button>`:'<span class="album-link"></span>'}
 <time title="${t.duration?'':'本地标签待读取'}">${t.duration?duration(t.duration):'待解析'}</time>
 <div class="actions">${a?`<button class="i-btn fav" data-act="fav" aria-label="喜欢">${I('Heart',17)}</button>`:''}${iconBtn('Ellipsis','更多操作','more')}</div></div>`
}
const headings=`<div class="song headings"><span>#</span><span>歌曲 / 歌手</span><span>专辑</span><span>时长</span><span></span></div>`
function quickTiles(){
 const items=[['likes','我喜欢的音乐',(mine.favorites||[]).length,'Heart'],['recent','最近播放',(mine.recent||[]).length,'History'],
  ['synced','同步歌词',sceneCounts.synced||0,'AudioLines'],['instrumental','轻音乐 / 器乐',sceneCounts.instrumental||0,'Disc3'],
  ['featured','封面与歌词',sceneCounts.featured||0,'Sparkles'],
  ['short','短曲合集',sceneCounts.short||0,'ListMusic'],['random','随便听听',total,'Shuffle']]
 return '<div class="quick">'+items.filter(it=>it[2]).map(([k,name,n,ico])=>
  `<button class="qcard" data-quick="${k}"><span class="qico">${I(ico,18)}</span><b>${escape(name)}</b><small>${n} 首</small></button>`).join('')+'</div>'
}
function option(t){
 popup(`<div class="brief">${art(t.cover?t.id:null)}<div><strong>${escape(t.title)}</strong><p>${escape(t.artist)}</p></div></div>`+
 [['Play','立即播放','play'],['ListStart','下一首播放','next'],...t.kind==='audio'?[['Heart',isFavorite(t)?'取消喜欢':'我喜欢','fav'],['ListPlus','添加到歌单','list']]:[],
 ['Layers3','歌曲详情与版本','detail'],...page==='list'?[['Trash2','从歌单移除','remove']]:[],
 ...account.admin?[['SquarePen','编辑曲目信息','edit']]:[]].map(([ico,name,a])=>`<button class="choice" data-act="${a}">${I(ico,19)}${name}</button>`).join(''),
 a=>{sheet.close();return act(a,t)})
}
async function detail(t){
 const d=await api('/api/works?'+new URLSearchParams({tab:t.kind,id:t.id}))
 const value=(key,text=t[key])=>text&&t.inferred?.includes(key)?text+'（推断）':text
 const yearText=t.year?(t.year_span?t.year_span+'（标注区间，不是首发年份）':t.year+'（'+(t.year_source||'目录或专辑')+'标注，不是首发年份）'):''
 const items=[['歌手',t.artist+(t.artist_role?'（'+(roles[t.artist_role]||t.artist_role)+'）':'')],['专辑',value('album',t.album&&t.album_source==='folder'?t.album+'（按目录）':t.album)],['作曲',t.composer||t.composer_name],['曲库目录',t.source],['归档主题',t.topic],['版本',t.version?.join('、')],['语种',value('language',lang[t.language]||t.language)],['年份',value('year',yearText)],['风格',value('genre')],['标签',value('tags',t.tags?.join('、'))],['形态',value('form')],['格式',recordingFormat(t,true)],['歌词',t.instrumental?'轻音乐/器乐，通常无人声歌词':labels[t.lyric_status]],['时长提示',t.short_flag?'时长较短，可能是节选或片段。可试听核实。':'']]
 popup(`<div class="brief">${art(t.cover?t.id:null)}<div><strong>${escape(t.title)}</strong><p>${escape(t.artist)}</p></div></div>
 <dl>${items.filter(([,v])=>v).map(([k,v])=>'<dt>'+k+'</dt><dd>'+escape(v)+'</dd>').join('')}</dl>
 <h3>${d.verified?'录音版本':d.tracks.length>1?'同名录音 · 尚未确认同版':'播放录音'}</h3>
 ${d.tracks.map((x,i)=>`<button class="choice" data-act="v${i}">${I('Play',16)}<span>${escape(x.album||x.title)} · ${escape(recordingFormat(x))} · ${duration(x.duration)}</span>${now===x.id?' ✓':''}</button>`).join('')}
 ${account.admin?'<button class="choice" data-act="edit">'+I('SquarePen',18)+'编辑资料</button>':''}`,a=>{
   sheet.close()
   if(a==='edit')return act(a,t)
   const v=d.tracks[+a.slice(1)]
   if(deck.current()?.id===t.id&&v.id!==t.id){deck.replace(v);deck.show()}
   else if(deck.current()?.id===v.id)deck.show()
   else if(tracks.some(x=>x.id===v.id))act('play',v)
   else deck.play([v])
 },'detail')
}
function act(a,t){
 switch(a){
  case 'play':if(deck.current()?.id===t.id){if(!playing)deck.toggle();deck.show()}else playPage(tracks.findIndex(x=>x.id===t.id));break
  case 'fav':return favorite(t)
  case 'next':deck.next(t);break
  case 'artist':goto(t.kind==='video'?'video':'artist',t.kind==='video'?{artist:t.artist}:{name:t.artist});break
  case 'album':goto(t.kind==='video'?'video':'songs',{album:t.album});break
  case 'topic':change('scene',topicScene[t.topic]);break
  case 'detail':return detail(t)
  case 'more':option(t);break
  case 'list':listAdd(t);break
  case 'remove':return updateList('remove',t,+qs.get('id'))
  case 'edit':goto('studio',{edit:t.id});break
 }
}
// Keep original directory identifiers in URLs. Format the numeric prefix only for display.
const sourceLabel=it=>String(it.label||it.value).replace(/^\d+\s+/,'')
const sourceItems=items=>(items||[]).filter(it=>it.value&&it.value!=='__unknown__'&&it.count>0)
 .sort((a,b)=>a.value.localeCompare(b.value,'zh-CN',{numeric:true}))
function sourceShelf(items){
 const sources=sourceItems(items)
 if(!sources.length)return ''
 return `<section class="shelf source-shelf"><div class="shelfhead"><h2>曲库目录</h2><small class="faint">${sources.length} 类</small></div>
 <div class="source-grid">${sources.map(it=>{
  const num=it.value.match(/^\d+(?=\s)/)?.[0]
  return `<button data-axis="source" data-value="${escape(it.value)}" title="${escape(it.value)} · ${it.count} 首">
   <span style="--tone:${hue(it.value)}">${num||I('Music4',16)}</span><b>${escape(sourceLabel(it))}</b><small>${it.count} 首</small></button>`
 }).join('')}</div></section>`
}
const mvLanguages={'':'全部',zh:'中文',en:'英文',other:'其他语种',unknown:'待确认'}
function mvLanguageBar(){
 if(page!=='video')return ''
 const current=qs.get('mv_lang')||'',counts={...facets.mv_counts}
 if(facets.mv_counts)counts['']=['zh','en','other','unknown'].reduce((sum,k)=>sum+Number(counts[k]||0),0)
 return `<div class="mv-languages" role="group" aria-label="按 MV 语种筛选" title="优先使用语种标签和同名同歌手的歌曲，缺失时按标题文字分组，仅用于浏览">${Object.entries(mvLanguages).filter(([code])=>!code||current===code||counts[code]!==0).map(([code,name])=>
  `<button data-mv-lang="${code}" aria-pressed="${current===code}">${name}${counts[code]!=null?`<small>${Number(counts[code]).toLocaleString('zh-CN')}</small>`:''}</button>`
 ).join('')}</div>`
}
function sourceBar(){
 const sources=sourceItems(facets.source),selected=qs.getAll('source')
 if(!['songs','video'].includes(page)||!sources.length)return ''
 return `<nav class="source-bar" aria-label="按曲库目录筛选">
 ${page==='video'?'':'<a href="#explore">'+I('LayoutGrid',16)+'分类浏览</a>'}
 <div><button data-source="" aria-pressed="${!selected.length}">全部目录</button>${sources.map(it=>
  `<button data-source="${escape(it.value)}" title="${escape(it.value)} · ${it.count} ${page==='video'?'个视频':'首'}" aria-pressed="${selected.includes(it.value)}">${escape(sourceLabel(it))}<small>${it.count}</small></button>`
 ).join('')}</div></nav>`
}
function filters(){
 const p=new URLSearchParams(qs)
 p.delete('p')
 let generation=0,matched=total,timer,request
 const token=Symbol()
 sheet.filterToken=token
 const original={...facets}
 const options={...facets}
 const canCount=!['recent','list'].includes(page)
 const showing=()=>sheet.filterToken===token&&sheet.open&&sheet.matches('.filters')
 function scheduleCount(){
   const id=++generation
   clearTimeout(timer)
   request?.abort()
   if(!canCount)return
   timer=setTimeout(()=>{if(showing())recount(id).catch(e=>{
    if(id===generation&&showing()&&e.name!=='AbortError')toast(e.message)
   })},180)
 }
 sheet.addEventListener('close',()=>{clearTimeout(timer);request?.abort()},{once:true})
 async function recount(id){
   const query=new URLSearchParams(p)
   query.delete('id')
   if(page==='likes')query.set('favorite','1')
   request=new AbortController()
   const d=await api('/api/facets?'+query,undefined,request.signal)
   if(generation!==id||!showing())return
   matched=d.total
   for(const k in dims){
    const values=d.facets[k]||[]
    const present=new Set(values.map(v=>v.value))
    options[k]=[...values,...(original[k]||[]).filter(v=>!present.has(v.value)).map(v=>({...v,count:0}))]
   }
   draw()
 }
 function draw(){
  const omitted=[]
  const top=sheet.open?sheet.scrollTop:0
  const focus=sheet.contains(document.activeElement)?document.activeElement.dataset:null
  const rows=Object.entries(dims).map(([k,label])=>{
   const selected=p.getAll(k)
   const list=k==='source'?sourceItems(options[k]):[...(options[k]||[])].filter(x=>x.count>0||selected.includes(x.value))
   for(const v of selected)if(!list.some(x=>x.value===v))list.push({value:v,label:v,count:0})
   if(!selected.length&&!list.some(x=>x.value!=='__unknown__')){
    omitted.push(label);return ''
   }
   return `<div class="dim"><h3>${label}</h3><button class="tag ${selected.length?'':'chosen'}" data-act="${k}">不限</button>
   ${list.map(v=>`<button class="tag ${selected.includes(v.value)?'chosen':''}" aria-pressed="${selected.includes(v.value)}" data-act="${k}" data-value="${escape(v.value)}">${escape(v.label)} <small>${v.count}</small></button>`).join('')}</div>`
  }).join('')
  const hint=options.lang?.some(v=>v.value==='zh')?'「中文」未区分普通话、粤语等。':''
  const status=omitted.length?`当前范围暂无可用的${omitted.join('、')}信息。`:''
  const apply=canCount&&Number.isInteger(matched)?`查看 ${matched} 首`:'应用筛选'
  popup(`<h2>筛选歌曲</h2><p class="filter-hint">${hint}自动推断的字段会在歌曲详情中标注。${status}</p>${rows}<div class="filter-actions"><button class="link" data-act="reset">全部清除</button><button class="main-btn" data-act="ok">${apply}</button></div>`,(a,b)=>{
   if(a==='ok'){sheet.close();goto(page,p);return}
   if(a==='reset')for(const k of Object.keys(dims))p.delete(k)
   if(a!=='reset'){
    const v=b.dataset.value
    if(!v)p.delete(a)
    else if(p.getAll(a).includes(v))p.delete(a,v)
    else p.append(a,v)
   }
   matched=null;draw();scheduleCount()
  },'filters')
  if(focus?.act)Array.from(sheet.querySelectorAll('button')).find(b=>b.dataset.act===focus.act&&b.dataset.value===focus.value)?.focus({preventScroll:true})
  sheet.scrollTop=top
 }
 draw()
 if(canCount&&(page==='likes'||p.size))scheduleCount()
}
function scenesRow(keys){
 if(!keys.length)return ''
 return `<div class="scenes" style="--cards:${keys.length}">`+keys.map(key=>`<button class="scene ${qs.get('scene')===key?'selected':''}" aria-pressed="${qs.get('scene')===key}" data-scene="${key}">${sceneArt(key)}<strong>${scenes[key]}</strong><span>${sceneCounts[key]} 首 ${I('ArrowUpRight',14)}</span></button>`).join('')+'</div>'
}
// Home shelves reuse the same real records the table shows; nothing is invented.
let homeCtx={},heroIndex=0
const heroPool=()=>tracks.filter(t=>t.cover)
function heroStats(){
 const sync=(facets.filter||[]).find(f=>f.value==='synced')?.count||0
 const stat=(n,unit)=>n?`<span><b>${n}</b>${unit}</span>`:''
 return stat(total,'首曲目')+stat(homeCtx.totalAlbums,'张专辑')+stat(homeCtx.totalArtists,'位个人歌手')+stat(sync,'首同步歌词')
}
const hue=s=>{let h=0;for(const c of String(s||''))h=(h*31+(c.codePointAt(0)||0))%360;return h}
function heroBlock(){
 const pool=heroPool(),item=pool.length?pool[heroIndex%pool.length]:null
 if(!item)return ''
 if(!now)ambient(item.id,hue(item.artist||item.title))
 const sub=item.album&&albumKey(item.album)!==albumKey(item.title)?' · '+escape(item.album):''
 return `<section class="hero"><i class="herowash" style="background-image:url('${'/api/cover/'+enc(item.id)}')"></i><div class="heroart"><img loading="lazy" decoding="async" src="/api/cover/${enc(item.id)}" alt="">${I('Disc3',54)}</div>
 <div class="herobody"><small class="eyebrow">${I('Sparkles',14)}今日推荐</small>
 <h1>${escape(item.title)}</h1><p>${escape(item.artist||'未知歌手')}${sub}</p>
 <div class="herobtns"><button class="main-btn" data-act="heroPlay">${I('Play',15,true)}播放这首</button><button class="sub-btn" data-act="another">${I('Shuffle',15)}换一首</button></div></div>
 <div class="herostats">${heroStats()}</div></section>`
}
// 随享卡：对标 Fung-song Plus 的 enjoy-card，放在 Hero 之下、快捷入口之上。
function enjoyCard(){
 return `<section class="enjoybar" id="enjoyCard">
  <div class="enjoytxt"><small class="eyebrow">${I('Sparkles',14)}Daily Enjoy · 本地曲库智能随播</small>
   <h2>不用挑，点一下就开始听</h2>
   <p>从本地曲库里按封面、时长、同步歌词打分挑歌，不用挑也能一直连着听。</p></div>
  <div class="enjoyact"><button class="main-btn" data-act="enjoyStart">${I('Play',15,true)}开启随享模式</button>
   <button class="sub-btn" data-act="enjoyOff" hidden>退出随享</button></div></section>`
}
function albumCard(a,side=false){
 const fallback=`<span aria-hidden="true" class="album-art blank" style="--tone:${hue(a.name)}"></span>`
 const info=[a.year||'',side?'':(a.artist||'群星'),`${a.count} 首`].filter(Boolean).join(' · ')
 return `<button class="disc" data-open-album="${escape(a.name)}" title="${escape(a.name+' · '+info)}">
  <span class="discart">${a.cover_id?art(a.cover_id):fallback}</span>
  <b>${escape(a.name)}</b><small>${escape(info)}</small></button>`
}
function artistCard(a,showType=false){
 const mark=artistMonogram(a.name)
 const type=showType&&Object.hasOwn(artistTypes,a.artist_type)?artistTypes[a.artist_type]+' · ':''
 return `<button class="face" data-open-artist="${escape(a.name)}" title="${escape(a.name)}">
  <span class="faceid" aria-hidden="true" style="--tone:${hue(a.name)}">${escape(mark)}</span>
  <b>${escape(a.name)}</b><small>${type}${a.count} 首</small></button>`
}
function albumShelf(list){
 if(!list?.length)return ''
 return `<section class="shelf"><div class="shelfhead"><h2>精选专辑</h2><button class="link" data-act="up">全部专辑 ${I('ChevronRight',14)}</button></div><div class="rail">${list.map(a=>albumCard(a)).join('')}</div></section>`
}
function artistShelf(list){
 if(!list?.length)return ''
 return `<section class="shelf"><div class="shelfhead"><h2>个人歌手</h2><button class="link" data-act="upArtists">浏览歌手 ${I('ChevronRight',14)}</button></div><div class="rail">${list.map(a=>artistCard(a)).join('')}</div></section>`
}
const skeleton=()=>`<div class="skel" aria-hidden="true"><div class="skhero"></div><div class="skrail">${'<div class="skcard"><i></i><b></b><em></em></div>'.repeat(6)}</div><div class="skrows">${'<div class="skrow"><i></i><b></b><em></em></div>'.repeat(7)}</div></div>`
const empty=(title,hint)=>`<div class="empty">${I('Headphones',38)}<strong>${escape(title)}</strong><p>${escape(hint)}</p><a href="#songs">查看全部歌曲</a></div>`
const artistTypes={solo:'个人歌手',band:'乐队与组合',ensemble:'团体与合辑',all:'全部'}
const artistType=()=>Object.hasOwn(artistTypes,qs.get('artist_type'))?qs.get('artist_type'):'solo'
function artistTabs(d){
 const counts={...d.artist_counts}
 if(d.artist_counts)counts.all=['solo','band','ensemble'].reduce((sum,k)=>sum+Number(counts[k]||0),0)
 return `<div class="artist-types" role="group" aria-label="歌手类型">${Object.entries(artistTypes).map(([type,name])=>
   `<button data-artist-type="${type}" aria-pressed="${artistType()===type}">${name}${counts[type]!=null?`<small>${Number(counts[type]).toLocaleString('zh-CN')}</small>`:''}</button>`
 ).join('')}</div>${artistType()==='ensemble'?'<p class="artist-hint">包括合唱团、歌舞团、乐团和群星合辑</p>':''}`
}
const artistSorts={popular:'知名优先',name:'首字母',count:'收录数'}
const artistSort=()=>Object.hasOwn(artistSorts,qs.get('sort'))?qs.get('sort'):'popular'
function sortBar(){
 const notes={popular:'常见歌手按精选分档，同档按曲库收录数排序',name:'按首字母 A–Z 排列，同字母内知名优先',count:'按当前筛选结果中的曲目数从多到少排列'}
 return `<div class="artist-order" role="group" aria-label="歌手排序">${Object.entries(artistSorts).map(([key,label])=>
  `<button data-artist-sort="${key}" aria-pressed="${artistSort()===key}" title="${notes[key]}">${label}</button>`).join('')}</div>`
}
function collections(d){
 const isArtist=page==='artists'
 const letters=['',...'ABCDEFGHIJKLMNOPQRSTUVWXYZ','#']
 screen.innerHTML=`<div class="head"><h1>${titles[page]}</h1><small>${d.total.toLocaleString('zh-CN')} ${isArtist?'位':'张'}</small>${isArtist?sortBar():''}</div>
 ${isArtist?artistTabs(d)+'<div class="letters" role="group" aria-label="按首字母筛选">'+letters.map(l=>`<button class="${(qs.get('initial')||'')===l?'active':''}" aria-pressed="${(qs.get('initial')||'')===l}" data-initial="${l}">${l||'不限'}</button>`).join('')+'</div>':''}
 <div class="tiles ${page}">${d[page].map(g=>isArtist?artistCard(g,artistType()==='all'):albumCard(g)).join('')}</div>
 ${d.total?'':isArtist?'<div class="empty"><strong>当前分类没有符合条件的歌手</strong><p>试试其他分类、名称或首字母</p></div>':empty('没有找到结果','试试其他名称')}
 <div class="pages">${d.page>1?'<button class="sub-btn" data-act="prev">上一页</button>':''}${d.total>d.page*d.limit?'<button class="sub-btn" data-act="morePage">下一页</button>':''}</div>`
}
// Mix local recordings deterministically without hiding any entries or inventing metadata.
function variety(rows){
 const sync=[],other=[],ranks=new Map()
 for(const t of rows){
   const list=t.lyric_status==='synced'?sync:other
   const key=list===sync?'s':'o'
   const credit=key+t.artist
   list.push({t,rank:ranks.get(credit)||0})
   ranks.set(credit,(ranks.get(credit)||0)+1)
 }
 for(const list of [sync,other])list.sort((a,b)=>a.rank-b.rank||Number(b.t.cover)-Number(a.t.cover)||a.t.id.localeCompare(b.t.id))
 let i=0,j=0
 return rows.map((_,n)=>((i<sync.length&&(n%2===0||j>=other.length))?sync[i++]:other[j++]).t)
}
// Discovery starts closed. Album and artist groupings are expensive on a large
// library and have no bearing on the queue, including its first playable row.
function bindDiscovery(details){
 const n=renderNo
 async function shelf(kind,show,key){
  const target=details.querySelector('[data-shelf="'+kind+'"]')
  if(target.dataset.state)return
  target.dataset.state='busy'
  target.textContent=kind==='albums'?'正在加载精选专辑…':'正在加载个人歌手…'
  try{
   const result=await catalogData('/api/'+kind+'?limit=12'+(kind==='artists'?'&artist_type=solo&sort=popular&order=desc':''),24000)
   if(n!==renderNo||!target.isConnected)return
   target.innerHTML=show(result[kind])
   target.dataset.state='ready'
   homeCtx[key]=result.total
   const stats=screen.querySelector('.herostats')
   if(stats)stats.innerHTML=heroStats()
  }catch(err){
   if(n!==renderNo)return
   delete target.dataset.state
   target.textContent=(kind==='albums'?'专辑':'歌手')+'暂时无法加载，请重新展开发现音乐重试。'
  }
 }
 details.ontoggle=()=>{
  if(n!==renderNo||!details.open)return
  shelf('artists',artistShelf,'totalArtists')
  shelf('albums',albumShelf,'totalAlbums')
 }
}
function setFacets(doc){
 facets=page==='video'?{...doc?.facets,mv_counts:doc?.mv_counts}:doc?.facets||{}
 sceneCounts=doc?.scenes||Object.fromEntries((facets.scene||[]).map(v=>[v.value,v.count]))
}
function songs(){
 const vid=page==='video',sub=qs.get('album')||qs.get('artist')
 const list=mine.lists.find(l=>l.id===+qs.get('id'))
 const filtered=Object.keys(dims).some(k=>qs.has(k))
 const scene=qs.get('scene')
 const t=qs.get('q')?'搜索 “'+qs.get('q')+'”':sub||(Object.hasOwn(scenes,scene)&&scenes[scene])||list?.name||(filtered?'筛选结果':titles[page])
 const unit=vid?'个视频':'首'
 const cards=()=>page==='songs'&&!sub&&!qs.get('q')&&!filtered?
  homeSceneOrder.filter(k=>sceneCounts[k]>=6).slice(0,10):[]
 const isHome=queuePage===1&&page==='songs'&&!sub&&!qs.get('q')&&!filtered&&!qs.get('scene')
 const homeBlock=isHome&&tracks.length?heroBlock()+`<details class="discovery">
 <summary>${I('Radio',17)}发现音乐<span>随享 · 专题 · 专辑与歌手</span>${I('ChevronDown',16)}</summary>
 ${enjoyCard()}<div data-discovery-links>${quickTiles()+scenesRow(cards())}</div>
 <div data-shelf="albums"></div><div data-shelf="artists"></div></details>`:''
 const sorts=[['',vid?(qs.get('mv_lang')?'按歌名':'中文优先'):'默认顺序'],['title','歌名'],['artist','歌手'],['album','专辑'],['year','最新发行'],['duration','时长']]
 function controls(){
 const hasYear=qs.get('sort')==='year'||facets.decade?.some(d=>d.value!=='__unknown__'&&d.count)
 return `${mvLanguageBar()}${sourceBar()}
 <div class="head">${sub?iconBtn('ArrowLeft','返回','up'):scene?iconBtn('ArrowLeft','退出场景','leaveScene'):''}<h1>${escape(t)}</h1><small>${total} ${unit}${queuePages>1?' · 第 '+queuePage+' 页':''}</small>
 <div class="controls">
 ${!vid&&scene!=='synced'&&!cards().includes('synced')&&facets.filter?.some(f=>f.value==='synced')?'<button class="sub-btn lyric-toggle '+(qs.get('filter')==='synced'?'lit':'')+'" data-act="sync">'+I('AudioLines',17)+'同步歌词</button>':''}
 <button class="main-btn" data-act="all" ${tracks.length?'':'disabled'}>${I('Play',15,true)}${queuePage>1?'从本页播放':'播放全部'}</button>
 ${tracks.length?iconBtn('Shuffle','随机播放','shuffle'):''}
 ${!vid?`<button class="sub-btn ${filtered?'lit':''}" data-act="filter">${I('SlidersHorizontal',16)}<span>筛选</span></button>`:''}
 <label class="order${vid?' mv-order':''}" aria-label="排序">${I('ArrowUpDown',17)}${vid?sorts.find(([k])=>k===(qs.get('sort')||''))?.[1]||'中文优先':''}<select id="sort" title="排序">${sorts.filter(([k])=>(k!=='year'||hasYear)&&(!vid||k!=='album')&&!(vid&&qs.get('mv_lang')&&k==='title'&&qs.get('sort')!=='title')).map(([k,n])=>`<option value="${k}" ${(qs.get('sort')||'')===k?'selected':''}>${n}</option>`).join('')}</select></label>
 </div></div>
 <div class="applied">${Object.entries(dims).map(([k,name])=>qs.getAll(k).map(v=>`<button data-drop="${k}" data-value="${escape(v)}">${name} · ${escape(facets[k]?.find(x=>x.value===v)?.label||v)} ${I('X',13)}</button>`).join('')).join('')}</div>`
 }
 screen.innerHTML=`${homeBlock}<div data-song-controls>${controls()}</div>
 ${!tracks.length&&vid?'<div class="empty"><strong>没有符合条件的 MV</strong><p>试试其他语种、目录或关键词</p><a href="#video">查看全部 MV</a></div>':!tracks.length?empty(page==='likes'?'还没有收藏歌曲':page==='recent'?'暂无播放记录':'暂无符合条件的歌曲',page==='likes'?'点击歌曲旁的爱心即可收藏。':qs.has('scene')?'退出当前专题或调整筛选条件。':'换个条件试试。'):
 `${vid?headings.replace('<span>专辑</span>','<span>来源目录</span>'):headings}<div id="songs"></div><div id="loadMore"></div>`}${songPager()}`
 const pager=$('#songPage')
 if(pager)pager.onsubmit=e=>{e.preventDefault();change('p',pager.querySelector('input').value)}
 function bindControls(){
 const selectedSource=$('.source-bar [data-source][aria-pressed=true]')
 if(selectedSource?.dataset.source){
  const strip=selectedSource.parentElement
  strip.scrollLeft=selectedSource.offsetLeft-(strip.clientWidth-selectedSource.offsetWidth)/2
 }
 $('#sort').onchange=e=>{const p=new URLSearchParams(qs);p.delete('order');p.delete('sort');p.delete('p')
 if(e.target.value)p.set('sort',e.target.value)
 if(e.target.value==='year')p.set('order','desc')
 goto(page,p)}
 }
 bindControls()
 if(tracks.length){
  visible=[];appendRows()
  const obs=new IntersectionObserver(entries=>{if(entries[0]?.isIntersecting&&entries[0].target.isConnected&&visible.length<tracks.length)appendRows()},{rootMargin:'250px'})
  obs.observe($('#loadMore'));dispose=()=>obs.disconnect()
 }
 if(homeBlock){bindDiscovery(screen.querySelector('.discovery'));enjoyPaint()}
 // A delayed facet response updates just the controls, never the playing
 // rows or the open/closed state of Discovery.
 return ()=>{
  const target=screen.querySelector('[data-song-controls]')
  if(!target)return
  const focused=target.contains(document.activeElement)?document.activeElement:null
  target.innerHTML=controls()
  bindControls()
  if(focused){
   const next=focused.id==='sort'?$('#sort'):[...target.querySelectorAll('[data-act]')].find(el=>el.dataset.act===focused.dataset.act)
   next?.focus({preventScroll:true})
  }
  const stats=screen.querySelector('.herostats'),links=screen.querySelector('[data-discovery-links]')
  if(stats)stats.innerHTML=heroStats()
  if(links)links.innerHTML=quickTiles()+scenesRow(cards())
 }
}
function appendRows(){
 const from=visible.length,more=tracks.slice(from,from+24)
 $('#songs').insertAdjacentHTML('beforeend',more.map((t,i)=>row(t,(queuePage-1)*pageSize+from+i)).join(''))
 visible.push(...more);mark()
}
async function artistPage(n){
 const name=qs.get('name')||''
 if(!name){screen.innerHTML=empty('没有选定歌手','请从歌手列表进入');return}
 if(!screen.children.length)screen.innerHTML=skeleton()
 let d
 try{d=await catalogData('/api/artist?'+new URLSearchParams({name,limit:'60'}))}
 catch(err){
  if(n!==renderNo)return
  if(err.status===404){screen.innerHTML=empty('曲库里没有这位歌手',name);return}
  throw err
 }
 if(n!==renderNo)return
 tracks=d.tracks.map(t=>({...t,favorite:isFavorite(t)}))
 const albums=(d.albums||[]).filter(a=>a.name&&a.name!=='未知专辑')
 if(!now)ambient(albums.find(a=>a.cover_id)?.cover_id||tracks.find(t=>t.cover)?.id||null,hue(name))
 const years=d.years||[]
 const span=years.length?(years[0]===years[1]?years[0]+' 年':years[0]+'–'+years[1]+' 年'):''
 const info=[`${d.count} 首歌曲`,span,d.synced?`${d.synced} 首同步歌词`:''].filter(Boolean)
 const chips=[...(d.genres||[]).filter(g=>g.value!=='__unknown__'&&g.count).slice(0,5).map(g=>`<button class="chip" data-genre="${escape(g.value)}">${escape(g.label)} <small>${g.count}</small></button>`),
  ...(d.decades||[]).filter(g=>g.value!=='__unknown__'&&g.count).slice(0,4).map(g=>`<button class="chip" data-decade="${escape(g.value)}">${escape(g.label)} <small>${g.count}</small></button>`)].join('')
 screen.innerHTML=`<section class="ahero" style="--tone:${hue(name)}">
  <span class="aface" aria-hidden="true">${escape(artistMonogram(name))}</span>
  <div class="abody"><small class="eyebrow">${I('Mic2',14)}${escape(d.role_label||roles[d.role]||'歌手')}</small>
   <h1>${escape(name)}</h1><p>${escape(info.join(' · '))}</p></div>
  <div class="herobtns"><button class="main-btn" data-act="all" ${tracks.length?'':'disabled'}>${I('Play',15,true)}${d.more?'播放本页':'播放全部'}</button>
   <button class="sub-btn" data-act="shuffle" ${tracks.length?'':'disabled'}>${I('Shuffle',15)}随机播放</button>
   <button class="link" data-act="upArtists">${I('ArrowLeft',15)}歌手列表</button></div>
  ${chips?'<div class="achips">'+chips+'</div>':''}</section>
 <div class="artist-catalog">
  <section class="artist-songs"><div class="shelfhead"><h2>${d.more?'曲目':'全部曲目'}</h2>
   ${d.more?`<button class="link" data-act="fullArtist">全部 ${d.count} 首 ${I('ChevronRight',14)}</button>`:''}</div>
   ${tracks.length?`${headings}<div id="songs"></div><div id="loadMore"></div>`:empty('这位歌手暂无可播放曲目','换个歌手或稍后重试')}</section>
  ${albums.length?`<aside class="artist-albums"><div class="shelfhead"><h2>专辑与合辑</h2><small class="faint">${albums.length} 张</small></div>
   <div class="tiles albums">${albums.slice(0,12).map(a=>albumCard(a,true)).join('')}</div>
   ${albums.length>12?`<button class="link" data-act="allAlbums">查看全部专辑 ${I('ChevronRight',14)}</button>`:''}</aside>`:''}
 </div>`
 document.title=name+' · '+brandName
 if(tracks.length){
  visible=[];appendRows()
  const obs=new IntersectionObserver(entries=>{if(entries[0]?.isIntersecting&&entries[0].target.isConnected&&visible.length<tracks.length)appendRows()},{rootMargin:'250px'})
  obs.observe($('#loadMore'));dispose=()=>obs.disconnect()
 }
}
const categoryArt=key=>`<img loading="lazy" decoding="async" fetchpriority="low" src="/api/cover/${enc(key)}" alt="">`
function drawExplore(d){
 tracks=[];visible=[]
 const section=g=>{
  if(g.axis==='source')return sourceShelf(g.items)
  const items=g.items.filter(it=>it.count>0)
  if(!items.length)return ''
  return `<section class="shelf"><div class="shelfhead"><h2>${escape(g.title)}</h2><small class="faint">${items.length} 类</small></div>
  <div class="egrid${g.axis==='genre'?' genre-grid':''}">${items.map(it=>`<button class="ecard" data-axis="${escape(g.axis)}" data-value="${escape(it.value)}" title="${escape(it.label)} · ${it.count} 首">
   <span class="eart">${it.cover_id?categoryArt(it.cover_id):I('Disc3',20)}</span>
   <b>${escape(it.label)}</b><small>${it.count} 首</small></button>`).join('')}</div></section>`
 }
 const groups=[...d.groups.filter(g=>g.axis==='source'),...d.groups.filter(g=>g.axis!=='source')]
 screen.innerHTML=`<div class="head"><h1>分类浏览</h1><small>${d.total} 首</small></div>
 ${groups.map(section).join('')}<p class="egrid-note">${I('Info',13)}分类统计仅包含已审核入库的曲目。</p>`
}
async function explorePage(n){
 const path='/api/explore?compact=1'
 const ready=cachedCatalog(path)
 if(ready)return drawExplore(ready)
 // Only the unfiltered audio summary of this login can seed navigation.
 // Preserve tappable nodes and focus as optional artwork arrives.
 const summary=cachedCatalog('/api/facets?tab=audio')
 if(summary?.facets){
  const names={source:'曲库目录',genre:'按风格',decade:'按年代',lang:'按语种',scene:'按场景'}
  drawExplore({total:summary.total,groups:Object.entries(names).map(([axis,title])=>({axis,title,items:summary.facets[axis]||[]}))})
  catalogData(path).then(d=>{
   if(n!==renderNo||page!=='explore')return
   const artwork=new Map(d.groups.map(g=>[g.axis,new Map(g.items.map(it=>[it.value,it.cover_id]))]))
   for(const button of screen.querySelectorAll('.ecard')){
    const key=artwork.get(button.dataset.axis)?.get(button.dataset.value)
    if(key)button.querySelector('.eart').innerHTML=categoryArt(key)
   }
  }).catch(()=>{})
  return
 }
 screen.innerHTML=skeleton()
 const d=await catalogData(path)
 if(n===renderNo)drawExplore(d)
}

async function render(restore=false){
 clearTimeout(searchTimer)
 const n=++renderNo
 dispose?.();dispose=null;sheet.close();toggleSide(false)
 active=location.hash
 const [key,s]=active.slice(1).split('?')
 page=(Object.hasOwn(titles,key)||key==='list')&&(key!=='studio'||account.admin)?key:'songs'
 qs=new URLSearchParams(s)
 if(page!=='video'||!Object.hasOwn(mvLanguages,qs.get('mv_lang')))qs.delete('mv_lang')
 nav()
 queuePage=queuePages=1;queuePlan=null;total=0
 document.title=(titles[page]||'歌单')+' · '+brandName
 input.value=qs.get('q')||''
 input.placeholder=page==='artists'?'搜索歌手、乐队与团体':page==='albums'?'搜索专辑、歌手':page==='video'?'搜索 MV、歌手、专辑':'搜索歌曲、歌手、专辑'
 $('.finder').hidden=page==='studio'
 screen.className=page==='studio'?'manage':''
 const y=restore?(cacheScroll.get(active)??scrollY):0
 screen.inert=page!=='studio'
 const loading=setTimeout(()=>{
  if(n===renderNo&&screen.inert)screen.innerHTML=skeleton()
 },130)
 try{
  if(page==='studio'){
   screen.replaceChildren()
   const play=async id=>{
    try{const d=await api('/api/queue?limit=1&page=1&id='+enc(id))
     if(d.tracks.length)deck.play(d.tracks)
     else toast('该条目暂不可播放')
    }catch(err){toast(err.message)}
   }
   dispose=mount(screen,{api,refresh:()=>{clearCatalog();deck.reconcile().catch(()=>toast('播放列表更新失败，请刷新网页'))},pausePlayback:()=>deck.pause(),toast,accounts:openAccounts,play,trackId:qs.get('edit')})
  }else if(page==='artists'||page==='albums'){
   const p=new URLSearchParams(qs);p.set('page',p.get('p')||1);p.delete('p');p.set('limit',48)
   if(page==='artists'){p.set('artist_type',artistType());p.set('sort',artistSort());p.set('order',artistSort()==='name'?'asc':'desc')}
   p.sort()
   const path='/api/'+page+'?'+p
   const d=await (p.has('q')||p.has('favorite')?api(path):catalogData(path,24000));if(n!==renderNo)return
   collections(d)
  }else if(page==='artist'){
   await artistPage(n)
  }else if(page==='explore'){
   await explorePage(n)
  }else{
   const p=new URLSearchParams(qs);p.delete('id');p.delete('p');p.delete('ids')
   if(page==='likes')p.set('favorite','1')
   p.set('tab',page==='video'?'video':'audio')
   const number=pageNumber()
   if(!screen.children.length)screen.innerHTML=skeleton()
   const ids=page==='recent'?mine.recent:page==='list'?(mine.lists.find(l=>l.id===+qs.get('id'))?.ids||[]):null
   const mix=page==='songs'&&!qs.has('sort')&&!qs.get('artist')&&!qs.get('album')&&!qs.get('q')&&qs.get('scene')!=='recent'
   const plan={query:p.toString(),ids:ids?.slice(),mix}
   // Directory shortcuts always use library totals; re-count inside the filter sheet only.
   const queue=fetchPage(plan,number)
   let known
   const summary=catalogData('/api/facets?tab='+p.get('tab')).then(data=>known=data,()=>null)
   const r=await queue
   if(n!==renderNo)return
   setFacets(known)
   tracks=r.tracks;total=r.total??tracks.length
   queuePages=Math.max(1,Math.ceil(total/pageSize),r.has_more?number+1:1)
   if(number>queuePages){const q=new URLSearchParams(qs);q.set('p',queuePages);return goto(page,q,true)}
   queuePage=number;queuePlan=plan
   homeCtx={}
   const updateControls=songs()
   if(!known)summary.then(data=>{
    if(n!==renderNo||!data)return
    setFacets(data);updateControls()
   })
   while(y>document.body.scrollHeight-innerHeight&&visible.length<tracks.length&&$('#songs'))appendRows()
  }
  if(n===renderNo)scrollTo(0,y)
 }catch(err){if(n===renderNo)screen.innerHTML=empty('暂时无法加载',err.message)+'<div class="retry-row"><button class="sub-btn" data-act="retry">重新加载</button></div>'}
 finally{clearTimeout(loading);if(n===renderNo)screen.inert=false}
}
screen.addEventListener('click',async e=>{
 if(page==='studio')return
 const el=e.target.closest('button,[data-id]');if(!el)return
 const d=el.dataset,a=d.act
 try{
  if(a==='retry')return render()
  if(d.quick){const q=d.quick
   if(q==='likes')return goto('likes')
   if(q==='recent')return goto('recent')
   if(q==='random')return playPage(0,true)
   return goto('songs',{scene:q})}
  if(d.scene)return change('scene',qs.get('scene')===d.scene?'':d.scene)
  if(page==='video'&&(d.mvLang!==undefined||d.source!==undefined)){
   const p=new URLSearchParams(qs),term=input.value.trim()
   p.delete('p')
   if(term)p.set('q',term);else p.delete('q')
   const [k,v]=d.mvLang!==undefined?['mv_lang',d.mvLang]:['source',d.source]
   if(v)p.set(k,v);else p.delete(k)
   return goto('video',p)
  }
  if(d.source!==undefined)return change('source',d.source)
  if(d.axis)return goto('songs',{[d.axis]:d.value})
  const scoped=page==='artist'?{artist:qs.get('name')}:{}
  if(d.genre)return goto('songs',{...scoped,genre:d.genre})
  if(d.decade)return goto('songs',{...scoped,decade:d.decade})
  if(a==='fullArtist')return goto('songs',scoped)
  if(a==='allAlbums')return goto('albums',scoped)
  if(a==='leaveScene')return change('scene','')
  if(d.group)return goto(page==='albums'?'songs':'artist',{[page==='albums'?'album':'name']:d.group})
  if(d.artistType||d.artistSort||d.initial!=null){
   const p=new URLSearchParams(qs),term=input.value.trim()
   p.delete('p')
   if(term)p.set('q',term);else p.delete('q')
   if(d.artistType)p.set('artist_type',d.artistType)
   else if(d.artistSort)p.set('sort',d.artistSort)
   else if(d.initial)p.set('initial',d.initial);else p.delete('initial')
   return goto('artists',p)
  }
  if(d.drop){const p=new URLSearchParams(qs);p.delete('p');p.delete(d.drop,d.value);return goto(page,p)}
  if(a==='prev'||a==='morePage')return change('p',+(qs.get('p')||1)+(a==='prev'?-1:1))
  if(a==='up')return qs.get('artist')&&page==='songs'?goto('artist',{name:qs.get('artist')}):goto(qs.get('artist')?'artists':'albums')
  if(a==='upArtists')return goto('artists',page==='artist'?qs.get('from')||'':'')
  if(a==='heroPlay'){const t=heroPool()[heroIndex%Math.max(1,heroPool().length)];if(t)return act('play',t);return}
  if(a==='another'){heroIndex++;$('.hero').outerHTML=heroBlock();return}
  if(d.openAlbum)return goto('songs',{...scoped,album:d.openAlbum})
  if(d.openArtist)return goto('artist',{name:d.openArtist,...(page==='artists'?{from:qs.toString()}:{})})
  if(a==='filter'){
   if(!facets.form){
    const n=renderNo
    el.disabled=true
    try{
     const data=await catalogData('/api/facets?tab=audio')
     if(n!==renderNo||sheet.open)return
     setFacets(data)
    }finally{el.disabled=false}
   }
   return filters()
  }
  if(a==='sync')return change('filter',qs.get('filter')==='synced'?'':'synced')
  if(a==='all'||a==='shuffle')return playPage(0,a==='shuffle')
  if(a==='enjoyStart')return enjoyStart(enjoy.on)
  if(a==='enjoyOff')return enjoyStop()
  if(a==='cinema')return deck.show()
  const item=el.closest('[data-id]')
  if(item)await act(a||'play',tracks.find(t=>t.id===item.dataset.id))
 }catch(err){toast(err.message)}
})
// 双击歌曲行直接进大屏，对齐 Fung-song Plus 的“双击进 cinema”。
screen.addEventListener('dblclick',e=>{
 if(page==='studio'||!deck?.current())return
 if(e.target.closest('#songs .song'))deck.show()
})
document.addEventListener('keydown',e=>{ if(!account||$('dialog[open]')||e.target.matches('input,textarea,select'))return
 if(e.key==='Escape')toggleSide(false)
 if((e.key==='/'||e.key==='k'&&(e.ctrlKey||e.metaKey))&&!deck?.isOpen()&&page!=='studio'){
  e.preventDefault();input.focus()
 }
})
api('/api/me').then(enter).catch(err=>reset(err.status===401?'':err.message))
