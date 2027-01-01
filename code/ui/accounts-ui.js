// SPDX-License-Identifier: GPL-3.0-only
// One in-page dialog. Account names are always text, never HTML or selectors.
const css = `
dialog.sr-users{
  --ink:#f4f5f7;--mute:#b4bac7;--line:#353942;--panel:#1b1d23;--well:#13151a;
  --mint:#a5edcb;--wash:#243a33;--warn:#ffb5a9;
  width:min(620px,calc(100vw - 32px));max-width:100vw;max-height:88vh;max-height:88dvh;
  background:var(--panel);color:var(--ink);border:1px solid var(--line);color-scheme:dark;
  border-radius:22px;padding:0;margin:auto;box-shadow:0 24px 96px #0007;font:inherit;
  font-size:14px;line-height:1.5;overscroll-behavior:contain;
}
.sr-users[open]{display:flex;flex-direction:column}
.sr-users:not([open]),.sr-users [hidden]{display:none!important}
.sr-users::backdrop{background:#04070bc4;backdrop-filter:blur(5px)}
.sr-users *{box-sizing:border-box;min-width:0}
.sr-users :is(h2,p,form){margin:0}
.sr-users :is(button,input){color:inherit;font:inherit}
.sr-users button{
  cursor:pointer;padding:8px 12px;border-radius:10px;background:none;border:1px solid transparent;
  display:inline-flex;align-items:center;justify-content:center;gap:6px;white-space:nowrap;min-height:38px;
}
.sr-users button:hover{background:#ffffff0d}
.sr-users button:disabled{cursor:wait;opacity:.55}
.sr-users :is(input,button):focus-visible{outline:2px solid var(--mint);outline-offset:2px}
.sr-users button.u-main{background:var(--mint);color:#10251d;font-weight:650}
.sr-users button.u-main:hover{background:#beffdf}
.sr-users button.u-outline{border-color:var(--line)}
.sr-users button.u-danger{color:var(--warn)}
.sr-users button.u-danger:hover{background:#ff756915}
.sr-users :is(header,.u-tabs,.u-buttons,.u-row,.u-summary){display:flex;align-items:center;gap:10px}
.sr-users header{justify-content:space-between;padding:20px 23px 16px;border-bottom:1px solid var(--line)}
.sr-users h2{font-size:21px;letter-spacing:-.3px;color:var(--ink);font-weight:650}
.sr-users .u-close{width:38px;padding:0;color:var(--mute);background:#ffffff08;border-radius:50%}
.sr-users .u-close svg{width:17px;height:17px;stroke:currentColor;stroke-width:2}
.sr-users .u-content{padding:18px 24px 22px;overflow:auto;scrollbar-width:thin;min-height:150px}
.sr-users .u-tabs{gap:3px;margin-bottom:12px}
.sr-users .u-tabs button{font-size:13px}
.sr-users .u-tabs button[aria-pressed=true]{color:var(--mint);background:var(--wash)}
.sr-users .u-tabs .u-main{margin-left:auto}
.sr-users .u-row{padding:16px 0;gap:12px}
.sr-users .u-row+.u-row{border-top:1px solid var(--line)}
.sr-users .u-who{flex:1;line-height:1.5;overflow-wrap:anywhere}
.sr-users .u-who strong{font-size:15px}
.sr-users .u-who small{font-size:12px;display:block;margin-top:2px;color:var(--mute)}
.sr-users .u-summary{background:var(--well);padding:13px;margin-bottom:18px;border-radius:13px}
.sr-users .u-avatar{display:grid;place-items:center;color:var(--mint);background:var(--wash);
  width:40px;height:40px;border-radius:50%;flex:none;font-weight:650;font-size:17px}
.sr-users .u-disabled{color:var(--mute);background:var(--line)}
.sr-users .u-note,.sr-users .u-feedback{color:var(--mute);font-size:13px}
.sr-users .u-note{padding-top:13px;border-top:1px solid var(--line)}
.sr-users .u-feedback{color:var(--mint);padding:12px 0 2px}
.sr-users [role=alert]{color:var(--warn)}
.sr-users .u-empty{padding:30px 6px;text-align:center;color:var(--mute)}
.sr-users label{display:block;margin:14px 0}
.sr-users input{display:block;width:100%;padding:12px 14px;background:var(--well);
  font-size:16px;border:1px solid var(--line);border-radius:10px;margin-top:6px}
.sr-users input::placeholder{color:var(--mute);font-size:14px}
.sr-users .u-buttons{justify-content:flex-end;gap:6px;flex-wrap:wrap}
.sr-users form .u-buttons{margin-top:18px}
.sr-users .u-row .u-buttons button{font-size:13px;padding:8px 10px}
.sr-users .u-hint{font-size:13px;color:var(--mute);margin-top:8px}
@media(max-width:540px){
  dialog.sr-users{width:calc(100vw - 20px);border-radius:18px;max-height:92dvh}
  .sr-users header{padding:13px 15px}.sr-users h2{font-size:19px}
  .sr-users .u-content{padding:14px 15px 18px}.sr-users button{min-height:42px}
  .sr-users .u-row{gap:10px;flex-wrap:wrap;padding:13px 0}
  .sr-users .u-row .u-buttons{width:100%;margin-left:50px;justify-content:flex-start}
  .sr-users .u-tabs{flex-wrap:wrap;gap:3px}
  .sr-users .u-tabs button{padding-inline:8px;font-size:13px}
}
`

