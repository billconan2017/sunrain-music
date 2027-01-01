// SPDX-License-Identifier: GPL-3.0-only
import * as api from './listen-api.js?v=043a'
import { createPlayer } from './listen-player.js?v=043a'

const $ = (s) => document.querySelector(s)
const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (v) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[
        v
      ],
  )
const icons = {
  phone:
    'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2M11 18h2',
  menu: 'M3 6h18M3 12h18M3 18h18',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  spark: 'M10 3q1 9 8 10-7 1-8 9-1-8-8-9 7-1 8-10M19 2v6M16 5h6',
  asc: 'M3 5h11M3 11h8M3 17h5M18 20V4l-3 3m3-3 3 3',
  desc: 'M3 5h5M3 11h8M3 17h11M18 4v16l-3-3m3 3 3-3',
  heart: 'M12 21 4.2 13.5C-3 6 7.2 0 12 7c4.8-7 15 0 7.8 6.5Z',
  album:
    'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l4 2',
  list: 'M3 6H20M3 12H14M3 18H10M20 11v7a3 2 0 1 1-3-2h3M20 11l2 1',
  studio: 'M3 7h5m4 0h9M3 17h10m4 0h4M8 5h4v4H8zM13 15h4v4h-4z',
  review: 'M6 4h12v17H6zM9 3h6v3H9zM9 14l2 2 4-5',
  accounts:
    'M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2a5 5 0 0 1 5-5h5M15 18l2 2 5-6',
  arrow: 'M10 6l6 6-6 6',
  down: 'M6 9l6 6 6-6',
  expand: 'M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  refresh: 'M20 4v6h-6M4 20v-6h6M20 10a8 8 0 0 0-15-2M4 14a8 8 0 0 0 15 2',
  play: 'M7 4.4v15.2L20 12Z',
  pause: 'M6 5h3v14H6zM15 5h3v14h-3z',
  prev: 'M18 5 8 12l10 7ZM5 5v14',
  next: 'M6 5l10 7L6 19ZM19 5v14',
  plus: 'M4 12h16M12 4v16',
  loop: 'M18 2l3 3-3 3M3 11V9a4 4 0 0 1 4-4h14M6 22l-3-3 3-3m15-3v2a4 4 0 0 1-4 4H3',
  single:
    'M18 2l3 3-3 3M3 11V9a4 4 0 0 1 4-4h14M6 22l-3-3 3-3m15-3v2a4 4 0 0 1-4 4H3M11 10l2-1v6',
  shuffle:
    'M3 6h3q3 0 6 6t6 6h3l-3-3m3 3-3 3M3 18h3q2 0 3-2M15 8q1-2 3-2h3l-3-3m3 3-3 3',
  sound: 'M3 9h4l5-5v16l-5-5H3zM16 9q3 3 0 6m3-9q6 6 0 12',
  mute: 'M3 9h4l5-5v16l-5-5H3zM16 10l5 5m-5 0 5-5',
  close: 'M6 6l12 12M18 6 6 18',
  lang: 'M3 5h11M8 3v2M4 9l7 7M12 5q-2 8-9 11M12 21l5-12 5 12M14 17h6',
  music: 'M9 17V6l11-3v12M9 17a3 2.5 0 1 1-3-2.5h3m11 .5a3 2.5 0 1 1-3-2.5h3',
}
const icon = (k) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}" ${['play', 'pause', 'next', 'prev'].includes(k) ? 'fill="currentColor"' : ''}/></svg>`
const dict = {
  brand: '曦宝music|Xibao Music',
  account: '账号|Username',
  password: '密码|Password',
  welcome: '登录音乐播放器|Sign in to listen',
  register: '申请账号|Request an account',
  toLogin: '返回登录|Back to sign in',
  joinHint:
    '只需填写想用的账号。管理员审核通过后会为你设置初始密码。|Choose a username. An administrator will set your initial password after approval.',
  joinRules:
    '3–32 个字符，以汉字、英文字母或数字开头，后面还可用下划线、点和短横线。|Use 3–32 characters. Start with a Chinese character, English letter or digit. You can also use _ . - after the first character.',
  submitJoin: '提交申请|Submit request',
  joining: '正在提交…|Submitting…',
  joinSuccess:
    '已提交申请。请联系管理员确认审核结果，领取初始密码后再登录。|Request submitted. Contact your administrator for approval and an initial password before signing in.',
  invalidName:
    '请按上面的规则填写账号。|Check the username requirements above.',
  rateLimit:
    '申请过于频繁，请稍后再试。|Too many requests. Please try again later.',
  joinFailed:
    '申请提交失败，请稍后重试。|Could not submit your request. Try again later.',
  accounts: '账号审核|Account requests',
  login: '登录|Sign in',
  logout: '退出登录|Sign out',
  home: '全部歌曲|All songs',
  favTitle: '我的收藏|Favourites',
  sorted: '排序方式|Sort by',
  byTitle: '歌名|Title',
  byArtist: '歌手|Artist',
  asc: '升序|Ascending',
  desc: '降序|Descending',
  results: '搜索结果|Results',
  nowReady: '准备播放|Ready to play',
  upNext: '接下来播放|Up next',
  shuffleNext: '随机队列|Shuffled queue',
  closePanel: '返回听歌|Back to player',
  noAccess: '请重新登录管理员账号|Sign in again as an administrator',
  listOrder: '歌单顺序|Playlist order',
  menu: '账号菜单|Account menu',
  fav: '收藏|Favourites',
  lists: '歌单|Playlists',
  studio: '刮削整理|Tag editor',
  review: '曲目审核|Track review',
  management: '管理|Admin',
  artist: '歌手|Artist',
  albumName: '专辑|Album',
  albumArtist: '专辑歌手|Album artist',
  composer: '作曲|Composer',
  version: '歌曲版本|Track version',
  albumVersion: '专辑版本|Album version',
  details: '歌曲信息|Track details',
  format: '格式|Format',
  trackName: '歌曲|Tracks',
  length: '时长|Time',
  noResults:
    '没有匹配的结果，试试其他曲名或歌手。|No matches. Try another title or artist.',
  favEmpty:
    '点歌曲旁的爱心，即可在这里找到它。|Tap the heart next to a track to save it here.',
  noQueue:
    '播放队列为空，点歌曲旁的加号即可添加。|Use the plus button next to a track to add it here.',
  noTracks: '暂无歌曲|No tracks yet',
  queueLabel: '播放队列|Playback queue',
  missing: '未标注|Not listed',
  search: '搜索歌曲、歌手、专辑|Find tracks, artists or albums',
  loading: '正在加载…|Loading…',
  empty: '暂无内容|Nothing here yet',
  play: '播放|Play',
  pause: '暂停|Pause',
  prev: '上一首|Previous',
  next: '下一首|Next',
  like: '收藏|Like',
  unlike: '取消收藏|Unlike',
  more: '加载更多|Load more',
  add: '加入播放队列|Add to queue',
  added: '已加入播放队列|Added to queue',
  close: '关闭|Close',
  list: '列表循环|Repeat all',
  single: '单曲循环|Repeat one',
  shuffle: '随机播放|Shuffle',
  volume: '音量|Volume',
  queue: '播放队列|Queue',
  lyrics: '歌词|Lyrics',
  full: '正在播放|Now playing',
  remove: '从队列移除|Remove from queue',
  nothing: '选择一首歌开始播放|Select a track',
  genre: '类型|Genre',
  allGenres: '全部|All',
  browseGenres: '选择类型|Browse genres',
  none: '这首歌暂时没有歌词，继续听音乐吧。|No lyrics for this track yet. Enjoy the music.',
  plain: '纯文本歌词，可上下滚动查看|Plain lyrics · scroll to read',
  earlier: '提早 0.5 秒|Earlier 0.5s',
  later: '推迟 0.5 秒|Later 0.5s',
  resetOffset: '重置本曲歌词时间|Reset timing for this song',
  report: '歌词不对|Wrong lyrics',
  reportTitle: '反馈歌词不匹配？|Report incorrect lyrics?',
  reportUser:
    '仅为你隐藏此版本的歌词，原歌词文件会保留。|These lyrics will be hidden only for you. The original file will be kept.',
  reportAdmin:
    '你是管理员。此版本的歌词将对全库听众隐藏，原歌词文件会保留。|As an administrator, you will hide these lyrics for everyone. The original file will be kept.',
  reportedUser: '已为你隐藏不匹配的歌词。|Incorrect lyrics hidden for you.',
  reportedAdmin:
    '已为全库听众隐藏不匹配的歌词。|Incorrect lyrics hidden for everyone.',
  cancel: '取消|Cancel',
  sendReport: '反馈并隐藏|Report and hide',
  reportError:
    '暂时无法提交反馈，请稍后重试。|Could not submit feedback. Please try again.',
  err: '加载失败，请重试|Could not load. Try again.',
  bad: '暂时无法播放这首歌|This track is unavailable',
  again: '重试|Retry',
  wrong:
    '登录失败，请检查账号、密码或网络|Sign-in failed. Check credentials or network.',
  time: '播放进度|Seek',
  exit: '收起|Collapse',
  unknown: '未知歌手|Unknown artist',
}
let english = (localStorage.getItem('locale') || '').startsWith('en')
const t = (k) => (dict[k] || `${k}|${k}`).split('|')[english ? 1 : 0]
const tt = (a, b) => (english ? b : a)
const btn = (a, txt, k, idx = '', cls = '') =>
  `<button class="${cls}" data-a="${a}" data-i="${idx}" aria-label="${esc(txt)}" title="${esc(txt)}">${icon(k)}</button>`
