// SPDX-License-Identifier: GPL-3.0-only
import * as api from './listen-api.js?v=040a'
import { createPlayer } from './listen-player.js?v=040a'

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
  home: 'M3 11 12 3l9 8v10h-6v-7H9v7H3z',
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
  back: 'M15 6l-6 6 6 6',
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
  home: '首页|Home',
  fav: '收藏|Favourites',
  recent: '最近播放|Recent',
  recently: '最近播放的专辑|Recently played albums',
  albums: '专辑|Albums',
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
  noAlbums: '暂无专辑|No albums yet',
  noPlaylists: '暂无歌单|No playlists yet',
  noQueue:
    '播放队列为空，点歌曲旁的加号即可添加。|Use the plus button next to a track to add it here.',
  noTracks: '暂无歌曲|No tracks yet',
  morePlaylists: '我的歌单|My playlists',
  queueLabel: '播放队列|Playback queue',
  missing: '未标注|Not listed',
  search: '搜索歌曲、歌手、专辑|Find tracks, artists or albums',
  back: '返回|Back',
  daily: '今日推荐|Daily mix',
  playAll: '播放全部|Play all',
  change: '换一批|Refresh',
  selection: '精选专辑|Featured albums',
  all: '查看全部|View all',
  radio: '随心听|Song picks',
  loading: '正在加载…|Loading…',
  empty: '暂无内容|Nothing here yet',
  play: '播放|Play',
  pause: '暂停|Pause',
  prev: '上一首|Previous',
  next: '下一首|Next',
  like: '收藏|Like',
  unlike: '取消收藏|Unlike',
  more: '显示更多|Show more',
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
  none: '这首歌还没有歌词|No lyrics available',
  err: '加载失败，请重试|Could not load. Try again.',
  bad: '暂时无法播放这首歌|This track is unavailable',
  again: '重试|Retry',
  wrong:
    '登录失败，请检查账号、密码或网络|Sign-in failed. Check credentials or network.',
  time: '播放进度|Seek',
  exit: '收起|Collapse',
  unknown: '未知歌手|Unknown artist',
  playlists: '歌单|Playlists',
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
let view = 'home',
  selected,
  albums = [],
  songs = [],
  playlists = [],
  mix = [],
  featured = [],
  seq = 0,
  previous = [],
  count = 36,
  toastTimer,
  lyricId = 0,
  loadingPage = false,
  pageError = false,
  lyricLines = [],
  activeLine = -1,
  lastState,
  lastVolume = 0.8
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
    title: nameOf(row.title),
    name: nameOf(row.name),
    album: nameOf(row.album),
    artist:
      credit(row.displayArtist) || credit(row.artists) || credit(row.artist),
    albumArtist:
      credit(row.displayAlbumArtist) ||
      credit(row.albumArtists) ||
      credit(row.albumArtist),
    composer:
      credit(row.displayComposer) || credit(creators) || credit(row.composer),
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
function readable(s) {
  return (
    s &&
    !/unknown (artist|title|album)|^未知|[\u0080-\u00ff]{2}|\ufffd|www\.|\.com\b|\.cn\b|https?:|音乐网|娱乐网|下载站|串烧/i.test(
      s,
    )
  )
}
// Use available album metadata immediately, without probing a batch of thumbnails.
function recommend(items) {
  const pool = items.map(cleanRecord)
  const covered = pool.filter(
    (x) => x.coverArt && readable(x.name) && readable(x.artist),
  )
  const best = [],
    ids = new Set(),
    artists = new Set()
  for (const x of [...covered, ...pool]) {
    if (!x.id || ids.has(x.id) || artists.has(x.artist)) continue
    ids.add(x.id)
    artists.add(x.artist)
    best.push(x)
  }
  return [...new Set([...best, ...covered, ...pool])].slice(0, 6)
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
    icon('music') +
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
  document.title = tt('Sunrain · 听歌', 'Sunrain · Listen')
  document
    .querySelectorAll('[data-t]')
    .forEach((el) => (el.textContent = t(el.dataset.t)))
  document
    .querySelectorAll('.switch')
    .forEach((el) => (el.innerHTML = icon('lang') + tt('English', '简体中文')))
  document.querySelectorAll('.brand').forEach((el) => {
    el.innerHTML =
      '<svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="12" fill="#0d5646"/><path fill="#f2d59d" d="M8 19a12 12 0 1 1 24 0Z"/><path d="M8 23h24m-20 4v1m4-1v4m4-4v2m4-2v5m4-5v1" stroke="#c2efd2" stroke-width="2.2"/></svg><span>Sunrain</span>'
  })
  $('#menu').innerHTML = [
    ['home', 'home'],
    ['albums', 'album'],
    ['fav', 'heart'],
    ['recent', 'clock'],
    ['lists', 'list'],
  ]
    .map(
      ([k, i]) =>
        `<button title="${t(k)}" data-a="${k}" class="${k === (view === 'album' ? 'albums' : view === 'playlist' ? 'lists' : view) ? 'active' : ''}">${icon(i)}<span>${t(k)}</span></button>`,
    )
    .join('')
  $('#lists').innerHTML = playlists.length
    ? `<small>${t('morePlaylists')}</small>` +
      playlists
        .map(
          (x, i) =>
            `<button title="${esc(x.name)}" data-a="playlist" data-i="${i}">${icon('music')}${txt(x.name)}</button>`,
        )
        .join('')
    : ''
  const admin = !!api.session()?.isAdmin
  $('footer').hidden = $('#adminMenu').hidden = !admin
  for (const el of document.querySelectorAll('#accountMenu a')) el.remove()
  for (const [id, key] of [
    ['review', 'review'],
    ['manage', 'studio'],
    ['accounts', 'accounts'],
  ]) {
    const link = $('#' + id)
    link.hidden = !admin
    if (admin) {
      link.innerHTML = icon(key) + '<span>' + t(key) + '</span>'
      link.title = t(key)
      const a = link.cloneNode(true)
      a.removeAttribute('id')
      $('#accountMenu').append(a)
    }
  }
  $('#loupe').innerHTML = icon('search')
  $('#loupe').title = t('search')
  $('#query').placeholder = t('search')
  $('#query').setAttribute('aria-label', t('search'))
  $('.back').innerHTML = icon('back')
  $('.back').title = t('back')
  $('.back').hidden = !previous.length && view === 'home'
  $('#verse').setAttribute('aria-label', t('lyrics'))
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
  lastState = null
  renderPlayer(player.getState())
}
function tile(x, i, action) {
  const name = caption(x)
  return `<button class="tile" title="${esc(name)}" data-a="${action}" data-i="${i}">${art(x)}${txt(name, 'b')}${txt(action === 'playlist' ? tt(`${x.songCount || 0} 首`, `${x.songCount || 0} tracks`) : x.artist || t('unknown'), 'small')}</button>`
}
function songRow(x, i, inQ = false) {
  const now = player.getState()
  const active = inQ ? i === now.index : x.id === now.song?.id
  const title = caption(x)
  const titleLine = `<span class="trackCopy">${txt(title, 'b')}${txt(x.artist || t('unknown'), 'small')}</span>`
  const number = `<span class="index"><span>${String(i + 1).padStart(2, '0')}</span>${icon('play')}</span>`
  const album = txt(x.album || '—', 'small', 'albumName')
  const quality = txt(x.suffix?.toUpperCase() || '—', 'small', 'format')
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
const heading = (title, actions = '') =>
  `<div class="heading"><h2 class="cut" title="${esc(title)}">${esc(title)}</h2>${actions}</div>`
const empty = (key = 'empty') => `<p class="empty">${t(key)}</p>`
const playAll = () =>
  `<button class="primary" data-a="playAll">${icon('play')} ${t('playAll')}</button>`
const grid = (items, action = 'album', style = '') =>
  items.length
    ? `<div class="grid ${style}">${items.map((x, i) => tile(x, i, action)).join('')}</div>`
    : empty(action === 'playlist' ? 'noPlaylists' : 'noAlbums')
function paint() {
  const page = $('#page')
  page.setAttribute('aria-busy', String(loadingPage))
  if (loadingPage) {
    page.innerHTML = empty('loading')
    return
  }
  if (pageError) {
    page.innerHTML = `<p class="empty">${t('err')} <button data-a="retry">${t('again')}</button></p>`
    return
  }
  let html = ''
  const playButton = songs.length ? playAll() : ''
  if (view === 'home') {
    if (featured.length) {
      html += heading(
        t('selection'),
        `<button class="textButton" data-a="albums">${t('all')}${icon('arrow')}</button>`,
      )
      html += grid(featured, 'album', 'strip')
    }
    html += heading(
      t('radio'),
      `<div class="row"><button class="textButton" data-a="refresh">${icon('refresh')}${t('change')}</button>${playButton}</div>`,
    )
  } else if (view === 'lists') {
    html = heading(t('morePlaylists')) + grid(playlists, 'playlist')
  } else if (['albums', 'recent'].includes(view)) {
    html = heading(t(view === 'recent' ? 'recently' : view)) + grid(albums)
    if (view === 'albums' && albums.length >= count)
      html += `<div class="empty"><button class="primary" data-a="more">${t('more')}</button></div>`
  } else if (view === 'search') {
    html = heading(`“${selected}”`)
    if (albums.length) html += grid(albums, 'album', 'searchAlbums')
    if (songs.length) html += heading(t('trackName'), playButton)
  } else if (view === 'album' || view === 'playlist') {
    const meta = [
      selected.artist,
      selected.year,
      tt(songs.length + ' 首', songs.length + ' tracks'),
    ].filter(Boolean)
    html = `<div class="collection">${art(selected)}<div><small>${t(view === 'album' ? 'albumName' : 'lists')}</small><h2>${esc(caption(selected))}</h2>${txt(meta.join(' · '), 'p')}${playButton}</div></div>`
  } else html = heading(t(view), playButton)
  if (songs.length) {
    html += `<div class="song songLabels" aria-hidden="true"><div class="begin"><span class="index">#</span><span class="labelTrack">${t('trackName')}</span><span class="albumName">${t('albumName')}</span><span class="format">${t('format')}</span></div><span class="tool"></span><span class="tool"></span><span class="duration">${t('length')}</span></div>`
    html += `<div class="songs">${songs.map((s, i) => songRow(s, i)).join('')}</div>`
  } else if (
    !['lists', 'albums', 'recent'].includes(view) &&
    !(view === 'search' && albums.length)
  ) {
    html += empty({ fav: 'favEmpty', search: 'noResults' }[view] || 'noTracks')
  }
  page.innerHTML = html
}
function unauth(e) {
  if (e?.status === 401 || !api.session()) {
    quit()
    return true
  }
  return false
}
async function open(v, arg, remember = true) {
  const n = ++seq
  if (remember && v !== view) {
    previous.push([view, selected])
    previous = previous.slice(-14)
  }
  const more = v === 'albums' && view === 'albums' && arg === 'more'
  if (!more) count = 36
  view = v
  selected = more ? null : arg
  $('#query').value = v === 'search' ? arg : ''
  closeQueue()
  closeFull()
  frame()
  if (!more) $('main').scrollTop = 0
  loadingPage = !more
  pageError = false
  if (more) $('#page [data-a=more]').disabled = true
  else paint()
  try {
    let next = [],
      s = []
    if (v === 'home') {
      if (!mix.length) {
        const [a, b] = await Promise.all([
          api.albums('random', 36),
          api.random(60),
        ])
        if (n !== seq) return
        featured = recommend(a)
        const all = b.map(cleanRecord)
        const good = all.filter(
          (x) =>
            readable(x.title) &&
            readable(x.artist) &&
            x.title.length <= 45 &&
            x.artist.length <= 35 &&
            x.duration >= 55 &&
            x.duration <= 660,
        )
        mix = (good.length ? good : all).slice(0, 30)
      }
      s = mix
      next = featured
    } else if (v === 'fav') s = await api.favorites()
    else if (v === 'lists') playlists = (await api.playlists()).map(cleanRecord)
    else if (v === 'albums') {
      const chunk = await api.albums(
        'alphabeticalByName',
        36,
        more ? albums.length : 0,
      )
      if (n !== seq) return
      next = more ? [...albums, ...chunk] : chunk
      if (more) count += 36
    } else if (v === 'recent') next = await api.albums('recent', 36)
    else if (v === 'album') s = await api.album(arg.id)
    else if (v === 'playlist') s = await api.playlist(arg.id)
    else if (v === 'search') {
      const result = await api.searchLibrary(arg)
      next = result.albums
      s = result.songs
    }
    if (n !== seq) return
    songs = s.map(cleanRecord)
    albums = next.map(cleanRecord)
    loadingPage = false
    if (v === 'lists') frame()
    paint()
  } catch (e) {
    if (n !== seq || unauth(e)) return
    loadingPage = false
    if (more) toast(t('err'))
    else pageError = true
    paint()
  }
}
function closeQueue() {
  $('#queue').hidden = true
  $('#qToggle').setAttribute('aria-expanded', 'false')
}
function closeFull() {
  ++lyricId
  $('#full').hidden = true
  $('main').inert = $('aside').inert = false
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
  if (changed) {
    $('#track').title = t('full')
    $('#track').innerHTML =
      art(x, 120) +
      `<span>${txt(x ? caption(x) : t('nothing'), 'b')}${txt(x?.artist || 'Sunrain', 'small')}</span>`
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
    st.mode !== lastState.mode
  ) {
    const action = st.playing ? 'pause' : 'play'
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
  lastState = st
  const duration = st.duration || x?.duration || 0
  $('#time').textContent = clock(st.current)
  $('#total').textContent = clock(duration)
  $('#seek').disabled = !duration
  fill($('#seek'), duration ? (1000 * st.current) / duration : 0)
  syncWords()
}
function syncWords() {
  if ($('#full').hidden || !lyricLines.length) return
  const now = player.getState().current
  const target = lyricLines.findLastIndex(
    (l) => l.time != null && l.time <= now + 0.12,
  )
  if (target === activeLine) return
  $('#verse .active')?.classList.remove('active')
  activeLine = target
  const verse = $('#verse')
  const node = verse.children[target]
  if (node) {
    node.classList.add('active')
    const top = node.offsetTop - (verse.clientHeight - node.offsetHeight) / 2
    verse.scrollTo?.({
      top,
      behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
        ? 'instant'
        : 'smooth',
    })
  }
}
function details(x) {
  const credits = [
    ['version', songVersion(x) || t('missing')],
    ['albumName', x.album],
    ['albumVersion', x.albumVersion],
    ['albumArtist', x.albumArtist || t('missing')],
    ['composer', x.composer || t('missing')],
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
async function showFull() {
  const x = player.getState().song
  if (!x) {
    closeFull()
    return toast(t('nothing'))
  }
  closeQueue()
  $('#full').hidden = false
  $('main').inert = $('aside').inert = true
  const track = enriched.get(x) || x
  $('#record').innerHTML =
    art(x, 800) +
    `<div class="nowMeta"><h2>${esc(x.title)}</h2><p>${esc(x.artist || t('unknown'))}</p></div><details open><summary>${t('details')}</summary><dl>${details(track)}</dl></details>`
  const v = $('#verse')
  v.innerHTML = txt(t('loading'), 'p')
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
    if (key !== lyricId) return
    lyricLines = ls
    v.innerHTML = ls.length
      ? ls
          .map((l, i) =>
            l.time == null
              ? `<p>${esc(l.text)}</p>`
              : `<button data-a="line" data-i="${i}">${esc(l.text)}</button>`,
          )
          .join('')
      : `<p class="noLyrics">${t('none')}</p>`
    v.scrollTop = 0
    syncWords()
  } catch (e) {
    if (key === lyricId && !unauth(e)) v.textContent = t('err')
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
  if (!s) return
  const value = await api.star(s.id, !s.starred)
  for (const item of [s, ...mix, ...songs, ...player.getState().queue])
    if (item.id === s.id) item.starred = value
  if (view === 'fav' && !value) songs = songs.filter((x) => x.id !== s.id)
  if (player.getState().song?.id === s.id) {
    updateHeart(player.getState().song)
  }
  paint()
}
function toggle() {
  const st = player.getState()
  if (st.queue.length) player.toggle()
  else if (songs.length || mix.length)
    player.play(songs.length ? songs : mix, 0)
  else toast(t('nothing'))
}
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
  open('home', null, false)
  try {
    playlists = (await api.playlists()).map(cleanRecord)
    frame()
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
  const q = $('#query').value.trim()
  open(q ? 'search' : 'home', q)
}
$('#seek').oninput = (e) =>
  player.seek(
    (e.target.value / 1000) *
      (player.getState().duration || player.getState().song?.duration || 0),
  )
$('#level').oninput = (e) => player.setVolume(e.target.value / 100)
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (!$('#queue').hidden) closeQueue()
    else if (!$('#full').hidden) closeFull()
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
    switch (a) {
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
      case 'home':
      case 'fav':
      case 'recent':
      case 'albums':
      case 'lists':
        open(a)
        break
      case 'refresh':
        mix = []
        open('home', null, false)
        break
      case 'more':
        open(view, 'more', false)
        break
      case 'retry':
        open(view, selected, false)
        break
      case 'back': {
        const [v, x] = previous.pop() || ['home', null]
        open(v, x, false)
        break
      }
      case 'album':
        open('album', albums[i])
        break
      case 'playlist':
        open('playlist', playlists[i])
        break
      case 'song':
      case 'playAll':
        if (songs.length) player.play(songs, i || 0)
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
        await like(state.song)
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
        break
      case 'remove':
        player.remove(i)
        break
      case 'line':
        player.seek(lyricLines[i].time)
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
  if (!e.key || ['role', 'userId', 'is-authenticated'].includes(e.key))
    location.reload()
})
if (api.session()) enter()
else signIn()
