# SPDX-License-Identifier: GPL-3.0-only
"""Listener-only genre shelves. The editor keeps the exact original tag.

Each published recording has just one genre facet. Group existing counts and
keep their exact source keys for the reverse lookup, without touching media or
depending on a particular database. Never guess from an artist or a language.
"""
import re
import unicodedata


UNKNOWN = '风格待核实'

# Whole labels only. Do not classify by substring: an ad can contain 'Pop',
# 'Rock' or a Chinese genre name. Separators inside e.g. R&B and Drum & Bass
# are significant. Keep narrow aliases ahead of the generic compound rule.
_ALIASES = {
    '流行': (
        'Pop|Popular|Pop Music|Pop Songs|General Pop|General Pop Vocal|Vocal Pop|'
        'C-Pop|J-Pop|J-Pops|K-Pop|T-Pop|Mandopop|Cantopop|Mando Pop|Canto Pop|'
        'Chinese Pop|Chinese Pop Music|Chinese Jpop|Japanese Pop|Korean Pop|'
        'Asian Pop|English Pop|International Pop|International/Pop|Domestic(J-Pops)|'
        '流行音乐|流行音樂|流行乐|流行樂|流行歌曲|流行金曲|流行曲|普通流行乐|'
        '华语流行|華語流行|华语流行音乐|華語流行音樂|华语流行歌曲|'
        '华语流行音乐【Chinese Pop Music】|国语流行|國語流行|国语流行歌曲|'
        '国语流行 (台版)|国语流行音乐|国语流行曲|粤语流行|粵語流行|粤语流行曲|'
        '港台流行|香港流行音乐|香港流行音樂|台湾流行音乐|台灣流行音樂|'
        '欧美流行|日韩流行|英文流行曲|流行ポップ|ポップ|팝|팝 > 팝'
    ),
    '电子': (
        '电子音乐|電子音樂|电音|電音|电子舞曲|舞曲|迪斯科|舞曲串烧|'
        'Electro|Electronic|Electronica|Electronic Music|Electronic Dance Music|EDM|'
        'Dance|Dance Music|Electro Dance|Dance & Trance|Eurodance|Pop Dance|'
        'Drum & Bass|Drum and Bass|DnB|Drumstep|Techno|House|Club|Club House|'
        'Lounge|Trip Hop|Chill Hop|Chill Out|Downtempo|Ambient|Trance|Hard trance|'
        'Pop trance|Progressive Trance|Acid House|Progressive House|Deep House|'
        'Euro House|Electro House|Electronic House|Tech House|Dubstep|Complextro|'
        'Hardstyle|Disco|Nu Disco|Electropop|Synthpop|Future Bass|Psytrance'
    ),
    '摇滚': (
        '摇滚乐|搖滾|搖滾樂|重金属|朋克|Rock|Rock Music|Rock & Roll|Rock and Roll|'
        "Rock'n'Roll|Alternative Rock|AlternRock|Classic Rock|Slow Rock|Soft Rock|"
        'Hard Rock|Metal|Heavy Metal|Punk|Punk Rock|Christian Rock|Pop Rock|'
        'Pop/Rock|Folk Rock|Folk/Rock|Rock/Folk|Post Hardcore|Post Rock|'
        'Psychedelic Rock|Indie Rock|Progressive Rock|J-Rock|Gothic Rock|팝 락 (Pop Rock)'
    ),
    '民谣': (
        '民謠|校园民谣|城市民谣|独立民谣|吉他弹唱|Folk|General Folk|Pop Folk|'
        'Folk Pop|Japanese Folk|Indie Folk|Contemporary Folk'
    ),
    '民歌': '民族歌曲|山歌|民族民歌|民歌金曲|National Folk|Folk Songs|Chinese Folk Songs',
    '民乐': '民樂|民族器乐|民族乐器|中国民乐|国乐|古筝|古箏|二胡|琵琶|唢呐',
    '古风': '古風|古风音乐|国风|國風|国风音乐|中国风|中國風',
    '说唱': '說唱|嘻哈|饶舌|饒舌|Rap|Hip Hop|Hip-Hop/Rap|Hip Hop & Rap|Chinese Hip Hop|Trap',
    '乡村': (
        '鄉村|乡村音乐|鄉村音樂|乡村歌曲|欧美乡村音乐|超好听的欧美乡村音乐|'
        'Country|Country Music|Country & Folk|Country Pop|Country Rock|Americana'
    ),
    '古典': '古典乐|古典音乐|古典音樂|交响乐|室内乐|Classical|Classique|General Classical|Classical Music|Opera|Symphony',
    '爵士与蓝调': '爵士|爵士乐|爵士樂|蓝调|藍調|布鲁斯|Jazz|Blues|Acid Jazz|Smooth Jazz|Jazz Fusion|Jazz & Blues|Swing|Bossa Nova',
    '纯音乐与轻音乐': (
        '纯音乐|純音樂|轻音乐|輕音樂|器乐|器樂|钢琴曲|钢琴独奏|小提琴独奏|'
        '新世纪音乐|New Age|Easy Listening|Instrumental|Instrumental Music|Ambient Instrumental|'
        'New age, Relax, Instrumental'
    ),
    '影视与游戏原声': (
        '影视原声|影视原声带|电影原声|電影原聲|电影原声带|電影原聲帶|影视金曲|电视原声|'
        '电视剧原声|游戏原声|游戏原声带|OST|Soundtrack|Soundtracks|Original Soundtrack|'
        'Movie Music|Film Music|Film Soundtracks|Sound Track|Bandes originales de films|'
        'Musique de films|Screen Music(Sound Tracks)|Video Game Soundtrack|Game Music'
    ),
    '动漫与ACG': '动漫|動漫|动漫音乐|动漫原声|ACG|Anime|Animation|アニメ|アニメソング|Anisong',
    '红色经典': '红歌|经典红歌|红色歌曲|革命歌曲|红色金曲',
    '军旅': '军歌|军旅歌曲|军旅音乐|军旅歌谣|Military March',
    '儿歌': "兒歌|童谣|童謠|儿童歌曲|少儿歌曲|儿童音乐|童声|Children's Music|Childrens|Nursery Rhymes",
    '戏曲': '戲曲|戏歌|京剧|京劇|越剧|豫剧|黄梅戏|评剧|秦腔|川剧|昆曲|花鼓戏|二人转|Chinese Opera',
    '节奏布鲁斯与灵魂乐': (
        '节奏布鲁斯|节奏蓝调|灵魂乐|放克|R&B|RnB|R and B|Soul|General R&B|R&B/Soul|'
        'Rhythm and Blues|Rhythm & Blues|Funk|Neo Soul|Contemporary R&B'
    ),
    '独立与另类': (
        '独立音乐|另类音乐|Alternative|Indie|Alternative & Indie|Indie Pop|'
        'Alternative Pop|Singer/Songwriter|Singer Songwriter|Alternative & Indie Pop'
    ),
    '经典老歌': '经典怀旧|怀旧金曲|怀旧老歌|老歌|Oldies|Golden Oldies',
    '世界音乐': '民族|民族音乐|世界民族音乐|World|World Music|Ethnic|Musique du monde|Latin|Reggae|Reggaeton|Salsa',
    '人声': '人聲|清唱|合唱|无伴奏合唱|Vocal|Vocals|A Cappella|A Capella|Choral',
    '音乐剧': '音樂劇|Musical|Musicals|Broadway',
    '抒情': '抒情歌曲|抒情曲|Ballad|Ballads|Pop Ballad',
}