const txt = (s, tag = 'span', cls = '') =>
  `<${tag} class="cut ${cls}">${esc(s)}</${tag}>`
const clock = (n) =>
  `${Math.floor((+n || 0) / 60)}:${String(Math.floor((+n || 0) % 60)).padStart(2, '0')}`
const routes = Object.freeze({
  review: '/app/review.html',
  studio: '/app/#/studio',
  accounts: '/app/accounts.html',
})
const pageSize = 60
const sortKeys = { title: 'byTitle', artist: 'byArtist', duration: 'length' }
const localeSort = new Intl.Collator('zh-Hans', {
  numeric: true,
  sensitivity: 'base',
})
let view = 'home',
  selected,
  songs = [],
  playlists = [],
  sourceTracks = [],
  seq = 0,
  offset = 0,
  query = '',
  sort = 'title',
  order = 'ASC',
  total = null,
  moreAvailable = false,
  timeout,
  request,
  toastTimer,
  lyricId = 0,
  loadingPage = false,
  pageError = false,
  lyricLines = [],
  activeLine = -1,
  lastState,
  lastVolume = 0.8,
  shuffleRequest = 0
const starRequests = new Set()
const starState = new Map()
let genres = [],
  genre = '',
  lyricOffset = 0,
  synced = false,
  reportTrack = null
