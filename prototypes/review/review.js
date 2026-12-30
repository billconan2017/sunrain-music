// SPDX-License-Identifier: GPL-3.0-only
// Fictional examples for this offline prototype. This page never reads or writes files.
'use strict'

const $ = (id) => document.getElementById(id)
const narrow = matchMedia('(max-width: 920px)')
const columns = ['曲名', '歌手', '专辑', '年份', '曲序']
const states = {pending: '待审', passed: '已通过', returned: '已退回', all: '全部'}
const issues = ['标签缺失', '版本冲突', '低匹配度']
const samples = [
  [0, '03:46', 'FLAC', ['潮线以南', '岬角来信', '', '', '02'],
    [94, '潮线以南', '岬角来信', '玻璃岛手记', '2024', '02'],
    [78, '潮线以南（现场）', '岬角来信', '候潮之夜', '2025', '07']],
  [1, '04:12', 'MP3', ['苔藓天台 Demo', '折页电台', '晴空样带', '2021', '06'],
    [83, '苔藓天台', '折页电台', '长夏折页', '2022', '04'],
    [96, '苔藓天台（样带）', '折页电台', '晴空样带', '2021', '06']],
  [2, '02:58', 'FLAC', ['十一月的橘灯', '', '柑橘来客', '', ''],
    [61, '十一月橘灯', '琥珀邮差', '柑橘来客', '2023', '08'],
    [86, '十一月的橘灯', '南风裁缝店', '岛边的橘子', '2024', '01']],
  [0, '05:03', 'FLAC', ['雾色候车室', '迟早回声', '第六座站台', '', ''],
    [95, '雾色候车室', '迟早回声', '第六座站台', '2020', '03'],
    [81, '雾色候车室（重录）', '迟早回声', '北站重访', '2026', '05']],
  [1, '03:27', 'MP3', ['风在抄写', '蓝柳公社', '铅笔与海', '2023', '09'],
    [72, '风在抄写（不插电）', '蓝柳公社', '雨前练习', '2025', '02'],
    [91, '风在抄写', '蓝柳公社', '铅笔与海', '2023', '09']],
  [0, '04:38', 'FLAC', ['月台漂移', '山影收发室', '', '', ''],
    [89, '月台漂移', '山影收发室', '山隙观测', '', '04'],
    [67, '月台漂移（器乐版）', '山影收发室', '无字星图', '2025', '08']],
  [0, '03:06', 'MP3', ['青檐的雨钟', '纸筒星群', '青檐', '', '01'],
    [98, '青檐的雨钟', '纸筒星群', '青檐', '2025', '01'],
    [82, '青檐的雨钟', '纸筒星群', '花房试听会', '2024', '05'], 'passed'],
  [2, '03:55', 'FLAC', ['松针信号', '小岛色谱', '', '', ''],
    [54, '松针信号', '松涛采样组', '慢慢偏北', '2022', '07'],
    [74, '松针信号', '小岛色谱', '绿墙附近', '2023', '05'], 'returned'],
]

// Draw a small print for each fictional album from paths and solid inks.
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
function examples() {
  return samples.map(([issue,time,format,original,first,second,state='pending'],id) => ({
    id, issue, time, format, original, candidates:[first,second], state,
    values:first.slice(1), manual:new Set(), take:0, busy:false,
    reason: state === 'returned' ? '候选歌手与原始标签不符，请核对发行信息。' : '',
  }))
}
let rows = examples()
let current = rows[0]
let tab = 'pending'
let visible = []
let toastTimer
let dialogTarget

