import httpClient from '../dataProvider/httpClient'

const base = '/studio/api'

async function request(path = '', options = {}) {
  try {
    const { json } = await httpClient(base + path, {
      cache: 'no-store',
      ...options,
    })
    if (json && !json.error) return json
    throw new Error(json?.error || '整理服务没有返回有效数据。')
  } catch (err) {
    if (err.body?.error) throw new Error(err.body.error)
    if (err.status === 401) throw new Error('登录已过期，请重新登录。')
    if (err.status === 403) throw new Error('仅管理员可整理曲目。')
    if (err.status || err instanceof TypeError) {
      throw new Error('无法连接整理服务，请稍后重试。')
    }
    throw err
  }
}

export const loadTracks = (signal) => request('/tracks', { signal })

export const findCandidates = (id, signal) =>
  request(`/tracks/${encodeURIComponent(id)}/candidates`, { signal })

export const importTrack = (id, fields, cover = false, lyrics = false) =>
  request(`/tracks/${encodeURIComponent(id)}/import`, {
    method: 'POST',
    body: JSON.stringify({ fields, cover, lyrics }),
  })

export const loadBatch = (signal) => request('/batch', { signal })
export const startBatch = (options) =>
  request('/batch', { method: 'POST', body: JSON.stringify(options) })
export const cancelBatch = () =>
  request('/batch/cancel', { method: 'POST', body: '{}' })

export const privacy =
  '在线补全会按需向 iTunes、MusicBrainz、TheAudioDB、LRCLIB 等服务发送曲名、歌手、专辑、时长等信息，并可能用发行编号查询 Cover Art Archive，不上传音频。'

export const fieldLabels = {
  title: '曲名',
  artist: '歌手',
  album: '专辑',
  albumArtist: '专辑歌手',
  year: '年份',
  track: '曲序',
}

export function readFields(track) {
  return Object.fromEntries(
    Object.keys(fieldLabels).map((key) => [key, String(track[key] ?? '')]),
  )
}

const emptyAlbums = new Set([
  '',
  '未分类专辑',
  '未知专辑',
  '[unknown album]',
  'unknown album',
])

export const missing = {
  缺专辑: (track) =>
    !track.readonly &&
    emptyAlbums.has((track.album || '').trim().toLowerCase()),
  缺封面: (track) => !track.readonly && !track.cover,
  缺歌词: (track) => !track.readonly && !track.lyrics,
}

export const filters = {
  全部: () => true,
  未导入: (track) => !track.imported && !track.readonly,
  ...missing,
  已导入: (track) => track.imported,
}

export function searchTracks(tracks, query) {
  const terms = query.trim().toLowerCase().split(/\s+/)
  if (!terms[0]) return tracks
  return tracks.filter(({ path, title, artist, album, albumArtist }) => {
    const text = [title, artist, album, albumArtist, path]
      .join(' ')
      .toLowerCase()
    return terms.every((term) => text.includes(term))
  })
}