const labels = {add:'新建账号', approve:'通过申请', reject:'驳回申请',
  change:'修改密码', reset:'重设密码', disable:'停用账号', enable:'恢复账号'}
const success = {add:'已创建听众账号', approve:'已通过申请并创建账号', reject:'已驳回申请',
  reset:'已重设密码', disable:'已停用账号', enable:'已恢复账号'}
const help = {
  add:'新账号只能听歌和管理自己的收藏、歌单。请将初始密码私下交给本人。',
  approve:'请先核实申请人身份，再设置初始密码并私下告知本人。',
  reject:'驳回后这条申请会从列表移除。申请人可以重新提交。',
  reset:'保存后旧密码立即失效，使用该账号的设备需要重新登录。',
  change:'保存后所有设备将退出此账号，请用新密码重新登录。收藏、歌单和播放记录会保留。',
  disable:'该账号将无法继续使用。已保存的收藏、歌单和播放历史会保留。',
  enable:'恢复后可使用原密码登录，收藏、歌单和播放历史不变。'
}

function el(tag, cls='', text=''){
  const node=document.createElement(tag)
  if(cls) node.className=cls
  if(text) node.textContent=text
  return node
}
function button(label, cls, action){
  const b=el('button',cls,label)
  b.type='button'
  b.onclick=action
  return b
}
function identity(name, hint, disabled=false){
  const avatar=el('span','u-avatar'+(disabled?' u-disabled':''),Array.from(name)[0]?.toUpperCase())
  avatar.setAttribute('aria-hidden','true')
  const who=el('div','u-who')
  who.append(el('strong','',name),el('small','',hint))
  return [avatar,who]
}
export function validPassword(value){
  const length=Array.from(value).length
  return length>=6 && length<=128 && value===value.trim() && !/[\p{C}\p{Z}]/u.test(value.replaceAll(' ',''))
}
function message(error){
  const status=error?.status || error?.code
  return ({400:'请检查用户名和密码格式。',401:'会话已失效，请重新登录。',
    403:'当前账号没有此操作权限。',404:'申请已处理，请返回刷新。',
    409:'用户名已被使用或申请已变化，请刷新列表。',429:'请求过于频繁，请稍候再试。'})[status]
    || '暂时无法完成操作，请检查连接，刷新后再试。'
}

