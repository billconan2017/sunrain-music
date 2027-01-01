# SPDX-License-Identifier: GPL-3.0-only
"""Local archive naming conventions. Pure functions, no media I/O or publication."""
from functools import lru_cache
from pathlib import PurePosixPath
import re
import unicodedata

from artist_identity import is_placeholder
from review_core import screen


SINGERS = ('01 华语歌手', '02 海外歌手')
_DISK = re.compile(
    r'(?:cd|disc|disk|dvd|vcd|compact disc)[ -]*\d{0,3}(?:\s*[(（]视频[)）])?|'
    r'第?[一二三四五六七八九十上下\d]+[碟辑盘]|(?:单曲|无损|专辑|精选)?[\s·_-]*(?:mp3|flac|wav|ape|无损)?(?:格式)?|'
    r'(?:其他版本|原有精选|车载视频|单曲合集|专辑合集|精选集|其他|散曲|带歌词|新歌榜)|'
    r'[\d.-]+|.*(?:月份?更新|年?更新|排行榜|歌曲榜单|首歌曲|\d+首|格式|新歌榜|带歌词).*', re.I)
_AD = re.compile(r'https?[:：]|www\.|[.](?:com|net|cn|org)\b|下载地址|加群|微信|公众号|'
                 r'QQ\s*[:：]?\s*\d+|免费试听|提取码|(?:token|passkey|pwd)=', re.I)
_LIVE = re.compile(r'现[场場]|現場|演唱[会會]|音乐节|巡演|(?<![a-z])(?:live|concert|unplugged)(?![a-z])', re.I)
_SET = re.compile(r'串[烧燒]|连续混音|连播|continuous mix|megamix|non[ -]?stop|\bdj set\b', re.I)
_DJ = re.compile(r'(?<![a-z])(?:dj|re[- ]?mix|rmx|megamix)(?![a-z])|混音版|慢[摇搖]|电音版', re.I)
_NUM = re.compile(r'^(?:\d{1,4}[.、_]\s*(?!\d)|\d{1,3}\s*[-－—–]\s*|'
                  r'(?:0\d{1,2}|\d{1,2}|[1-9]\d\d)\s+(?!bpm\b))', re.I)
_DASH = re.compile(r'\s+[-－—–]\s+')
_MARK = re.compile(r'([^《》]{1,90})《([^《》]{1,178})》(.*)')
_SUFFIX = re.compile(r'\s*【(?:玄音|高端无损|无损音质|超清|高清|官方|音质)[^】]*】\s*$|'
                     r'\s*~[0-9a-f]{10}$', re.I)


def _key(s):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', s or '').casefold())


def _valid(s, field):
    return bool(s and not _AD.search(s) and not screen({field: s}).get(field)
                and (field != 'artist' or not is_placeholder(s)))


@lru_cache(maxsize=8192)
def _folders(parts):
    # Accept relative inventory paths and absolute mounted paths alike.
    root = next((i for i, p in enumerate(parts) if p in ('音频', '视频')), None)
    folders = parts[root + 1:] if root is not None else parts
    shelf = folders[0] if folders else ''
    subs = folders[1:]
    singer = album = raw_album = ''
    if shelf in SINGERS + ('随专辑视频',) and subs:
        singer = re.sub(r'[(（][^()（）]{1,25}[)）]$| 女团$', '', subs[0]).strip()
        singer = re.split(r'\s+-\s*|-\s+|\.-\.|(?<=[\u3400-\u9fff])-(?=\S)', singer)[0]
        if re.search(r'精选|合集|合辑|经典|专辑|系列|首歌|格式|^\d+[.]', singer) or not _valid(singer, 'artist'):
            singer = ''
        subs = subs[1:]
    if shelf in SINGERS + ('随专辑视频', '08 器乐与纯音乐', '10 影视与游戏'):
        for part in reversed(subs):
            if (_DISK.fullmatch(part) or is_placeholder(part) or part == singer or
                    part in ('影视OST背景音乐', '古筝鉴赏') or len(part) > 150):
                continue
            value = _SUFFIX.sub('', part).strip()
            if singer:
                value = re.sub('^' + re.escape(singer) + r'\s*[-－—–]\s*', '', value, flags=re.I)
            value = re.sub(r'^(?:19|20)\d\d(?:\.\d\d)?[\s.－—–-]+', '', value)
            value = re.sub(r'\s*(?:\[(?:来源\d+|(?:mp3|flac|ape|wav)(?:\+flac)?)\]|'
                           r'[. ]?(?:cd|disc)\s*\d+)$', '', value, flags=re.I).strip()
            if value != singer and _valid(value, 'album'):
                raw_album, album = part, value
                break
    return shelf, ' '.join(folders[1:]), singer, album, raw_album