const reports = new Map()
const reporting = new Set()
const player = createPlayer({
  audio: $('#sound'),
  url: api.stream,
  change: renderPlayer,
  error: () => toast(t('bad')),
})
function toast(m) {
  const el = $('#toast')
  el.textContent = m
  el.hidden = false
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (el.hidden = true), 2300)
}
// Repair common GBK/UTF-8 tags decoded as Latin-1 for display only.
function nameOf(s) {
  if (!s || !/[\u0080-\u00ff]{2}/.test(s) || /[\u0100-\uffff]/.test(s)) return s
  const raw = Uint8Array.from(s, (c) => c.charCodeAt(0))
  for (const encoding of ['utf-8', 'gb18030']) {
    try {
      const out = new TextDecoder(encoding, { fatal: true }).decode(raw)
      if (/[\u3400-\u9fff]/.test(out)) return out
    } catch {
      /* Incomplete multi-byte string, keep original text. */
    }
  }
  return s
}
function credit(value) {
  const list = Array.isArray(value) ? value : [value]
  return [
    ...new Set(
      list
        .map((x) => (typeof x === 'string' ? x : x?.name))
        .filter(Boolean)
        .map(nameOf),
    ),
  ].join(' / ')
}
function cleanRecord(row) {
  const creators = Array.isArray(row.contributors)
    ? row.contributors
        .filter((c) => c?.role?.toLowerCase() === 'composer')
        .map((c) => c.artist)
    : []
  return {
    ...row,
    title:
      nameOf(row.title)
        ?.replace(
          /\s*[-－—]\s*《[^》]+》(?:电视|剧|电影|片|主题|插曲|动漫|动画).*/,
          '',
        )
        .trim() || nameOf(row.title),
    name: nameOf(row.name),
    album: /^(?:\[?unknown album\]?|未分类专辑|未知唱片集.*|未知专辑)$/i.test(
      row.album || '',
    )
      ? ''
      : nameOf(row.album),
    artist:
      credit(row.displayArtist) || credit(row.artists) || credit(row.artist),
    albumArtist:
      credit(row.displayAlbumArtist) ||
      credit(row.albumArtists) ||
      credit(row.participants?.albumartist) ||
      credit(row.albumArtist),
    composer:
      credit(row.displayComposer) ||
      credit(row.participants?.composer) ||
      credit(creators) ||
      credit(row.composer),
    version:
      credit(row.version) || credit(row.subtitle) || credit(row.subTitle),
  }
}
function caption(x) {
  const title = x.title || x.name || '—'
  return x.version && !title.includes(x.version)
    ? title + ' · ' + x.version
    : title
}
function songVersion(x) {
  if (x.version) return x.version
  const part = x.title?.match(
    /[（(【[]([^（）()【】[\]]{1,55})[）)】\]]\s*$/,
  )?.[1]
  return part &&
    /现场|伴奏|翻唱|合唱|重制|混音|版|live|remix|instrumental|acoustic|version|remaster|demo|edit/i.test(
      part,
    )
    ? part
    : ''
}
function soundInfo(x) {
  const quality =
    x.bitDepth && x.samplingRate
      ? x.bitDepth + ' bit · ' + x.samplingRate / 1000 + ' kHz'
      : x.bitRate
        ? x.bitRate + ' kbps'
        : ''
  return [x.suffix?.toUpperCase(), quality].filter(Boolean).join(' · ')
}
function backdrop(seed, size) {
  if (size < 400) return '<i class="microDisc"></i>'
  const horizon = 230 + (seed % 60),
    cx = 108 + (seed % 190)
  let print = '<svg class="aurora" viewBox="0 0 400 400" aria-hidden="true">'
  print +=
    '<circle cx="' +
    cx +
    '" cy="' +
    (horizon - 67) +
    '" r="69" fill="var(--sun)" opacity=".96"/>'
  for (let i = 0; i < 38; i++) {
    const y = horizon - 37 + i * 5
    print +=
      '<path fill="var(--sea)" stroke="var(--sky)" stroke-width=".8" stroke-opacity=".55" d="M-8 ' +
      y +
      ' C 109 ' +
      (y - 116 * Math.cos(seed + i / 22)) +
      ' 181 ' +
      (y + 80 * Math.sin(i / 13)) +
      ' 250 ' +
      (y - 22) +
      ' S 362 ' +
      (y + 56 * Math.sin(seed + i / 11)) +
      ' 410 ' +
      (y - 8) +
      ' V420 H-8Z"/>'
  }
  return print + '</svg><i class="sigil">' + t('brand') + '</i>'
}
function art(x, size = 360) {
  const seed = Array.from(String(x?.id || 'sun')).reduce(
    (n, c) => (n * 31 + c.codePointAt(0)) >>> 0,
    0,
  )
  const tint = x ? seed % 7 : 0
  const path = x && api.cover(x, size)
  return (
    '<span class="art tint-' +
    tint +
    '">' +
    backdrop(seed, size) +
    (path
      ? '<img src="' +
        esc(path) +
        '" loading="lazy" alt="" referrerpolicy="no-referrer">'
      : '') +
    '</span>'
  )
}
document.addEventListener(
  'error',
  (e) => {
    if (e.target.tagName === 'IMG') e.target.remove()
  },
  true,
)
function frame() {
  document.documentElement.lang = english ? 'en' : 'zh-Hans'
  document.title = t('brand') + tt(' · 听歌', ' · Listen')
  document
    .querySelectorAll('[data-t]')
    .forEach((el) => (el.textContent = t(el.dataset.t)))
  document
    .querySelectorAll('.switch')
    .forEach((el) => (el.innerHTML = icon('lang') + tt('English', '简体中文')))
  document.querySelectorAll('.brand').forEach((el) => {
    el.innerHTML =
      '<svg viewBox="0 0 40 40" aria-hidden="true"><circle fill="currentColor" stroke="none" cx="20" cy="20" r="19"/><path d="M9 21v-3m5-4v12m6-18v24m6-19v14m5-9v4" stroke="#12211d" stroke-width="3.2"/></svg><span>' +
      t('brand') +
      '</span>'
  })
  const admin = !!api.session()?.isAdmin
  $('#adminMenu').hidden = $('#adminLinks').hidden = !admin
  $('#adminLinks').innerHTML = admin
    ? Object.keys(routes)
        .map(
          (key) =>
            `<button data-a="admin" data-route="${key}">${icon(key)}${t(key)}</button>`,
        )
        .join('')
    : ''
  $('#closeAdmin').innerHTML = icon('close') + t('closePanel')
  $('#loupe').innerHTML = icon('search')
  $('#loupe').title = t('search')
  $('#query').placeholder = window.matchMedia?.('(max-width: 480px)').matches
    ? tt('搜索歌曲', 'Search')
    : t('search')
  $('#query').setAttribute('aria-label', t('search'))
  $('#lists').setAttribute('aria-label', t('lists'))
  $('#lists').replaceChildren(
    new Option(t('home'), ''),
    ...playlists.map((p, i) => new Option(p.name, String(i))),
  )
  $('#pickList').hidden = !playlists.length
  $('#sort').setAttribute('aria-label', t('sorted'))
  $('#sort').replaceChildren(
    ...Object.entries(sortKeys).map(([k, v]) => new Option(t(v), k)),
  )
  $('#verse').setAttribute('aria-label', t('lyrics'))
  $('#offset').title = t('resetOffset')
  $('#offset').setAttribute('aria-label', t('resetOffset'))
  drawGenres()
  $('#level').setAttribute('aria-label', t('volume'))
  $('#seek').setAttribute('aria-label', t('time'))
  $('.collapse').innerHTML = icon('down')
  $('.collapse').title = t('exit')
  $('#words').textContent = t('lyrics')
  $('#words').title = t('full')
  $('#qToggle').innerHTML = icon('list')
  $('#qToggle').title = t('queue')
  const name = api.session()?.username || '?'
  $('#accountMenu span').textContent = name
  $('#openUser').textContent = name[0].toUpperCase()
  $('#openUser').title = name
  $('#openUser').setAttribute('aria-label', t('account') + ' · ' + name)
  $('#followLine').textContent = tt('回到当前歌词', 'Follow lyrics')
  rail()
  lastState = null
  renderPlayer(player.getState())
}
function drawGenres() {
  $('#genres').hidden = !genres.length
  if (!genres.length) return
  const options = [{ id: '', name: t('allGenres') }, ...genres]
  $('#genreChoices').setAttribute('aria-label', t('genre'))
  $('#genreChoices').innerHTML = options
    .map(
      ({ id, name, count }, i) =>
        `<button data-a="genre" data-i="${i}" aria-pressed="${genre === id}">${esc(name)}${Number.isFinite(count) ? '<small>' + count + '</small>' : ''}</button>`,
    )
    .join('')
  $('#genreSelect').setAttribute('aria-label', t('browseGenres'))
  $('#genreSelect').replaceChildren(
    ...options.map((g) => new Option(g.name, g.id)),
  )
  $('#genreSelect').value = genre
  $('#genrePicker span').innerHTML = icon('down')
  $('#genrePicker').title = t('browseGenres')
  const active = $('#genreChoices [aria-pressed="true"]')
  if (active)
    $('#genreChoices').scrollLeft = Math.max(0, active.offsetLeft - 16)
}
function filterGenre(id) {
  genre = id
  if (view === 'playlist' || view === 'recent') {
    view = 'home'
    selected = null
  }
  drawGenres()
  loadSongs()
}
function toolLabels() {
  rail()
  const fav = view === 'fav'
  const heading = query
    ? t('results')
    : fav
      ? t('favTitle')
      : view === 'recent'
        ? tt('最近播放', 'Recently played')
        : selected?.name ||
          genres.find((g) => g.id === genre)?.name ||
          t('home')
  $('#libraryTitle').textContent = heading
  $('#libraryTitle').title = heading
  const favButton = $('#filterFav')
  favButton.innerHTML = icon('heart') + '<span>' + t('fav') + '</span>'
  favButton.setAttribute('aria-label', t('fav'))
  favButton.setAttribute('aria-pressed', String(fav))
  favButton.classList.toggle('liked', fav)
  $('#lists').value = selected ? String(playlists.indexOf(selected)) : ''
  $('#pickList').classList.toggle('chosen', !!selected)
  $('#pickList span').innerHTML =
    icon('list') + '<span>' + t('lists') + '</span>' + icon('down')
  $('#pickOrder').hidden = $('#direction').hidden = view === 'recent'
  $('#sort').value = sort
  $('#pickOrder span').innerHTML = t(sortKeys[sort]) + icon('down')
  $('#direction').innerHTML = icon(order.toLowerCase())
  $('#direction').title = t(order.toLowerCase())
  $('#direction').setAttribute('aria-label', $('#direction').title)
  $('#shuffle').innerHTML =
    icon('shuffle') + '<span>' + t('shuffle') + '</span>'
  $('#shuffle').setAttribute('aria-label', t('shuffle'))
  $('#shuffle').disabled = !songs.length
  const n = total ?? songs.length
  $('#counter').textContent =
    loadingPage && !songs.length
      ? ''
      : tt(
          n.toLocaleString('zh-CN') + ' 首',
          n.toLocaleString('en') + (n === 1 ? ' song' : ' songs'),
        )
}
function songRow(x, i, inQ = false) {
  const now = player.getState()
  const active = inQ ? i === now.index : x.id === now.song?.id
  const title = caption(x)
  const titleLine = `<span class="trackCopy">${txt(title, 'b')}${txt(x.artist || t('unknown'), 'small')}</span>`
  const number = `<span class="index"><span>${String(i + 1).padStart(2, '0')}</span>${icon('play')}</span>`
  const album = txt(x.album || '—', 'small', 'albumName')
  const quality =
    '<small class="format"><em>' +
    esc(x.suffix?.toUpperCase() || '—') +
    '</em></small>'
  const label = [t('play'), title, x.artist].filter(Boolean).join(' · ')
  const song = `<button class="begin${active ? ' current' : ''}" aria-label="${esc(label)}" title="${esc(label)}" data-a="${inQ ? 'select' : 'song'}" data-i="${i}">${inQ ? '' : number}${art(x, 104)}${titleLine}${inQ ? '' : album + quality}</button>`
  const controls = inQ
    ? btn('remove', t('remove'), 'close', i, 'tool')
    : btn(
        'like',
        t(x.starred ? 'unlike' : 'like'),
        'heart',
        i,
        'tool' + (x.starred ? ' liked' : ''),
      ) +
      btn('add', t('add'), 'plus', i, 'tool') +
      `<small class="duration">${clock(x.duration)}</small>`
  return `<div class="song">${song}${controls}</div>`
}
const empty = (key = 'empty') => `<p class="empty">${t(key)}</p>`
function paint(append = false) {
  toolLabels()
  const page = $('#page')
  page.setAttribute('aria-busy', String(loadingPage))
  if (loadingPage && !songs.length) {
    spotlight(player.getState())
    page.innerHTML = empty('loading')
    return
  }
  if (pageError && !songs.length) {
    page.innerHTML = `<p class="empty">${t('err')} <button data-a="retry">${t('again')}</button></p>`
    return
  }
  if (songs.length) {
    const body = append && $('.songs')
    if (body) {
      const start = body.childElementCount
      body.insertAdjacentHTML(
        'beforeend',
        songs
          .slice(start)
          .map((s, i) => songRow(s, i + start))
          .join(''),
      )
    } else {
      page.innerHTML = `<div class="song songLabels" aria-hidden="true"><div class="begin"><span class="index">#</span><span class="labelTrack">${t('trackName')} / ${t('artist')}</span><span class="albumName">${t('albumName')}</span><span class="format">${t('format')}</span></div><span class="tool"></span><span class="tool"></span><span class="duration">${t('length')}</span></div><div class="songs">${songs.map((s, i) => songRow(s, i)).join('')}</div>`
    }
  } else
    page.innerHTML = empty(
      query ? 'noResults' : view === 'fav' ? 'favEmpty' : 'noTracks',
    )
  page.querySelector('.more')?.remove()
  if (moreAvailable || pageError)
    page.insertAdjacentHTML(
      'beforeend',
      `<button class="more" data-a="more" ${loadingPage ? 'disabled' : ''}>${t(loadingPage ? 'loading' : pageError ? 'again' : 'more')}${icon('down')}</button>`,
    )
  spotlight(player.getState())
}
function unauth(e) {
  if (e?.status === 401 || !api.session()) {
    quit()
    return true
  }
  return false
}
function recentPage() {
  const q = query.toLowerCase()
  const tracks = recent.filter((x) =>
    [x.title, x.artist, x.album].join(' ').toLowerCase().includes(q),
  )
  return { tracks, total: tracks.length }
}
function localPage() {
  const terms = query.toLowerCase().split(/\s+/)
  const visible = sourceTracks
    .filter((x) => {
      const text = [x.title, x.artist, x.album].join(' ').toLowerCase()
      return terms.every((term) => text.includes(term))
    })
    .sort(
      (a, b) =>
        localeSort.compare(a[sort] || '', b[sort] || '') *
        (order === 'ASC' ? 1 : -1),
    )
  return {
    total: visible.length,
    tracks: visible.slice(offset, offset + pageSize),
  }
}
async function loadSongs(more = false) {
  if (more && loadingPage) return
  if ($('#query').value.trim() !== query) more = false
  clearTimeout(timeout)
  request?.abort()
  request = new AbortController()
  const controller = request
  const deadline = setTimeout(() => controller.abort(), 25000)
  const n = ++seq
  ++shuffleRequest
  if (!more) {
    songs = []
    offset = 0
    total = null
    moreAvailable = false
    $('.shelf').scrollTop = 0
  }
  query = $('#query').value.trim()
  loadingPage = true
  pageError = false
  paint(more)
  try {
    if (view === 'playlist' && !sourceTracks) {
      const list = await api.playlist(selected.id)
      if (n !== seq) return
      sourceTracks = list.map(cleanRecord)
    }
    const result =
      view === 'recent'
        ? recentPage()
        : view === 'playlist'
          ? localPage()
          : await api.songPage({
              offset,
              limit: pageSize,
              query,
              sort,
              order,
              starred: view === 'fav',
              genre,
              signal: request.signal,
            })
    if (n !== seq) return
    const additions = result.tracks.map(cleanRecord)
    for (const s of additions)
      if (starState.has(s.id)) s.starred = starState.get(s.id)
    // Only extend an unchanged queue created from this exact list.
    const queue = player.getState().queue
    if (
      more &&
      queue.length &&
      queue.length === songs.length &&
      queue.every((row, i) => row === songs[i])
    )
      player.enqueue(...additions)
    songs.push(...additions)
    offset += pageSize
    total = result.total
    moreAvailable =
      total == null ? additions.length >= pageSize : offset < total
    loadingPage = false
    paint(more)
  } catch (e) {
    if (n !== seq || unauth(e)) return
    loadingPage = false
    pageError = true
    paint(more)
  } finally {
    clearTimeout(deadline)
  }
}

