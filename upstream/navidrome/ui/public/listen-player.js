// SPDX-License-Identifier: GPL-3.0-only
// One HTMLAudioElement, with a queue scoped to this page. Resolve a stream URL
// only when it is needed, never put it into the queue or a notification.
export function createPlayer({
  audio,
  url,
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
  let remaining = []
  let history = []
  let future = []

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
    volume: audio.muted ? 0 : audio.volume,
  })

  function notify() {
    if (media) {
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

  function activate(i, autoplay) {
    revision++
    wanted = attached = playing = loading = false
    audio.pause()
    index = i
    current = 0
    duration = seconds(song()?.duration)
    pendingSeek = null
    if (autoplay && song()) {
      resume()
    } else {
      audio.removeAttribute('src')
      audio.load()
      notify()
    }
  }

  function resetShuffle(i) {
    remaining =
      mode === 'shuffle' ? queue.map((_, n) => n).filter((n) => n !== i) : []
    history = []
    future = []
  }

  function play(songs, i = 0) {
    if (!Array.isArray(songs)) return
    queue = Object.freeze([...songs])
    const start = !queue.length ? -1 : valid(i) ? i : 0
    resetShuffle(start)
    activate(start, true)
  }

  function enqueue(...items) {
    if (!items.length || !items.every(Boolean)) return
    const start = queue.length
    queue = Object.freeze([...queue, ...items])
    if (index < 0) activate(0, false)
    else {
      if (mode === 'shuffle')
        for (let i = start; i < queue.length; i++) remaining.push(i)
      notify()
    }
  }

  function select(i) {
    if (!valid(i)) return
    resetShuffle(i)
    activate(i, true)
  }

  function remove(i) {
    if (!valid(i)) return
    queue = Object.freeze(queue.filter((_, n) => n !== i))
    if (i === index) {
      const replacement = queue.length ? i % queue.length : -1
      resetShuffle(replacement)
      activate(replacement, wanted)
    } else {
      if (i < index) index--
      resetShuffle(index)
      notify()
    }
  }

  function step(direction) {
    if (!song()) return
    if (mode !== 'shuffle' || queue.length < 2) {
      activate((index + direction + queue.length) % queue.length, true)
      return
    }
    if (direction < 0 && history.length) {
      future.push(index)
      activate(history.pop(), true)
      return
    }
    // Sample without replacement. Going back and then forward retraces history.
    if (!remaining.length && !future.length) {
      remaining = queue.map((_, n) => n).filter((n) => n !== index)
    }
    const i = future.length
      ? future.pop()
      : remaining.splice(Math.floor(Math.random() * remaining.length), 1)[0]
    history.push(index)
    if (history.length > queue.length) history.shift()
    activate(i, true)
  }

  const next = () => step(1)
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
    resetShuffle(index)
    notify()
  }

  function cycleMode() {
    mode = { list: 'single', single: 'shuffle', shuffle: 'list' }[mode]
    resetShuffle(index)
    notify()
    return mode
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
    if (!attached || audio.paused) return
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
    if (!attached || !wanted) return
    // A truncated response can end without a usable media timeline. Replaying
    // that response in single-track mode would create an endless request loop.
    if (audio.error || (audio.duration === 0 && !seconds(audio.currentTime))) {
      fail(audio.error)
      return
    }
    if (mode === 'single' || queue.length === 1) {
      wanted = playing = false
      seek(0)
      resume()
    } else next()
  })
  audio.addEventListener('error', () => {
    if (attached && audio.error) fail(audio.error)
  })

  if (media) {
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
        media.setActionHandler(name, handler)
      } catch {
        /* Unsupported action. */
      }
    }
  }

  return {
    play,
    enqueue,
    select,
    remove,
    toggle,
    prev,
    next,
    seek,
    setVolume,
    cycleMode,
    setMode,
    getState,
  }
}