def context(path):
    name = PurePosixPath(path.replace('\\', '/'))
    return _folders(name.parts[:-1])


def _identity(stem, singer, known_artist='', known_title=''):
    stem = re.sub(r'^(?:mp[34]_|车载mv_|【(?:高清|超清|官方|[\d ]+FPS)[^】]*】\s*)', '', stem.lstrip('.'), flags=re.I)
    stem = re.sub(r'(?:、+|\\+)u0026', ' & ', stem, flags=re.I)
    stem = _SUFFIX.sub('', stem).strip()
    numbered = _NUM.match(stem)
    if numbered and _key(stem) != _key(known_title):
        stem = stem[numbered.end():].strip()
    marked = _MARK.fullmatch(stem)
    if marked:
        a, b, tail = marked.groups()
        b += tail
    else:
        parts = _DASH.split(stem, 1)
        if len(parts) < 2:
            # A hyphen inside a name such as A-Lin must survive splitting.
            boundary = next((len(n) for n in (known_artist, singer) if n and
                             stem.casefold().startswith(n.casefold() + '-')), None)
            if boundary:
                parts = [stem[:boundary], stem[boundary + 1:]]
            else:
                parts = re.split(r'(?<![a-zA-Z])[-－—–]|[-－—–](?!\d{2,4}(?:_|-|$))', stem, 1)
        if len(parts) < 2 or not all(p.strip() for p in parts):
            return singer, stem
        a, b = parts
    a, b = a.strip(), b.strip()
    anchors = {_key(singer), _key(known_artist)} - {''}
    if _key(b) in anchors or (known_title and _key(a) == _key(known_title)):
        a, b = b, a
    elif not marked and singer and _key(a) not in anchors and _key(singer) not in _key(a):
        # A numbered title can itself contain a dash. Preserve that title.
        if numbered or _LIVE.search(b) or _DJ.search(b):
            return singer, stem
    if not _valid(a, 'artist') or len(a) > 90 or _key(a)==_key(b):
        a = singer
    return a, b