function node(tag, cls, text) {
  const el = document.createElement(tag)
  if (cls) el.className = cls
  if (text != null) el.textContent = text
  return el
}
function tell(text) {
  $('message').textContent = text
  $('toast').hidden = false
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { $('toast').hidden = true }, 2600)
}
function selectRow(row, focus=false) {
  current = row
  for (const button of $('list').children) {
    button.setAttribute('aria-current', String(button.id === 'row-' + row.id))
  }
  if (narrow.matches) {
    document.body.classList.add('inspecting')
    window.scrollTo(0,0)
    $('detail').focus({preventScroll:true})
  } else if (focus) {
    $('row-' + row.id).scrollIntoView({block:'nearest'})
  }
  inspect()
}
function back() {
  document.body.classList.remove('inspecting')
  if (current) $('row-' + current.id)?.focus()
}
function renderList() {
  const counts = {pending:0, passed:0, returned:0, all:rows.length}
  for (const row of rows) counts[row.state]++
  const done = rows.length - counts.pending
  $('progress').max = rows.length
  $('progress').value = done
  $('done').textContent = done + ' / ' + rows.length
  $('tabs').replaceChildren()
  for (const [key,label] of Object.entries(states)) {
    const btn = node('button','',label)
    btn.append(node('span','',counts[key]))
    btn.setAttribute('aria-pressed',String(key === tab))
    btn.onclick = () => {tab = key; renderList(); $('tabs').querySelector('[aria-pressed=true]').focus()}
    $('tabs').append(btn)
  }
  const query = $('query').value.trim().toLowerCase()
  const filter = $('filter').value
  visible = rows.filter(r => (tab==='all' || r.state===tab) && (!filter || issues[r.issue]===filter)
    && [...r.original,...r.values].join(' ').toLowerCase().includes(query))
  if (!visible.includes(current)) current = visible[0]
  $('list').replaceChildren()
  $('column').textContent = tab === 'pending' ? '问题' : tab === 'all' ? '问题 / 状态' : '状态'
  $('empty').hidden = !!visible.length
  $('summary').textContent = '当前 ' + visible.length + ' 首  ·  共 ' + rows.length + ' 首模拟曲目'
  visible.forEach(row => {
    const btn = node('button','line song')
    btn.id = 'row-' + row.id
    btn.setAttribute('aria-current',String(current === row))
    const tune = node('span','tune')
    tune.innerHTML = artwork(row.id)
    const title = node('span')
    const data = row.state === 'passed' ? row.values : row.original
    title.append(node('strong','',data[0]), node('small','',data[1] || '歌手待补录'))
    tune.append(title)
    const label = row.state === 'pending' ? issues[row.issue] : states[row.state]
    btn.append(node('span','num',String(row.id+1).padStart(2,'0')), tune,
      node('span','issue v' + row.issue + ' ' + row.state,label), node('span','duration',row.time))
    btn.onclick = () => selectRow(row)
    $('list').append(btn)
  })
  inspect()
}

function field(row, index, editing) {
  const wrap = node('div','matrix field')
  const title = columns[index]
  const original = row.original[index]
  const label = node('label','',title)
  const input = node('input')
  label.htmlFor = input.id = 'edit-' + index
  input.value = row.values[index]
  input.placeholder = editing ? '手工补录' : '未填写'
  input.maxLength = 70
  input.readOnly = !editing
  input.required = index < 2
  if (input.required) input.pattern = '.*\\S.*'
  input.disabled = row.busy
  if (index > 2) {
    input.inputMode = 'numeric'
    input.pattern = index === 3 ? '[1-9][0-9]{3}' : '0*[1-9][0-9]{0,2}'
    input.title = index === 3 ? '请填写四位年份' : '请填写 1 至 999 的曲序'
    input.maxLength = index === 3 ? 4 : 3
  }
  function color() {
    input.className = row.manual.has(index) ? 'manual' : (input.value!==original ? 'different' : '')
  }
  color()
  input.oninput = () => {
    input.setCustomValidity(input.required && !input.value.trim() ? '请填写' + title : '')
    row.values[index] = input.value
    if (input.value === row.candidates[row.take][index+1]) row.manual.delete(index)
    else row.manual.add(index)
    color()
  }
  const left = node('div','source')
  left.append(node('span',original ? '' : 'absent', original || '未填写'))
  if (editing && original) {
    const use = node('button')
    use.type='button'
    use.title = '采用原' + title
    use.setAttribute('aria-label',use.title)
    use.innerHTML = '<svg class="i"><use href="#icon-arrow"/></svg>'
    use.disabled = row.busy
    use.onclick = () => { input.value = original; input.oninput(); input.focus() }
    left.append(use)
  }
  wrap.append(label,left,input)
  return wrap
}
function inspect() {
  const row = current
  const position = visible.indexOf(row)
  $('inspector').hidden = !row
  $('placeholder').hidden = !!row
  $('position').textContent = (position+1) + ' / ' + visible.length
  $('prev').disabled = position <= 0
  $('next').disabled = position < 0 || position >= visible.length-1
  if (!row) return
  const editing = row.state === 'pending'
  const data = row.state === 'passed' ? row.values : row.original
  $('badge').dataset.state = row.state
  $('badge').textContent = states[row.state] + ' · ' + issues[row.issue]
  $('art').innerHTML = artwork(row.id)
  $('track').textContent = data[0]
  $('artist').textContent = data[1] || '歌手待补录'
  $('file').textContent = [row.format,row.time,'青屿样本 ' + String(row.id+1).padStart(2,'0')].join('  /  ')
  $('confidence').textContent = row.busy ? '模拟匹配中…' : '匹配度 ' + row.candidates[row.take][0] + '%'
  $('edition').textContent = row.busy ? '' : '模拟候选 ' + (row.take+1) + ' / 2'
  $('rematch').hidden = !editing
  $('rematch').disabled = $('approve').disabled = $('reject').disabled = row.busy
  $('approve').hidden = $('reject').hidden = !editing
  $('reopen').hidden = editing
  $('destination').textContent = editing ? '候选值 · 可编辑' : row.state==='passed' ? '已通过的值' : '退回时的值'
  $('fields').replaceChildren(...columns.map((_,i) => field(row,i,editing)))
  $('tip').textContent = editing ? '曲名、歌手必填。浅绿为差异，浅黄为手改。重配保留手改值。' : '模拟结果仅在本页保留。'
  $('reason').hidden = row.state !== 'returned'
  $('reason').textContent = '退回原因：' + row.reason
}

