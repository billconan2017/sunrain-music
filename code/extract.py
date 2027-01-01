# SPDX-License-Identifier: GPL-3.0-only
"""Bounded read-only metadata for one previously authorized, already open stream."""
import base64
import io
import math
import re
import struct
import unicodedata
from pathlib import PurePosixPath
from types import SimpleNamespace

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.monkeysaudio import MonkeysAudio
from mutagen.wave import WAVE
from PIL import Image, ImageOps

from musictext import repair
from phase2_lyrics import resolve, sidecar_language
from review_core import screen

_VIDEO = {'mp4','m4v','mov','3gp','mkv','avi','webm','wmv','flv','ts','m2ts',
          'mpg','mpeg','vob','rmvb','dat','mts','f4v'}
_READERS = {'mp3':MP3,'flac':FLAC,'wav':WAVE,'wave':WAVE,'ape':MonkeysAudio,
            **{k:MP4 for k in ('m4a','m4b','mp4','mov','m4v','3gp','alac')}}
_AD = re.compile(r'https?[:：]|www\.|[.](?:com|net|cn|top|xyz|vip)(?:\W|$)|'
                 r'付费(?:音乐|下载|收听|链接)|(?:购买|解锁|开通).{0,10}(?:会员|VIP|下载)|'
                 r'(?:扫码|关注|添加).{0,8}(?:微信|公众号|客服)|免费(?:试听|下载)|仅供试听|'
                 r'提取码|加群|QQ\s*[:：]?\s*\d{5,}|[易酷]云音乐下载|(?:passkey|token|pwd|key)=',re.I)
_NOTICE = re.compile(r'(?:版权|版權|授权).{0,12}(?:限制|原因|保护)|(?:付费|购买|会员|vip).{0,12}(?:播放|收听|试听|歌词|完整版)|'
                     r'(?:本歌|本曲|歌曲).{0,10}(?:付费|购买|开通|会员|版权)|请.{0,8}(?:下载|登录|前往).{0,10}(?:客户端|音乐|APP)',re.I)
_LIVE = re.compile(r'现场|現場|演唱[会會]|音乐节|音樂節|尊享会|歌友会|伦敦站|巡演|'
                   r'(?<![a-z])(?:live|concert|livehouse|unplugged)(?![a-z])',re.I)
_DJ = re.compile(r'(?<![a-z])(?:dj|re[- ]?mix|rmx|megamix)(?![a-z])|混音版|慢摇|慢搖',re.I)
_SPEED = re.compile(r'加快|加速|慢速|减速|減速|升[调調]|降[调調]|变速|变调|'
                    r'\d\.\d+\s*[x倍]|spe(?:e)?d[ _-]*up|slowed|nightcore',re.I)
_NO_VOICE = re.compile(r'纯音[乐樂]|純音樂|纯演奏|器乐版|钢琴(?:独奏|版|曲)|鋼琴版|'
                       r'吉他独奏|二胡独奏|古筝独奏|无人声|instrumental|piano (?:solo|ver|cover)',re.I)
_BACKING = re.compile(r'伴奏|原版伴唱|分轨素材|人声干声|干声|和声分轨|karaoke|a ?capp?ella',re.I)
_SET = re.compile(r'串[烧燒]|连续混音|连版|连播|continuous mix|megamix|non[ -]?stop|dj\s+set\b',re.I)
_SPOKEN = re.compile(r'有声书|广播剧|相声|评书|音乐访谈|播客|audiobook|podcast',re.I)
_LYRIC_KEY = {'lyrics','syncedlyrics','unsyncedlyrics','synchronizedlyrics','unsynchronizedlyrics','lyric','wm/lyrics','©lyr'}
_MAX_TEXT = 512 * 1024
_MAX_ART = 8 * 1024 * 1024