export function accounts({api,toast,user,direct=false,onPasswordChanged}){
  if(document.querySelector('dialog.sr-users[open]')) return
  const modal=el('dialog','sr-users')
  modal.setAttribute('aria-labelledby','sr-users-heading')
  const title=el('h2','','账号管理')
  title.id='sr-users-heading'
  const head=el('header')
  const close=button('','u-close',()=>modal.close())
  close.setAttribute('aria-label','关闭账号管理')
  close.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M19 5 5 19"/></svg>'
  head.append(title,close)
  const pane=el('div','u-content')
  modal.append(el('style','',css),head,pane)
  document.body.append(modal)
  let state,tab='users',busy=false,editing=false
  const leave=()=>modal.close()
  const cancelEdit=()=>{if(direct) leave();else{list();close.focus()}}
  window.addEventListener('hashchange',leave)
  modal.onclose=()=>{
    window.removeEventListener('hashchange',leave)
    pane.replaceChildren()
    modal.remove()
  }
  modal.oncancel=event=>{
    if(busy || editing){
      event.preventDefault()
      if(!busy) cancelEdit()
    }
  }
  modal.showModal()

  function reset(heading){
    title.textContent=heading
    pane.replaceChildren()
    pane.scrollTop=0
  }
  function list(note=''){
    editing=false
    reset('账号管理')
    const tabs=el('div','u-tabs')
    for(const [key,label] of [['users','账号'],['pending','申请']]){
      const b=button(label+' '+state[key].length,'',()=>{tab=key;list();tabsFocus()})
      b.setAttribute('aria-pressed',String(tab===key))
      tabs.append(b)
    }
    function tabsFocus(){pane.querySelector('[aria-pressed=true]')?.focus()}
    tabs.append(button('＋ 新建账号','u-main',()=>edit('add')))
    pane.append(tabs)
    if(note){
      const done=el('p','u-feedback',note)
      done.setAttribute('role','status')
      pane.append(done)
    }
    if(tab==='pending' && !state.pending.length) pane.append(el('p','u-empty','暂时没有待处理的注册申请'))
    for(const record of state[tab]){
      const row=el('div','u-row'), actions=el('div','u-buttons')
      const name=record.username || record.user
      if(tab==='pending'){
        const date=new Date(record.createdAt).toLocaleString('zh-CN',{hour12:false})
        row.append(...identity(name,date+(record.hasPassword?' · 已自设密码':' · 需设置初始密码')))
        actions.append(button('驳回','u-danger',()=>edit('reject',name,record.id)),
          button('通过申请','u-outline',()=>record.hasPassword?approve(record):edit('approve',name,record.id)))
      }else{
        const self=record.admin && name===user
        const fixed=record.admin
        const role=record.admin?'管理员':'听众'
        row.append(...identity(name,[role,record.enabled?'已启用':'已停用',self?'当前账号':fixed?'受保护':''].filter(Boolean).join(' · '),!record.enabled))
        if(self) actions.append(button('修改密码','u-outline',()=>edit('change',name)))
        if(!fixed) actions.append(button('重设密码','u-outline',()=>edit('reset',name)),
          record.enabled?button('停用','u-danger',()=>edit('disable',name)):button('恢复','u-main',()=>edit('enable',name)))
      }
      if(actions.childElementCount) row.append(actions)
      pane.append(row)
    }
    pane.append(el('p','u-note',tab==='pending'?'请先核实申请人身份。已自设密码的申请通过后即可登录。':'管理员可修改自己的密码，也可为听众重设密码。'))
  }

  async function approve(record){
    if(busy)return
    busy=true
    const controls=[close,...pane.querySelectorAll('button')]
    for(const control of controls)control.disabled=true
    pane.querySelector('.u-feedback')?.remove()
    try{
      await api('/api/users',{action:'add',username:record.username||record.user,request:record.id})
      if(!modal.open)return
      toast?.(success.approve)
      await load(success.approve)
    }catch(error){
      if(!modal.open)return
      const warning=el('p','u-feedback',message(error))
      warning.setAttribute('role','alert')
      pane.prepend(warning)
      pane.scrollTop=0
    }finally{
      busy=false
      for(const control of controls)control.disabled=false
    }
  }

  async function load(note=''){
    editing=false
    reset('账号管理')
    pane.append(el('p','u-empty','正在读取账号…'))
    try{
      state=await api('/api/users')
      if(modal.open) list(note)
    }catch(error){
      if(!modal.open) return
      const warning=el('p','u-empty',message(error))
      warning.setAttribute('role','alert')
      pane.replaceChildren(warning,button('重新加载','u-outline',()=>load(note)))
    }
  }
  function edit(mode,name='',request){
    editing=true
    reset(labels[mode])
    const change=mode==='change'
    const form=el('form')
    const warning=el('p','u-feedback')
    warning.setAttribute('role','alert')
    warning.hidden=true
    function field(label,placeholder,password=false){
      const group=el('label','',label),input=el('input')
      input.autocomplete=password?'new-password':'off'
      input.placeholder=placeholder
      input.required=true
      input.type=password?'password':'text'
      input.spellcheck=false
      input.maxLength=password?256:32
      group.append(input)
      form.append(group)
      return input
    }
    if(name){
      const summary=el('div','u-summary')
      summary.append(...identity(name,change?'管理员 · 当前账号':request?'注册申请':'听众账号'))
      form.append(summary)
    }
    const username=name?null:field('用户名','3 至 32 位汉字、字母或数字')
    if(change){
      const login=el('input')
      login.type='hidden'
      login.autocomplete='username'
      login.value=name
      form.append(login)
    }
    const current=change?field('当前密码','输入当前密码',true):null
    if(current){
      current.autocomplete='current-password'
      current.maxLength=160
    }
    const needsPassword=change || ['add','approve','reset'].includes(mode)
    const password=needsPassword?field(change || mode==='reset'?'新密码':'初始密码','请设置 6 至 128 位独立密码',true):null
    const repeat=needsPassword?field(change?'确认新密码':'确认密码','再次输入密码',true):null
    const actions=el('div','u-buttons')
    const submit=el('button', ['reject','disable'].includes(mode)?'u-danger u-outline':'u-main',labels[mode])
    submit.type='submit'
    const cancel=button('取消','u-outline',cancelEdit)
    actions.append(cancel,submit)
    form.append(el('p','u-hint',help[mode]),warning,actions)
    pane.append(form)
    ;(current || username || password || cancel).focus()

    function invalid(text,input){
      warning.textContent=text
      warning.hidden=false
      input?.focus()
    }
    form.onsubmit=async event=>{
      event.preventDefault()
      if(busy) return
      const user=name || username.value.trim()
      if(!/^[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff_.-]{2,31}$/.test(user))
        return invalid('用户名需要 3 至 32 位。首位外可以使用下划线、点或短横线。',username)
      if(password && !validPassword(password.value))
        return invalid('密码须为 6 至 128 个可打印字符，首尾不留空格。',password)
      if(change && current.value===password.value) return invalid('新密码不能与当前密码相同。',password)
      if(password && password.value!==repeat.value) return invalid('两次输入的密码不一致。',repeat)
      const data=change?{current_password:current.value,new_password:password.value}
        :{action:mode==='approve'?'add':mode,username:user}
      if(request!==undefined) data.request=request
      if(password && !change) data.password=password.value
      const controls=[close,...form.elements]
      for(const c of controls) c.disabled=true
      warning.hidden=true
      busy=true
      try{
        if(change) await api('/api/password',data)
        else await api('/api/users',data)
      }catch(error){
        invalid(change && error.status===400?error.message:message(error))
        return
      }finally{
        delete data.password
        delete data.current_password
        delete data.new_password
        if(current) current.value=''
        if(password) password.value=repeat.value=''
        busy=false
        for(const c of controls) c.disabled=false
      }
      if(change){
        leave()
        onPasswordChanged()
        return
      }
      if(!modal.open) return
      toast?.(success[mode])
      if(mode==='add') tab='users'
      await load(success[mode])
      if(modal.open) close.focus()
    }
  }
  if(direct) edit('change',user)
  else load()
}
