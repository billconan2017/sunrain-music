# SPDX-License-Identifier: GPL-3.0-only
"""Pure artist credit and initial rules used by both Navidrome and the catalog."""
import hashlib
import re
import unicodedata
from functools import lru_cache
from musictext import repair, _simp

_JOINT = re.compile(r'[、;；,&＆]|(?<=[\u3400-\u9fff])[/／_+](?=[\u3400-\u9fff])|'
                    r'\s+(?:feat(?:uring)?\.?|ft\.?|×|/|x)\s+',re.I)
_BROKEN = re.compile(r'([^\r\n]{1,100}?)\s*[-－–—]\s*([^\r\n]{1,150}?)\s*([(（])(游戏|电影|电视剧|动画片)?')
_HAN_DUET = re.compile(r'[\u3400-\u9fff]{2,5}(?:\s*[.．]\s*[\u3400-\u9fff]{2,5})+')
_HAN_END = re.compile(r'(?<=[\u3400-\u9fff])\s*[.．。]+$')
_GEM = re.compile(r'g[.．_]?\s*e[.．_]?\s*m[.．_]?\s*邓紫棋',re.I)
_FIR = re.compile(r'f[.．_]?\s*i[.．_]?\s*r[.．_]?\s*飞儿乐团',re.I)
# A hyphenated title from the legacy soundtrack pattern. Never strip an
# arbitrary hyphen from a credited name.
_THEME = re.compile(r'([^-()\r\n]{1,85})-([^-\r\n]{1,120})-')
_USE = re.compile(r'电影|电视剧|主题曲|片尾曲|片头曲|插曲|推广曲|宣传曲|动画片|背景音乐|影视剧|网剧')


def _broken_credit(value):
    # One clear "artist - song (" prefix only. Do not strip ordinary titles,
    # hyphenated bands, Edition (Live) or arbitrary parenthesized credits.
    if not value or not value.endswith(('(','（','游戏','电影','电视剧','动画片')):
        return None
    match=_BROKEN.fullmatch(value)
    if match:
        if not match[4] and not re.search(r'\s+[-－–—]\s+',value):return None
        for part in (match[1],match[2]):
            if not part.strip() or re.search(r'[-－–—]',part):return None
            if re.search(r'[()（）]',re.sub(r'\([^()]*\)|（[^（）]*）','',part)):return None
        return match
    return None


def _person(value):
    label=_HAN_END.sub('',value.strip())
    if _FIR.fullmatch(label):
        return '飞儿乐团'
    if _GEM.fullmatch(label):
        return '邓紫棋'
    if _HAN_DUET.fullmatch(label):
        return re.sub(r'\s*[.．]\s*','、',label)
    return label


@lru_cache(maxsize=16384)
def simplified(value):
    """Convert script only. No nickname, fuzzy, transliteration or punctuation rules."""
    if not value or not re.search(r'[\u3400-\u9fff\uf900-\ufaff]', value):
        return value or ''
    return _simp.convert(value)


@lru_cache(maxsize=16384)
def artist_label(value):
    """Normalize explicit spellings only, without changing evidence in the catalog."""
    value=(value or '').strip()
    broken=_broken_credit(value)
    converted=simplified(broken[1] if broken else value)
    converted=re.sub(r'(?<=[\u3400-\u9fff])\s*_\s*(?=G[.．_]E[.．_]M|F[.．_]I[.．_]R|\s+[\u3400-\u9fff])','、',converted,flags=re.I)
    parts=_JOINT.split(converted)
    if len(parts)==1:
        return '、'.join(dict.fromkeys(_person(converted).split('、')))
    labels=[_person(p) for p in parts]
    names=[n for label in labels for n in label.split('、')]
    if all(names) and len(set(names))<len(names):
        return '、'.join(dict.fromkeys(names))
    if any(a.strip()!=b for a,b in zip(parts,labels)):
        return '、'.join(labels)
    return converted


