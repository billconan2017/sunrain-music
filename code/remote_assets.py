"""Restricted metadata transport. Fetch only JSON records, lyric text and front JPEG/PNG artwork."""
import os, re, json, time, math, unicodedata as ud, urllib.request as u, urllib.parse as p, urllib.error
from collections import OrderedDict
from email.utils import parsedate_to_datetime
from lyric_lookup import SPECIAL, VERSION
from phase2_lyrics import resolve
from library_api import lang_code
from artist_identity import is_placeholder
from extract import _thumb,_SPEED,_AD

def agent():
    contact=os.getenv('XIBAO_CONTACT','')
    return 'XibaoMusic/1.1' + (' ( '+contact+' )' if re.fullmatch(r'https://[a-zA-Z0-9._/-]{3,150}', contact) else '')

class Temporary(Exception):pass
class Cooling(Temporary):
    """Provider is already cooling down. No HTTP request was attempted."""
    def __init__(self,site,delay):
        self.delay=max(1,math.ceil(delay))
        super().__init__(site+' 暂时限流')

def retry_seconds(value):
    value=value.strip()
    try:
        delay=int(value) if value.isdigit() else math.ceil(parsedate_to_datetime(value).timestamp()-time.time())
    except (TypeError,ValueError,OverflowError,OSError):delay=180
    return max(60,min(86400,delay))