let picks = [],
  focusIndex = 0,
  picking = false,
  recent = [],
  recentSeq = 0
const recentKey = () => 'sunrain:recent:' + api.session()?.username
function lastIds() {
  try {
    const ids = JSON.parse(localStorage.getItem(recentKey()) || '[]')
    return Array.isArray(ids)
      ? ids
          .filter(
            (id) => typeof id === 'string' && /^[a-z0-9_-]{1,90}$/i.test(id),
          )
          .slice(0, 40)
      : []
  } catch {
    return []
  }
}
function remember(s) {
  if (!s?.id) return
  try {
    localStorage.setItem(
      recentKey(),
      JSON.stringify(
        [s.id, ...lastIds().filter((id) => id !== s.id)].slice(0, 40),
      ),
    )
  } catch {}
}
function rail() {
  const side = (a, ic, label, on = false, rest = '') =>
    '<button data-a="' +
    a +
    '" ' +
    rest +
    (on ? ' aria-current="page"' : '') +
    '>' +
    icon(ic) +
    '<span class="cut">' +
    esc(label) +
    '</span></button>'
  const head = (label) => '<h3>' + esc(label) + '</h3>'
  $('#openRail').innerHTML = icon('menu')
  $('#openRail').title = tt('打开菜单', 'Menu')
  $('#navRail').innerHTML =
    head(tt('音乐库', 'Library')) +
    side('home', 'music', t('home'), view === 'home' && !query && !genre) +
    side('favorites', 'heart', tt('我喜欢的', 'Favorites'), view === 'fav') +
    side(
      'history',
      'clock',
      tt('最近播放', 'Recently played'),
      view === 'recent',
    ) +
    side('queue', 'list', t('queue')) +
    (playlists.length
      ? head(t('lists')) +
        playlists
          .map((p, i) =>
            side(
              'playlist',
              'album',
              p.name,
              selected === p,
              'data-i="' + i + '"',
            ),
          )
          .join('')
      : '') +
    (api.session()?.isAdmin
      ? head(t('management')) +
        Object.keys(routes)
          .map((key) =>
            side('admin', key, t(key), false, 'data-route="' + key + '"'),
          )
          .join('')
      : '')
  $('#apkDownload').innerHTML =
    icon('phone') +
    '<span>' +
    tt('安卓客户端', 'Android app') +
    '</span>' +
    icon('download')
}
function drawer(on) {
  $('#shell').classList.toggle('drawer', on)
  $('.veil').hidden = !on
  $('#openRail').setAttribute('aria-expanded', String(on))
}
async function libraryTab(tab) {
  const key = ++recentSeq
  genre = ''
  selected = null
  view = tab
  $('#query').value = ''
  drawGenres()
  if (tab === 'recent') {
    recent = []
    const ids = lastIds()
    $('#page').innerHTML = empty('loading')
    $('#editorial').hidden = true
    $('#page').setAttribute('aria-busy', 'true')
    request?.abort()
    ++seq
    for (let n = 0; n < ids.length; n += 6) {
      const batch = await Promise.allSettled(
        ids.slice(n, n + 6).map((id) => api.song(id)),
      )
      if (key !== recentSeq || view !== tab) return
      for (const r of batch)
        if (r.status === 'fulfilled' && r.value?.id && !r.value.missing)
          recent.push(cleanRecord(r.value))
    }
  }
  loadSongs()
}
function spotlight() {
  const hero = $('#editorial')
  hero.hidden = !!query || view !== 'home' || !!genre || !picks.length
  if (hero.hidden) return
  const s = picks[focusIndex]
  if (!s) return
  const next = picks
    .map((x, i) => [x, i])
    .filter(([x]) => x !== s)
    .slice(0, 3)
  const title = caption(s)
  const toggle = player.getState().song?.id === s.id
  const heart = btn(
    'pickLike',
    t(s.starred ? 'unlike' : 'like'),
    'heart',
    focusIndex,
    'glass' + (s.starred ? ' liked' : ''),
  )
  const hot =
    '<div class="pitch"><span class="pillMark">' +
    icon('spark') +
    tt('今日推荐', 'Daily pick') +
    '</span>' +
    '<h2 title="' +
    esc(title) +
    '">' +
    esc(title) +
    '</h2><p class="cut">' +
    esc(s.artist) +
    (s.album && s.album !== title
      ? '<span> · ' + esc(s.album) + '</span>'
      : '') +
    '</p>' +
    '<div class="heroTools"><button class="primary" data-a="pick" data-i="' +
    focusIndex +
    '">' +
    icon(toggle ? 'sound' : 'play') +
    (toggle ? t('full') : tt('立即播放', 'Play now')) +
    '</button>' +
    heart +
    '</div></div>'
  const sleeve =
    '<button class="sleeve" data-a="pick" data-i="' +
    focusIndex +
    '" aria-label="' +
    esc(t('play') + ' ' + title) +
    '"><i class="vinyl"></i>' +
    art(s, 520) +
    '</button>'
  const sig = [
    s.id,
    english,
    toggle,
    s.starred,
    picking,
    ...next.map(([y]) => y.id),
  ].join('|')
  if (sig === hero.dataset.sig) return
  hero.dataset.sig = sig
  hero.innerHTML =
    '<div class="feature shade' +
    (focusIndex % 4) +
    '"><div class="wash">' +
    art(s, 96) +
    '</div>' +
    hot +
    sleeve +
    '<div class="dots">' +
    picks
      .map(
        (x, i) =>
          '<button data-a="promote" data-i="' +
          i +
          '" aria-label="' +
          esc(caption(x)) +
          '" aria-pressed="' +
          (i === focusIndex) +
          '"></button>',
      )
      .join('') +
    '</div></div>' +
    '<div class="sampler"><div class="samplerTitle"><strong>' +
    tt('随心听', 'For you') +
    '</strong><button data-a="renew" ' +
    (picking ? 'disabled' : '') +
    '>' +
    icon('refresh') +
    tt('换一批', 'Refresh') +
    '</button></div>' +
    next
      .map(
        ([x, i]) =>
          '<button class="nextItem" data-a="pick" data-i="' +
          i +
          '">' +
          art(x, 120) +
          '<span>' +
          txt(caption(x), 'b') +
          txt(x.artist, 'small') +
          '</span>' +
          icon('play') +
          '</button>',
      )
      .join('') +
    '</div>'
}
async function recommendations() {
  if (picking) return
  picking = true
  spotlight()
  try {
    const pool = (await api.random(74))
      .map(cleanRecord)
      .filter(
        (x) =>
          x.id &&
          x.coverArt &&
          x.title &&
          x.artist &&
          x.duration > 70 &&
          x.duration < 520 &&
          !x.missing &&
          x.title.length <= 19 &&
          x.artist.length < 32 &&
          !/dj|串烧|试听|环绕|QQ|网盘|下载|[０-９]{3}|[a-z0-9]{13}/i.test(
            x.title + x.artist,
          ),
      )
    const choices = []
    const byLanguage = (x) =>
      (/[\u3400-\u9fff]/.test(x.title) === !english ? 0 : 10) +
      (x.title.length > 7 ? 4 : 0) +
      (x.album ? 0 : 1)
    for (const x of pool.sort((a, b) => byLanguage(a) - byLanguage(b))) {
      if (
        choices.some(
          (s) =>
            s.artist === x.artist || s.id === x.id || s.coverArt === x.coverArt,
        )
      )
        continue
      if (starState.has(x.id)) x.starred = starState.get(x.id)
      choices.push(x)
      if (choices.length === 8) break
    }
    // Keep artwork and song IDs together. No media is prefetched.
    const tested = await Promise.all(
      choices.map(async (x) => {
        try {
          const im = new Image()
          im.referrerPolicy = 'no-referrer'
          im.src = api.cover(x, 120)
          await im.decode()
          return im.naturalWidth > 24 ? x : null
        } catch {
          return null
        }
      }),
    )
    const valid = tested.filter(Boolean)
    if (valid.length < 4) return
    picks = valid.slice(0, 6)
    focusIndex = 0
    spotlight()
    const first = picks
    const syncedPick = await Promise.all(
      first.slice(0, 4).map(async (s) => {
        try {
          return (await api.lyrics(s)).some((l) => l.time != null)
        } catch {
          return false
        }
      }),
    )
    const idx = syncedPick.indexOf(true)
    if (
      picks === first &&
      idx > 0 &&
      !focusIndex &&
      !player.getState().song &&
      !$('#editorial').matches(':hover')
    )
      focusIndex = idx
  } catch (e) {
    unauth(e)
  } finally {
    picking = false
    spotlight()
  }
}
function playPick(i) {
  const s = picks[i]
  if (!s) return
  ++shuffleRequest
  const st = player.getState()
  if (!st.queue.length) player.play([s, ...picks.filter((x) => x !== s)], 0)
  else if (st.song?.id !== s.id) {
    const index = st.queue.findIndex((x) => x.id === s.id)
    if (index < 0) player.enqueue(s)
    player.select(index < 0 ? player.getState().queue.length - 1 : index)
  } else if (!st.playing && !st.loading) player.toggle()
  openPlaying()
}
function noWords(reason) {
  const st = player.getState()
  if (!st.song) return
  $('#verse').hidden = true
  $('#nextTracks').hidden = false
  $('#followLine').hidden = true
  $('.lyricBar').hidden = true
  const upcoming = [...st.queue.keys()]
    .slice(st.index + 1)
    .concat([...st.queue.keys()].slice(0, st.index))
    .filter((i) => st.queue[i].id !== st.song.id)
    .slice(0, 4)
  const rows = upcoming.length
    ? upcoming.map((i) => [st.queue[i], i, 'select'])
    : picks
        .map((x, i) => [x, i, 'pick'])
        .filter(([x]) => x.id !== st.song.id)
        .slice(0, 4)
  $('#nextTracks').innerHTML =
    '<div class="lyricEmpty">' +
    icon('music') +
    esc(reason) +
    '</div>' +
    (rows.length
      ? '<div class="nextHead"><strong>' +
        (st.mode === 'list' && upcoming.length
          ? t('upNext')
          : tt('继续听', 'More to play')) +
        '</strong>' +
        btn('queue', t('queue'), 'list') +
        '</div>'
      : '') +
    rows
      .map(
        ([x, i, a]) =>
          '<button class="nextItem" data-a="' +
          a +
          '" data-i="' +
          i +
          '">' +
          art(x, 120) +
          '<span>' +
          txt(caption(x), 'b') +
          txt(x.artist, 'small') +
          '</span><small>' +
          clock(x.duration) +
          '</small>' +
          icon('play') +
          '</button>',
      )
      .join('')
}
let following = true
function follow(on) {
  following = on
  $('#followLine').hidden = on
  if (on) {
    activeLine = -1
    syncWords()
  }
}
for (const evt of ['wheel', 'touchmove'])
  $('#verse').addEventListener(
    evt,
    () => {
      if (synced) follow(false)
    },
    { passive: true },
  )

