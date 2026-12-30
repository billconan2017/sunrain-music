# SPDX-License-Identifier: GPL-3.0-only
"""Resolve only defensible identities; no remote audio or fingerprint upload."""
from collections import Counter, defaultdict
from pathlib import Path
from contextlib import closing
import re
from identify import audio_db, similar
from enrichment import _key, _artists, _VERSION
from localtags import hints, valid
from review_core import blocking, screen
from mix_identity import mix_fields
from recognition_catalog import unique_name

_BAD = re.compile(r'^(?:artist|unknown|群星|网络歌手|网络红人|无名氏|不详|匿名|DJ|Various Artists|v\.?a\.?|歌手|未知|(?:mp3|cd|track|曲目)\s*\d*)$|'
                  r'http|www\.|下载|音乐网|混音网|舞曲网|加群|首选|公众号|微信|QQ\d+|广告|免费|\.com|\.cn\b|\.net\b|[0-9]{7}|首歌曲',re.I)
_MIX = re.compile(r'串烧|车载|铃声|环绕|慢摇|慢嗨|电音大碟|排行|打碟|语录|舞曲集|低音炮|热播|榜单|^mp3[ _-]|^track\d',re.I)
_SUFFIX = re.compile(r'(?:[（(](?:live|remix|dj|伴奏|演唱会|国语|粤语|原唱|翻唱|版|合唱|cover)|\b(?:dj|live|mix|remix|cover)\b)',re.I)
_PREFIX = re.compile(r'^(?:mp3[ _-]+)?\d{1,3}[.、_ \-]+',re.I)
_MARK = re.compile(r'(?<![a-z])live(?![a-z])|remix|原唱|翻唱|演唱会|现场|混音|伴奏|纯音乐|不插电|重制|加速|慢速|DJ|粤语|国语|翻录|acoustic|instrumental|cover',re.I)


class Conflict(ValueError):
    pass


def acceptable(value):
    return (isinstance(value,str) and valid(value) and not _BAD.search(value) and not _MIX.search(value)
            and not value.isdigit() and bool(_key(value)))


def artist_parts(s):
    return [_key(x) for x in re.split(r'[,，、/&;；+]', s) if _key(x)]


def known(tags, field):
    value = str(tags.get(field) or '').strip()
    return value if acceptable(value) and field not in screen(tags) else ''


def parts(item):
    stem = Path(item['path']).stem.strip()
    stem = re.sub(r'(?:_HQ|_SQ|_320[kK](?:bps)?)$', '', stem)
    stem = _PREFIX.sub('', stem).strip()
    if not stem or _MIX.search(stem) or _BAD.search(stem) or len(stem)>110:
        return None
    # Explicit song--singer convention and version-bearing filenames.
    multi = re.fullmatch(r'(.+?)\s*--\s*([^-]+)',stem)
    if multi:
        return 'double', multi[1].strip(), multi[2].strip()
    tokens = re.split(r'\s+[-－–—]\s*|\s*[-－–—]\s+',stem,maxsplit=1)
    if len(tokens)==2:
        return 'spaced', *map(str.strip,tokens)
    pair = re.fullmatch(r'(.+?)[（(]([^()（）]{2,20})[）)]',stem)
    if pair and not _SUFFIX.search(stem) and not _VERSION.search(pair[2]):
        return 'bracket', pair[1].strip(), pair[2].strip()
    if len(re.findall('[-－—–]',stem))==1:
        return 'tight', *map(str.strip,re.split('[-－—–]',stem))
    return None


