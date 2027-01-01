"""Restricted metadata transport. Fetch only JSON records, lyric text and front JPEG/PNG artwork."""
import os, re, json, time, math, unicodedata as ud, urllib.request as u, urllib.parse as p, urllib.error
from collections import OrderedDict
import threading
import listen_order
from email.utils import parsedate_to_datetime
from lyric_lookup import SPECIAL, VERSION
from phase2_lyrics import resolve
from library_api import lang_code
from artist_identity import is_placeholder,simplified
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
    return ' '.join(simplified(ud.normalize('NFKC',str(s or ''))).casefold().split())

def lookup_meta(m):
    """Search by the listener-facing name. All identity and revision fields stay local."""
    if 'title' in (m.get('locks') or ()) or not safe(m.get('title')):return m
    title=listen_order.display(m).get('title')
    return dict(m,title=title) if title and title!=m['title'] else m

def spelling(s):
    return clean(s).translate(str.maketrans({'’':"'",'‘':"'",'–':'-','—':'-'}))

def people(s):
    return tuple(sorted(x.strip() for x in re.split(r'\s*(?:[,、;&；]|\bfeat\.?\s+)\s*',spelling(s)) if x.strip()))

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
    if spelling(title)!=spelling(m['title']) or people(artist)!=people(m['artist']) or special(title+' '+str(album or '')):return
    if type(seconds) not in (float,int) or not math.isfinite(seconds):return
    delta=abs(seconds-m['duration'])
    if delta>3:return
    exact=bool(album and spelling(album)==spelling(m.get('album')) and not is_placeholder(album)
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

def script_fit(m,body):
    """Unknown language is not a conflict. Never infer a spoken dialect from Han text."""
    code=lang_code(m.get('language',''))
    if code not in ('','und','unknown','未知','不详','未知语种'):
        return language(m,body)
    hints=m['title']+' '+m['artist']
    def has(pattern,text,n=1):return len(re.findall(pattern,text))>=n
    han=r'[\u3400-\u9fff]'
    kana=r'[\u3040-\u30ff]'
    hangul=r'[\uac00-\ud7af]'
    if has(kana,hints):return has(kana,body,10) and not has(hangul,body,5)
    if has(hangul,hints):return has(hangul,body,10) and not has(kana,body,5)
    if has(han,m['title']):
        return has(han,body,18) and not has(kana,body,4) and not has(hangul,body,4)
    if has('[a-zA-Z]',m['title'],3):
        return has('[a-zA-Z]',body,30) and not has(han+'|'+kana+'|'+hangul,body,6)
    return False

def combine_sources(a,b):
    """Two text sources may corroborate a recording with missing album metadata."""
    if not a:return b
    if not b:return a
    if b['grade']=='exact':return b
    if a['grade']=='exact':return a
    def rank(doc):
        return (doc['status']=='synced',doc.get('album_match',False),doc.get('unique',False),-doc['delta'])
    best=max([a,b],key=rank)
    if (a['provider']==b['provider'] or any(not s.get('corroborate') for s in (a,b))):return best
    def core(s):
        return re.sub(r'[\W_]+','',simplified(s).casefold())
    def points(doc):
        return [(core(i['text']),i['start_ms']) for i in doc['lines'] if len(core(i['text']))>=4]
    left,right=points(a),points(b)
    if len(left)<8 or len(right)<8:return best
    # Match independent lines only, not a single repeated hook or a shared credit.
    agree=set()
    for text,t in left:
        if any(text==other and abs(t-u)<=800 for other,u in right):agree.add(text)
    if len(agree)<max(8,.65*max(len({e[0] for e in r}) for r in (left,right))):return best
    return dict(best,grade='exact',match_note='两处来源的署名、曲名、时长与逐句时间一致',
                peers=[a['provider'],b['provider']])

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
        script=script_fit(m,body)
        sound=field==('syncedLyrics' if synced else 'plainLyrics')
        album=not weak and m.get('album_source')!='folder'
        # Static text also requires an unambiguous matching release. A real conflict
        # with a local sidecar is adjudicated on the main DB thread, never here.
        strong=(album and delta<=1.5 and unique and script and sound
                and m.get('lyric_status') in ('none','review'))
        # Multiple catalog IDs for a single recording are common on reissues.
        # No single ambiguous source can publish. Two independent matching
        # timelines may corroborate it; never weaken the identity gate.
        support=bool(synced and sound and script and delta<=1 and not strong)
        why=('歌词文字与语种或标题不一致' if not script else '时长相差超过 1.5 秒' if delta>1.5 else
             '有多个录音版本' if not unique else '缺少一致的专辑信息' if not album else
             '歌词时间格式待核对' if not sound else '歌名、完整署名、专辑和时长一致')
        if delta>1.5 or (not album and not support):
            lines=[dict(text=i['text'],start_ms=None) for i in lines];synced=False
        # A small length difference in an otherwise unique, same-release
        # match can justify the text, never the timing.
        if (album and 1.5<delta<=2.5 and unique and sound and script
                and m.get('lyric_status')=='none' and len(lines)>=8):
            strong=True
            why='同专辑唯一匹配，时长差异仅采用静态文本'
        return dict(status='synced' if synced else 'static',lines=lines,offset_ms=0,delta=delta,
                    unique=bool(unique),album_match=album,corroborate=support,match_note=why,
                    provider='LRCLIB',record_id=rid,grade='exact' if strong else 'review')

class Fetch:
    def __init__(self,gate):
        self.gate=gate
        self.client=u.build_opener(u.ProxyHandler({}),NoRedirect())
        self.next={};self.cache=OrderedDict();self.bytes=0
        self.cooldown={}
        self.guard=threading.RLock()
        self.lanes={}
        self.failures={}
        from china_catalog import LYRIC_SITES,COVER_SITES
        self.lyric_sites=tuple(LYRIC_SITES)
        self.cover_sites=tuple(COVER_SITES)
    def blocked(self):
        now=time.monotonic()
        with self.guard:sites={name for name,end in self.cooldown.items() if end>now}
        result=set()
        if all(s in sites for s in ('LRCLIB','网易云',*self.lyric_sites)):result.add('lyrics')
        if (sites & {'网易云','网易云封面'} and sites & {'MusicBrainz','CAA'}
                and all(s in sites or s+'封面' in sites for s in self.cover_sites)):result.add('cover')
        return result
    def raw(self,site,url,image=False):
        # Only distinct providers may overlap. One shared quota, cache and
        # cooldown per provider, even if both network slots select it.
        with self.guard:lane=self.lanes.setdefault(site,threading.Lock())
        with lane:
            try:
                data=self._read(site,url,image)
                self.failures[site]=0
                return data
            except Cooling:raise
            except Temporary:
                with self.guard:
                    n=self.failures.get(site,0)+1
                    self.failures[site]=n
                    if n>=3:self.cooldown[site]=max(self.cooldown.get(site,0),time.monotonic()+min(1800,60*2**min(5,n-3)))
                raise
    def _read(self,site,url,image):
        key=(site,url)
        with self.guard:
            if key in self.cache:
                self.cache.move_to_end(key);return self.cache[key]
        if not url.startswith('https://'):raise Invalid()
        start=time.monotonic()
        if self.cooldown.get(site,0)>start:raise Cooling(site,self.cooldown[site]-start)
        time.sleep(max(0,self.next.get(site,0)-start))
        self.gate()
        self.next[site]=time.monotonic()+{'LRCLIB':1.15,'MusicBrainz':1.6,'网易云':1.35,'CAA':1.6}.get(site,1.25)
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
                    with self.guard:self.cooldown[site]=time.monotonic()+retry_seconds(e.headers.get('Retry-After',''))
                raise Temporary(site+' HTTP '+str(e.code)) from None
            except (OSError,TimeoutError):raise Temporary(site+' 连接失败') from None
        else:raise Invalid()
        if len(raw)>limit:raise Invalid()
        if image:
            raw=_thumb(raw)
            if not raw:raise Invalid()
        with self.guard:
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
            with self.guard:self.bytes-=len(self.cache.pop((site,url),b''))
            raise Temporary(site+' 响应异常')
    def _available_first(self,routes,site_index=0):
        # Prefer a source ready now rather than making both slots sleep on
        # the same site. Stable sort preserves the normal provider order.
        now=time.monotonic()
        with self.guard:
            def busy(route):
                site=route[site_index]
                lane=self.lanes.get(site)
                return bool(lane and lane.locked()) or self.next.get(site,0)>now+.1
            return sorted(routes,key=busy)
    def lyrics(self,m):
        import china_catalog
        from domestic_lyrics import netease
        if not eligible(m) or 'lyrics' in (m.get('locks') or ()):return
        m=lookup_meta(m)
        cn=re.search('[\u3400-\u9fff]',m['title']+m['artist'])
        sources=[('网易云',lambda:netease(self,m))]
        sources.extend((site,lambda s=site:china_catalog.lyrics(self,m,s)) for site in self.lyric_sites)
        sources.insert(len(sources) if cn else 0,('LRCLIB',lambda:self.lrclib(m)))
        found=None;errors=[];evidence=[]
        for site,query in self._available_first(sources):
            try:
                left=self.cooldown.get(site,0)-time.monotonic()
                if left>0:raise Cooling(site,left)
                result=query()
                if not result:continue
                if result['grade']=='exact':return result
                for prev in evidence:
                    match=combine_sources(prev,result)
                    if match['grade']=='exact':return match
                evidence.append(result)
                found=combine_sources(found,result)
            except Temporary as e:errors.append(e)
            except (Invalid,ValueError,TypeError,AttributeError,KeyError):continue
        if found:return found
        if errors:
            for error in errors:
                if not isinstance(error,Cooling):raise error
            raise min(errors,key=lambda e:e.delay)

    def lrclib(self,m):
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
        pool={key for score,_,key in matches if not score[0] and score[1]<=1.5}
        if not pool:pool={key for score,_,key in matches if score[1]<=1}
        if not pool and len(matches)==1 and matches[0][0][0] is False and matches[0][0][1]<=2.5:
            pool={matches[0][2]}
        matches.sort(key=lambda item:(item[2] not in pool,item))
        for score,_,key in matches[:2]:
            record=self.obj('LRCLIB',api+'get/'+str(key))
            if not isinstance(record,dict) or record.get('id')!=key:continue
            data=parse_text(m,record,pool=={key})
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
        import china_catalog
        if 'cover' in (m.get('locks') or ()):return
        if 'kind' in m and not eligible(m):return
        m=lookup_meta(m)
        errors=[];alternate=None
        routes=[(self.netease,'网易云','网易云封面')]
        routes.extend((lambda meta,s=site:china_catalog.cover(self,meta,s),site,site+'封面')
                      for site in self.cover_sites)
        # MusicBrainz is a last resort. An unavailable fallback does not
        # discard a domestic candidate or delay other valid local matches.
        for source,search,image in self._available_first(routes,1)+[(self.brainz,'MusicBrainz','CAA')]:
            try:
                for site in (search,image):
                    left=self.cooldown.get(site,0)-time.monotonic()
                    if left>0:raise Cooling(site,left)
                data=source(m)
                if data and data['grade']=='exact':return data
                if data and not alternate:alternate=data
            except Temporary as e:errors.append(e)
            except (Invalid,ValueError,TypeError,AttributeError,KeyError):continue
        if alternate:return alternate
        if errors:
            for error in errors:
                if not isinstance(error,Cooling):raise error
            raise min(errors,key=lambda e:e.delay)
