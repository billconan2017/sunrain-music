// SPDX-License-Identifier: GPL-3.0-only
// Xibao Music web deck. The player engine comes from the original listen player.
// Time validation, line coalescing and the late-response guards come from
// phase2/full/ui/app.js. Song data is always read from the current account.
import {createPlayer} from './deck-engine.js?v=108'

const glyphs = {
  play:'M7 4L20 12 7 20Z', pause:'M6 5h4v14H6zM14 5h4v14h-4z',
  next:'M5 5l11 7-11 7zM19 5v14', prev:'M19 5L8 12l11 7zM5 5v14',
  list:'M4 6h15l-3-3m3 3-3 3M20 18H5l3 3m-3-3 3-3M20 10v3M4 11v3',
  single:'M4 7h15l-3-3m3 3-3 3M20 17H5l3 3m-3-3 3-3m3-3 2-1v5',
  shuffle:'M3 6h3c5 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3c2 0 3-2 4-3.5m4-5C15 8 16 6 18 6h3m-3-3 3 3-3 3',
  queue:'M3 5h18M3 11h11M3 17h8m4-4 6 4-6 4z',down:'M5 9l7 7 7-7',
  heart:'M12 21l-8.1-8.3a5.5 5.5 0 0 1 7.8-7.8l.3.4.3-.4a5.5 5.5 0 0 1 7.8 7.8Z',
  volume:'M3 9h4l5-4v14l-5-4H3zM15.5 8.5a5 5 0 0 1 0 7M18 5a9 9 0 0 1 0 14',
  muted:'M3 9h4l5-4v14l-5-4H3zM16 10l5 5m-5 0 5-5',
  expand:'M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5',
  more:'M5 12h.1m6.9 0h.1m6.9 0h.1',
  close:'M6 6l12 12M18 6 6 18',note:'M9 17V6l11-3v11M9 9l11-3M9 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0M20 14a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  report:'M5 21V4m0 1c4-6 9 4 15-1v10c-5 5-9-5-15 1',
  wave:'M3 11v3m4-7v10m5-14v18m5-14v10m4-6v3',
  adjust:'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.5'
}
const icon = key => '<svg aria-hidden="true" fill="' + (['play','pause','prev','next'].includes(key)?'currentColor':'none') +
  '" viewBox="0 0 24 24" stroke-width="' + (key==='more'?3.6:1.8) +
  '" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="' + glyphs[key] + '"/></svg>'
const btn = (action, symbol, label, cls='') => '<button type="button" class="dk-btn '+cls+
  '" data-dk="'+action+'" aria-label="'+label+'" title="'+label+'">'+icon(symbol)+'</button>'
const modes = {list:'列表循环',single:'单曲循环',shuffle:'随机播放'}
const controls = () => '<div class="dk-controls">' +
  btn('mode','list','列表循环')+btn('prev','prev','上一首')+btn('toggle','play','播放','dk-main')+
  btn('next','next','下一首')+btn('queue','queue','播放队列')+'</div>'
const volume = () => '<div class="dk-volume">'+btn('mute','volume','静音')+
  '<input type="range" data-dk-input="volume" min="0" max="1" step=".01" aria-label="音量"></div>'
const time = seconds => {
  const n = Math.floor(Number.isFinite(+seconds)?Math.max(0,+seconds):0)
  const parts = [Math.floor(n/60)%60,n%60]
  if(n>=3600)parts.unshift(Math.floor(n/3600))
  return parts.map(s=>String(s).padStart(2,'0')).join(':')
}
const progress = () => '<div class="dk-progress"><time class="dk-from">00:00</time>' +
  '<input type="range" data-dk-input="seek" min="0" max="1" value="0" step=".01" aria-label="播放进度">' +
  '<time class="dk-to">00:00</time></div>'