class Paused(Exception):pass
class Invalid(Exception):pass
class NoRedirect(u.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None

def clean(s):
    return ' '.join(ud.normalize('NFKC',str(s or '')).casefold().split())

def people(s):
    return tuple(sorted(x.strip() for x in re.split(r'\s*(?:[,、;&；]|\bfeat\.?\s+)\s*',clean(s)) if x.strip()))

def safe(s):
    return isinstance(s,str) and 0<len(s)<=150 and not _AD.search(s) and not re.search(
        r'[/\\<>@]|://|(?:\d+\.){3}\d+|[\x00-\x1f\ufffd]|(?:token|password|secret|passkey)[=:]|(?:\.mp3|\.flac|\.m4a)$',s,re.I)

def special(s):
    return bool(VERSION.search(s) or SPECIAL.search(s) or _SPEED.search(s)
        or re.search(r'現場|演唱會|翻唱|nightcore|karaoke|rework|re-?mix|伴唱|radio edit|instrumental|demo版|抖音版|剪辑版|卡拉OK',s,re.I))

def eligible(m):
    if (m.get('kind')!='audio' or m.get('review') or m.get('form')!='单曲' or m.get('metadata_source')!='local'
            or not 45<=float(m.get('duration') or 0)<=900 or not safe(m.get('title')) or not safe(m.get('artist'))
            or not people(m['artist']) or is_placeholder(m['artist']) or lang_code(m.get('language',''))=='zxx'):return False
    if special(' '.join([m['title'],m['artist'],m.get('album') or ''])):return False
    return not set(m.get('tags') or ()) & {'现场','DJ','变速变调','混音','纯音乐','翻唱','伴奏','器乐'}

def compare(m,title,artist,album,seconds):
    if not safe(title) or not safe(artist) or (album and not safe(album)):return
    if clean(title)!=clean(m['title']) or people(artist)!=people(m['artist']) or special(title+' '+str(album or '')):return
    if type(seconds) not in (float,int) or not math.isfinite(seconds):return
    delta=abs(seconds-m['duration'])
    if delta>3:return
    exact=bool(album and clean(album)==clean(m.get('album')) and not is_placeholder(album)
               and not re.search(r'群星|合集|合辑|精选集|unknown|various artists|无专辑',album,re.I))
    return (not exact,round(delta,3))

def language(m,body):
    code=lang_code(m.get('language',''))
    has=lambda regex:len(re.findall(regex,body))>=6
    if code in ('zh','yue','cmn','中文','国语','普通话','粤语'):return has(r'[\u3400-\u9fff]') and not has(r'[\u3040-\u30ff\uac00-\ud7af]')
    if code=='ja':return has(r'[\u3040-\u30ff]')
    if code=='ko':return has(r'[\uac00-\ud7af]')
    if code=='en':return has('[a-zA-Z]') and not has(r'[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]')
    return False

def parse_text(m,record,unique=True):
    score=compare(m,record.get('trackName'),record.get('artistName'),record.get('albumName'),record.get('duration'))
    rid=record.get('id')
    if (not eligible(m) or not score or record.get('instrumental') is not False or type(rid)!=int or rid<1):return
    weak,delta=score
    for field in ('syncedLyrics','plainLyrics'):
        raw=record.get(field)
        if not isinstance(raw,str) or not raw.strip() or len(raw)>150000:continue
        rev=m['lyric_revision']
        result=resolve(m['title'],m['artist'],m['duration'],[dict(kind='lrc',raw=raw,
            version_id=rev,timeline_revision=rev)],album=m.get('album',''),version_id=rev,timeline_revision=rev)
        lines=result.get('lines',[])
        if result.get('status') not in ('synced','static') or not 4<=len(lines)<=2500:continue
        body=''.join(i['text'] for i in lines)
        if len(body)<18 or _AD.search(body) or re.search(r'[<>]|扫码|加群|公众号|微信号|仅供试听|暂无歌词|\ufffd',body):continue
        synced=result['status']=='synced'
        if synced:
            ts=[r['start_ms'] for r in lines]
            if (any(type(x)!=int for x in ts) or min(ts)<0 or max(ts)>=m['duration']*1000
                    or len(set(ts))<4 or max(ts)<m['duration']*450 or ts!=sorted(ts)):continue
        strong=(not weak and delta<=1.5 and unique and m.get('album_source')!='folder'
                and m.get('lyric_status')=='none' and language(m,body) and field==('syncedLyrics' if synced else 'plainLyrics'))
        if weak or delta>1.5:
            lines=[dict(text=i['text'],start_ms=None) for i in lines];synced=False
        return dict(status='synced' if synced else 'static',lines=lines,offset_ms=0,delta=delta,
                    provider='LRCLIB',record_id=rid,grade='exact' if strong else 'review')

class Fetch:
    def __init__(self,gate):
        self.gate=gate
        self.client=u.build_opener(u.ProxyHandler({}),NoRedirect())
        self.next={};self.cache=OrderedDict();self.bytes=0
        self.cooldown={}
    def blocked(self):
        # Called by the scheduler only when the network thread is idle.
        now=time.monotonic()
        sites={name for name,end in self.cooldown.items() if end>now}
        result=set()
        if 'LRCLIB' in sites:result.add('lyrics')
        if sites & {'网易云','网易云封面'} and sites & {'MusicBrainz','CAA'}:result.add('cover')
        return result
    def raw(self,site,url,image=False):
        key=(site,url)
        if key in self.cache:
            self.cache.move_to_end(key);return self.cache[key]
        if not url.startswith('https://'):raise Invalid()
        start=time.monotonic()
        if self.cooldown.get(site,0)>start:raise Cooling(site,self.cooldown[site]-start)
        time.sleep(max(0,self.next.get(site,0)-start))
        self.gate()
        self.next[site]=time.monotonic()+{'LRCLIB':1.6,'MusicBrainz':1.6,'网易云':2.2,'CAA':1.6}.get(site,1.25)
        limit=3500000 if image else 1800000
        for hop in range(5):
            req=u.Request(url,headers={'User-Agent':agent(),
                         'Accept':'image/jpeg,image/png,image/webp' if image else 'application/json','Accept-Encoding':'identity'})
            try:
                with self.client.open(req,timeout=7) as resp:
                    if image and resp.headers.get_content_type() not in ('image/jpeg','image/jpg','image/png','image/webp','application/octet-stream'):raise Invalid()
                    raw=resp.read(limit+1)
                break
            except urllib.error.HTTPError as e:
                if e.code in (301,302,303,307,308) and site=='CAA':
                    url=p.urljoin(url,e.headers.get('Location',''));dest=p.urlsplit(url)
                    if (dest.scheme!='https' or dest.username or dest.password or dest.port not in (None,443)
                        or not re.fullmatch(r'(?:coverartarchive\.org|(?:[a-z0-9-]+\.)*archive\.org)',dest.hostname or '')
                        or not re.search(r'/(?:download/|[0-9]+/items/|items/)?mbid-[a-f0-9-]{36}/(?:mbid-[a-f0-9-]+-\d{2,4}\.(?:jpg|png)|index\.json)$',dest.path,re.I)):raise Invalid()
                    self.gate();continue
                if e.code in (404,400):return b''
                if e.code in (403,429,503):
                    self.cooldown[site]=time.monotonic()+retry_seconds(e.headers.get('Retry-After',''))
                raise Temporary(site+' HTTP '+str(e.code)) from None
            except (OSError,TimeoutError):raise Temporary(site+' 连接失败') from None
        else:raise Invalid()
        if len(raw)>limit:raise Invalid()
        if image:
            raw=_thumb(raw)
            if not raw:raise Invalid()
        self.cache[key]=raw;self.bytes+=len(raw)
        while self.bytes>10*1024**2 or len(self.cache)>300:
            self.bytes-=len(self.cache.popitem(last=False)[1])
        return raw
    def obj(self,site,base,**kwargs):
        url=base+('?' + p.urlencode(kwargs) if kwargs else '')
        data=self.raw(site,url)
        if not data:return None
        try:return json.loads(data)
        except (ValueError,UnicodeError):
            # Never replay an invalid 200 response indefinitely from the cache.
            self.bytes-=len(self.cache.pop((site,url),b''))
            raise Temporary(site+' 响应异常')
    def lyrics(self,m):
        api='https://lrclib.net/api/'
        results=self.obj('LRCLIB',api+'v2/search',track_name=m['title'],artist_name=m['artist'])
        if not isinstance(results,list):raise Temporary('LRCLIB 查询异常')
        matches=[]
        for r in results[:45]:
            if (not isinstance(r,dict) or type(r.get('id'))!=int or r['id']<=0 or r.get('instrumental') is not False
                or not (r.get('hasPlainLyrics') or r.get('hasSyncedLyrics'))):continue
            score=compare(m,r.get('trackName'),r.get('artistName'),r.get('albumName'),r.get('duration'))
            if score:matches.append((score,not r.get('hasSyncedLyrics'),r['id']))
        if not matches:return
        matches.sort()
        unique=len({key for score,_,key in matches if not score[0] and score[1]<=1.5})==1
        for score,_,key in matches[:2]:
            record=self.obj('LRCLIB',api+'get/'+str(key))
            if not isinstance(record,dict) or record.get('id')!=key:continue
            data=parse_text(m,record,unique)
            if data:return data
    def netease(self,m):
        base='https://music.163.com/api/search/get'
        def search(text,kind,key):
            result=self.obj('网易云',base,s=text,type=kind,limit=12)
            if not isinstance(result,dict) or result.get('code')!=200:raise Temporary('网易云 目录暂不可用')
            return (result.get('result',{}).get(key) or [])[:12]
        rows=search(m['title']+' '+m['artist'],1,'songs')
        matches=[]
        for item in rows:
            album=item.get('album') or {}
            if type(album.get('id'))!=int or not safe(album.get('name')):continue
            artist=' & '.join(a['name'] for a in item['artists'])
            name=item.get('name')
            score=compare(m,name,artist,album['name'],(item.get('duration') or 0)/1000)
            if score:matches.append((score,album['id'],name,artist,album['name']))
        if not matches:return
        matches.sort()
        (weak,dt),aid,title,artist,album=matches[0]
        rows=search(album+' '+artist,10,'albums')
        image=next((a.get('picUrl') for a in rows if a.get('id')==aid and clean(a.get('name'))==clean(album)),None)
        if not image:
            rows=search(album,10,'albums')
            image=next((a.get('picUrl') for a in rows if a.get('id')==aid and clean(a.get('name'))==clean(album)),None)
        if not image:return
        dest=p.urlsplit(image)
        if (not re.fullmatch(r'p[0-9]{1,3}\.music\.126\.net',dest.hostname or '') or not
            re.fullmatch(r'/[A-Za-z0-9_=-]{5,120}/[0-9]{4,30}\.(?:jpg|jpeg|png)',dest.path,re.I)):return
        pic=self.raw('网易云封面','https://'+dest.hostname+dest.path+'?param=500y500',True)
        return self.art(m,'网易云音乐',str(aid),title,artist,album,pic,weak,dt,len({a[1] for a in matches if a[0][0]==weak})==1)
    def brainz(self,m):
        if 'https://' not in agent():return
        def term(v):return '"'+re.sub(r'([\\"])',r'\\\1',v)+'"'
        obj=self.obj('MusicBrainz','https://musicbrainz.org/ws/2/recording/',query='recording:'+term(m['title'])+' AND artist:'+term(m['artist']),fmt='json',limit=12)
        if not isinstance(obj,dict) or 'recordings' not in obj:raise Temporary('MusicBrainz 查询异常')
        matches=[]
        for r in obj['recordings'][:12]:
            if not r.get('length') or special(r.get('disambiguation','')):continue
            artist=' & '.join(x['name'] for x in r.get('artist-credit',[]))
            for a in (r.get('releases') or [])[:12]:
                if not re.fullmatch('[0-9a-f-]{36}',a.get('id','')) or not safe(a.get('title')):continue
                if a.get('status')!='Official':continue
                score=compare(m,r.get('title'),artist,a['title'],r['length']/1000)
                if score:matches.append((score,a['id'],r['title'],artist,a['title'],r.get('id')))
        matches.sort()
        for (weak,dt),key,title,artist,album,rid in matches[:2]:
            try:pic=self.raw('CAA','https://coverartarchive.org/release/'+key+'/front-500',True)
            except Invalid:continue
            if pic:return self.art(m,'Cover Art Archive',key,title,artist,album,pic,weak,dt,len({a[5] for a in matches if a[0][0]==weak})==1)
    def art(self,m,provider,aid,title,artist,album,pic,weak,dt,unique):
        if not pic:return
        strong=not weak and dt<=1.5 and unique and m.get('album_source')!='folder'
        return dict(grade='exact' if strong else 'review',provider=provider,record_id=aid,match_title=title,
                    match_artist=artist,match_album=album,pic=pic,
                    reason='专辑名称不同或缺失' if weak else '多版录音或时长、专辑待核对')
    def cover(self,m):
        errors=[];alternate=None
        cn=re.search('[\u3400-\u9fff]',m['title']+m['artist'])
        routes=((self.netease,'网易云','网易云封面'),(self.brainz,'MusicBrainz','CAA'))
        for source,search,image in (routes if cn else reversed(routes)):
            try:
                for site in (search,image):
                    left=self.cooldown.get(site,0)-time.monotonic()
                    if left>0:raise Cooling(site,left)
                data=source(m)
                if data and data['grade']=='exact':return data
                if data:alternate=data
            except Temporary as e:errors.append(e)
            except (Invalid,ValueError,TypeError,AttributeError,KeyError):continue
        if alternate:return alternate
        if errors:
            for error in errors:
                if not isinstance(error,Cooling):raise error
            raise min(errors,key=lambda e:e.delay)