def for_listener(track):
    """Return simplified credits only in the outgoing document; preserve raw curator fields."""
    if not track or track.get('review'):
        return track
    view=dict(track,**{k:artist_label(track[k]) for k in ('artist','albumArtist')
                       if isinstance(track.get(k),str)})
    broken=_broken_credit((track.get('artist') or '').strip())
    suffix=track.get('title') or ''
    if broken and re.fullmatch(r'[^()（）\r\n]{1,100}[)）]',suffix):
        left=broken[3]
        view['title']=broken[2].strip()+(' (' if left=='(' else '（')+(broken[4] or '')+suffix[:-1]+(')' if left=='(' else '）')
    theme=_THEME.fullmatch(track.get('artist') or '')
    if theme and _USE.search(suffix) and theme[2].strip() and not is_placeholder(theme[1].strip()):
        view['artist']=artist_label(theme[1])
        view['title']=theme[2].strip()+' ('+suffix+')'
    return view


_GENERIC = re.compile(
    r'(?:[0-9\s._-]+|(?:cd|disc|track|曲目|音轨)\s*\d+|\d{1,3}\s*bpm|'
    r'(?:华语|华人|欧美|日韩|网络|港台|中国)?群星|众歌手|佚名|不详|匿名|'
    r'未知(?:歌手|艺人|艺术家)?|unknown(?: artist)?|various(?: artists?)?|v\.?a\.?|'
    r'合辑|合集|精选集|(?:华语|海外)歌手|(?:新歌|经典|金曲|车载|老歌|DJ)(?:精选|合集|合辑|系列)|'
    r'纯音乐|轻音乐|古筝|钢琴|器乐|合唱|网络歌手|儿歌|军歌|红歌|DJ|车载(?:DJ)?|'
    r'连续串烧|经典老歌|经典红歌|军旅歌曲|原声带|游戏原声|电影原声|影视原声|胎教音乐|闽南语歌曲|'
    r'(?:车载|劲爆|经典|超嗨)?DJ(?:电音)?舞曲|(?:mp3|wav|flac)(?:格式)?)', re.I)


@lru_cache(maxsize=8192)
def is_placeholder(name):
    """A collection, index or tempo is not an artist, even in a joint credit."""
    value = unicodedata.normalize('NFKC', name or '').strip()
    return not value or bool(_GENERIC.fullmatch(value))


@lru_cache(maxsize=16384)
def credits(value):
    """Keep names such as AC/DC intact. Only split explicit joint credits."""
    name=unicodedata.normalize('NFKC',repair(value or '',field='artist')).strip()
    parts=_JOINT.split(name)
    result={}
    for part in parts:
        part=' '.join(part.split())
        if is_placeholder(part) or len(part)>320:continue
        slug=part.casefold()
        if not any(c.isalnum() for c in slug):continue
        result.setdefault(hashlib.sha256(slug.encode()).hexdigest()[:32],part)
    return tuple(result.items())


def initial(name):
    # GB2312 level-one Han characters are arranged by pronunciation.
    ch=unicodedata.normalize('NFKD',name)[0].upper()
    if 'A'<=ch<='Z':return ch
    try:raw=ch.encode('gb2312')
    except UnicodeError:return '#'
    num=int.from_bytes(raw,'big')
    if not 0xb0a1<=num<=0xd7f9:return '#'
    starts=(0xb0a1,0xb0c5,0xb2c1,0xb4ee,0xb6ea,0xb7a2,0xb8c1,0xb9fe,0xbbf7,
            0xbfa6,0xc0ac,0xc2e8,0xc4c3,0xc5b6,0xc5be,0xc6da,0xc8bb,0xc8f6,
            0xcbfa,0xcdda,0xcef4,0xd1b9,0xd4d1)
    return next(c for n,c in reversed(list(zip(starts,'ABCDEFGHJKLMNOPQRSTWXYZ'))) if num>=n)