class _Stream:
    """Bound allocations even for forged tag sizes. No path, writable or reopen API."""
    def __init__(self, fp):
        self._fp = fp
        self.tell = fp.tell
        self.seek = fp.seek
        self.remaining = 48 * 1024 * 1024
        self.seek(0,2)
        self.size = self.tell()
        self.seek(0)

    def read(self, n=-1):
        if n < 0:
            n = max(0,self.size - self.tell())
        if n > min(16*1024*1024,self.remaining):
            raise ValueError('metadata budget')
        data = self._fp.read(n)
        self.remaining -= len(data)
        return data


def _many(value):
    value = getattr(value,'text',value)
    return value if isinstance(value,(tuple,list)) else [value]


def _ebml(data, start, limit):
    """Walk only top-level EBML elements inside a bounded header prefix."""
    def number(pos, keep):
        mask, n = 128, 1
        while pos<limit and mask and not data[pos] & mask:
            n += 1
            mask >>= 1
        if not mask or pos+n>limit or (keep and n>4):
            raise ValueError('ebml')
        value = int.from_bytes(data[pos:pos+n],'big')
        return (value if keep else value ^ (1 << (7*n))),pos+n
    for _ in range(512):
        if start>=limit:
            return
        ident,pos = number(start,True)
        size,begin = number(pos,False)
        end = begin+size
        if end>limit and ident!=0x18538067:
            return
        yield ident,begin,min(end,limit)
        start=end


def _container(stream,ext):
    """Read only verified Matroska/WebM or AVI duration. Do not infer tags from payload."""
    data=stream.read(min(256*1024,stream.size))
    if ext=='avi':
        if (data[:4]!=b'RIFF' or data[8:12]!=b'AVI ' or data[12:16]!=b'LIST'
                or data[20:28]!=b'hdrlavih' or b'vids' not in data or len(data)<88):
            raise ValueError('avi')
        if int.from_bytes(data[4:8],'little')+8>stream.size:
            raise ValueError('truncated')
        micros = struct.unpack_from('<I',data,32)[0]
        frames = struct.unpack_from('<I',data,48)[0]
        seconds = micros*frames/1e6
    else:
        if not data.startswith(b'\x1aE\xdf\xa3'):
            raise ValueError('ebml')
        top=dict((tag,(a,b)) for tag,a,b in _ebml(data,0,len(data)))
        segments=dict((tag,(a,b)) for tag,a,b in _ebml(data,*top[0x18538067]))
        info={tag:data[a:b] for tag,a,b in _ebml(data,*segments[0x1549A966])}
        tracks={data[i:j] for tag,a,b in _ebml(data,*segments[0x1654AE6B]) if tag==0xae
                for field,i,j in _ebml(data,a,b) if field==0x83}
        if not tracks or (ext=='mka' and b'\x01' in tracks) or (
                b'\x02' not in tracks if ext=='mka' else b'\x01' not in tracks):
            raise ValueError('container track type')
        ticks=info[0x4489]
        if len(ticks) not in (4,8):
            raise ValueError('ebml duration')
        scale=int.from_bytes(info[0x2AD7B1],'big') if 0x2AD7B1 in info else 1_000_000
        seconds=struct.unpack('>f' if len(ticks)==4 else '>d',ticks)[0]*scale/1e9
    return SimpleNamespace(info=SimpleNamespace(length=seconds),tags={})


def _field(tags, *names, join=False):
    for key in names:
        values = []
        # VorbisComment rejects MP4 keys (for example the copyright symbol).
        try: field=tags.get(key)
        except (ValueError,KeyError,TypeError):continue
        for v in _many(field):
            if v is None or isinstance(v,bytes):
                continue
            v = str(v).strip()
            if v and v not in values:
                values.append(v)
            if values and not join:
                break
        if values:
            return ' & '.join(values)[:512]
    return ''


def _thumb(data):
    if not isinstance(data,bytes) or not 32 <= len(data) <= _MAX_ART:
        return None
    try:
        with Image.open(io.BytesIO(data),formats=('JPEG','PNG','WEBP')) as im:
            if min(im.size) < 32 or max(im.size)>8192 or im.width*im.height>16000000:
                return None
            im.thumbnail((384,384),resample=Image.Resampling.BILINEAR)
            out = io.BytesIO()
            ImageOps.exif_transpose(im).convert('RGB').save(out,format='JPEG',quality=82)
            return out.getvalue()
    except Exception:
        return None