const layout = `
  <audio preload="none"></audio>
  <section class="dk-bar" aria-label="迷你播放器" hidden>
    <div class="dk-left">
      <button class="dk-small" data-dk="show" aria-label="打开播放页"><span class="dk-thumb"></span>
        <span class="dk-ident"><strong class="dk-title"></strong><span class="dk-artist"></span></span>
      </button>`+btn('favorite','heart','收藏')+`
    </div>
    <div class="dk-center">`+controls()+progress()+`</div>
    <div class="dk-right">`+volume()+btn('show','expand','展开播放页')+`</div>
  </section>
  <section class="dk-stage" role="dialog" aria-modal="true" aria-label="正在播放" hidden>
    <div class="dk-ambient" aria-hidden="true"></div>
    <div class="dk-inner">
      <header class="dk-heading">
        `+btn('hide','down','收起播放页')+`
        <div class="dk-counter"><span></span><b></b></div>
        `+btn('detail','info','查看歌曲详情与版本')+`
      </header>
      <div class="dk-body">
        <div class="dk-art">
          <div class="dk-sleeve" aria-hidden="true"></div>
          <div class="dk-credit">
            <div><h1 class="dk-title"></h1><button class="dk-artist" data-dk="artist"></button></div>
            `+btn('favorite','heart','收藏')+`
          </div>
          <div class="dk-album"></div>
          <div class="dk-stamps"></div>
        </div>
        <div class="dk-lyrics">
          <div class="dk-tools">
            <div class="dk-line-mode"></div>
            <button class="dk-text" data-dk="follow" hidden>跟随播放</button>
            `+btn('timing','adjust','个人校时')+btn('report','report','反馈歌词不对')+`
          </div>
          <div class="dk-timing" hidden>
            <span>歌词校时</span>
            <button type="button" class="dk-text" data-dk="earlier">提前</button>
            <output></output>
            <button type="button" class="dk-text" data-dk="later">延后</button>
            <button type="button" class="dk-text" data-dk="reset">重置</button>
          </div>
          <div class="dk-lines" tabindex="0" aria-label="歌词"></div>
        </div>
        <div class="dk-watch"><video playsinline preload="none" controls></video><h1 class="dk-title"></h1></div>
      </div>
      <footer class="dk-foot">
        `+progress()+`
        <div class="dk-transport">
          <div class="dk-jump" hidden>
            <button class="dk-text" data-dk="back" aria-label="快退 10 秒">−10 秒</button>
            <button class="dk-text" data-dk="forward" aria-label="快进 30 秒">+30 秒</button>
          </div>
          `+controls()+volume()+`
        </div>
      </footer>
    </div>
  </section>
  <div class="dk-scrim" data-dk="closeQueue" hidden></div>
  <aside class="dk-queue" aria-label="播放队列" hidden>
    <div class="dk-queue-head"><h2>播放队列</h2><span></span>`+btn('closeQueue','close','关闭队列')+`</div>
    <div class="dk-queue-rows"></div>
  </aside>
  <div class="dk-notice" role="status" hidden></div>`
function node(tag,text,cls=''){
  const el=document.createElement(tag)
  el.className=cls
  el.textContent=text
  return el
}
const mediaPath = (kind,id) => '/api/'+kind+'/'+encodeURIComponent(id)
const playable = (t,kind) => !!t && t.kind===kind && !!t.id && t.review===false
function unique(items){
  const seen=new Set()
  return items.filter(t=>!seen.has(t.id)&&seen.add(t.id))
}
function shuffled(items){
  const copy=[...items]
  for(let i=copy.length-1;i>0;i--){
    const j=Math.floor(Math.random()*(i+1))
    ;[copy[i],copy[j]]=[copy[j],copy[i]]
  }
  return copy
}
// Only collapse duplicate events within the same timestamp. A line sung
// twice at different positions needs two independent seek targets. A second
// language at the same position belongs in the same row as the first.
function lyricRows(lines,synced){
  if(!synced)return lines
  const rows=[]
  const seen=new Set()
  let last=''
  for(const {start_ms,text} of lines){
    const previous=rows.at(-1)
    const sameTime=previous?.start_ms===start_ms
    if(!sameTime)seen.clear()
    const key=text.normalize('NFC').trim()
    if(seen.has(key))continue
    seen.add(key)
    if(sameTime)previous.text+='\n'+text
    else{
      // Repeated chorus rows stay seekable but render as an echo, so a page
      // that sings 敬爱的毛主席 three times still reads like lyrics.
      rows.push({start_ms,text,echo:key&&key===last})
      last=key
    }
  }
  return rows
}
function picture(t,ambient=false,container=null){
  const blank = node('span','','dk-blank')
  if(!ambient)blank.innerHTML=icon('note')
  if(!t.cover)return blank
  const img=new Image()
  img.alt=''
  img.decoding='async'
  img.onerror=()=>img.replaceWith(blank)
  if(container)img.onload=()=>{
    if(!container.contains(img))return
    const size=Math.min(img.naturalWidth,img.naturalHeight)
    if(size>0)container.style.setProperty('--dk-size',size+'px')
  }
  img.src=mediaPath('cover',t.id)
  return img
}

