"""NetEase public catalogue and original lyric text only. No media URLs."""
import re

import remote_assets as remote


SITE = '网易云'
PROVIDER = '网易云音乐'
SEARCH = 'https://music.163.com/api/search/get'
LYRIC = 'https://music.163.com/api/song/lyric'
_TIMED = re.compile(r'(?m)^\s*\[\d+:\d+')


def _lookup(fetch, endpoint, **params):
    data = fetch.obj(SITE, endpoint, **params)
    if data is None or isinstance(data, dict) and data.get('code') == 404:
        return {}
    if not isinstance(data, dict) or data.get('code') != 200:
        # A provider outage is not a permanent 'no lyrics' result.
        raise remote.Temporary('网易云歌词服务暂不可用')
    return data


def _match(meta, row):
    if not isinstance(row, dict):
        return
    key = row.get('id')
    duration = row.get('duration')
    artists = row.get('artists')
    album = row.get('album') or {}
    if (type(key) is not int or not 0 < key < 2**63
            or type(duration) not in (int, float) or not 0 < duration < 10**7
            or not isinstance(artists, list) or not 1 <= len(artists) <= 32
            or not isinstance(album, dict)):
        return
    # Keep all performers. Silently dropping a missing name can match the wrong duet.
    if any(not isinstance(a, dict) or not remote.safe(a.get('name')) for a in artists):
        return
    for field in ('alias', 'alia', 'transNames'):
        hints = row.get(field) or []
        if not isinstance(hints, list) or any(not isinstance(s, str) or remote.special(s) for s in hints):
            return
    title = row.get('name')
    artist = ' & '.join(a['name'] for a in artists)
    name = album.get('name') or ''
    seconds = duration / 1000
    score = remote.compare(meta, title, artist, name, seconds)
    if score is not None:
        return score, dict(id=key, trackName=title, artistName=artist,
                           albumName=name, duration=seconds, instrumental=False)


def netease(fetch, m):
    """Use the existing rate-limited transport and the shared confidence gate."""
    if (not remote.eligible(m) or not m.get('lyric_revision')
            or 'lyrics' in (m.get('locks') or ())
            or m.get('lyric_status') not in ('none', 'review')):
        return
    # Identical URL and parameter order to the cover lookup, for a shared cache hit.
    data = _lookup(fetch, SEARCH, s=m['title']+' '+m['artist'], type=1, limit=12)
    result = data.get('result') or {}
    songs = (result.get('songs') or []) if isinstance(result, dict) else None
    if not isinstance(songs, list):
        raise remote.Temporary('网易云曲目目录响应异常')
    matches = {}
    for row in songs[:12]:
        matched = _match(m, row)
        if matched:
            key = matched[1]['id']
            if key in matches and matches[key] != matched:
                return  # Contradictory identities for the same provider ID.
            matches[key] = matched
    if not matches:
        return
    # Count distinct recordings, not repeated search rows. An unavailable first
    # choice must not make a second, ambiguous version unique.
    pool = {key for key, ((weak, dt), _) in matches.items() if not weak and dt <= 1.5}
    if not pool:
        pool = {key for key, ((_, dt), _) in matches.items() if dt <= 1}
    if not pool and len(matches)==1:
        pool = {key for key, ((weak,dt), _) in matches.items() if not weak and dt<=2.5}
    order = sorted(matches, key=lambda k: (k not in pool, matches[k][0], k))
    for key in order[:2]:
        doc = _lookup(fetch, LYRIC, id=key, lv=-1, kv=-1, tv=-1)
        if (doc.get('nolyric') or doc.get('uncollected') or doc.get('instrumental')
                or doc.get('id', key) != key or doc.get('songId', key) != key):
            continue
        track = doc.get('lrc')
        text = track.get('lyric') if isinstance(track, dict) else None
        if not isinstance(text, str) or not 0 < len(text) <= 150000:
            continue
        # Exclude translated, phonetic and karaoke tracks. Do not rewrite the
        # original text, headers or time axis to force a passing score.
        record = matches[key][1]
        field = 'syncedLyrics' if _TIMED.search(text) else 'plainLyrics'
        record[field] = text
        parsed = remote.parse_text(m, record, unique=pool == {key})
        if parsed:
            return dict(parsed, provider=PROVIDER, record_id=key)