def _embedded(obj):
    tags = obj.tags or {}
    sources, pictures = [], []
    def add(raw,kind='embedded',lang='und'):
        if len(sources)>32 or not raw:
            return
        if isinstance(raw,str) and not raw.strip():
            return
        if len(raw) > (10000 if kind=='sylt' else _MAX_TEXT):
            sources.append(dict(kind='invalid'))
            return
        sources.append(dict(kind=kind,raw=raw,lang=lang or 'und'))
    def art(pic,priority=1):
        if isinstance(pic,bytes) and 32<=len(pic)<=_MAX_ART and len(pictures)<8:
            pictures.append((priority,pic))
    for p in getattr(obj,'pictures',()):
        art(p.data,0 if p.type==3 else 1)
    for k,t in tags.items():
        key = re.sub(r'[\s_-]+','',str(k).casefold())
        if k.startswith('APIC') and hasattr(t,'data'):
            art(t.data,0 if t.type==3 else 1)
        elif k.startswith('USLT') and hasattr(t,'text'):
            add(t.text,lang=t.lang)
        elif k.startswith('SYLT') and getattr(t,'format',None)==2 and t.type==1:
            if len(t.text)<=10000:
                add([(ms,v) for v,ms in t.text],'sylt',t.lang)
        elif key in _LYRIC_KEY or (k.startswith('TXXX') and hasattr(t,'desc') and
                re.sub(r'[\s_-]+','',t.desc.casefold()) in _LYRIC_KEY):
            for value in _many(t):
                add(value if isinstance(value,bytes) else str(value))
        elif key=='covr':
            for raw in _many(t):
                art(raw)
        elif key.startswith('coverart(front)'):
            raw = getattr(t,'value',b'')
            if isinstance(raw,bytes) and len(raw)<=_MAX_ART+1024:
                art(raw.partition(b'\0')[2],0)
        elif key=='wm/picture':
            for entry in _many(t)[:3]:
                raw=getattr(entry,'value',b'')
                if isinstance(raw,bytes) and len(raw)>9:
                    n=int.from_bytes(raw[1:5],'little')
                    if 0<n<=min(_MAX_ART,len(raw)-9):
                        art(raw[-n:],0 if raw[0]==3 else 1)
        elif key in ('metadatablockpicture','coverart'):
            for raw in _many(t)[:3]:
                try:
                    if len(raw)<=11*1024*1024:
                        blob = base64.b64decode(raw,validate=True)
                        art(Picture(blob).data if key=='metadatablockpicture' else blob)
                except Exception:
                    continue
    for _,pic in sorted(pictures,key=lambda x:x[0])[:3]:
        jpeg = _thumb(pic)
        if jpeg:
            return sources,jpeg
    return sources,None


def _attachments(name, attachments, duration, sources):
    cue = False
    stem = unicodedata.normalize('NFC',name.stem.casefold())
    for i,(leaf,raw) in enumerate(attachments):
        if i>=24:
            sources.append(dict(kind='invalid'))
            break
        if not isinstance(raw,bytes) or not 0<len(raw)<=_MAX_TEXT or '/' in leaf or '\\' in leaf:
            continue
        alias = unicodedata.normalize('NFC',leaf.casefold())
        if alias == stem+'.cue':
            for codec in ('utf-8-sig','utf-16' if raw[:2] in (b'\xff\xfe',b'\xfe\xff') else 'gb18030','big5'):
                try:
                    text = raw.decode(codec)
                except UnicodeError:
                    continue
                names = re.findall(r'(?im)^\s*FILE\s+"([^"]+)"',text)
                if len(names)!=1 or names[0].casefold()!=name.name.casefold():
                    continue
                points = [int(m)*60+int(s)+int(f)/75 for m,s,f in re.findall(
                    r'(?im)^\s*INDEX\s+01\s+(\d{1,4}):([0-5]\d):([0-6]\d|7[0-4])\s*$',text)]
                if len(points)>1 and points==sorted(set(points)) and points[-1]<duration:
                    cue = True
                    break
        elif alias.endswith('.lrc'):
            lang = sidecar_language(name.stem, leaf)
            if lang is not None:
                sources.append(dict(kind='lrc',raw=raw,lang=lang))
    return cue


