# SPDX-License-Identifier: GPL-3.0-only
"""Conservative DJ-set credits from a basename. Never infer a component song's singer."""
import re
import unicodedata

from review_core import screen


# A short attached locality can be part of a DJ's credited stage name.
# Require a real boundary. Do not guess how many letters before a song name
# are part of the DJ's name. The year form is limited to short signatures.
_CREDIT = r'(?:[\u3400-\u9fff]{2,4}[ ]?)?dj[._ ]?[a-z0-9\u3400-\u9fff]{1,12}?'
_MODE = r'(?:(?:club|rnb)[ -]?)?(?:remix|rmx|mix)'
_SEP = r'(?:\s*[-_—–－+]+\s*|\s+)'
_HEAD = re.compile(rf'^({_CREDIT})(?:[ -]?({_MODE}))?(?:{_SEP}|(?=[《【（(\[]))(.+)$', re.I)
_YEAR = re.compile(r'^((?:[\u3400-\u9fff]{2,4})?dj[a-z\u3400-\u9fff]{2,5}?)((?:remix|rmx|mix)?20[0-9]{2}\D.+)$', re.I)
_TAIL = re.compile(rf'^(.+?)(?:{_SEP}|(?<=[》】]))({_CREDIT})(?:[ -]?({_MODE}))?$', re.I)
_END = re.compile(rf'^(.+?)\s*[(（【〔\[]({_CREDIT})(?:[ -]?({_MODE}))?[)）】〕\]]$', re.I)
_BAD = re.compile(
    r'[/\\@]|https?:|w\s*w\s*w|[a-z0-9]\s*\.\s*(?:com|cn|net|org|cc|top|vip|xyz|tv|club|io|info|co|me)(?![a-z])|'
    r'(?<![a-z0-9])(?!(?:dj)\.)[a-z0-9-]{2,}\.[a-z]{2,24}(?![a-z])|%[a-f0-9]{2}|'
    r'下载|推广|广告|微信|公众号|加群|QQ群|群号|联系|网址|免费试听|音乐网|舞曲网|嗨曲网|'
    r'电话|订阅|淘宝|客服|热销|(?:qq?|vx|wx)\s*[:号]?\s*\d{4,}|\d{7,}|mixed\s+by|'
    r'锟斤拷|�|[\x80-\xff]{4,}|[?？]{2,}', re.I)
_NOT_NAME = re.compile(
    r'^(?:x+|某某?|匿名|未知|佚名|无名|unknown|various|artist|mc|hq|vdj|cd|mp3|v\d+)$|'
    r'舞曲|慢摇|慢嗨|串烧|串燒|嗨串|音乐|音樂|歌曲|嗨曲|劲爆|电音|电子|重低音|'
    r'精选|混音|连版|车载|中文|英文|粤语|国语|外文|女声|男声|专辑|夜店|酒吧|为$|客户|订做|定做|20\d\d|'
    r'现场|经典|金曲|动感|热播|打造|制作|出品|专用|原装|版|类型|风格|无损|'
    r'歌手|榜单|大全|国粤|节奏|全英|嗨歌|串曲|摇滚|纯音|劲嗨|专场|合集|'
    r'vs|remix|mix|rmx|techno|trance|house|club|disco|edm|dance|mashup|electro|music|set|rnb', re.I)
_MIX = re.compile(
    r'串烧|串燒|窜烧|连串|嗨串|慢[摇搖嗨]|连版|联播|混音|混搭|大碟|嗨碟|热碟|音乐碟|'
    r'专辑|专集|现场|打碟|舞曲|电音|车载|派对|试音碟|情感碟|特辑|天碟|套曲|mix|rmx|house|club|disco|electro|mashup|'
    r'\b(?:sets?|sessions?|megamix|mixtape)\b', re.I)
_GENERIC = re.compile(
    r'全?[中英外]文|中英文|国粤语|全粤语|粤语|国语|慢摇|串烧|串燒|舞曲|歌曲|音乐|汽车|'
    r'劲爆|经典|车载|动感|精选|电音|混音|大碟|专辑|现场|连版|伤感|流行|夜店|酒吧|'
    r'最新|热播|独家|重低音|高音质|高清|无损|专用|女声|男声|情歌|嗨曲|嗨歌|加长|'
    r'track|untitled|unknown|remix|mix|rmx|mashup|electro|house|club|disco|music|dance|'
    r'sessions?|sets?|vol|mp3|hifi|hq|cd|[ab]面|第|辑|版|年', re.I)


def mix_fields(filename: str, duration: float) -> dict[str, str] | None:
    """Return title and DJ artist for one unambiguous long mix, else None.

    Accept a basename only. Duration is in seconds. The result supplies no
    album, composer, individual singer, recording ID, or publication decision.
    """
    if (not isinstance(filename, str) or not 1 <= len(filename) <= 320
            or type(duration) not in (int, float) or not 900 < duration <= 86400):
        return None
    text = re.sub(r'\.(?:mp3|flac|wav|ape)$', '', filename.strip(), flags=re.I)
    text = re.sub(r'^(?:\d{1,3}[._ -]+)?(?:mp3|wav|flac)[_-]+', '', text, flags=re.I)
    text = re.sub(r'^\d{1,3}[.、_ -]+', '', text.replace('%20', ' ')).strip()
    if text.lower().count('dj') != 1 or _BAD.search(unicodedata.normalize('NFKC', text)):
        return None
    suffix = re.search(r'(?:\[(?:独家|\d{1,2})\])+$', text)
    extra = suffix[0] if suffix else ''
    if suffix:
        text = text[:suffix.start()].rstrip()

    mode = ''
    if match := _YEAR.fullmatch(text):
        artist, title = match.groups()
    elif match := _HEAD.fullmatch(text):
        artist, mode, title = match.groups()
        # A space alone cannot tell where a multi-word Latin stage name ends.
        if (not mode and re.search('[A-Za-z]$', artist) and re.match('[A-Za-z]', title)
                and text[len(artist):].strip() == title):
            return None
    elif match := _TAIL.fullmatch(text) or _END.fullmatch(text):
        title, artist, mode = match.groups()
    else:
        return None

    name = re.split('dj', artist, flags=re.I)[1].lstrip(' ._')
    if not any(c.isalpha() for c in name) or _NOT_NAME.search(name):
        return None
    title = title.strip(' -_—–－+')
    if not (_MIX.search(title) or mode):
        return None
    if sum(c.isalpha() for c in _GENERIC.sub('', title)) < 2:
        return None
    fields = {'artist': artist, 'title': title + (f' ({mode})' if mode else '') + extra}
    return None if screen(fields) else fields
