# SPDX-License-Identifier: GPL-3.0-only
"""Conservative Chinese tag hints and embedded artwork/lyrics handling."""
import io,re,unicodedata
from pathlib import Path
from mutagen.id3 import APIC,ID3,USLT,ID3NoHeaderError
from mutagen.flac import FLAC,Picture
from PIL import Image
from opencc import OpenCC
from functools import lru_cache

simp=OpenCC('t2s')
BAD=re.compile(r'www\.|https?:|\.com\b|\.cn\b|\.net\b|[\\]|微信|公众号|加群|免费下载|[Qq]{2}\s*\d+|[\u0000-\u001f]|�')
SKIP=re.compile(r'串烧|串燒|车载串|连续混音|全中文慢摇|全英文慢摇|(?:DJ|重低音).{0,7}(?:串|舞曲集)|纯音乐|伴奏|instrumental|\bpiano\s+cover',re.I)
def valid(s):
    return bool(s and s.strip() and not BAD.search(s) and len(s)<180 and s.casefold() not in
                ('[unknown album]','[unknown artist]','unknown','unknown album','未分类专辑','未知专辑','未知歌手','未知艺术家','群星','various artists'))
def text(s):
    if not s:return ''
    if re.search('[À-ÿ]{3}',s):
        for enc in ('gb18030','utf8'):
            try:
                value=s.encode('latin1').decode(enc)
                if re.search('[一-龥]',value):return value
            except UnicodeError:pass
    return s.strip()
@lru_cache(maxsize=24000)
def norm(s):
    return re.sub(r'[\s._·-]+','',simp.convert(unicodedata.normalize('NFKC',s)).casefold())
def hints(t):
    out=dict(t)
    for k in ('title','artist','album','albumArtist'):
        s=text(t.get(k,''))
        if not valid(s):s=''
        if s!=t.get(k,'') and s:out['predicted'+k.capitalize()]=s
        if not s or s!=t.get(k,''):out[k]=''
    stem=Path(t['path']).stem
    stem=re.sub(r'^(?:mp3[_ ]?)?\d{1,4}[.、_ \-]+','',stem,flags=re.I)
    if not out['artist'] and not out['title'] and stem.count('--')==1:
        song,singer=map(str.strip,stem.split('--'))
        if valid(song) and valid(singer) and len(singer)<20:
            out.setdefault('predictedTitle',song)
            out.setdefault('predictedArtist',singer)
    parts=[x.strip() for x in re.split(r'\s*[-－–—]\s*',stem)]
    if len(parts)==2 and all(valid(v) for v in parts):
        a,b=parts
        if not out['artist'] and out['title']:
            if norm(out['title']) in (norm(a),norm(b)):
                out.setdefault('predictedArtist',b if norm(a)==norm(out['title']) else a)
        elif not out['title'] and out['artist']:
            if norm(out['artist']) in (norm(a),norm(b)):
                out.setdefault('predictedTitle',b if norm(a)==norm(out['artist']) else a)
        elif not out['title'] and not out['artist'] and 1<len(a)<18:
            out.setdefault('predictedArtist',a);out.setdefault('predictedTitle',b)
    return out

def proposed(item,allow):
    """Candidates are query hints, not authoritative tags."""
    t=dict(item)
    if allow:
        for field in ('title','artist'):
            val=t.get('predicted'+field.capitalize(),'')
            if not t.get(field) and valid(val) and len(val)<80:t[field]=val
    return t

def album_key(t):
    if not valid(t.get('album','')) or not valid(t.get('artist','')):return None
    return norm(t['artist']),norm(t['album'])

def jpeg(data):
    if not data or len(data)>6*1024**2:return None
    with Image.open(io.BytesIO(data),formats=('JPEG','PNG','WEBP')) as im:
        if max(im.size)>4600 or min(im.size)<64:return None
        im.thumbnail((1000,1000))
        b=io.BytesIO(); im.convert('RGB').save(b,format='JPEG',quality=90)
        return b.getvalue()

@lru_cache(maxsize=28)
def embedded(path,mtime):
    try:
        if path.suffix.lower()=='.mp3':pictures=ID3(path).getall('APIC')
        elif path.suffix.lower()=='.flac':pictures=FLAC(path).pictures
        else:return None
        for pic in sorted(pictures,key=lambda x:x.type!=3):
            if pic.type in (0,3):return jpeg(pic.data)
    except Exception:return None

def embedded_lyrics(path):
    """Only use local text. Avoid converting binary synchronized frames."""
    try:
        if path.suffix.lower()=='.mp3':
            values=[v.text for v in ID3(path).getall('USLT')]
        elif path.suffix.lower()=='.flac':
            obj=FLAC(path)
            values=[v for k in ('syncedlyrics','lyrics','unsyncedlyrics') for v in obj.get(k,[])]
        else:return ''
        for value in values:
            if isinstance(value,str) and value.strip() and len(value)<65536 and not re.search(r'[\x00-\x08\x0e-\x1f]|https?://|<[/!a-zA-Z]',value,re.I):
                return value.strip()
    except Exception:pass
    return ''

def write_extras(path,art,lyrics):
    if not art and not lyrics:return
    if path.suffix.lower()=='.mp3':
        try:obj=ID3(path)
        except ID3NoHeaderError:obj=ID3()
        if art and not obj.getall('APIC'):obj.add(APIC(mime='image/jpeg',type=3,desc='Cover',data=art))
        if lyrics and not obj.getall('USLT') and not obj.getall('SYLT'):obj.add(USLT(encoding=3,lang='und',desc='',text=lyrics))
        v=3 if obj.version[:2]==(2,3) else 4
        if v==3:obj.update_to_v23()
        obj.save(path,v2_version=v)
    else:
        obj=FLAC(path)
        if art and not obj.pictures:
            pic=Picture();pic.type=3;pic.mime='image/jpeg';pic.data=art;obj.add_picture(pic)
        if lyrics and not obj.get('lyrics'):obj['lyrics']=lyrics
        obj.save()

def suitable(t):
    return (valid(t.get('title','')) and valid(t.get('artist','')) and 12<=t.get('duration',0)<=1200
            and not SKIP.search(' '.join((t['title'],t['artist'],t.get('album',''),Path(t['path']).stem))))