def enrich(m, path):
    """Add evidence to missing fields. Never change publication, lyrics or locks."""
    shelf, folders, singer, album, _ = context(path)
    stem = PurePosixPath(path.replace('\\', '/')).stem
    locks = set(m.get('locks') or ())
    changed = {}

    def put(key, value, reason):
        if key not in locks and value != m.get(key):
            m[key] = value
            changed[key] = dict(value=value, reason=reason, applied=True)

    artist, title = m.get('artist') or '', m.get('title') or ''
    if not _valid(artist, 'artist') or not _valid(title, 'title') or title == stem:
        a, t = _identity(stem, singer, artist, title)
        if not _valid(artist, 'artist') and _valid(a, 'artist'):
            put('artist', a, '歌手目录或文件名署名')
        if (not _valid(title, 'title') or title == stem) and _valid(t, 'title'):
            put('title', t, '文件名中的曲名，去除曲序和署名')
    # In these two local collections the numbered files use "NNN.title-artist";
    # unnumbered files have the opposite order. Only reverse an exact filename split.
    if m.get('kind')=='video' and not locks.intersection(('title','artist')):
        if shelf in ('新MV','经典MV'):
            numbered=re.fullmatch(r'(?:40\d{2}|4100)\.(\S+)\s+(\S+)\s*',stem)
            if numbered and not m.get('artist') and _valid(numbered[2],'artist') and _valid(numbered[1],'title'):
                put('title',numbered[1],'编号视频目录按空格分隔曲名与署名')
                put('artist',numbered[2],'编号视频目录末尾署名')
            if re.fullmatch(r'车载DJ串烧-[a-f0-9]{8}',stem,re.I) and re.fullmatch('[a-f0-9]{8}',m.get('title') or ''):
                put('title',stem.split('-')[0],'跳过视频文件去重后缀')
                if m.get('artist')==stem.split('-')[0]:put('artist','','未注明演出者')
        if shelf in ('新MV','经典MV') and re.match(r'^(?:\d{3}|40\d{2}|4100)\.{1,2}',stem):
            pair=re.fullmatch(r'\d{3,4}\.{1,2}\s*([^-]+?)\s*-\s*([^-]+?)\s*',stem)
            if pair and _key(m.get('artist',''))==_key(pair[1]) and _key(m.get('title',''))==_key(pair[2]):
                if _valid(pair[2],'artist') and _valid(pair[1],'title'):
                    put('title',pair[1],'编号视频目录按曲名在前解析')
                    put('artist',pair[2],'编号视频目录按署名在后解析')
    old = m.get('album') or ''
    if album and (not _valid(old, 'album') or _DISK.fullmatch(old) or _key(old) == _key(title)):
        put('album', album, '歌手或原声目录的专辑名')
        if 'album' in changed:
            m['album_source'] = 'folder'
    core = ' '.join((stem, m.get('title') or ''))
    desc = core + ' ' + (m.get('album') or '')
    live = _LIVE.search(desc)
    form = m.get('form')
    if m.get('kind') == 'video':
        if form in (None, '', '待判定视频', 'MV'):
            if re.search(r'纪录片|documentary', core, re.I):
                form = '纪录片'
            elif '访谈' in core:
                form = '访谈'
            elif live:
                form = '现场视频'
            elif _SET.search(core):
                form = '连续串烧视频'
            elif re.search(r'歌词(?:版|视频|MV)|lyrics? video', core, re.I):
                form = '歌词视频'
            elif shelf in ('新MV', '经典MV') or re.search(r'(?<![a-z])mv(?![a-z])|music video', core, re.I):
                form = 'MV'
            else:
                form = form or '待判定视频'
    elif form in (None, '', '单曲', '待判定'):
        if re.search(r'整轨|整軌|full album|cd image', core, re.I):
            form = '整轨录音'
        elif re.search(r'伴奏|karaoke|卡拉\s*ok', desc, re.I):
            form = '伴奏'
        elif re.search(r'有声书|广播剧|评书|播客|podcast|audiobook', core, re.I):
            form = '非音乐音频'
        elif shelf == '04 连续串烧':
            form = '连续串烧'
        elif re.search(r'mash[ -]?up|混搭', core, re.I):
            form = '混搭'
        elif re.search(r'联唱|聯唱|medley', core, re.I) or (_SET.search(core) and live):
            form = '联唱'
        elif _SET.search(core):
            form = '连续串烧'
        else:
            form = form or '单曲'
    put('form', form, '依据目录和明确的录音或视频标记归类')
    tags = list(m.get('tags') or [])
    for label, test in (
        ('车载', shelf == '03 车载与DJ' or re.search(r'车载|車載|汽车音乐', desc + ' ' + folders)),
        ('DJ', _DJ.search(desc + ' ' + folders)),
        ('现场', live),
        ('翻唱', re.search(r'翻唱|(?<![a-z])cover(?![a-z])', desc, re.I)),
        ('变速变调', re.search(r'加速版|慢速版|升调版|降调版|spe(?:e)?d[ _-]*up|slowed|nightcore', desc, re.I)),
        ('纯音乐', re.search(r'纯音乐|纯演奏|钢琴独奏|器乐版|无人声|\binstrumental\b', desc, re.I))):
        if test and label not in tags and len(tags) < 16:
            tags.append(label)
    if tags:
        put('tags', tags, '目录或曲名中的场景及版本标记')
    return changed


def seed(path, kind, ext, size):
    """Provisional display metadata for inventory-only rows. No guessed duration."""
    m = dict(kind=kind, format=ext.lower().lstrip('.'), artist='', title='', album='',
             tags=[], form='', duration=0.0, genre='', language='', year='', review=False,
             reason='', metadata_source='filename')
    enrich(m, path)
    stem = PurePosixPath(path.replace('\\', '/')).stem
    if size is not None and size <= 0:
        reason = '空文件'
    elif _AD.search(stem):
        reason = '含推广或付费链接，需核对来源'
    elif not m['title'] or (not m['artist'] and m['title'].isdecimal()):
        reason = '曲名缺失、乱码或不明确'
    else:
        reason = ''
    m.update(review=bool(reason), reason=reason)
    return m
