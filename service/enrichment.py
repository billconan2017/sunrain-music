# SPDX-License-Identifier: GPL-3.0-only
"""Conservative, synchronous lookup for the background worker. No audio endpoints.

https://musicbrainz.org/doc/MusicBrainz_API/Search
https://musicbrainz.org/doc/Cover_Art_Archive/API
https://performance-partners.apple.com/search-api (text fields only)
https://lrclib.net/docs.txt
"""
import io
import json
import os
import random
import re
import threading
import time
import unicodedata
from functools import lru_cache
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, build_opener

from opencc import OpenCC
from PIL import Image
from lyric_review import review_lyrics

from tagcore import _NoRedirect, _candidate, _credit, _text, _track

_MB = 'https://musicbrainz.org/ws/2/'
_CAA = 'https://coverartarchive.org/'
_APPLE = 'https://itunes.apple.com/search'
_LRC = 'https://lrclib.net/api/get'
_ID = r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
_S = OpenCC('t2s')
_T = OpenCC('s2t')
_SPLIT = re.compile(r'[,;/&、+]|(?:\s+(?:x|and|feat(?:uring)?\.?|ft\.?)\s+)', re.I)
_VERSION = re.compile(r'现场|演唱会|伴奏|翻唱|混音|重制|纯音乐|精选|串烧|'
                      r'\b(?:live|instrumental|cover|remix|karaoke|remaster(?:ed)?|demo|acoustic|deluxe)\b', re.I)
_FIELDS = ('album', 'albumArtist', 'year', 'track')
_ERRORS = (HTTPException, OSError, ValueError, RecursionError, Image.DecompressionBombError)


def _apple_interval():
    try:
        return max(4., min(60., float(os.getenv('SUNRAIN_ITUNES_INTERVAL', '4'))))
    except ValueError:
        return 4.


# Background limits are independent of interactive searches. Serialize each host
# and wait on cache misses rather than interpreting a busy queue as a missing song.
_INTERVAL = {'mb': 1.4, 'apple': _apple_interval(), 'cover': 1.2, 'lrc': 1.5, 'tadb': 2.3}
_LOCK = {key: threading.Lock() for key in _INTERVAL}
_NEXT = dict.fromkeys(_INTERVAL, 0.)


class _Ambiguous(Exception):
    """A smaller backup catalogue cannot resolve conflicting release evidence."""


