# SPDX-License-Identifier: GPL-3.0-only
"""Direct Mutagen bindings for Sunrain's private staging files."""
import re
from urllib.request import HTTPRedirectHandler
from mutagen.flac import FLAC
from mutagen.mp3 import MP3
from mutagen.id3 import TIT2, TPE1, TALB, TPE2, TRCK, TDRC, TCOM

# Each column stores its Vorbis-comment key and ID3v2 frame constructor.
SCHEMA = {
    'title': ('title', TIT2),
    'artist': ('artist', TPE1),
    'albumArtist': ('albumartist', TPE2),
    'composer': ('composer', TCOM),
    'album': ('album', TALB),
    'track': ('tracknumber', TRCK),
    'year': ('date', TDRC),
}


def media(path):
    with path.open('rb') as f:
        kind = f.read(4)
    return FLAC(path) if kind == b'fLaC' else MP3(path)


def _text(val):
    if not isinstance(val, str) or re.search(r'[\x00-\x1f\x7f\ud800-\udfff]', val):
        return ''
    return val.strip()[:320]


def _track(val):
    if not isinstance(val, (int, str)):
        return ''
    number = str(val).split('/', 1)[0].strip()
    return str(int(number)) if re.fullmatch('[0-9]{1,5}', number) and int(number) else ''


def _year(val):
    match = re.match(r'^([1-9]\d{3})(?:$|[-T./ ])', _text(val))
    return match[1] if match else ''


def raw_value(obj, field):
    name, constructor = SCHEMA[field]
    tags = obj.tags
    if not tags:
        return ''
    if isinstance(obj, FLAC):
        parts = tags.get(name, []) or (tags.get('year', []) if field == 'year' else [])
    else:
        frame = tags.get(constructor.__name__)
        if not frame and field == 'year':
            frame = tags.get('TDOR')
        parts = frame.text if frame else []
    return ', '.join(str(s).strip() for s in parts if str(s).strip())


def read_tags(path):
    obj = media(path)
    result = {k: raw_value(obj, k) for k in SCHEMA}
    result['year'] = _year(result['year'])
    result['track'] = _track(result['track'])
    result['duration'] = round(obj.info.length, 2)
    tags = obj.tags or {}
    if isinstance(obj, FLAC):
        result['cover'] = bool(obj.pictures or tags.get('metadata_block_picture') or tags.get('coverart'))
        result['lyrics'] = any(any(str(item).strip() for item in tags.get(k, ()))
                               for k in ('lyrics','unsyncedlyrics','syncedlyrics'))
    else:
        result['cover'] = bool(tags and any(pic.data for pic in tags.getall('APIC')))
        result['lyrics'] = bool(tags and any(lyr.text for group in ('SYLT','USLT') for lyr in tags.getall(group)))
    return result


def write_tags(path, values):
    changes = {}
    for field in SCHEMA:
        value = values.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if not isinstance(value, str) and not (field in ('year','track') and type(value) is int):
            raise ValueError('字段格式错误')
        value = str(value).strip()
        if len(value) > 512 or re.search(r'[\x00-\x1f\x7f\ud800-\udfff]', value):
            raise ValueError('字段含无效字符或过长')
        if field == 'year' and not re.fullmatch('[1-9][0-9]{3}', value):
            raise ValueError('年份需要四位数字')
        if field == 'track' and (not _track(value) or not re.fullmatch('[0-9]{1,5}(/[1-9][0-9]{0,4})?', value)):
            raise ValueError('无效曲序')
        changes[field] = value
    if not changes:
        return
    obj = media(path)
    if obj.tags is None:
        obj.add_tags()
    dirty = False
    for field, value in changes.items():
        previous = raw_value(obj, field)
        if value == previous or field == 'year' and _year(previous) == value:
            continue
        if field == 'track' and '/' not in value:
            more = re.search('/[1-9][0-9]{0,4}$', previous)
            if more:
                value += more[0]
        name, constructor = SCHEMA[field]
        if isinstance(obj, FLAC):
            obj[name] = [value]
        else:
            obj.tags.setall(constructor.__name__, [constructor(encoding=3, text=[value])])
        dirty = True
    if not dirty:
        return
    if isinstance(obj, FLAC):
        obj.save()
    else:
        version = 3 if obj.tags.version[:2] == (2,3) else 4
        if version == 3:
            obj.tags.update_to_v23()
        obj.tags.save(path, v2_version=version)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _credit(artists):
    if not isinstance(artists, list):
        return ''
    parts = []
    for item in artists:
        if not isinstance(item, dict):
            continue
        nested = item.get('artist') or {}
        name = item.get('name') or (nested.get('name') if isinstance(nested,dict) else '')
        join = item.get('joinphrase')
        parts.append(_text(name) + (join if isinstance(join,str) else ''))
    return _text(''.join(parts))


def _candidate(source, title, singer, record, album_singer, date, number, ms):
    length = round(ms/1000, 2) if type(ms) in (int,float) and 0 < ms < 86400000 else 0
    return {'source':source, 'duration': length, 'track':_track(number), 'year':_year(date),
            'title':_text(title), 'artist':_text(singer), 'album':_text(record),
            'albumArtist':_text(album_singer)}


def search_tags(title, artist):
    from enrichment import interactive_search
    return interactive_search(_text(title), _text(artist))