export function createDeck(root,{api,toast,favorite,isFavorite,artist,detail,onChange,user,fetchPage,prepared}){
  root.classList.add('sr-deck')
  root.innerHTML=layout
  const $ = selector=>root.querySelector(selector)
  const all = selector=>[...root.querySelectorAll(selector)]
  const bind=(target,type,fn,options={})=>target.addEventListener(type,fn,{...options,signal:life.signal})
  const life=new AbortController()
  const stage=$('.dk-stage'), bar=$('.dk-bar'), sheet=$('.dk-queue'), scrim=$('.dk-scrim'), lines=$('.dk-lines')
  const alive=()=>!life.signal.aborted
  const open=()=>!stage.hidden
  let kind='audio', lastTrack, lastPlay, lastMode, lastVolume, lastQueue, lastIndex
  let lastFocus, noticeTimer, raf, lyricEpoch=0, timed=[], lineIndex=-1, follow=true, adjustMs=0, revision=''
  let returnToAudio=false, resumeAudio=false, restoreEpoch=0, beforeMute=.8
  const order={audio:[],video:[]}
  const plans={audio:null,video:null}
  const pending={audio:null,video:null}
  let preparing=null,prepareTimer
  // Metadata may arrive after playback starts. Ignore responses for old tracks and old accounts.
  function prepare(t){
    if(!t||t.kind!=='audio'||preparing===t)return
    clearTimeout(prepareTimer)
    preparing=t
    const stale=()=>!alive()||current()!==t||preparing!==t
    async function poll(attempt){
      if(stale())return
      try{
        const d=await api(mediaPath('prepare',t.id),{})
        if(stale())return
        if(!d.ready){
          if(attempt<6)prepareTimer=setTimeout(()=>poll(attempt+1),1500)
          else preparing=null
          return
        }
        if(d.track?.id!==t.id)return
        const refreshNeeded=attempt||['cover','title','artist','album','lyric_status','lyric_revision','duration','format','bitrate_kbps'].some(k=>k in d.track&&d.track[k]!==t[k])
        Object.assign(t,d.track)
        if(refreshNeeded){
          renderSong(t)
          prepared?.(t)
        }
      }catch{if(!stale())preparing=null}
    }
    poll(0)
  }
  // Keep only a bounded history in the player. A page request never changes the current stream.
  function more(k){
    const plan=plans[k]
    if(!alive()||!plan?.pages?.length||kind!==k||!current())return
    if(pending[k]?.plan===plan)return pending[k].request
    const request=(async()=>{
      try{
        const result=await fetchPage(plan,plan.pages[0])
        if(!alive()||plans[k]!==plan||kind!==k||!current())return
        plan.pages.shift()
        const s=state(),oldIds=new Set(s.queue.map(x=>x.id))
        const add=unique(result.tracks.filter(x=>playable(x,k)&&!oldIds.has(x.id)))
        if(!add.length){saveQueue(s);return}
        const keep=s.queue.slice(Math.max(0,s.index-119))
        const kept=new Set(keep.map(x=>x.id))
        order[k]=[...order[k].filter(id=>kept.has(id)),...add.map(x=>x.id)]
        engine().reorder([...keep,...(s.mode==='shuffle'?shuffled(add):add)])
      }catch{if(alive()&&plans[k]===plan)notice('下一页暂时无法加载，请稍后重试')}
      finally{if(pending[k]?.plan===plan)pending[k]=null}
    })()
    pending[k]={plan,request}
    return request
  }
  async function lookup(ids){
    const tracks=[]
    for(let i=0;i<ids.length&&alive();i+=60){
      const p=new URLSearchParams({tab:'audio',ids:ids.slice(i,i+60).join(','),page:1,limit:60})
      const d=await api('/api/queue?'+p)
      tracks.push(...d.tracks)
    }
    return tracks
  }
  const namespace='sr:deck:2:'+encodeURIComponent(user)+':'
  const save=(key,value)=>{try{localStorage.setItem(namespace+key,JSON.stringify(value))}catch{}}
  const read=(key,def)=>{try{return JSON.parse(localStorage.getItem(namespace+key))??def}catch{return def}}
  function notice(text){
    if(!alive())return
    if(!open()&&sheet.hidden){toast(text);return}
    const el=$('.dk-notice')
    clearTimeout(noticeTimer)
    el.textContent=text
    el.hidden=false
    noticeTimer=setTimeout(()=>{el.hidden=true},3000)
  }
  const movie=$('video')
  movie.addEventListener('playing',()=>{
    if(kind==='video'&&movie.readyState>=2&&!movie.videoWidth)
      notice('当前浏览器只解出了音轨，请使用支持该视频编码的播放器')
  },{signal:life.signal})
  const players={}
  let switching=false
  for(const type of ['audio','video']){
    players[type]=createPlayer({
      audio:$(type),
      active:()=>alive()&&type===kind,
      beforePlay:()=>{
        document.dispatchEvent(new Event('sunrain:playback'))
        prepare(players[type].getState().song)
      },
      beforeWrap:()=>more(type),
      url:t=>mediaPath('stream',t.id),
      position:t=>Number(read('time:'+t?.id,0))||0,
      change:s=>{if(alive()&&!switching&&type===kind)render(s)},
      error:message=>{
        const err=type==='video'&&movie.error
        if(err&&(err.code===3||err.code===4))notice('此浏览器无法解码这个视频，请尝试安卓播放器或其他版本')
        else notice(message)
      }
    })
  }
  const engine=()=>players[kind]
  const state=()=>engine().getState()
  const current=()=>state().song
  const saveTime=s=>{
    if(!s.song)return
    const end=s.duration>0&&s.current>=s.duration-Math.min(3,s.duration*.05)
    save('time:'+s.song.id,end?0:Math.floor(s.current*10)/10)
  }
  function saveQueue(s){
    save('queue:'+kind,{ids:s.queue.map(t=>t.id),order:order[kind], selected:s.song?.id,mode:s.mode,plan:plans[kind]})
  }
  async function restore(){
    if(!alive()||current()||restoreEpoch)return
    const key=restoreEpoch
    const old=read('queue:audio',null)
    if(!old?.ids?.length||!Array.isArray(old.ids))return
    try{
      const start=Math.max(0,Math.min(old.ids.indexOf(old.selected)-119,old.ids.length-240))
      const ids=old.ids.slice(start,start+240)
      const result=await lookup(ids)
      if(!alive()||key!==restoreEpoch||current())return
      const byId=new Map(result.filter(t=>playable(t,'audio')).map(t=>[t.id,t]))
      const queue=unique(ids.map(id=>byId.get(id)).filter(Boolean))
      if(!queue.length)return
      order.audio=Array.isArray(old.order)?old.order.filter(id=>byId.has(id)):queue.map(t=>t.id)
      if(typeof old.plan?.query==='string'&&Array.isArray(old.plan.pages))plans.audio=old.plan
      players.audio.setMode(old.mode)
      players.audio.play(queue,Math.max(0,queue.findIndex(t=>t.id===old.selected)),false)
    }catch{/* An outdated private queue never blocks browsing. */}
  }

  function selectMedium(type){
    if(type===kind)return
    saveTime(state())
    const old=engine()
    switching=true
    try{
      kind=type
      old.suspend()
      engine().focus()
      engine().setVolume(+read('volume',1))
    }finally{switching=false}
  }
  function play(items,index=0,shuffle=false,plan=null){
    const target=items?.[index]
    if(!target||!players[target.kind]||!playable(target,target.kind))return
    ++restoreEpoch
    if(target.kind==='video'&&kind==='audio'){
      returnToAudio=!!current()
      resumeAudio=state().wanted
    }
    if(target.kind==='audio')returnToAudio=false
    const queue=unique(items.filter(t=>playable(t,target.kind)))
    saveTime(state())
    selectMedium(target.kind)
    switching=true
    try{engine().setMode(shuffle?'shuffle':'list')}
    finally{switching=false}
    plans[kind]=plan
    order[kind]=queue.map(t=>t.id)
    engine().play(shuffle?shuffled(queue):queue,shuffle?0:queue.findIndex(t=>t.id===target.id))
    show()
  }
  // 0.9.8 随享续杯：只往队尾补歌，不打断当前这首。
  function extend(items){
    if(!current()||!Array.isArray(items))return 0
    const k=kind,known=new Set(order[k]||[])
    const add=unique(items.filter(t=>t&&t.kind===k&&playable(t,k)&&!known.has(t.id)))
    if(!add.length)return 0
    order[k]=[...known,...add.map(t=>t.id)]
    engine().append(add)
    return add.length
  }
  function next(track){
    if(!track||!playable(track,track.kind))return
    if(!current())return play([track])
    if(track.kind!==kind)return notice('请在对应的播放队列中添加')
    if(track.id===current().id)return notice('这首歌正在播放')
    const q=state().queue.filter(t=>t.id!==track.id)
    q.splice(q.findIndex(t=>t.id===current().id)+1,0,track)
    order[kind]=order[kind].filter(id=>id!==track.id)
    order[kind].splice(order[kind].indexOf(current().id)+1,0,track.id)
    engine().reorder(q)
    notice('已设为下一首')
  }
  function replace(track){
    if(!current()||!playable(track,kind))return play([track])
    if(current().id===track.id){show();return}
    const id=current().id
    const replaceIn=ids=>ids.filter(k=>k!==track.id).map(k=>k===id?track.id:k)
    const queue=state().queue.filter(t=>t.id!==track.id).map(t=>t.id===id?track:t)
    order[kind]=replaceIn(order[kind])
    saveTime(state())
    engine().play(queue,queue.indexOf(track))
    show()
  }
  function changeMode(){
    const s=state(), mode={list:'shuffle',shuffle:'single',single:'list'}[s.mode]
    engine().setMode(mode)
    if(mode==='shuffle'){
      order[kind]=s.queue.map(x=>x.id)
      engine().reorder([s.song,...shuffled(s.queue.filter(x=>x.id!==s.song.id))])
    }else if(s.mode==='shuffle'){
      const ranks = new Map(order[kind].map((id,i)=>[id,i]))
      engine().reorder([...s.queue].sort((a,b)=>(ranks.get(a.id)??Infinity)-(ranks.get(b.id)??Infinity)))
    }
    notice(modes[mode])
  }
  function show(){
    if(!current()||open())return
    lastFocus=document.activeElement
    stage.hidden=false
    bar.hidden=true
    document.body.classList.add('deck-open')
    if(!history.state?.sunrainDeck)history.pushState({...history.state,sunrainDeck:true},'')
    $('[data-dk="hide"]').focus({preventScroll:true})
    center(false)
    animate()
  }
  function close(fromHistory=false){
    closeQueue()
    if(!open())return
    stage.hidden=true
    document.body.classList.remove('deck-open')
    cancelAnimationFrame(raf)
    if(kind==='video'){
      engine().pause()
      saveTime(state())
      if(returnToAudio){
        returnToAudio=false
        selectMedium('audio')
        render(state())
        if(resumeAudio)engine().resume()
      }
    }
    bar.hidden=!current()
    if(lastFocus?.isConnected)lastFocus.focus({preventScroll:true})
    if(!fromHistory&&history.state?.sunrainDeck)history.back()
  }
  function leave(fn){
    const t=current()
    if(!history.state?.sunrainDeck){close();fn(t);return}
    bind(window,'popstate',()=>fn(t),{once:true})
    close()
  }
  bind(window,'popstate',e=>{
    if(e.state?.sunrainDeck&&current())show()
    else close(true)
  })
  function changeIcon(key,symbol,label){
    for(const el of all('[data-dk="'+key+'"]')){
      el.innerHTML=icon(symbol)
      el.title=label
      el.setAttribute('aria-label',label)
    }
  }
  function refresh(){
    if(!current()||!alive())return
    const liked=isFavorite(current())
    for(const b of all('[data-dk="favorite"]')){
      b.setAttribute('aria-pressed',String(!!liked))
      b.title=liked?'取消收藏':'收藏'
      b.setAttribute('aria-label',b.title)
    }
  }
  // Update an existing queue in place after an admin decision. Keep the actual
  // audio element, time position, and shuffle order, but invalidate stale lyrics.
  let refreshEpoch=0
  async function reconcile(){
    const seq=++refreshEpoch
    const old=players.audio.getState()
    if(!old.song||!alive())return
    const data=await lookup(old.queue.map(t=>t.id))
    if(!alive()||seq!==refreshEpoch||old.queue!==players.audio.getState().queue)return
    const fresh=new Map(data.map(t=>[t.id,t]))
    const clean=old.queue.map(t=>fresh.get(t.id)).filter(Boolean)
    order.audio=order.audio.filter(k=>fresh.has(k))
    const latest=players.audio.getState()
    if(!fresh.has(latest.song?.id)){
      players.audio.play(clean,clean.length?latest.index%clean.length:0,latest.wanted)
      return
    }
    players.audio.reorder(clean)
  }
  function renderSong(t){
    root.classList.toggle('dk-video',kind==='video')
    // Keep a previous MV's frame out of the next selection during buffering.
    if(kind==='video'&&t.cover)movie.poster=mediaPath('cover',t.id)
    else movie.removeAttribute('poster')
    for(const n of all('.dk-title'))n.textContent=t.title||'未命名'
    for(const n of all('.dk-artist'))n.textContent=t.artist||'未知歌手'
    const art=$('.dk-art')
    art.style.removeProperty('--dk-size')
    $('.dk-sleeve').replaceChildren(picture(t,false,art))
    $('.dk-ambient').replaceChildren(picture(t,true))
    $('.dk-thumb').replaceChildren(picture(t))
    $('.dk-album').textContent=[t.album!==t.title?t.album:'',t.year].filter(Boolean).join(' · ')
    const quality=[t.format?.toUpperCase(),t.bitrate_kbps>0?Math.round(t.bitrate_kbps)+' kbps':''].filter(Boolean).join(' ')
    const tags=[quality,t.form,...(t.tags||[])].filter(Boolean)
    $('.dk-stamps').replaceChildren(...[...new Set(tags)].slice(0,4).map(k=>node('span',k)))
    refresh()
    loadLyrics(t)
  }
  let lastSave=0, lastState
  function render(s){
    const t=s.song, changed=lastTrack!==t
    const queueChanged=lastQueue!==s.queue||s.index!==lastIndex
    if(changed&&lastState)saveTime(lastState)
    lastState=s
    document.body.classList.toggle('has-deck',!!t)
    bar.hidden=!t||open()
    if(!t){
      movie.removeAttribute('poster')
      if(lastTrack){
        plans[kind]=null
        lastTrack=null
        lastQueue=null
        saveQueue(s)
        ++lyricEpoch
        close()
        if(!current())onChange(null,false)
      }
      return
    }
    if(changed){
      lastTrack=t
      renderSong(t)
    }
    if(changed||lastPlay!==s.wanted){
      lastPlay=s.wanted
      root.classList.toggle('dk-playing',s.wanted)
      changeIcon('toggle',s.wanted?'pause':'play',s.wanted?'暂停':'播放')
      onChange(t,s.wanted)
      if(s.wanted&&s.queue.length-s.index<=6&&s.mode!=='single')more(kind)
    }
    if(changed||lastVolume!==s.volume){
      lastVolume=s.volume
      save('volume',s.volume)
      changeIcon('mute',s.volume===0?'muted':'volume',s.volume===0?'取消静音':'静音')
      for(const n of all('[data-dk-input="volume"]')){
        n.value=s.volume
        n.style.setProperty('--dk-fill',(100*s.volume)+'%')
      }
    }
    if(changed||queueChanged||lastMode!==s.mode){
      lastMode=s.mode
      lastQueue=s.queue
      lastIndex=s.index
      saveQueue(s)
      changeIcon('mode',s.mode,modes[s.mode])
      for(const b of all('[data-dk="mode"]'))b.classList.toggle('dk-accent',s.mode!=='list')
      $('.dk-counter span').textContent=kind==='video'?'视频播放':'正在播放'
      $('.dk-counter b').textContent=(s.index+1)+' / '+s.queue.length+(plans[kind]?.pages.length?' +':'')
      if(!sheet.hidden)renderQueue()
    }
    for(const n of all('.dk-from'))n.textContent=time(s.current)
    for(const n of all('.dk-to'))n.textContent=time(s.duration)
    $('.dk-jump').hidden=s.duration<1200
    for(const n of all('[data-dk-input="seek"]')){
      n.disabled=!s.duration
      n.max=s.duration||1
      n.value=s.current
      n.setAttribute('aria-valuetext',time(s.current)+' / '+time(s.duration))
      n.style.setProperty('--dk-fill',Math.min(100,100*s.current/(s.duration||1))+'%')
    }
    if(!s.wanted||performance.now()-lastSave>5000){
      saveTime(s)
      lastSave=performance.now()
    }
    sync(s.current)
    animate()
  }
  function animate(){
    cancelAnimationFrame(raf)
    if(!timed.length||!open()||!state().playing||kind!=='audio')return
    raf=requestAnimationFrame(()=>{if(alive()){sync($('audio').currentTime);animate()}})
  }
  function center(smooth=true){
    const line=lines.children[lineIndex]
    if(!open()||!line||!follow)return
    // Snap to whole rows and allow the scroll bounds to clamp at both ends.
    // Do not leave half the lyrics panel blank during the intro or outro.
    const rowHeight=line.offsetHeight||1
    const above=Math.max(0,Math.floor(lines.clientHeight/rowHeight/2))
    lines.scrollTo({top:line.offsetTop-above*rowHeight,
      behavior:smooth&&!matchMedia('(prefers-reduced-motion: reduce)').matches?'smooth':'instant'})
  }
  function sync(seconds){
    if(!timed.length)return
    const now=seconds*1000-adjustMs
    let lo=0, hi=timed.length
    while(lo<hi){
      const mid=(lo+hi)>>>1
      if(timed[mid].start_ms<=now)lo=mid+1
      else hi=mid
    }
    if(lo-1===lineIndex)return
    lines.children[lineIndex]?.classList.remove('dk-on')
    lineIndex=lo-1
    lines.children[lineIndex]?.classList.add('dk-on')
    center()
  }
  function setFollow(v){
    follow=v
    $('[data-dk="follow"]').hidden=v
    if(v)center()
  }
  const offsetKey=()=> 'offset:'+current().id+':'+revision
  function setOffset(value){
    adjustMs=Math.max(-10000,Math.min(10000,Number(value)||0))
    $('.dk-timing output').textContent=(adjustMs>0?'+':'')+(adjustMs/1000).toFixed(1)+' 秒'
    save(offsetKey(),adjustMs)
    setFollow(true)
    sync(state().current)
  }
  function emptyLyrics(title,hint=''){
    lines.className='dk-lines dk-empty'
    const symbol=node('span','','dk-sound')
    symbol.innerHTML=icon('wave')
    lines.replaceChildren(symbol,node('strong',title),node('span',hint))
  }
  async function loadLyrics(t){
    const id=++lyricEpoch
    lineIndex=-1
    timed=[]
    revision=''
    adjustMs=0
    lines.scrollTop=0
    setFollow(true)
    $('.dk-timing').hidden=$('[data-dk="timing"]').hidden=$('[data-dk="report"]').hidden=true
    $('.dk-line-mode').textContent='歌词'
    emptyLyrics('正在载入歌词…')
    if(t.kind==='video')return
    const stale=()=>!alive()||id!==lyricEpoch||current()!==t
    const timer=setTimeout(()=>{if(!stale())emptyLyrics(t.title,t.artist)},1800)
    try{
      const doc=await api(mediaPath('lyrics',t.id))
      if(stale())return
      if(doc.id!==t.id||t.lyric_revision!=null&&doc.revision!==t.lyric_revision)throw Error('changed')
      if(doc.status==='none'||doc.status==='review'){
        const instrumental=t.instrumental||t.tags?.some(x=>['纯音乐','轻音乐','器乐','伴奏'].includes(x))||t.form==='伴奏'
        return emptyLyrics(instrumental?'轻音乐 / 器乐，请欣赏':doc.status==='review'?'歌词尚待核对':'暂无本地歌词',instrumental?'这首曲目通常没有人声歌词。':(t.album||''))
      }
      if(!['synced','static'].includes(doc.status)||!doc.revision||!Array.isArray(doc.lines)||
        !doc.lines.length||!doc.lines.every(l=>typeof l.text==='string'))throw Error('invalid')
      const synced=doc.status==='synced'&&doc.lines.length>1&&doc.lines.every((l,i)=>
        Number.isSafeInteger(l.start_ms)&&l.start_ms>=0&&(!i||l.start_ms>=doc.lines[i-1].start_ms)&&
        (!t.duration||l.start_ms<=t.duration*1000))
      const rows=lyricRows(doc.lines,synced)
      revision=doc.revision
      if(synced&&rows.length>1)timed=rows
      $('.dk-line-mode').textContent=timed.length?'同步歌词':'静态歌词'
      $('[data-dk="report"]').hidden=false
      $('[data-dk="timing"]').hidden=!timed.length
      lines.className='dk-lines '+(timed.length?'dk-synced':'dk-plain')
      lines.replaceChildren(...rows.map(l=>{
        const el=node(timed.length?'button':'p',l.text,l.echo?'dk-echo':'')
        if(timed.length)el.onclick=()=>{
          if(stale())return
          setFollow(true)
          engine().seek((l.start_ms+adjustMs)/1000)
          center(false)
        }
        return el
      }))
      if(timed.length){
        setOffset(read(offsetKey(),0))
        center(false)
        animate()
      }
    }catch{if(!stale())emptyLyrics('歌词暂时不可用','请重新打开这首歌后重试')}
    finally{clearTimeout(timer)}
  }

  function renderQueue(){
    const s=state(), rows=$('.dk-queue-rows')
    $('.dk-queue-head span').textContent=(s.index+1)+' / '+s.queue.length+(plans[kind]?.pages.length?' · 自动续播':'')
    rows.replaceChildren(...s.queue.map((t,i)=>{
      const row=node('div','','dk-row')
      const pick=node('button','','dk-pick')
      const thumb=node('span',String(i+1).padStart(2,'0'),'dk-number')
      const active=i===s.index
      if(active){row.classList.add('dk-current');thumb.innerHTML=icon('wave')}
      const ident=node('span','','dk-ident')
      ident.append(node('strong',t.title),node('span',t.artist))
      pick.append(thumb,ident,node('time',time(t.duration)))
      pick.onclick=()=>{engine().select(i);closeQueue()}
      const drop=node('button','','dk-btn')
      drop.innerHTML=icon('close')
      drop.title='从队列移除'
      drop.setAttribute('aria-label','从队列移除 '+t.title)
      drop.onclick=()=>{
        order[kind]=order[kind].filter(k=>k!==t.id)
        engine().remove(i)
      }
      row.append(pick,drop)
      return row
    }))
    rows.scrollTop=Math.max(0,s.index*62-124)
  }
  function closeQueue(){sheet.hidden=scrim.hidden=true}
  const actions={
    show, hide:()=>close(), closeQueue,
    queue:()=>{
      sheet.hidden=scrim.hidden=!sheet.hidden
      if(!sheet.hidden){renderQueue();$('[data-dk="closeQueue"].dk-btn').focus({preventScroll:true})}
    },
    favorite:async()=>{try{await favorite(current());refresh()}catch{notice('收藏失败，请稍后重试')}},
    detail:()=>leave(t=>detail(t)),
    artist:()=>leave(t=>artist(t.artist)),
    mode:changeMode, toggle:()=>{
      if(kind==='video'&&!open())show()
      engine().toggle()
    },
    next:()=>engine().next(), prev:()=>engine().prev(),
    forward:()=>engine().seek(state().current+30),
    back:()=>engine().seek(state().current-10),
    mute:()=>{
      if(state().volume>0){beforeMute=state().volume;engine().setVolume(0)}
      else engine().setVolume(beforeMute)
    },
    follow:()=>setFollow(true),
    timing:()=>{$('.dk-timing').hidden=!$('.dk-timing').hidden; center(false)},
    earlier:()=>setOffset(adjustMs-200),
    later:()=>setOffset(adjustMs+200),
    reset:()=>setOffset(0),
    report:async()=>{
      if(!current()||!revision)return
      const id=current().id, token=revision
      try{
        await api('/api/feedback',{id,revision:token})
        if(current()?.id===id&&token===revision)notice('已提交歌词纠错')
      }catch{notice('暂时无法提交歌词纠错')}
    }
  }
  bind(root,'click',event=>{
    const b=event.target.closest('[data-dk]')
    if(b&&current())actions[b.dataset.dk]?.()
  })
  bind(root,'input',event=>{
    const key=event.target.dataset.dkInput
    if(key==='volume')engine().setVolume(+event.target.value)
    if(key==='seek'){
      setFollow(true)
      engine().seek(+event.target.value)
    }
  })
  bind(window,'resize',()=>center(false))
  bind(window,'pagehide',()=>saveTime(state()))
  for(const type of ['wheel','touchmove','keydown'])bind(lines,type,e=>{
    if(type==='keydown'&&!['ArrowUp','ArrowDown','PageUp','PageDown','Home','End'].includes(e.key))return
    if(timed.length)setFollow(false)
  },{passive:true})
  bind(document,'keydown',e=>{
    if(e.defaultPrevented||document.fullscreenElement||!current())return
    if(e.key==='Escape'&&(!sheet.hidden||open())){
      e.stopPropagation()
      e.preventDefault()
      if(!sheet.hidden)closeQueue()
      else close()
      return
    }
    if(!open()||e.altKey||e.ctrlKey||e.metaKey||e.target.matches('input,textarea,select,[contenteditable=true]'))return
    if(e.code==='Space'&&!e.target.closest('button')){e.preventDefault();engine().toggle()}
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
      e.preventDefault()
      engine().seek(state().current+(e.key==='ArrowLeft'?-5:5))
    }
  },{capture:true})
  function destroy(){
    if(!alive())return
    saveTime(state())
    const active=engine()
    if(history.state?.sunrainDeck){
      const {sunrainDeck,...other}=history.state
      history.replaceState(other,'')
    }
    life.abort();clearTimeout(prepareTimer)
    clearTimeout(noticeTimer)
    cancelAnimationFrame(raf)
    active.focus(true)
    for(const p of Object.values(players))p.reset()
    try{
      if(navigator.mediaSession){
        navigator.mediaSession.metadata=null
        navigator.mediaSession.playbackState='none'
      }
    }catch{}
    root.replaceChildren()
    root.classList.remove('sr-deck','dk-video','dk-playing')
    document.body.classList.remove('has-deck','deck-open')
  }
  engine().focus()
  engine().setVolume(+read('volume',1))
  return {restore,play,extend,next,show,hide:()=>close(),destroy,current,refresh,toggle:actions.toggle,pause:()=>engine().pause(),
    replace,reconcile,isOpen:open}
}
