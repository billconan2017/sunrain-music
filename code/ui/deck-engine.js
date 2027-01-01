// SPDX-License-Identifier: GPL-3.0-only
// Adapted from upstream/navidrome/ui/public/listen-player.js. One controller
// per medium. Only the foreground one owns the OS media session. Its
// suspended sibling retains the queue, index and timestamp but no stream.
export function createPlayer({
  active = () => true,
  position = () => 0,
  audio,
  url,
  beforePlay = () => {},
  beforeWrap = () => null,
  routeAction = () => false,
  change = () => {},
  error = () => {},
}) {
  let queue = Object.freeze([])
  let index = -1
  let mode = 'list'
  let current = 0
  let duration = 0
  let playing = false
  let loading = false
  let wanted = false
  let attached = false
  let revision = 0
  let pendingSeek = null


  const media = globalThis.navigator?.mediaSession
  let mediaSong = null
  const song = () => queue[index] ?? null
  const seconds = (n) => (Number.isFinite(+n) && +n > 0 ? +n : 0)
  const valid = (i) => Number.isInteger(i) && i >= 0 && i < queue.length
  const getState = () => ({
    song: song(),
    queue,
    index,
    playing,
    current,
    duration,
    mode,
    loading,
    wanted,
    volume: audio.muted ? 0 : audio.volume,
  })

  function notify() {
    if (media && active()) {
      if (mediaSong !== song()) {
        mediaSong = song()
        try {
          media.metadata = mediaSong
            ? new MediaMetadata({
                title: mediaSong.title || '未命名歌曲',
                artist: mediaSong.artist || '',
                album: mediaSong.album || '',
              })
            : null
        } catch {
          /* The OS may not support metadata. */
        }
      }
      try {
        media.playbackState = !song() ? 'none' : playing ? 'playing' : 'paused'
        if (duration > 0) {
          media.setPositionState?.({
            duration,
            position: Math.min(current, duration),
            playbackRate: audio.playbackRate || 1,
          })
        } else {
          media.setPositionState?.()
        }
      } catch {
        /* Some browsers implement only a subset of Media Session. */
      }
    }
    change(getState())
  }

  function fail(reason) {
    revision++
    attached = wanted = playing = loading = false
    audio.pause()
    notify()
    // Leave the failed entry selected. Only a user action can retry it.
    error(
      reason?.name === 'NotAllowedError'
        ? '浏览器暂停了自动播放，请点播放继续'
        : '这首歌播放失败，请检查连接或选择其他歌曲',
    )
  }

  function applySeek() {
    if (!attached || pendingSeek === null || audio.readyState === 0) return
    try {
      audio.currentTime = duration
        ? Math.min(pendingSeek, duration)
        : pendingSeek
      pendingSeek = null
    } catch {
      pendingSeek = null
      current = seconds(audio.currentTime)
      error('当前音频暂时无法跳转')
    }
  }

  function resume() {
    if (!song() || wanted) return
    beforePlay()
    const request = ++revision
    wanted = loading = true
    let started
    try {
      if (!attached) {
        const src = url(song())
        if (!src) throw new Error()
        audio.src = src
        attached = true
        if (current > 0) pendingSeek = current
      }
      applySeek()
      started = audio.play()
    } catch (reason) {
      fail(reason)
      return
    }
    notify()
    // A previous play() may settle after a pause, rapid skip or removal.
    started?.then(
      () => {
        if (request !== revision || !wanted || playing) return
        playing = true
        loading = false
        notify()
      },
      (reason) => {
        if (request !== revision) return
        if (reason?.name === 'AbortError') pause()
        else fail(reason)
      },
    )
  }

  function pause() {
    revision++
    wanted = playing = loading = false
    audio.pause()
    notify()
  }

  // Release the audio stream during video playback. Resume at the same
  // position only when the listener explicitly switches back to music.
  function suspend() {
    if (attached && pendingSeek === null) current = seconds(audio.currentTime)
    attached = false
    pause()
    audio.removeAttribute('src')
    audio.load()
  }

  function activate(i, autoplay, startAt = position(queue[i])) {
    revision++
    wanted = attached = playing = loading = false
    audio.pause()
    index = i
    current = seconds(startAt)
    duration = seconds(song()?.duration)
    if (duration && current >= duration) current = 0
    pendingSeek = null
    if (autoplay && song()) {
      resume()
    } else {
      audio.removeAttribute('src')
      audio.load()
      notify()
    }
  }

  // Shuffle order is materialised by the view so it can be restored after
  // a refresh. Reordering the queue never restarts the active recording.
  function play(songs, i = 0, autoplay = true, startAt) {
    if (!Array.isArray(songs)) return
    queue = Object.freeze([...songs])
    activate(!queue.length ? -1 : valid(i) ? i : 0, autoplay, startAt)
  }

  function reorder(items) {
    const i = items.findIndex(x => x.id === song()?.id)
    if (i < 0) return
    queue = Object.freeze([...items])
    index = i
    notify()
  }

  function reset() {
    mode = 'list'
    play([])
  }

  function select(i) {
    if (valid(i)) activate(i, true)
  }

  function remove(i) {
    if (!valid(i)) return
    queue = Object.freeze(queue.filter((_, n) => n !== i))
    if (i === index) {
      activate(queue.length ? i % queue.length : -1, wanted)
    } else {
      if (i < index) index--
      notify()
    }
  }

  function step(direction) {
    if (song()) activate((index + direction + queue.length) % queue.length, true)
  }

  function next(){
    if(song()&&index===queue.length-1){
      const key=revision
      const pending=beforeWrap()
      if(pending){
        pending.then(()=>{if(revision===key)step(1)})
        return
      }
    }
    step(1)
  }
  const prev = () => step(-1)
  const toggle = () => (wanted ? pause() : resume())

  function seek(value) {
    if (!song() || !Number.isFinite(+value)) return
    current = pendingSeek = Math.max(0, Math.min(+value, duration || Infinity))
    applySeek()
    notify()
  }

  function setVolume(value) {
    if (!Number.isFinite(+value)) return
    audio.volume = Math.max(0, Math.min(1, +value))
    if (audio.muted && +value > 0) audio.muted = false
    notify()
  }

  function setMode(value) {
    if (!['list', 'single', 'shuffle'].includes(value)) return
    mode = value
    notify()
  }

  function metadata() {
    if (!attached) return
    duration = seconds(audio.duration) || seconds(song()?.duration)
    applySeek()
    if (duration) current = Math.min(current, duration)
    notify()
  }

  audio.addEventListener('loadedmetadata', metadata)
  audio.addEventListener('durationchange', metadata)
  audio.addEventListener('volumechange', notify)
  audio.addEventListener('timeupdate', () => {
    if (!attached || pendingSeek !== null) return
    current = seconds(audio.currentTime)
    notify()
  })
  audio.addEventListener('playing', () => {
    if (!attached || !wanted) return audio.pause()
    if (audio.paused) return
    wanted = playing = true
    loading = false
    notify()
  })
  audio.addEventListener('waiting', () => {
    if (attached && wanted) {
      loading = true
      notify()
    }
  })
  audio.addEventListener('pause', () => {
    if (!attached || !audio.paused || audio.ended || !wanted || audio.error)
      return
    revision++
    wanted = playing = loading = false
    notify()
  })
  audio.addEventListener('ended', () => {
    // A queued event from the preceding source can arrive after a manual skip.
    if (!attached || !wanted || audio.ended === false) return
    // A truncated response can end without a usable media timeline. Replaying
    // that response in single-track mode would create an endless request loop.
    if (audio.error || (audio.duration === 0 && !seconds(audio.currentTime))) {
      fail(audio.error)
      return
    }
    if (mode === 'single') {
      wanted = playing = false
      seek(0)
      resume()
    } else next()
  })
  audio.addEventListener('error', () => {
    if (attached && audio.error) fail(audio.error)
  })

  function focus(release = false) {
    if (!media) return
    mediaSong = null
    const actions = {
      play: resume,
      pause,
      nexttrack: next,
      previoustrack: prev,
      stop: () => {
        pause()
        seek(0)
      },
      seekto: ({ seekTime }) => seek(seekTime),
      seekbackward: ({ seekOffset = 10 } = {}) => seek(current - seekOffset),
      seekforward: ({ seekOffset = 10 } = {}) => seek(current + seekOffset),
    }
    for (const [name, handler] of Object.entries(actions)) {
      try {
        media.setActionHandler(name, release ? null : (details) => {
          if (!routeAction(name, details)) handler(details)
        })
      } catch {
        /* Unsupported action. */
      }
    }
  }

  // 0.9.8 随享模式：往队尾追加，不动正在放的那一首。
  function append(songs) {
    if (!Array.isArray(songs) || !songs.length) return 0
    const known = new Set(queue.map(x => x.id))
    const add = songs.filter(x => x && x.id && !known.has(x.id))
    if (!add.length) return 0
    queue = Object.freeze([...queue, ...add])
    notify()
    return add.length
  }

  return {
    play,
    append,
    reset,
    suspend,
    reorder,
    focus,
    pause,
    resume,
    select,
    remove,
    toggle,
    prev,
    next,
    seek,
    setVolume,
    setMode,
    getState,
  }
}
