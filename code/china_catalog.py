# SPDX-License-Identifier: GPL-3.0-only
"""Public song metadata, album thumbnails and plain timed text. Never request media."""
import base64
import binascii
import re
from urllib.parse import urlsplit

import remote_assets as remote


SITES = COVER_SITES = LYRIC_SITES = ('酷狗', '酷我')
KG_SEARCH = 'https://songsearch.kugou.com/song_search_v2'
KG_TEXT = 'https://lyrics.kugou.com/search'
KG_LRC = 'https://lyrics.kugou.com/download'
KW_SEARCH = 'https://search.kuwo.cn/r.s'
KW_TEXT = 'https://m.kuwo.cn/newh5/singles/songinfoandlrc'
_TIMED = re.compile(r'(?m)^\s*\[\d+:\d+')
_ALTERNATE = re.compile(r'伴奏|片段|铃声|串烧|清唱|改编|演唱会|加速|降调|现场|翻唱|剪辑|环绕|DJ\b', re.I)


def _id(x):
    if type(x) in (str, int) and re.fullmatch(r'[1-9][0-9]{0,17}', str(x)):
        return int(x)


def _duration(x):
    if type(x) in (int, str, float) and re.fullmatch(r'[0-9]{1,7}(?:\.[0-9]{1,4})?', str(x)):
        return float(x)
    return 0


def _obj(fetch, site, endpoint, **params):
    doc = fetch.obj(site, endpoint, **params)
    if doc is None:
        return {}
    if not isinstance(doc, dict):
        raise remote.Temporary(site+' 响应异常')
    if str(doc.get('code')) in ('403', '429', '503') or str(doc.get('status')) in ('403', '429', '503'):
        raise remote.Temporary(site+' 服务暂不可用')
    return doc


def _cover_url(site, row):
    if site == '酷我':
        short = row.get('web_albumpic_short')
        if isinstance(short, str) and re.fullmatch(r'\d{2,4}/(?:[0-9s]{1,12}/){1,3}\d{3,24}\.(?:jpg|png)', short):
            return 'https://img1.kuwo.cn/star/albumcover/500/'+short.split('/', 1)[1]
        return
    for name in ('AlbumImage', 'Image'):
        raw = row.get(name)
        if not isinstance(raw, str):
            continue
        if re.fullmatch(r'https?://imge\.kugou\.com/stdmusic/(?:\{size\}|\d{2,4})/\d{8}/[0-9a-fA-F]{8,64}\.(jpg|png)', raw):
            return 'https://imge.kugou.com/stdmusic/400/'+urlsplit(raw).path.split('/', 3)[-1]


def _rows(fetch, m, site):
    query = m['title']+' '+m['artist']
    if site == '酷狗':
        doc = _obj(fetch, site, KG_SEARCH, keyword=query, page=1, pagesize=12, format='json')
        if not doc:
            return []
        if doc.get('status') != 1 or not isinstance(doc.get('data'), dict):
            raise remote.Temporary(site+' 曲目目录异常')
        rows = doc['data'].get('lists', [])
    else:
        doc = _obj(fetch, site, KW_SEARCH, all=query, ft='music', pn=0, rn=12,
                   encoding='utf8', rformat='json', mobi=1)
        if not doc:
            return []
        rows = doc.get('abslist')
    if not isinstance(rows, list):
        raise remote.Temporary(site+' 曲目目录异常')
    return rows[:12]


def _metadata(site, row):
    if not isinstance(row, dict):
        return
    if site == '酷我':
        rid = row.get('MUSICRID')
        if not isinstance(rid, str) or not rid.startswith('MUSIC_'):
            return
        key = _id(rid[6:])
        # NAME often strips the version suffix (DJ, excerpts, live performances).
        title, artist = row.get('SONGNAME'), row.get('ARTIST')
        album, duration = row.get('ALBUM') or '', _duration(row.get('DURATION'))
        hints = ('SUBTITLE', 'ALIAS')
    else:
        key = _id(row.get('MixSongID')) or _id(row.get('Audioid'))
        title, artist = row.get('SongName'), row.get('SingerName')
        album, duration = row.get('AlbumName') or '', _duration(row.get('Duration'))
        hints = ('Suffix', 'OtherName', 'OriOtherName')
        people = row.get('Singers')
        if people:
            if not isinstance(people, list) or len(people)>32 or not all(
                    isinstance(p, dict) and remote.safe(p.get('name')) for p in people):
                return
            artist = ' & '.join(p['name'] for p in people)
    if not key or not duration or not remote.safe(title) or not remote.safe(artist):
        return
    for field in hints:
        text = row.get(field) or ''
        if not isinstance(text, str) or remote.special(text) or _ALTERNATE.search(text):
            return
    return key, title, artist, album, duration


def _matches(fetch, m, site):
    matches = {}
    for row in _rows(fetch, m, site):
        record = _metadata(site, row)
        if not record:
            continue
        key, title, artist, album, seconds = record
        score = remote.compare(m, title, artist, album, seconds)
        if score is not None:
            entry = score, record, _cover_url(site, row)
            if key in matches and matches[key] != entry:
                return []
            matches[key] = entry
    return sorted(matches.values(), key=lambda x: (x[0], x[1][0]))