function decide(row,state,reason='') {
  if (row.busy || current !== row) return
  const ordering = [...visible.slice(visible.indexOf(row)+1),...visible]
  row.state = state
  row.reason = reason
  const next = ordering.find(r => r.state==='pending')
  current = state==='pending' ? row : next
  if (state==='pending') tab = 'pending'
  renderList()
  if (next && current===next) selectRow(current,true)
  else if (narrow.matches) back()
  tell((state==='pending' ? '已移回待审' : states[state]) + ' · ' + row.original[0])
}
function confirmAction(row) {
  dialogTarget = row
  $('dialog-title').textContent = row ? '退回曲目' : '重置演示？'
  $('dialog-description').textContent = row ? '《' + row.original[0] + '》将移至已退回。' : '将清空本次模拟的所有修改，恢复初始样本。'
  $('reason-box').hidden = !row
  $('reason-input').required = !!row
  $('reason-input').value = ''
  $('reason-input').setCustomValidity('')
  $('commit').textContent = row ? '确认退回' : '确认重置'
  $('dialog').showModal()
  if (row) $('reason-input').focus()
}
$('review').onsubmit = e => {
  e.preventDefault()
  if (current?.state !== 'pending' || current.busy) return
  current.values = current.values.map(v=>v.trim())
  decide(current,'passed')
}
$('reject').onclick = () => confirmAction(current)
$('reopen').onclick = () => decide(current,'pending')
$('reset').onclick = () => confirmAction(null)
$('cancel').onclick = () => $('dialog').close()
$('reason-input').oninput = e => e.target.setCustomValidity(e.target.value.trim() ? '' : '请填写退回原因')
$('confirm').onsubmit = e => {
  e.preventDefault()
  $('dialog').close()
  if (dialogTarget) return decide(dialogTarget,'returned',$('reason-input').value.trim())
  rows = examples()
  tab = 'pending'
  current = rows[0]
  $('query').value = $('filter').value = ''
  back()
  renderList()
  tell('演示已重置')
}
$('rematch').onclick = () => {
  const row = current
  if (!row || row.busy || row.state !== 'pending') return
  row.busy = true
  inspect()
  setTimeout(() => {
    if (!rows.includes(row)) return
    row.busy = false
    row.take = 1 - row.take
    row.values = row.values.map((v,i)=> row.manual.has(i) ? v : row.candidates[row.take][i+1])
    if (current === row) {
      inspect()
      tell(row.manual.size ? '已切换模拟候选，手改值已保留' : '已切换模拟候选')
    }
  },450)
}
$('prev').onclick = () => selectRow(visible[visible.indexOf(current)-1],true)
$('next').onclick = () => selectRow(visible[visible.indexOf(current)+1],true)
$('dismiss').onclick = () => { $('toast').hidden = true }
$('query').oninput = $('filter').onchange = renderList
$('back').onclick = back
$('clear').onclick = () => {
  tab='all'
  $('query').value = $('filter').value = ''
  renderList()
}
renderList()