def _norm(text):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',text).casefold())


def _identity(name, tags):
    title = _field(tags,'TIT2','©nam','title','Title')
    artist = _field(tags,'TPE1','©ART','artist','Author',join=True)
    album = _field(tags,'TALB','©alb','album','WM/AlbumTitle')
    reason = ''
    stem = re.sub(r'^【(?:高清|超清|官方|[\d ]+FPS)[^】]*】\s*','',name.stem,flags=re.I)
    folders = name.parts[:-1]
    anchors = {_norm(s) for s in folders[-3:]}
    for s in folders[-3:]:
        base=re.split(r'\s*[-―—－]\s*(?:19|20)\d\d|(?:单曲|全集|专辑|精选)(?:flac|mp3|无损)?$',s,1,re.I)[0]
        if base and base!=s:
            anchors.add(_norm(base))
    # A space after digits may belong to a credit or title (e.g. 180 BPM).
    # Preserve a corroborated full name even if it looks like a track number.
    numbered = re.match(r'^\d{1,3}([.、_ ]+)\s*',stem)
    if numbered:
        known = (anchors | {_norm(artist),_norm(title)}) - {''}
        def first(value):
            return _norm(re.split(r'[-－—–《]',value,1)[0])
        trimmed = stem[numbered.end():]
        if first(stem) not in known and (first(trimmed) in known or numbered[1].strip()):
            stem = trimmed
    # A CD entry like "03 - title" is easy to mistake for an artist.
    # Only discount the number when the track tag or the release corroborates it.
    numbered_title = re.fullmatch(r'(\d{1,3})\s+[-－—–]\s+(.+)',stem)
    if (numbered_title and title and artist and _norm(title)
            and _norm(numbered_title[2])==_norm(title) and not _norm(artist).isdigit()):
        number = re.fullmatch(r'(\d{1,3})(?:\s*/\s*\d+)?',_field(tags,'TRCK','tracknumber','TrackNumber'))
        matching_disc = (_norm(artist) in anchors or
                         (len(_norm(album))>=3 and _norm(album) in anchors))
        if (number and 0<int(number[1])==int(numbered_title[1])) or (
                not number and matching_disc and numbered_title[1].startswith('0')
                and int(numbered_title[1])>0):
            stem=numbered_title[2]
    evidence = set(anchors)
    parts = re.split(r'\s+[-－—–]\s+',stem)
    if len(parts)==1:
        parts = re.split(r'[-－—–]',stem)
    parts = [p.strip() for p in parts]
    evidence.update(_norm(p) for p in parts)
    for key,field in enumerate(('title','artist','album')):
        value = (title,artist,album)[key]
        fix = repair(value,field,str(name),artist)
        if fix and fix!=value:
            if _norm(fix) and _norm(fix) in evidence:
                if key==0:title=fix
                elif key==1:artist=fix
                else:album=fix
            elif key<2:
                reason = '旧编码署名或标题缺少独立佐证'
            else:
                album=''
    if title and artist and len(parts)==2 and all(parts):
        key1,key2=map(_norm,parts)
        if key2==_norm(artist):
            key1,key2=key2,key1
        if key1==_norm(artist) and key2 and not (
                key2==_norm(title) or re.fullmatch(re.escape(_norm(title))+r'\d{1,2}',key2)):
            reason=reason or '文件名与内嵌标题或版本不一致'
        if key2==_norm(title) and key1 and key1!=_norm(artist):
            reason=reason or '文件名与内嵌歌手不一致'
    if not title or not artist:
        marked = re.fullmatch(r'([^《》]{1,90})《([^《》]{1,180})》(.*)',stem)
        if marked:
            a,b,tail=marked.groups()
            if _LIVE.search(tail):
                b+=tail
            parts=[a.strip(),b.strip()]
        if len(parts)==2 and all(parts):
            a,b=parts
            if title and _norm(title) in (_norm(a),_norm(b)):
                artist = b if _norm(title)==_norm(a) else a
            elif artist and _norm(artist) in (_norm(a),_norm(b)):
                title = b if _norm(artist)==_norm(a) else a
            elif not artist and not title:
                if _norm(b) in anchors and _norm(a) not in anchors:
                    a,b=b,a
                artist,title=a,b
                if not marked and _norm(a) not in anchors:
                    reason = reason or '仅有文件名，需确认歌手与标题顺序'
        elif not title and artist and _norm(artist) in anchors:
            title=stem
    if _AD.search(' '.join((title,artist,album,name.stem))) or _NOTICE.search(title):
        reason='含推广或付费链接，需核对来源'
    elif screen({'title':title,'artist':artist}):
        reason=reason or '曲名或歌手缺失、乱码或不明确'
    title,artist,album=[v if not _AD.search(v) and not _NOTICE.search(v) else '' for v in (title,artist,album)]
    if screen({'album':album}).get('album') in ('garbled','invalid','placeholder'):
        album=''
    return title,artist,album,reason