def cover(fetch, m, site):
    if site not in COVER_SITES or not remote.eligible(m) or m.get('cover') or 'cover' in (m.get('locks') or ()):
        return
    choices = _matches(fetch, m, site)
    for (weak, dt), (key, title, artist, album, _), image in choices:
        if not image or not album:
            continue
        unique = len({v[0] for score, v, url in choices if score[0]==weak}) == 1
        # Different images for plausible recordings always need confirmation.
        unique = unique and len({url for score, _, url in choices if score[0]==weak}) == 1
        pic = fetch.raw(site+'封面', image, True)
        if pic:
            return fetch.art(m, site+'音乐', str(key), title, artist, album, pic, weak, dt, unique)
        return


def _parse(m, site, record, text, unique):
    if not text or len(text)>150000:
        return
    key, title, artist, album, seconds = record
    data = dict(id=key, trackName=title, artistName=artist, albumName=album,
                duration=seconds, instrumental=False)
    data['syncedLyrics' if _TIMED.search(text) else 'plainLyrics'] = text
    parsed = remote.parse_text(m, data, unique=unique)
    if parsed:
        return dict(parsed, provider=site+'音乐', record_id=key)


def _kugou(fetch, m):
    # Only use the public text catalogue's own per-result reference, never a
    # user credential. Keep it out of logs and of the returned metadata.
    doc = _obj(fetch, '酷狗', KG_TEXT, ver=1, man='yes', client='pc',
               keyword=m['artist']+' - '+m['title'], duration=round(m['duration']*1000))
    if doc.get('status') != 200 or doc.get('errcode', 200) != 200:
        return
    rows = doc.get('candidates')
    if not isinstance(rows, list):
        return
    choices = []
    for r in rows[:24]:
        if not isinstance(r, dict):
            continue
        key, ref = _id(r.get('id')), r.get('accesskey')
        if not key or not isinstance(ref, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{6,96}', ref):
            continue
        title, artist, duration = r.get('song'), r.get('singer'), _duration(r.get('duration'))/1000
        # The caption catalogue supplies no album. Never borrow the local album
        # to manufacture an exact release match.
        score = remote.compare(m, title, artist, '', duration)
        if score is not None:
            choices.append((score, (key, title, artist, '', duration), ref))
    if not choices:
        return
    _, record, ref = min(choices, key=lambda x:x[0])
    key = record[0]
    doc = _obj(fetch, '酷狗', KG_LRC, ver=1, client='pc', id=key,
               accesskey=ref, fmt='lrc', charset='utf8')
    raw = doc.get('content')
    if (doc.get('status') != 200 or doc.get('error_code', 0) != 0 or _id(doc.get('id')) != key
            or doc.get('fmt') != 'lrc' or doc.get('charset') not in ('utf8','utf-8')
            or not isinstance(raw, str) or not 0 < len(raw) <= 600000):
        return
    try:
        text = base64.b64decode(raw, validate=True).decode('utf-8-sig')
    except (binascii.Error, ValueError):
        return
    # Kugou emits opaque catalog metadata and a millisecond duration. Preserve
    # every identity, offset and timed line for the shared consistency checks.
    out = []
    for line in text.splitlines():
        if re.fullmatch(r'\[(?:hash|sign|qq):[^\]\r\n]{0,256}\]', line.strip(), re.I):
            continue
        total = re.fullmatch(r'\[total:(\d{1,7})\]', line.strip(), re.I)
        if total:
            ms = int(total[1])
            if not ms:  # Catalog sentinel for unknown duration, not a 0-second recording.
                continue
            line = f'[length:{ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}]'
        out.append(line)
    return _parse(m, '酷狗', record, '\n'.join(out), len({v[0] for s,v,_ in choices if s[1]<=1})==1)


def _kuwo(fetch, m):
    choices = _matches(fetch, m, '酷我')
    if not choices:
        return
    (weak,_), record, _ = choices[0]
    key, _, _, _, duration = record
    doc = _obj(fetch, '酷我', KW_TEXT, musicId=key)
    detail = doc.get('data')
    if str(doc.get('status')) != '200' or not isinstance(detail, dict):
        return
    info, rows = detail.get('songinfo'), detail.get('lrclist')
    if not isinstance(info, dict) or not isinstance(rows, list) or not 4<=len(rows)<=2500:
        return
    rid = str(info.get('id') or info.get('musicrId') or '').removeprefix('MUSIC_')
    seconds = _duration(info.get('duration'))
    if (_id(rid) != key or abs(seconds-duration)>1 or
            remote.compare(m, info.get('songName'), info.get('artist'), info.get('album') or '', seconds) is None):
        return
    lines = []
    for item in rows:
        if not isinstance(item, dict):
            return
        stamp, text = item.get('time'), item.get('lineLyric')
        if (not isinstance(text, str) or '\n' in text or '\r' in text or
                not re.fullmatch(r'\d{1,4}(?:\.\d{1,6})?', str(stamp))):
            return
        millis = round(float(stamp)*1000)
        if millis >= m['duration']*1000:
            return
        lines.append(f'[{millis//60000:02d}:{millis//1000%60:02d}.{millis%1000:03d}]'+text)
    unique = len([s for s,_,_ in choices if s[0]==weak and s[1]<=1.5])==1
    return _parse(m, '酷我', record, '\n'.join(lines), unique)


def lyrics(fetch, m, site):
    if (site not in LYRIC_SITES or not remote.eligible(m) or not m.get('lyric_revision')
            or 'lyrics' in (m.get('locks') or ()) or m.get('lyric_status') not in ('none', 'review')):
        return
    return _kugou(fetch, m) if site == '酷狗' else _kuwo(fetch, m)