class Matcher:
    def __init__(self, items, cache):
        self.cache=cache
        self.credits=set()
        self.titles=defaultdict(list)
        self.buckets=defaultdict(list)
        self.patterns=defaultdict(Counter)
        with closing(audio_db(cache/'fp.db')) as db:
            self.fp=dict(db.execute('SELECT id,fp FROM chroma WHERE length(fp)>0'))
        for k,(t,_,_) in items.items():
            if t['_review'].status != 'approved':
                continue
            if not known(t,'artist') or not known(t,'title'):
                continue
            self.credits.update(artist_parts(t['artist']))
            self.titles[_key(t['title'])].append(t)
            if k in self.fp:
                self.buckets[int(t['duration'])].append(t)
        for t,_,_ in items.values():
            if t['_review'].status=='manual' or not 30<=t['duration']<=900 or 'garbled' in screen(t).values():
                continue
            pair=parts(t)
            if not pair:continue
            style,a,b=pair
            direction=self.orientation(t,a,b)
            if t['_review'].status!='approved' and (
                    self.is_artist(a)==self.is_artist(b) or
                    direction!=(1 if self.is_artist(a) else 2)):
                continue
            if direction in (1,2):
                self.patterns[(Path(t['path']).parent,style)][direction]+=1

    def is_artist(self, value):
        keys=artist_parts(value)
        return bool(keys) and all(k in self.credits for k in keys)

    def orientation(self,t,a,b):
        singer=known(t,'artist')
        title=known(t,'title')
        if singer and _artists(singer)==_artists(a):return 1
        if singer and _artists(singer)==_artists(b):return 2
        if title and _key(title)==_key(a):return 2
        if title and _key(title)==_key(b):return 1
        left,right=self.is_artist(a),self.is_artist(b)
        if left!=right:return 1 if left else 2
        return 0

    def recording(self,t):
        secs=t['duration']
        fp=self.fp.get(t['id'])
        if not fp or not 45<=secs<=800:return None
        matches=[u for s in range(int(secs)-1,int(secs)+2) for u in self.buckets[s]
                 if abs(u['duration']-secs)<=0.85 and similar(fp,self.fp[u['id']],strong=True)]
        if not matches:return None
        if len({(_key(u['title']),_artists(u['artist'])) for u in matches})!=1:raise Conflict
        ref=matches[0]
        if known(t,'artist') and _artists(t['artist'])!=_artists(ref['artist']):raise Conflict
        if known(t,'title') and _key(t['title'])!=_key(ref['title']):raise Conflict
        def markers(s):
            return {m.casefold() for m in _MARK.findall(s)}
        if markers(Path(t['path']).stem+' '+t.get('title',''))!=markers(ref['title']):
            raise Conflict
        out=dict(title=ref['title'],artist=ref['artist'])
        albums={_key(u.get('album','')) for u in matches}
        if len(albums)==1 and ref.get('album') and (
                not known(t,'album') or _key(t['album']) in albums):
            for k in ('album','albumArtist','composer','year','track'):
                if not t.get(k) and ref.get(k) and k not in screen(ref) and len({r.get(k) for r in matches})==1:
                    out[k]=ref[k]
        return out

    def filename(self,t):
        pair=parts(t)
        if not pair:return None
        style,a,b=pair
        if not all(acceptable(x) for x in (a,b)):return None
        if re.search(r'^(?:dj|mc)\b',a,re.I) or _SUFFIX.search(a) and style!='double':
            return None
        counts=self.patterns[(Path(t['path']).parent,style)]
        expected=0
        if sum(counts.values())>=4:
            best,votes=counts.most_common(1)[0]
            if votes/sum(counts.values())>=.92:expected=best
        direction=self.orientation(t,a,b)
        if not direction and self.is_artist(a) and self.is_artist(b):return None
        if direction and expected and direction!=expected:return None
        direction=direction or expected
        if not direction:return None
        artist,title=(a,b) if direction==1 else (b,a)
        if style=='bracket' and direction!=2:return None
        if style=='double' and direction!=2:return None
        if (len(artist)>32 or len(title)>65 or re.search(r'[【】()（）\[\]]',artist)
                or _SUFFIX.search(artist) or _key(artist)==_key(title)):
            return None
        if not self.is_artist(artist) and not known(t,'artist') and not expected:
            return None
        prev=known(t,'title')
        if prev and _key(prev) not in (_key(title),_key(Path(t['path']).stem),_key(a+b)):
            return None
        singer=known(t,'artist')
        if singer and _artists(singer)!=_artists(artist):return None
        return dict(title=title,artist=artist)

    def propose(self, t, online=False):
        review=t['_review']
        if (review.status!='pending' or review.draft or t.get('readonly') or
                t.get('extension') not in ('.mp3','.flac') or t['duration']<30 or
                review.reason not in ('','标签需要重新核对')):
            return None
        if any(v=='garbled' for v in screen(t).values()):return None
        try:
            match=self.recording(t)
        except Conflict:
            return None
        source='本地录音指纹'
        if not match and t['duration']>900:
            match=mix_fields(Path(t['path']).name,t['duration'])
            source='混音集署名'
            if match and known(t,'artist') and _artists(t['artist'])!=_artists(match['artist']):
                return None
            if match and known(t,'title') and _key(t['title']) not in (
                    _key(match['title']), _key(Path(t['path']).stem)):
                return None
        if not match and 45<=t['duration']<=900:
            match=self.filename(t)
            source='文件名与本地署名'
            if not match and not known(t,'artist') and not _MIX.search(t['path'].split('/')[-1]):
                clean=hints(t)
                clean['title']=known(t,'title')
                match=unique_name(clean,self.cache,online)
                if match and re.search(r'伴奏|好fun唱|卡拉OK|翻唱|音乐人合集|Karaoke|纯音乐|歪唱|钢琴|吉他|铃声|Cover Band', match['artist'],re.I):
                    return None
                source='曲名与时长'
        if not match:return None
        if any(str(t.get(k,'')).isdigit() and t[k]!=match.get(k) for k in ('title','artist')):
            return None
        candidate={**t,**match}
        if blocking(candidate) or _BAD.search(match['artist']):return None
        fixed={k:v for k,v in match.items() if v and t.get(k)!=v}
        if not fixed:return None
        return fixed,source