function closeQueue() {
  $('#queue').hidden = true
  $('#qToggle').setAttribute('aria-expanded', 'false')
}
function closeFull() {
  ++lyricId
  $('#reportDialog').close()
  $('#full').hidden = true
  panel.inert = false
  $('main').inert = !panel.hidden
}
function accountMenu(show) {
  $('#accountMenu').hidden = !show
  for (const el of document.querySelectorAll('[aria-controls=accountMenu]'))
    el.setAttribute('aria-expanded', String(show))
}
function queueView(state) {
  if ($('#queue').hidden) return
  $('#qToggle').setAttribute('aria-expanded', 'true')
  $('#queueHead').innerHTML =
    `<b>${t('queue')} (${state.queue.length})</b>` +
    btn('mode', t(state.mode), state.mode === 'list' ? 'loop' : state.mode) +
    btn('queue', t('close'), 'close')
  $('#entries').innerHTML = state.queue.length
    ? state.queue.map((s, i) => songRow(s, i, true)).join('')
    : empty('noQueue')
}
function fill(input, value) {
  input.value = value
  input.style.setProperty('--filled', (value / Number(input.max)) * 100 + '%')
}
function renderPlayer(st) {
  const x = st.song,
    changed = !lastState || x?.id !== lastState.song?.id
  if (st.playing && x && (changed || !lastState?.playing)) remember(x)
  if (changed) {
    $('#track').title = t('full')
    $('#track').innerHTML =
      art(x, 120) +
      `<span>${txt(x ? caption(x) : t('nothing'), 'b')}${txt(x?.artist || t('brand'), 'small')}</span>`
    updateHeart(x)
    document
      .querySelectorAll('.begin[data-a=song]')
      .forEach((el) =>
        el.classList.toggle('current', songs[+el.dataset.i]?.id === x?.id),
      )
    if (!$('#full').hidden) showFull()
  }
  if (
    changed ||
    st.playing !== lastState.playing ||
    st.loading !== lastState.loading ||
    st.mode !== lastState.mode
  ) {
    const action = st.playing || st.loading ? 'pause' : 'play'
    $('#nav').innerHTML =
      btn('mode', t(st.mode), st.mode === 'list' ? 'loop' : st.mode) +
      btn('prev', t('prev'), 'prev') +
      btn('toggle', t(action), action, '', 'go') +
      btn('next', t('next'), 'next') +
      btn('full', t('full'), 'expand')
  }
  if (!lastState || st.volume !== lastState.volume) {
    $('#volume').innerHTML = icon(st.volume ? 'sound' : 'mute')
    $('#volume').title = t('volume')
    fill($('#level'), st.volume * 100)
  }
  if (
    changed ||
    st.mode !== lastState.mode ||
    st.queue !== lastState.queue ||
    st.index !== lastState.index
  )
    queueView(st)
  if (
    changed ||
    st.queue !== lastState.queue ||
    st.index !== lastState.index ||
    st.mode !== lastState.mode
  )
    spotlight(st)
  if (
    !$('#full').hidden &&
    !$('#nextTracks').hidden &&
    lastState &&
    (st.queue !== lastState.queue || st.mode !== lastState.mode)
  )
    noWords(t(reports.get(x?.id) || 'none'))
  if (
    changed ||
    st.playing !== lastState.playing ||
    st.loading !== lastState.loading
  ) {
    const active = st.playing || st.loading
    $('#shell').classList.toggle('playing', active)
    const button = $('.spotToggle')
    if (button) {
      const key = active ? 'pause' : 'play'
      button.innerHTML = icon(key)
      button.title = t(key)
      button.setAttribute('aria-label', t(key))
    }
  }
  lastState = st
  const duration = st.duration || x?.duration || 0
  $('#time').textContent = clock(st.current)
  $('#total').textContent = clock(duration)
  $('#seek').disabled = !duration
  fill($('#seek'), duration ? (1000 * st.current) / duration : 0)
  syncWords()
}
function centerLine(verse, node, instant = false) {
  if (!following || !node || !verse.clientHeight) return
  verse.scrollTo?.({
    top: node.offsetTop - (verse.clientHeight - node.offsetHeight) / 2,
    behavior:
      instant || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
        ? 'instant'
        : 'smooth',
  })
}
// Rotation, browser zoom and expanding credits can reflow lyrics without a
// timestamp change. Keep the current line in view even when paused.
function refocusLine() {
  const verse = $('#verse')
  if (!$('#full').hidden && synced && !verse.hidden && following)
    centerLine(verse, verse.querySelector('.active'), true)
}
if (typeof ResizeObserver !== 'undefined')
  new ResizeObserver(refocusLine).observe($('#verse'))