def _classify(name, kind, title, album, genre, duration, cue):
    core=' '.join((name.stem,title))
    desc=' '.join((core,album))
    folder=' '.join(name.parts[-3:-1])
    tags=[]
    for label, pattern in (('车载',r'车载|車載|汽车音乐'),('DJ',_DJ),('现场',_LIVE),
                           ('变速变调',_SPEED),('翻唱',r'翻唱|(?i:\bcover\b)'),('纯音乐',_NO_VOICE)):
        if re.search(pattern,desc if label in ('现场','变速变调','翻唱') else desc+' '+folder):
            tags.append(label)
    if kind=='video':
        if re.search('纪录片|访谈|幕后|documentary',desc,re.I):form='音乐纪录片与访谈'
        elif _SET.search(core) and not _LIVE.search(core):form='连续串烧视频'
        elif _LIVE.search(desc):form='现场视频'
        elif re.search(r'歌词(?:版|视频|MV)|lyric(?:s)? video',desc,re.I):form='歌词视频'
        elif re.search(r'(?<![a-z])mv(?![a-z])|music video',desc+' '+folder,re.I):form='MV'
        else:form='待判定视频'
    elif cue or re.search(r'整轨|整軌|full album|cd image',core,re.I):form='整轨录音'
    elif _BACKING.search(desc) or _BACKING.search(folder):form='伴奏'
    elif _SPOKEN.search(desc):form='非音乐音频'
    elif re.search(r'mash[ -]?up|混搭',core,re.I):form='混搭'
    elif re.search(r'medley|联唱|聯唱',core,re.I) or (_SET.search(core) and _LIVE.search(desc)):form='联唱'
    elif _SET.search(core) or (duration>900 and _SET.search(folder)):form='连续串烧'
    elif duration>1200:form='待判定'
    else:form='单曲'
    if _NO_VOICE.search(genre) and '纯音乐' not in tags:tags.append('纯音乐')
    return form,tags

def _empty(reason,status='review'):
    return dict(status=status,reason=reason,lines=[],lang='und',source_index=None,timing_index=None,offset_ms=0)


def _lyrics(meta, sources, version):
    if not sources:
        return _empty('no_sources','none')
    if (meta['review'] or meta['kind']!='audio' or meta['form']!='单曲' or not version
            or set(meta['tags']) & {'纯音乐','DJ','变速变调','翻唱'}):
        return _empty('unconfirmed_or_special')
    if '现场' in meta['tags'] and not _LIVE.search(meta['title']):
        return _empty('unconfirmed_live')
    if len(sources)>32:
        return _empty('source_limit')
    sources=[dict(source) for source in sources]
    for source in sources:
        source.setdefault('version_id',version)
        source.setdefault('timeline_revision',version)
        raw=source.get('raw')
        if isinstance(raw,str) and (len(raw)>_MAX_TEXT or _AD.search(raw) or _NOTICE.search(raw)):
            return _empty('promotional_content')
    result=resolve(meta['title'],meta['artist'],meta['duration'],sources,
                   album=meta['album'],version_id=version,timeline_revision=version,
                   track_language=meta.get('language',''))
    if result.get('reason') in ('axis_conflict','length_discrepancy','out_of_bounds','timestamp_order'):
        return _empty(result['reason'])
    if any(_AD.search(row['text']) or _NOTICE.search(row['text']) for row in result.get('lines',[])):
        return _empty('promotional_content')
    return result