def _archive_redirect(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.query or p.fragment or not url.isascii() or not url.isprintable():
        return False
    if p.netloc == 'coverartarchive.org':
        return bool(re.fullmatch(rf'/release/{_ID}/(?:front|[0-9]+)-500(?:\.jpg)?', p.path))
    return (bool(re.fullmatch(r'(?:[a-z0-9-]+\.)*archive\.org', p.netloc))
            and bool(re.fullmatch(rf'/(?:download/|[0-9]+/items/)?mbid-({_ID})/mbid-\1-[0-9]+(?:-500|_thumb500)\.jpg', p.path)))


def _fetch(service, url):
    artwork = service == 'cover'
    limit = (2048 if artwork else 768) * 1024
    agent = 'SunrainMusic/1.0'
    contact = {'lrc': 'LRCLIB_CONTACT', 'mb': 'MUSICBRAINZ_CONTACT'}.get(service)
    if contact:
        value = os.getenv(contact, '').strip()
        if value and value.isascii() and value.isprintable() and len(value) <= 200:
            agent += f' ({value})'
    headers = {'User-Agent': agent, 'Accept': 'image/jpeg' if artwork else 'application/json'}
    opener = build_opener(_NoRedirect())
    with _LOCK[service]:
        for attempt in range(2):
            delay = _NEXT[service] - time.monotonic()
            if delay > max(30, _INTERVAL[service]):
                raise TimeoutError('provider cooldown')
            if delay > 0:
                time.sleep(delay)
            _NEXT[service] = time.monotonic() + _INTERVAL[service]
            deadline = time.monotonic() + 12
            for _ in range(5):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError()
                try:
                    response = opener.open(Request(url, headers=headers), timeout=min(5, remaining))
                except HTTPError as exc:
                    with exc:
                        if exc.code == 404:
                            return None
                        if exc.code in (429, 503):
                            retry = exc.headers.get('Retry-After', '')
                            seconds = int(retry) if re.fullmatch('[0-9]{1,8}', retry) else 6
                            _NEXT[service] = max(_NEXT[service], time.monotonic() + seconds + random.random())
                            if not attempt:
                                break
                        if artwork and exc.code in (301, 302, 303, 307, 308):
                            location = exc.headers.get('Location')
                            if location and _archive_redirect(urljoin(url, location)):
                                url = urljoin(url, location)
                                continue
                        raise
                with response:
                    mime = response.headers.get_content_type()
                    allowed = ('image/jpeg',) if artwork else ('application/json', 'text/javascript', 'application/javascript')
                    if response.status != 200 or mime not in allowed:
                        raise ValueError('unexpected response')
                    body = bytearray()
                    while len(body) <= limit:
                        if time.monotonic() > deadline:
                            raise TimeoutError()
                        chunk = response.read1(min(65536, limit + 1 - len(body)))
                        if not chunk:
                            return bytes(body) if artwork else json.loads(body)
                        body.extend(chunk)
                    raise ValueError('response too large')
            else:
                raise ValueError('too many redirects')


def _rows(items):
    if isinstance(items, list):
        yield from (item for item in items[:64] if isinstance(item, dict))


@lru_cache(maxsize=2048)
def _key(text):
    return ''.join(c for c in _S.convert(unicodedata.normalize('NFKC', text)).casefold() if c.isalnum())


def _artists(text):
    parts = _SPLIT.split(unicodedata.normalize('NFKC', text))
    return tuple(sorted('光良' if k == '王光良' else k for k in map(_key, parts) if k))


def _matches(tags, title, artist, album, duration):
    if type(duration) not in (int, float) or not 0 < duration <= 86400 or abs(duration - tags['duration']) > 2:
        return False
    if _key(title) != _key(tags['title']) or _artists(artist) != _artists(tags['artist']):
        return False
    if tags.get('album'):
        return _key(album) == _key(tags['album'])
    return not _VERSION.search(_S.convert(album))


def _query(field, text):
    variants = dict.fromkeys((text, _S.convert(text), _T.convert(text)))
    parts = ['"' + re.sub(r'([\\"])', r'\\\1', v) + '"' for v in variants]
    return field + ':(' + ' OR '.join(parts) + ')'


def _lead(text):
    name = _SPLIT.split(unicodedata.normalize('NFKC', text))[0].strip()
    return '光良' if name == '王光良' else name


def _results(service, url, params, key):
    response = _fetch(service, url + '?' + urlencode(params))
    if not isinstance(response, dict) or not isinstance(response.get(key), list):
        raise ValueError('invalid search response')
    return _rows(response[key])


@lru_cache(maxsize=64)
def _recordings(title, artist, hour):
    query = _query('recording', title) + ' AND ' + _query('artist', _lead(artist))
    rows = _results('mb', _MB + 'recording/', dict(query=query, fmt='json', limit=12), 'recordings')
    candidates = []
    for rec in rows:
        name, credit = _text(rec.get('title')), _credit(rec.get('artist-credit'))
        if rec.get('video') or _key(name) != _key(title) or _artists(credit) != _artists(artist):
            continue
        if _VERSION.search(_S.convert(_text(rec.get('disambiguation')))) and not _VERSION.search(_S.convert(title)):
            continue
        for album in _rows(rec.get('releases')):
            if album.get('status', 'Official') != 'Official':
                continue
            group = album.get('release-group')
            group = group if isinstance(group, dict) else {}
            album_artist = _credit(album.get('artist-credit')) or credit
            for disc in _rows(album.get('media')):
                for track in _rows(disc.get('track') or disc.get('tracks')):
                    if track.get('title') and _key(_text(track['title'])) != _key(title):
                        continue
                    row = _candidate('MusicBrainz', name, credit, album.get('title'), album_artist,
                                     album.get('date'), track.get('number') or track.get('position'),
                                     track.get('length') or rec.get('length'))
                    row.update(release=_text(album.get('id')), group=_text(group.get('id')),
                               secondary=bool(group.get('secondary-types')))
                    candidates.append(row)
                    if len(candidates) >= 128:
                        return candidates
    return candidates


@lru_cache(maxsize=64)
def _store(title, artist, hour, region='HK'):
    params = dict(term=f'{title} {_lead(artist)}', country=region, entity='song', media='music', limit=15)
    rows = _results('apple', _APPLE, params, 'results')
    return [_candidate('iTunes', s.get('trackName'), s.get('artistName'), s.get('collectionName'),
                       s.get('collectionArtistName'), s.get('releaseDate'), s.get('trackNumber'),
                       s.get('trackTimeMillis')) for s in rows if s.get('kind','song') == 'song']


def _select(tags, candidates):
    usable = []
    for row in candidates:
        if not _key(row['album']) or (not tags.get('album') and row.get('secondary')):
            continue
        if not _matches(tags, row['title'], row['artist'], row['album'], row['duration']):
            continue
        if any(tags.get(k) and row[k] and str(tags[k]) != row[k] for k in ('year', 'track')):
            continue
        if tags.get('albumArtist') and row['albumArtist'] and _artists(tags['albumArtist']) != _artists(row['albumArtist']):
            continue
        usable.append(row)
    if not usable:
        return None
    # Never use provider order to choose between different albums or editions.
    if len({(_key(r['album']), r.get('group', '')) for r in usable}) != 1:
        raise _Ambiguous
    result = usable[0].copy()
    for field in ('albumArtist', 'track', 'year', 'release'):
        if len({r.get(field) for r in usable}) > 1:
            result[field] = ''
    return result


@lru_cache(maxsize=128)
def _album_group(album, artist, hour):
    query = _query('releasegroup', album) + ' AND ' + _query('artist', _lead(artist))
    rows = _results('mb', _MB + 'release-group/', dict(query=query, fmt='json', limit=12), 'release-groups')
    ids = {_text(r.get('id')) for r in rows if _key(_text(r.get('title'))) == _key(album)
           and _artists(_credit(r.get('artist-credit'))) == _artists(artist)}
    return ids.pop() if len(ids) == 1 else ''


@lru_cache(maxsize=24)
def _front(kind, mbid, hour):
    if not re.fullmatch(_ID, mbid):
        return None
    data = _fetch('cover', f'{_CAA}{kind}/{mbid}/front-500')
    return _render(data)


def _render(data):
    if not data:
        return None
    with Image.open(io.BytesIO(data), formats=('JPEG',)) as img:
        if min(img.size) < 64 or max(img.size) > 2600:
            raise ValueError('invalid dimensions')
        img.thumbnail((1000,1000))
        out = io.BytesIO()
        img.convert('RGB').save(out, format='JPEG', quality=90)
        return out.getvalue()


@lru_cache(maxsize=40)
def _audio_db(artist,album,hour):
    # TheAudioDB free API. No tracks or external audio URLs are requested.
    for convert in (lambda x:x, _T.convert):
        a,b=convert(artist),convert(album)
        if convert!=_T.convert or (a,b)!=(artist,album):
            url='https://www.theaudiodb.com/api/v1/json/123/searchalbum.php?'+urlencode({'s':a,'a':b})
            data=_fetch('tadb',url)
            rows=_rows(data.get('album')) if isinstance(data,dict) else ()
            images={_text(row.get('strAlbumThumb')) for row in rows
                    if _artists(_text(row.get('strArtist')))==_artists(artist)
                    and _key(_text(row.get('strAlbum')))==_key(album)}
            if len(images)>1:return None
            if len(images)==1:
                image=images.pop()
                if re.fullmatch(r'https://(?:r2|www)\.theaudiodb\.com/images/media/album/thumb/[a-zA-Z0-9_-]{4,80}\.jpg',image):
                    return _render(_fetch('cover',image))
    return None


@lru_cache(maxsize=48)
def _lyrics(title, artist, album, duration, hour):
    params = dict(track_name=title, artist_name=artist, duration=round(duration))
    if album:
        params['album_name'] = album
    row = _fetch('lrc', _LRC + '?' + urlencode(params))
    return _validated_lyrics(row,title,artist,album,duration)


def _validated_lyrics(row,title,artist,album,duration):
    if not isinstance(row, dict) or row.get('instrumental'):
        return ''
    if not _matches(dict(title=title, artist=artist, album=album, duration=duration),
                    _text(row.get('trackName')), _text(row.get('artistName')),
                    _text(row.get('albumName')), row.get('duration')):
        return ''
    for field in ('syncedLyrics', 'plainLyrics'):
        text = row.get(field)
        if not isinstance(text, str) or not text.strip() or len(text) > 65536:
            continue
        if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]|<[/!a-zA-Z]|https?://|data:', text, re.I):
            continue
        # The recording already passed _matches. Recheck the title, contributors
        # and album/version signature before checking timeline and encoding.
        def identity(name, singer):
            return repr((_key(name),_artists(singer)))
        source_album = _text(row.get('albumName'))
        check = review_lyrics(text, recording_id=identity(title,artist),
            source_recording_id=identity(_text(row.get('trackName')),_text(row.get('artistName'))),
            version=_key(album) or 'unmarked',
            source_version=(_key(source_album) if album else 'unmarked'),
            duration_ms=round(duration*1000))
        if check['status'] not in ('plain','synced') or (field=='syncedLyrics' and check['status']!='synced'):
            continue
        if re.search(r'\w', re.sub(r'\[[^][\n]*\]', '', text)):
            return text.strip().replace('\r\n', '\n').replace('\r', '\n')
    return ''