else window.addEventListener('resize', refocusLine)
function syncWords() {
  if ($('#full').hidden || !synced || !lyricLines.length) return
  const now = player.getState().current + lyricOffset / 1000
  let target = lyricLines.length - 1
  while (
    target >= 0 &&
    (lyricLines[target].time == null || lyricLines[target].time > now + 0.12)
  )
    target--
  if (target === activeLine) return
  $('#verse .active')?.classList.remove('active')
  activeLine = target
  const verse = $('#verse')
  const node = verse.children[target]
  if (node) {
    node.classList.add('active')
    centerLine(verse, node)
  }
}
function details(x) {
  const credits = [
    ['version', songVersion(x)],
    ['albumName', x.album],
    ['albumVersion', x.albumVersion],
    ['albumArtist', x.albumArtist],
    ['composer', x.composer],
    ['format', soundInfo(x)],
  ]
  return credits
    .filter(([, v]) => v)
    .map(
      ([label, value]) =>
        `<div><dt>${t(label)}</dt><dd>${esc(value)}</dd></div>`,
    )
    .join('')
}
const enriched = new WeakMap()
function openPlaying() {
  closeQueue()
  if ($('#full').hidden && player.getState().song) showFull()
}
const offsetKey = (id) => 'sunrain:lyrics-ms:' + id
function displayOffset() {
  const seconds = lyricOffset / 1000
  $('#offset').textContent =
    (seconds > 0 ? '+' : '') + seconds.toFixed(1) + tt(' 秒', 's')
}
function adjustTiming(delta) {
  const id = player.getState().song?.id
  if (!id || !synced) return
  lyricOffset =
    delta === 0 ? 0 : Math.max(-30000, Math.min(30000, lyricOffset + delta))
  try {
    if (lyricOffset) localStorage.setItem(offsetKey(id), String(lyricOffset))
    else localStorage.removeItem(offsetKey(id))
  } catch {
    /* timing remains active for this view */
  }
  displayOffset()
  syncWords()
}
function confirmReport() {
  const x = player.getState().song
  if (!x || !lyricLines.length || reporting.has(x.id)) return
  reportTrack = x
  $('#reportSong').textContent = [caption(x), x.artist]
    .filter(Boolean)
    .join(' · ')
  $('#reportHint').textContent = t(
    api.session()?.isAdmin ? 'reportAdmin' : 'reportUser',
  )
  $('#reportDialog').showModal()
}
async function sendReport() {
  const x = reportTrack
  $('#reportDialog').close()
  if (!x || player.getState().song?.id !== x.id || reporting.has(x.id)) return
  reporting.add(x.id)
  $('#report').disabled = true
  try {
    const { data } = await api.reportLyrics(x.id)
    if (!data?.ok) throw Error()
    const notice = data.scope === 'library' ? 'reportedAdmin' : 'reportedUser'
    reports.set(x.id, notice)
    if (player.getState().song?.id === x.id) {
      ++lyricId
      lyricLines = []
      synced = false
      $('.lyricBar').hidden = true
      $('#verse').innerHTML = `<p class="noLyrics">${t(notice)}</p>`
      noWords(t(notice))
    }
  } catch (e) {
    if (!unauth(e)) toast(t('reportError'))
  } finally {
    reporting.delete(x.id)
    if (player.getState().song?.id === x.id) $('#report').disabled = false
  }
}
async function showFull() {
  const x = player.getState().song
  if (!x) {
    closeFull()
    return toast(t('nothing'))
  }
  closeQueue()
  if (reportTrack?.id !== x.id) $('#reportDialog').close()
  const opening = $('#full').hidden
  $('#full').hidden = false
  if (opening) $('.collapse').focus({ preventScroll: true })
  panel.inert = true
  $('main').inert = true
  const track = enriched.get(x) || x
  $('#haze').innerHTML = art(x, 128)
  $('#nextTracks').hidden = true
  $('#verse').hidden = false
  following = true
  $('#followLine').hidden = true
  $('#record').innerHTML =
    '<div class="recordArt">' +
    art(x, 800) +
    '</div>' +
    '<div class="nowMeta"><h2>' +
    esc(caption(x)) +
    '</h2><p>' +
    esc(x.artist || t('unknown')) +
    '</p>' +
    '<details><summary>' +
    t('details') +
    icon('down') +
    '</summary><dl>' +
    details(track) +
    '</dl></details></div>'
  const v = $('#verse')
  v.innerHTML = txt(t('loading'), 'p')
  v.scrollTop = 0
  $('.lyricBar').hidden = true
  synced = false
  lyricOffset = 0
  try {
    const saved = Number(localStorage.getItem(offsetKey(x.id)))
    if (Number.isFinite(saved) && Math.abs(saved) <= 30000) lyricOffset = saved
  } catch {
    /* use the track's original timing */
  }
  displayOffset()
  lyricLines = []
  activeLine = -1
  const key = ++lyricId
  if (!enriched.has(x) && (!x.albumArtist || !x.composer || !songVersion(x))) {
    api
      .song(x.id)
      .then((data) => {
        if (data.id !== x.id) return
        const full = cleanRecord({ ...x, ...data })
        enriched.set(x, full)
        if (key === lyricId) $('#record dl').innerHTML = details(full)
      })
      .catch((err) => {
        if (key === lyricId) unauth(err)
      })
  }
  try {
    const ls = await api.lyrics(x)
    if (key !== lyricId || player.getState().song?.id !== x.id) return
    lyricLines = ls
    const timed = ls.filter((l) => l.time != null)
    synced =
      timed.length >= 2 &&
      timed[timed.length - 1].time > timed[0].time &&
      timed.every((l, i) => !i || l.time >= timed[i - 1].time)
    $('.lyricBar').hidden = !ls.length
    $('#syncTools').hidden = !synced
    $('#plainHint').hidden = synced
    $('#report').disabled = reporting.has(x.id)
    v.innerHTML = ls.length
      ? ls
          .map((l, i) =>
            !synced || l.time == null
              ? `<p>${esc(l.text)}</p>`
              : `<button data-a="line" data-i="${i}">${esc(l.text)}</button>`,
          )
          .join('')
      : `<p class="noLyrics">${t(reports.get(x.id) || 'none')}</p>`
    if (!ls.length) noWords(t(reports.get(x.id) || 'none'))
    v.scrollTop = 0
    syncWords()
  } catch (e) {
    if (key === lyricId && !unauth(e)) noWords(t('err'))
  }
}
function updateHeart(x) {
  for (const el of document.querySelectorAll('[data-a=favNow]')) {
    el.disabled = !x
    el.classList.toggle('liked', !!x?.starred)
    el.innerHTML = icon('heart')
    el.title = t(x?.starred ? 'unlike' : 'like')
    el.setAttribute('aria-label', el.title)
    el.setAttribute('aria-pressed', String(!!x?.starred))
  }
}
async function like(s) {
  if (!s || starRequests.has(s.id)) return
  starRequests.add(s.id)
  try {
    const value = await api.star(s.id, !s.starred)
    starState.set(s.id, value)
    const state = player.getState()
    for (const item of [s, ...songs, ...picks, ...recent, ...state.queue])
      if (item.id === s.id) item.starred = value
    if (state.song?.id === s.id) updateHeart(state.song)
    if (view === 'fav' && !value) {
      const i = songs.findIndex((item) => item.id === s.id)
      if (i >= 0) {
        songs.splice(i, 1)
        offset = Math.max(0, offset - 1)
        if (total != null) total = Math.max(0, total - 1)
      }
      if (!songs.length && moreAvailable) return loadSongs()
      paint()
    } else {
      document.querySelectorAll('[data-a=like]').forEach((el) => {
        if (songs[Number(el.dataset.i)]?.id !== s.id) return
        el.classList.toggle('liked', value)
        el.title = t(value ? 'unlike' : 'like')
        el.setAttribute('aria-label', el.title)
      })
      spotlight(state)
    }
  } finally {
    starRequests.delete(s.id)
  }
}
function toggle() {
  const st = player.getState()
  if (st.queue.length) player.toggle()
  else if (songs.length) {
    player.play(songs, 0)
    openPlaying()
  } else toast(t('nothing'))
}
async function shuffle() {
  const key = ++shuffleRequest
  const button = $('#shuffle')
  button.disabled = true
  try {
    const tracks =
      view === 'home' && !query && !genre && moreAvailable
        ? (await api.random(pageSize)).map(cleanRecord)
        : songs
    if (key !== shuffleRequest || !tracks.length) return
    player.setMode('shuffle')
    player.play(tracks, Math.floor(Math.random() * tracks.length))
    openPlaying()
  } finally {
    button.disabled = !songs.length
  }
}
// A trusted same-origin panel keeps the parent audio element and queue alive.
// Only the fixed destinations below may be opened. Never use a URL from messages.
const panel = $('#adminPanel')
const host = $('#adminHost')
function closeAdmin() {
  if (panel.hidden) return
  host.replaceChildren()
  panel.hidden = true
  $('main').inert = !$('#full').hidden
  if (!$('main').inert) $('#adminMenu').focus()
}
function openAdmin(key) {
  if (
    !api.session()?.isAdmin ||
    !localStorage.getItem('token') ||
    !Object.prototype.hasOwnProperty.call(routes, key)
  )
    return
  closeFull()
  closeQueue()
  accountMenu(false)
  const frame = document.createElement('iframe')
  frame.setAttribute(
    'sandbox',
    'allow-scripts allow-same-origin allow-forms allow-modals allow-downloads',
  )
  frame.referrerPolicy = 'no-referrer'
  frame.title = t(key)
  frame.src = routes[key]
  frame.onload = () => {
    if (host.firstElementChild !== frame) return
    try {
      const url = frame.contentWindow.location
      if (url.href === 'about:blank') return
      if (
        url.origin !== location.origin ||
        !['/app/', '/app/review.html', '/app/accounts.html'].includes(
          url.pathname,
        )
      ) {
        closeAdmin()
        toast(t('noAccess'))
      }
    } catch {
      closeAdmin()
    }
  }
  $('#adminTitle').textContent = t('management')
  $('main').inert = true
  panel.hidden = false
  host.replaceChildren(frame)
  $('#closeAdmin').focus()
}
window.addEventListener('message', (e) => {
  const frame = host.firstElementChild
  if (
    !frame ||
    e.origin !== location.origin ||
    e.source !== frame.contentWindow
  )
    return
  if (e.data?.type === 'sunrain:close-admin') closeAdmin()
})
function signIn() {
  $('#shell').hidden = true
  frame()
  if (location.hash === '#register') changeForm(true)
  if (!$('#sign').open) $('#sign').showModal()
}
function translate(el, key) {
  el.dataset.t = key
  el.textContent = t(key)
}
function changeForm(join) {
  $('#signForm').hidden = join
  $('#joinForm').hidden = !join
  $('#joinSuccess').hidden = true
  $('#pass').value = ''
  for (const el of [$('#problem'), $('#joinError')]) {
    delete el.dataset.t
    el.textContent = ''
  }
  translate($('#signTitle'), join ? 'register' : 'welcome')
  translate($('#changeForm'), join ? 'toLogin' : 'register')
  if (join) $('#requestedUser').value = $('#user').value.trim().slice(0, 32)
  if (!join && location.hash === '#register')
    history.replaceState(null, '', location.pathname + location.search)
  $(join ? '#requestedUser' : '#user').focus()
}
function quit() {
  ++seq
  ++lyricId
  api.logout()
  location.reload()
}
async function enter() {
  $('#sign').close()
  $('#shell').hidden = false
  frame()
  loadSongs()
  recommendations()
  api
    .genres()
    .then((data) => {
      genres = data
      drawGenres()
    })
    .catch(unauth)
  try {
    playlists = (await api.playlists()).map(cleanRecord)
    frame()
    toolLabels()
  } catch (e) {
    unauth(e)
  }
}
$('#sign').oncancel = (e) => e.preventDefault()
$('#changeForm').onclick = () => changeForm($('#joinForm').hidden)
$('#joinForm').onsubmit = async (e) => {
  e.preventDefault()
  const button = $('#joinForm .primary')
  if (button.disabled) return
  const input = $('#requestedUser')
  const username = input.value.trim()
  const error = $('#joinError')
  if (
    !/^[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff_.-]{2,31}$/.test(
      username,
    )
  ) {
    translate(error, 'invalidName')
    input.focus()
    return
  }
  delete error.dataset.t
  error.textContent = ''
  button.disabled = input.disabled = $('#changeForm').disabled = true
  translate(button, 'joining')
  try {
    const result = await fetch('/studio/api/register', {
      method: 'POST',
      mode: 'same-origin',
      redirect: 'error',
      cache: 'no-store',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({ username }),
      signal: AbortSignal.timeout(20000),
    })
    if (result.status !== 202) {
      translate(
        error,
        { 400: 'invalidName', 429: 'rateLimit' }[result.status] || 'joinFailed',
      )
      return
    }
    $('#user').value = username
    changeForm(false)
    $('#joinSuccess').hidden = false
  } catch {
    translate(error, 'joinFailed')
  } finally {
    button.disabled = input.disabled = $('#changeForm').disabled = false
    translate(button, 'submitJoin')
  }
}
$('#signForm').onsubmit = async (e) => {
  e.preventDefault()
  const button = $('#signForm .primary')
  if (button.disabled) return
  button.disabled = $('#changeForm').disabled = true
  $('#joinSuccess').hidden = true
  delete $('#problem').dataset.t
  $('#problem').textContent = ''
  try {
    await api.login($('#user').value.trim(), $('#pass').value)
    $('#pass').value = ''
    enter()
  } catch {
    translate($('#problem'), 'wrong')
  } finally {
    button.disabled = $('#changeForm').disabled = false
  }
}
$('#find').onsubmit = (e) => {
  e.preventDefault()
  loadSongs()
}
$('#query').oninput = (e) => {
  if (e.isComposing) return
  clearTimeout(timeout)
  timeout = setTimeout(() => loadSongs(), 260)
}
$('#lists').onchange = (e) => {
  genre = ''
  drawGenres()
  selected = e.target.value === '' ? null : playlists[Number(e.target.value)]
  sourceTracks = null
  view = selected ? 'playlist' : 'home'
  $('#query').value = ''
  loadSongs()
}
$('#sort').onchange = (e) => {
  sort = e.target.value
  loadSongs()
}
$('#genreSelect').onchange = (e) => filterGenre(e.target.value)
$('#seek').oninput = (e) =>
  player.seek(
    (e.target.value / 1000) *
      (player.getState().duration || player.getState().song?.duration || 0),
  )