def extract(path, fp, attachments, version):
    """Return metadata, local timed/static result, JPEG preview. Never persist or reopen."""
    name=PurePosixPath(path)
    ext=name.suffix[1:].casefold()
    kind='video' if ext in _VIDEO else 'audio'
    meta=dict(title='',artist='',album='',format=ext,kind=kind,form='待判定视频' if kind=='video' else '待判定',
              review=True,reason='文件损坏或格式暂不支持',genre='',duration=0.0,language='',year='',tags=[])
    try:
        stream=_Stream(fp)
        if not stream.size:
            meta['reason']='空文件'
            return meta,_empty('empty_media'),None
        obj=(_container(stream,ext) if ext in ('mkv','mka','webm','avi') else
             _READERS.get(ext,mutagen.File)(stream))
        duration=round(float(obj.info.length),3)
        if not math.isfinite(duration) or not 0<duration<7*86400:
            raise ValueError('duration')
        for field in ('bitrate','channels','sample_rate','bits_per_sample'):
            value=getattr(obj.info,field,None)
            if isinstance(value,(float,int)) and 0<value<1e9:meta[field]=int(value)
        tags=obj.tags or {}
        title,artist,album,reason=_identity(name,tags)
        genre=_field(tags,'TCON','©gen','genre','WM/Genre')
        if _AD.search(genre) or screen({'title':genre}).get('title'):
            genre=''
        year=re.search(r'(?<!\d)(?:18|19|20)\d\d(?!\d)',_field(tags,'TDRC','TYER','©day','date','year','WM/Year'))
        lang=_field(tags,'TLAN','language','WM/Language')
        if not re.fullmatch(r'[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8}){0,3}|普通话|粤语|国语|英语|日语|韩语',lang):
            lang=''
        try:
            sources,thumb=_embedded(obj)
            cue=_attachments(name,attachments,duration,sources)
        except Exception:
            sources,thumb,cue=[dict(kind='invalid')],None,False
        form,extra=_classify(name,kind,title,album,genre,duration,cue)
        if form in ('待判定','待判定视频'):
            reason=reason or '内容形态证据不足'
        if duration<10 or (duration<40 and re.fullmatch(r'intro|outro|序曲|前言',title,re.I)):
            reason=reason or '时长过短，需核对文件完整性'
        if '纯音乐' in extra:lang='无语言内容'
        meta.update(title=title,artist=artist,album=album,genre=genre[:96],duration=duration,
                    form=form,tags=extra,language=lang,year=year[0] if year else '',
                    review=bool(reason),reason=reason)
    except Exception:
        return meta,_empty('unreadable_media'),None
    try:
        import os as _os
        if _os.getenv('XB_ROOTS'):
            from archive_metadata import enrich,seed
            base=seed(str(name),kind,ext,stream.size)
            enrich(meta,str(name))
            if (kind=='video' and meta['reason']=='仅有文件名，需确认歌手与标题顺序' and not base['review']
                    and base['form'] in ('MV','现场视频','歌词视频','连续串烧视频') and duration>=10):
                meta.update(title=base['title'],artist=base['artist'],review=False,reason='',credit_source='filename')
            if meta['reason'] in ('内容形态证据不足','曲名或歌手缺失、乱码或不明确') and not base['review'] and meta['form']==base['form'] and meta['title']==base['title'] and meta['artist']==base['artist'] and (meta['artist'] or kind=='video') and duration>=10:
                meta.update(review=False,reason='')
        lyric=_lyrics(meta,sources,version)
    except Exception:
        lyric=_empty('unreadable_attachment')
    return meta,lyric,thumb