def _key(text):
    return re.sub(r'[\s_‐‑–—-]+', '', text.casefold())


_LOOKUP = {}
for _label, _terms in _ALIASES.items():
    for _term in (_label, *_terms.split('|')):
        _LOOKUP[_key(unicodedata.normalize('NFKC', _term))] = _label

# Compound tags with a recognized leading genre can be assigned once. Reject
# arbitrary descriptions instead of accepting any string containing a genre.
_OTHER_COMPONENTS = frozenset(map(_key, ('Acoustic', 'Relax', '팝 > 어쿠스틱')))
_SPLIT = re.compile(r'[,;/|、]+')
_TRACK_MARK = re.compile(r'^\([0-9]{1,3}\)\s*(?=\S)')
_NOISE = re.compile(r'[\x00-\x1f\x7f\ufffd]|分享|收藏|下载|推广|网址|微信|公众号|https?[:/]|www\.|@', re.I)


def genre_label(raw):
    """Convert a single original tag to a broad Chinese shelf, or UNKNOWN."""
    if not isinstance(raw, str) or not raw or len(raw) > 220:
        return UNKNOWN
    text = unicodedata.normalize('NFKC', raw).strip()
    if not text or _NOISE.search(text):
        return UNKNOWN
    # Some legacy ID3 strings include a numeric hint before a readable name.
    # An unaccompanied code is never used to assign a genre.
    text = _TRACK_MARK.sub('', text)
    if text.startswith(('[', '【')):
        text = text.strip('[]【】 ')
    key = _key(text)
    if key in _LOOKUP:
        return _LOOKUP[key]
    pieces = [_key(p) for p in _SPLIT.split(text) if p.strip()]
    if len(pieces) > 1 and all(p in _LOOKUP or p in _OTHER_COMPONENTS for p in pieces):
        return _LOOKUP.get(pieces[0], UNKNOWN)
    return UNKNOWN


def groups(rows):
    """Group (raw, count) pairs, preserving every original facet key exactly."""
    totals = {}
    keys = {}
    for raw, count in rows:
        n = int(count)
        if n <= 0:
            continue
        label = genre_label(raw)
        totals[label] = totals.get(label, 0) + n
        keys.setdefault(label, {})[raw] = None
    return [(label, totals[label], tuple(keys[label]))
            for label in sorted(totals, key=lambda k: (k == UNKNOWN, -totals[k], k))]


def raw_values(values, rows):
    """Expand shelf labels for a listener query. Legacy raw links stay exact."""
    wanted = {values} if isinstance(values, str) else set(values)
    if '__unknown__' in wanted:
        wanted.add(UNKNOWN)
    return tuple(dict.fromkeys(raw for raw, n in rows if int(n) > 0
                               and (raw in wanted or genre_label(raw) in wanted)))
