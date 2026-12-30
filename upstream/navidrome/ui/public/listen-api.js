// Same-origin Navidrome adapter for the standalone listener. No third-party SDK.
const authKeys = [
  'is-authenticated',
  'token',
  'userId',
  'name',
  'username',
  'role',
  'avatar',
  'subsonic-token',
  'subsonic-salt',
]

const messages = {
  0: [
    '暂时无法连接音乐库，请稍后重试。',
    'Cannot reach the music library. Try again later.',
  ],
  400: ['请填写用户名和密码。', 'Enter your username and password.'],
  401: [
    '登录已失效，请重新登录。',
    'Your session expired. Please sign in again.',
  ],
  403: ['没有权限执行此操作。', 'You do not have permission for this action.'],
  404: ['未找到对应的音乐或歌单。', 'Track, album or playlist not found.'],
  409: ['登录状态已改变，请刷新页面。', 'Your session changed. Please reload.'],
  500: [
    '音乐库暂时无法完成请求。',
    'The music library could not complete this request.',
  ],
  login: ['用户名或密码不正确。', 'Incorrect username or password.'],
}

function failure(status, reason = status) {
  const en = localStorage.getItem('locale') === 'en'
  const text = (messages[reason] || messages[500])[en ? 1 : 0]
  return Object.assign(new Error(text), { status })
}

function credentials() {
  if (localStorage.getItem('is-authenticated') !== 'true') return null
  const u = localStorage.getItem('username')
  const t = localStorage.getItem('subsonic-token')
  const s = localStorage.getItem('subsonic-salt')
  if (!u || !t || !s) return null
  return { u, t, s }
}

export function session() {
  const auth = credentials()
  if (!auth) return null
  return {
    username: auth.u,
    isAdmin: localStorage.getItem('role') === 'admin',
  }
}

let generation = 0

export function logout() {
  generation++
  for (const key of authKeys) localStorage.removeItem(key)
}

// Do not return upstream error payloads, request URLs or credential-bearing objects.
async function post(path, body, contentType) {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 25000)
  try {
    let response
    try {
      response = await fetch(path, {
        method: 'POST',
        body,
        mode: 'same-origin',
        redirect: 'error',
        credentials: 'same-origin',
        cache: 'no-store',
        referrerPolicy: 'no-referrer',
        headers: { Accept: 'application/json', 'Content-Type': contentType },
        signal: controller.signal,
      })
    } catch {
      throw failure(0)
    }
    if (!response.ok) throw failure(response.status)
    try {
      return await response.json()
    } catch {
      throw failure(500)
    }
  } finally {
    clearTimeout(timeout)
  }
}

export async function login(username, password) {
  const name = String(username ?? '').trim()
  if (!name || !password) throw failure(400)
  const attempt = ++generation
  const oldToken = localStorage.getItem('subsonic-token')
  const current = () =>
    attempt === generation &&
    localStorage.getItem('subsonic-token') === oldToken
  let data
  try {
    data = await post(
      '/auth/login',
      JSON.stringify({ username: name, password }),
      'application/json',
    )
  } catch (error) {
    if (!current()) throw failure(409)
    if (error.status === 401) {
      logout()
      throw failure(401, 'login')
    }
    throw error
  }
  if (!current()) throw failure(409)
  if (
    !data?.username ||
    !data.id ||
    !data.token ||
    !data.subsonicToken ||
    !data.subsonicSalt
  ) {
    logout()
    throw failure(500)
  }
  // Mirror the management UI. Publish the authenticated flag last.
  logout()
  try {
    localStorage.setItem('token', data.token)
    localStorage.setItem('userId', data.id)
    localStorage.setItem('name', data.name || data.username)
    localStorage.setItem('username', data.username)
    localStorage.setItem('role', data.isAdmin ? 'admin' : 'regular')
    localStorage.setItem('subsonic-token', data.subsonicToken)
    localStorage.setItem('subsonic-salt', data.subsonicSalt)
    if (data.avatar) localStorage.setItem('avatar', data.avatar)
    localStorage.setItem('is-authenticated', 'true')
  } catch {
    logout()
    throw failure(500)
  }
  return session()
}

function params(auth, fields) {
  return new URLSearchParams({
    ...fields,
    ...auth,
    f: 'json',
    v: '1.8.0',
    c: 'NavidromeUI',
  })
}

async function request(command, fields = {}) {
  const auth = credentials()
  if (!auth) throw failure(401)
  const started = generation
  const current = () => {
    const active = credentials()
    return (
      started === generation &&
      active?.u === auth.u &&
      active.t === auth.t &&
      active.s === auth.s
    )
  }
  try {
    // This server accepts form-encoded POST, avoiding credentials in metadata URLs.
    const data = await post(
      '/rest/' + command,
      params(auth, fields),
      'application/x-www-form-urlencoded;charset=UTF-8',
    )
    if (!current()) throw failure(409)
    const result = data?.['subsonic-response']
    if (result?.status !== 'ok') {
      const status = { 40: 401, 50: 403, 70: 404 }[Number(result?.error?.code)]
      throw failure(status || 500)
    }
    return result
  } catch (error) {
    // Late responses must never sign out a different user or a new session.
    if (!current()) throw failure(409)
    if (error.status === 401) logout()
    throw error
  }
}

const items = (value) => (Array.isArray(value) ? value : [])
const count = (n, max = 500) =>
  Math.max(1, Math.min(max, Math.trunc(Number(n)) || 1))