$('#level').oninput = (e) => player.setVolume(e.target.value / 100)
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if ($('#shell').classList.contains('drawer')) drawer(false)
    else if (!$('#queue').hidden) closeQueue()
    else if (!$('#full').hidden) closeFull()
    else if (!panel.hidden) closeAdmin()
    accountMenu(false)
  }
  if (e.code === 'Space' && e.target === document.body && !$('#shell').hidden) {
    e.preventDefault()
    toggle()
  }
})
document.addEventListener('click', async (e) => {
  const el = e.target.closest('button[data-a]')
  const a = el?.dataset.a,
    i = Number(el?.dataset.i)
  if (a !== 'user') accountMenu(false)
  if (!e.target.closest('#queue') && a !== 'queue') closeQueue()
  if (!a) return
  const state = player.getState()
  try {
    if (a !== 'openRail') drawer(false)
    switch (a) {
      case 'home':
        await libraryTab('home')
        break
      case 'favorites':
        await libraryTab('fav')
        break
      case 'history':
        await libraryTab('recent')
        break
      case 'openRail':
        drawer(true)
        break
      case 'hideRail':
        drawer(false)
        break
      case 'playlist':
        $('#lists').value = String(i)
        $('#lists').onchange({ target: $('#lists') })
        break
      case 'pick':
        playPick(i)
        break
      case 'pickLike':
        await like(picks[i])
        spotlight()
        break
      case 'promote':
        focusIndex = i
        spotlight()
        break
      case 'renew':
        await recommendations()
        break
      case 'follow':
        follow(true)
        break
      case 'lang':
        english = !english
        localStorage.setItem('locale', english ? 'en' : 'zh-Hans')
        frame()
        if (!$('#shell').hidden) paint()
        break
      case 'user':
        accountMenu($('#accountMenu').hidden)
        break
      case 'logout':
        quit()
        break
      case 'admin':
        openAdmin(el.dataset.route)
        break
      case 'closeAdmin':
        closeAdmin()
        break
      case 'direction':
        order = order === 'ASC' ? 'DESC' : 'ASC'
        loadSongs()
        break
      case 'genre':
        filterGenre(genres[i - 1]?.id || '')
        break
      case 'fav':
        selected = null
        view = view === 'fav' ? 'home' : 'fav'
        $('#query').value = ''
        loadSongs()
        break
      case 'shuffle':
        await shuffle()
        break
      case 'more':
        loadSongs(true)
        break
      case 'retry':
        loadSongs()
        break
      case 'song':
        ++shuffleRequest
        if (songs.length) {
          if (state.song?.id === songs[i]?.id) {
            if (!state.playing && !state.loading) player.toggle()
          } else player.play(songs, i)
          openPlaying()
        }
        break
      case 'toggle':
        toggle()
        break
      case 'add':
        player.enqueue(songs[i])
        toast(t('added'))
        break
      case 'prev':
        player.prev()
        break
      case 'next':
        player.next()
        break
      case 'mode':
        player.cycleMode()
        toast(t(player.getState().mode))
        break
      case 'volume':
        if (state.volume) lastVolume = state.volume
        player.setVolume(state.volume ? 0 : lastVolume)
        break
      case 'like':
        await like(songs[i])
        break
      case 'favNow':
        await like(state.song || songs[0])
        break
      case 'queue':
        if ($('#queue').hidden) {
          $('#queue').hidden = false
          queueView(state)
          $('#entries .current')?.scrollIntoView?.({ block: 'nearest' })
        } else closeQueue()
        break
      case 'select':
        player.select(i)
        openPlaying()
        break
      case 'remove':
        player.remove(i)
        break
      case 'line':
        follow(true)
        if (synced && lyricLines[i]?.time != null)
          player.seek(lyricLines[i].time - lyricOffset / 1000)
        break
      case 'earlier':
        adjustTiming(500)
        break
      case 'later':
        adjustTiming(-500)
        break
      case 'resetOffset':
        adjustTiming(0)
        break
      case 'report':
        confirmReport()
        break
      case 'dismissReport':
        $('#reportDialog').close()
        break
      case 'sendReport':
        await sendReport()
        break
      case 'collapse':
        closeFull()
        break
      case 'full':
        if ($('#full').hidden) showFull()
        else closeFull()
        break
    }
  } catch (e) {
    if (!unauth(e)) toast(t('err'))
  }
})
window.addEventListener('storage', (e) => {
  if (e.key === 'locale') {
    english = (e.newValue || '').startsWith('en')
    frame()
    if (!$('#shell').hidden) paint()
  }
  if (!e.key || ['role', 'userId', 'is-authenticated'].includes(e.key))
    location.reload()
})
if (window.parent !== window) {
  window.parent.postMessage({ type: 'sunrain:close-admin' }, location.origin)
} else if (api.session()) enter()
else signIn()