@lru_cache(maxsize=64)
def _lyric_search(title,artist,album,duration,hour):
    query=urlencode(dict(track_name=title,artist_name=_lead(artist)))
    rows=_fetch('lrc','https://lrclib.net/api/search?'+query)
    matched=[]
    for row in _rows(rows):
        if not _matches(dict(title=title,artist=artist,album=album,duration=duration),_text(row.get('trackName')),
                        _text(row.get('artistName')),_text(row.get('albumName')),row.get('duration')):
            continue
        content=_validated_lyrics(row,title,artist,album,duration)
        if content:matched.append((abs(row['duration']-duration),content))
    if not matched:return ''
    matched.sort()
    nearest={text for delta,text in matched if delta==matched[0][0]}
    return nearest.pop() if len(nearest)==1 else ''


def enrich(tags: dict, *, want_cover: bool = True, want_lyrics: bool = True, want_tags: bool = True) -> dict:
    """Return new text fields, validated cover bytes and text only. Never change tags."""
    result = dict(fields={}, cover=None, lyrics='', sources={}, notes=[])
    notes, sources = result['notes'], result['sources']
    want_cover = want_cover and not tags.get('cover')
    want_lyrics = want_lyrics and not tags.get('lyrics')
    missing = [k for k in _FIELDS if not str(tags.get(k) or '').strip()]
    want_tags = want_tags and bool(missing)
    if not (want_cover or want_lyrics or want_tags):
        return result
    title, artist, album = (_text(tags.get(k)) for k in ('title', 'artist', 'album'))
    duration = tags.get('duration')
    if (not _key(title) or not _artists(artist) or not _lead(artist) or max(map(len, (title, artist, album))) > 160
            or _key(artist) in {'群星', '未知歌手', '未知艺术家', 'unknown', 'unknownartist', 'variousartists'}
            or type(duration) not in (int, float) or not 1 <= duration <= 86400
            or (tags.get('album') and not _key(album))):
        notes.append('曲名、歌手、专辑或时长无效，已跳过')
        return result
    tags = dict(tags, title=title, artist=artist, album=album, albumArtist=_text(tags.get('albumArtist')),
                track=_track(str(tags.get('track', ''))))
    hour = int(time.monotonic() // 3600)
    match = {}
    ambiguous = False
    if want_tags or want_cover:
        for provider, name in ((_recordings, 'MusicBrainz'), (_store, 'iTunes')):
            try:
                match = _select(tags, provider(title, artist, hour)) or {}
            except _Ambiguous:
                notes.append('多个发行版本均符合条件，跳过自动选版')
                ambiguous = True
                break
            except _ERRORS:
                notes.append(f'{name} 查询暂时不可用')
            if match:
                break
        if want_tags:
            result['fields'] = {k: match[k] for k in missing if match.get(k)}
            if result['fields']:
                sources['fields'] = match['source']
            elif not match and not ambiguous:
                notes.append('没有唯一匹配的发行版本，保留原标签')
        album = album or match.get('album', '')
    if want_cover and not ambiguous:
        try:
            release, group = match.get('release', ''), match.get('group', '')
            if not (release or group) and album:
                group = _album_group(album, tags['albumArtist'] or match.get('albumArtist') or artist, hour)
            result['cover'] = _front('release', release, hour) or _front('release-group', group, hour)
            if result['cover']:
                sources['cover'] = 'Cover Art Archive'
        except _ERRORS:
            pass
        if not result['cover'] and album:
            try:
                result['cover']=_audio_db(tags['albumArtist'] or match.get('albumArtist') or artist,album,hour)
                if result['cover']:sources['cover']='TheAudioDB'
            except _ERRORS:
                notes.append('封面服务暂不可用或图片无效')
        if not result['cover']:
            notes.append('未找到可核实的专辑封面')
    if want_lyrics and (not ambiguous or album):
        try:
            if duration <= 3600:
                result['lyrics'] = _lyrics(title, artist, album, duration, hour)
                other = (match.get('title') or _T.convert(title), match.get('artist') or _T.convert(artist),
                         match.get('album') or _T.convert(album))
                if not result['lyrics']:
                    traditional=(_T.convert(title),_T.convert(artist),_T.convert(album))
                    for alt in dict.fromkeys((other,traditional)):
                        if alt!=(title,artist,album):
                            result['lyrics']=_lyrics(*alt,duration,hour)
                            if result['lyrics']:break
                if not result['lyrics']:
                    result['lyrics']=_lyric_search(title,artist,album,duration,hour)
            if result['lyrics']:
                sources['lyrics'] = 'LRCLIB'
            else:
                notes.append('未找到匹配版本的歌词')
        except _ERRORS:
            notes.append('LRCLIB 查询暂时不可用')
    return result

def interactive_search(title, artist):
    """Text candidates for manual approval. Share caches and limits with background jobs."""
    if not title or max(len(title),len(artist))>160:
        return []
    window=int(time.monotonic()//3600)
    for country in ('CN','HK'):
        try:
            hits=_store(title,artist,window,country)
        except _ERRORS:
            break
        result=[]
        for item in hits:
            if item['title'] and item['artist'] and item not in result:
                result.append(item)
        if result:return result
    try:
        rows=_results('mb',_MB+'recording/',dict(query=_query('recording',title)+
            (' AND '+_query('artist',artist) if artist else ''),limit=12,fmt='json'),'recordings')
        result=[]
        for row in rows:
            release=next(_rows(row.get('releases')),{})
            disc=next(_rows(release.get('media')),{})
            index=next(_rows(disc.get('track') or disc.get('tracks')),{})
            candidate=_candidate('MusicBrainz',row.get('title'),_credit(row.get('artist-credit')),
                release.get('title'),_credit(release.get('artist-credit')),release.get('date') or row.get('first-release-date'),
                index.get('number') or index.get('position'),row.get('length'))
            if candidate['title'] and candidate['artist'] and candidate not in result:
                result.append(candidate)
        return result
    except _ERRORS:
        return []