// Native Navidrome list API: apply filtering and ordering to the whole library,
// then read a single page. The proxy may omit recently withdrawn songs.
export async function songPage({
  offset = 0,
  limit = 60,
  query = '',
  sort = 'title',
  order = 'ASC',
  starred = false,
  genre = '',
  signal,
}) {
  const search = new URLSearchParams({
    _start: offset,
    _end: offset + limit,
    _order: order,
    _sort: sort,
    missing: 'false',
    ...(query && { title: query }),
    ...(starred && { starred: 'true' }),
    ...(genre && { sunrainGenre: genre }),
  })
  const { data: rows, response } = await authenticated(
    '/api/song?' + search,
    signal,
  )
  if (!Array.isArray(rows)) throw failure(500)
  const total = Number.parseInt(response.headers.get('X-Total-Count'), 10)
  return {
    total: Number.isFinite(total) ? total : null,
    tracks: rows
      .filter((row) => row?.id && !row.missing)
      .map((row) => ({
        ...row,
        coverArt:
          row.sunrainCoverArt || (row.hasCoverArt ? 'mf-' + row.id : ''),
        samplingRate: row.samplingRate || row.sampleRate,
      })),
  }
}

async function authenticated(path, signal, body) {
  const token = localStorage.getItem('token')
  const user = localStorage.getItem('userId')
  if (!credentials() || !token || !user) throw failure(401)
  const started = generation
  const response = await fetch(path, {
    method: body ? 'POST' : 'GET',
    body: body ? JSON.stringify(body) : undefined,
    cache: 'no-store',
    mode: 'same-origin',
    redirect: 'error',
    referrerPolicy: 'no-referrer',
    signal,
    headers: {
      Accept: 'application/json',
      'X-ND-Authorization': 'Bearer ' + token,
      ...(body && { 'Content-Type': 'application/json' }),
    },
  })
  const active = () =>
    started === generation && user === localStorage.getItem('userId')
  if (!active()) throw failure(409)
  if (!response.ok) {
    if (response.status === 401 && token !== localStorage.getItem('token'))
      throw failure(409)
    throw failure(response.status)
  }
  const data = response.status === 204 ? null : await response.json()
  if (!active()) throw failure(409)
  const refreshed = response.headers.get('X-ND-Authorization')
  if (refreshed && token === localStorage.getItem('token'))
    localStorage.setItem('token', refreshed.replace(/^Bearer /i, ''))
  return { data, response }
}
export async function genres() {
  const { data } = await authenticated(
    '/studio/api/genres',
    AbortSignal.timeout(25000),
  )
  return items(data?.genres).filter((g) => g?.id && g.name)
}
export async function reportLyrics(id) {
  return authenticated(
    '/studio/api/lyrics/report',
    AbortSignal.timeout(25000),
    { id },
  )
}

export async function song(id) {
  return (await request('getSong', { id })).song || {}
}

export async function playlists() {
  return items((await request('getPlaylists')).playlists?.playlist)
}

export async function playlist(id) {
  return items((await request('getPlaylist', { id })).playlist?.entry)
}

export async function random(size = 20) {
  return items(
    (await request('getRandomSongs', { size: count(size) })).randomSongs?.song,
  )
}

export async function star(id, liked) {
  await request(liked ? 'star' : 'unstar', { id })
  return Boolean(liked)
}

// Native image and audio elements require authenticated GET URLs. Treat them
// as private, short-lived DOM values. Never save them with a queue or share them.
function mediaUrl(command, fields) {
  const auth = credentials()
  if (!auth || !fields.id) return ''
  return '/rest/' + command + '?' + params(auth, fields)
}

export function cover(item, size = 400) {
  return mediaUrl('getCoverArt', {
    id: item?.coverArt,
    size: count(size, 1600),
    square: true,
  })
}

let probe
export function stream(song) {
  if (!song?.id) return ''
  const suffix = String(song.suffix || '').toLowerCase()
  const mime = song.contentType || (suffix && 'audio/' + suffix)
  let direct = !mime || suffix === 'mp3' || mime === 'audio/mpeg'
  if (!direct && typeof document !== 'undefined') {
    probe ||= document.createElement('audio')
    direct =
      !!probe.canPlayType(mime) ||
      (suffix === 'flac' && !!probe.canPlayType('audio/flac'))
  }
  // Prefer native, seekable playback. Ask Navidrome for MP3 on unsupported browsers.
  return mediaUrl(
    'stream',
    direct
      ? { id: song.id, format: 'raw' }
      : { id: song.id, format: 'mp3', maxBitRate: 320 },
  )
}

export async function lyrics(song) {
  if (!song?.id) return []
  let data
  try {
    data = await request('getLyricsBySongId', { id: song.id })
  } catch (error) {
    if (error.status === 404) return []
    throw error
  }
  const versions = items(data.lyricsList?.structuredLyrics).filter((version) =>
    items(version.line).some((line) => line.value?.trim()),
  )
  const version =
    versions.find(
      (v) => v.synced && v.line.some((line) => Number.isFinite(line.start)),
    ) || versions[0]
  if (!version) return []
  const offset = Number(version.offset) || 0
  return version.line
    .map((line) => ({
      time:
        version.synced !== false && Number.isFinite(line.start)
          ? Math.max(0, (line.start - offset) / 1000)
          : null,
      text: String(line.value || '').trim(),
    }))
    .filter((line) => line.text)
}
