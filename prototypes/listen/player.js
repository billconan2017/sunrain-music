// SPDX-License-Identifier: GPL-3.0-only
// This prototype keeps selected files inside the browser. No uploads or persistent storage.
'use strict'
const $ = (id) => document.getElementById(id)
const audio = document.querySelector('audio')
const examples = [
  ['海岸练习 01', '岚屿小组', '往南的云', '录音室版', '作曲 · 许岑青'],
  ['海岸练习 01', '岚屿小组', '岸边专场', '现场版', '作曲 · 许岑青'],
  ['玻璃桥的颜色', '灰蓝合奏团', '', '器乐版', '作曲 · 乔南辰'],
  ['秋月航线', '小纸舟乐队', '沿途笔记', '专辑版'],
].map(([title, artist, album, version, credit]) => ({ title, artist, album, version, credit }))

let songs = examples, index = 0, activeUrl = ''
function clearAudio() {
  audio.pause()
  audio.removeAttribute('src')
  audio.load()
  if (activeUrl) URL.revokeObjectURL(activeUrl)
  activeUrl = ''
}
function start() {
  const url = activeUrl
  audio.play().catch((e) => {
    if (url === activeUrl && e.name !== 'AbortError') $('state').textContent = '无法自动播放，请检查格式或点击播放。'
  })
}
function select(at, autoplay = true) {
  index = (at + songs.length) % songs.length
  const s = songs[index]
  $('title').textContent = s.title
  $('art').className = 'tone' + index % 4
  $('credit').textContent = [[s.artist, s.album].filter(Boolean).join(' · '), s.version, s.credit].filter(Boolean).join('\n')
  Array.from($('list').children).forEach((el, i) => el.setAttribute('aria-pressed', String(i === index)))
  audio.hidden = $('play').hidden = !s.file
  $('state').textContent = s.file ? '本机音频 · 尚未匹配歌词' : '示例资料 · 未附音频'
  if (!s.file) return
  clearAudio()
  activeUrl = audio.src = URL.createObjectURL(s.file)
  if (autoplay) start()
}
function renderList() {
  $('list').replaceChildren()
  songs.forEach((s, i) => {
    const btn = document.createElement('button')
    const tile = document.createElement('i')
    const text = document.createElement('span')
    const desc = document.createElement('small')
    tile.className = 'tone' + i % 4
    text.textContent = s.title
    desc.textContent = [s.artist, s.version].filter(Boolean).join(' · ')
    text.append(desc)
    btn.append(tile, text)
    btn.onclick = () => select(i)
    $('list').append(btn)
  })
  select(0, false)
}
$('pick').onchange = (e) => {
  const selected = Array.from(e.target.files)
  if (!selected.length) return
  songs = selected.map(file => ({ file, title: file.name.replace(/\.[^.]+$/, ''), version: '本地文件' }))
  renderList()
  e.target.value = ''
}
audio.onended = () => { if (index + 1 < songs.length) select(index + 1) }
audio.onplay = () => { $('play').textContent = '暂停' }
audio.onpause = () => { $('play').textContent = '播放' }
$('play').onclick = () => audio.paused ? start() : audio.pause()
$('previous').onclick = () => select(index - 1)
$('next').onclick = () => select(index + 1)
document.querySelectorAll('[data-mode]').forEach((tab) => {
  tab.onclick = () => {
    document.body.className = tab.dataset.mode
    for (const other of document.querySelectorAll('[data-mode]')) {
      other.classList.toggle('current', tab === other)
      other.setAttribute('aria-pressed', String(tab === other))
    }
  }
})
window.addEventListener('pagehide', (e) => { if (!e.persisted) clearAudio() })
renderList()
