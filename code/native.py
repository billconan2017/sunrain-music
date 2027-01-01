# SPDX-License-Identifier: GPL-3.0-only
"""Android 0.5.x and 0.6.x adapter for the isolated LAN library.

Call from the host-checked app only, with access logging disabled. The Android
app puts short-lived opaque credentials in /rest/ query strings. These are
not Navidrome credentials. The original mode remains entirely read-only. The
Studio adapter can change private favorites and submit reports in a test DB.
It cannot write public tags, approve submissions or change the media.
"""
import asyncio
from array import array
from collections import OrderedDict
from contextlib import closing
import random
from types import SimpleNamespace
import ipaddress
import json
import math
import re
import secrets
import time
import unicodedata
from bisect import bisect_right
from opencc import OpenCC
from artist_identity import artist_label, for_listener, simplified
import listen_order

_TRADITIONAL = OpenCC('s2t')
_TTL = 6*3600
_VIDEO_PREFIX = '56696430'  # Android expects exactly 32 hexadecimal digits.
_ID = re.compile('[0-9a-f]{24}')
_TOKEN = re.compile('[0-9a-f]{64}')
_HEADERS = {'Cache-Control':'private, no-store', 'Referrer-Policy':'no-referrer',
            'X-Content-Type-Options':'nosniff'}
_FIRST = (0xb0a1,0xb0c5,0xb2c1,0xb4ee,0xb6ea,0xb7a2,0xb8c1,0xb9fe,0xbbf7,
          0xbfa6,0xc0ac,0xc2e8,0xc4c3,0xc5b6,0xc5be,0xc6da,0xc8bb,0xc8f6,
          0xcbfa,0xcdda,0xcef4,0xd1b9,0xd4d1)


def _initial(name):
    # Same GB2312 first-level ordering as service/song_browser.py.
    c = unicodedata.normalize('NFKD',name or '#')[0].upper()
    if len(c)==1 and 'A'<=c<='Z':
        return c
    try:
        n=int.from_bytes(c.encode('gb2312'),'big')
    except UnicodeError:
        return '#'
    return 'ABCDEFGHJKLMNOPQRSTWXYZ'[bisect_right(_FIRST,n)-1] if 0xb0a1<=n<=0xd7f9 else '#'


def _norm(text):
    return ' '.join(unicodedata.normalize('NFKC',text).lower().split())


def _local(addr):
    try:
        ip=ipaddress.ip_address(addr)
    except ValueError:
        return False
    ip = getattr(ip, 'ipv4_mapped', None) or ip
    if ip.is_loopback:
        return True
    if ip.version == 6:
        return int(ip) >> 121 == 0x7e
    a,b,*_ = ip.packed
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


class _Sessions:
    """Independently issued REST and web handles with a shared lifetime."""
    def __init__(self):
        self.alive={}

    def issue(self,user,addr):
        now=time.monotonic()
        for token, row in list(self.alive.items()):
            if now>=row[0]:
                self.alive.pop(token,None)
        while len(self.alive)>=48:
            self.alive.pop(next(iter(self.alive)))
        salt,rest,bearer=secrets.token_hex(16),secrets.token_hex(32),secrets.token_hex(32)
        self.alive[rest]=(now+_TTL,user,addr,salt,bearer)
        return dict(username=user,subsonicSalt=salt,subsonicToken=rest,token=bearer)

    def lookup(self,req,rest):
        row=None
        if rest:
            token=req.query.get('t','')
            if _TOKEN.fullmatch(token):
                found=self.alive.get(token)
                if found and req.query.get('u')==found[1] and req.query.get('s')==found[3]:
                    row=found
        else:
            auth=req.headers.get('X-ND-Authorization','')
            if auth.startswith('Bearer ') and _TOKEN.fullmatch(auth[7:]):
                for token,found in self.alive.items():
                    if secrets.compare_digest(auth[7:],found[4]):
                        row=found
                        break
        if not row or row[2]!=req.remote:
            return None
        def valid():
            return time.monotonic()<row[0] and self.alive.get(token) is row
        return (row[1],valid) if valid() else None


def _item(row,studio=False):
    meta=json.loads(row['meta'])
    if studio:
        meta=listen_order.display(for_listener(meta))
    if (meta.get('review') is not False or meta.get('kind')!=row['tab']
            or meta.get('id')!=row['id'] or not _ID.fullmatch(row['id'])):
        return None
    if row['tab']=='video':
        video_id=_VIDEO_PREFIX+row['id']
        cover='mf-'+video_id if row['cover_key'] else ''
        return dict(id=video_id,title=meta['title'],artist=meta['artist'],size=row['size'],
                    hasCoverArt=bool(cover),sunrainCoverArt=cover,coverArt=cover)
    cover='mf-'+row['id'] if row['cover_key'] else ''
    genre=meta.get('genre','')
    if studio:
        from library_api import genre_is_suspect
        if genre_is_suspect(genre or '',meta):
            genre=''
    return dict(id=row['id'],title=meta['title'],artist=meta['artist'],album=meta.get('album',''),
                suffix=meta.get('format',''),duration=math.ceil(meta.get('duration',0)),
                genre=genre,size=row['size'],starred=False,
                **({'bitRate':meta['bitrate_kbps'],'bitrateEstimated':meta.get('bitrate_estimated',False)}
                   if studio and meta.get('bitrate_kbps') else {}),
                composer=meta.get('composer',''),albumArtist=meta.get('albumArtist',''),
                hasCoverArt=bool(cover),sunrainCoverArt=cover,coverArt=cover)


_BASE = """SELECT t.id,t.tab,t.meta,t.cover_key,f.size FROM tracks t
           JOIN files f ON f.id=t.id AND f.stage=1 AND f.kind=t.tab
           WHERE t.tab=?"""
_ORDER = " ORDER BY json_extract(t.meta,'$.title') COLLATE NOCASE,t.id"
_GENRE = "coalesce(nullif(json_extract(t.meta,'$.genre'),''),t.form)"
_STUDIO_GENRE = "coalesce(nullif(studio_genre(t.meta),''),t.form)"
_INDEX_GENRE = "coalesce(nullif(s.genre,''),t.form)"


def _projected(db):
    # The original, read-only snapshots predate these index tables.
    return db.execute("""SELECT count(*) FROM sqlite_master
        WHERE type='table' AND name IN ('xb_song','xb_credits')""").fetchone()[0] == 2


def _song_matches(db,query):
    """Search only listener titles and credits on the compact AV index."""
    term=_norm(query)
    simple=simplified(term)
    titles=tuple(dict.fromkeys((term,simple,_TRADITIONAL.convert(simple))))
    credit=_norm(artist_label(term))
    # Normalize the query once. SQLite can search Han text directly and fold
    # ASCII in C. Only punctuation, whitespace and other scripts need NFKC.
    if re.fullmatch(r'[0-9\u3400-\u9fff]+',term):
        title,artist='s.title','s.artist'
    elif re.fullmatch(r'[a-z0-9\u3400-\u9fff]+',term):
        title,artist='lower(s.title)','lower(s.artist)'
    else:
        db.create_function('xb_audio_norm',1,lambda text:_norm(text or ''),deterministic=True)
        title,artist='xb_audio_norm(s.title)','xb_audio_norm(s.artist)'
    clauses=[f'instr({title},?)>0' for _ in titles]
    args=list(titles)
    if credit:
        clauses.append(f'instr({artist},?)>0')
        args.append(credit)

    def rank(text):
        shown=_norm(listen_order.display_title(text) or '')
        if shown in titles:return 0
        return 1 if any(t in shown for t in titles) else 2
    db.create_function('xb_audio_rank',1,rank,deterministic=True)
    index=''
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='xb_av_identity'").fetchone():
        index=' INDEXED BY xb_av_identity'
    # Keep the tie-breaker on the index too. Resolve actual IDs only for the
    # requested batches, in this same read transaction.
    sql="SELECT s.rowid FROM xb_song s"+index+" WHERE s.tab='audio' AND ("+' OR '.join(clauses)+')'
    return db.execute(sql+' ORDER BY xb_audio_rank(s.title),s.title COLLATE NOCASE,s.rowid',args)


def _iter_rows(db,tab,start,count,query='',artist='',genre='',random=False,match=None,
               studio=False,favorite_user=None,mv_lang=""):
    indexed = studio and _projected(db)
    filters,params='',[]
    if artist:
        member_table='xb_artist_members' if indexed and db.execute("SELECT 1 FROM sqlite_master WHERE name='xb_artist_members'").fetchone() else 'artists'
        filters+=f' AND EXISTS (SELECT 1 FROM {member_table} a WHERE a.id=t.id AND a.name=?)'
        params.append(artist_label(artist) if member_table=='xb_artist_members' else artist)
    if genre:
        expr = _INDEX_GENRE if indexed else (_STUDIO_GENRE if studio else _GENRE)
        filters+=' AND '+expr+'=?'
        params.append(genre)
    if indexed and tab=='audio' and query!='""' and _norm(query) and not (random or match or favorite_user is not None):
        ordered=_song_matches(db,query)
        yield from _ordered_items(db,tab,ordered,start,count,filters,params)
        return
    sql,args=_BASE,[tab]
    if indexed:
        sql="""SELECT t.id,t.tab,t.meta,t.cover_key,f.size FROM xb_song s
            JOIN tracks t ON t.id=s.id AND t.tab=s.tab
            JOIN files f ON f.id=t.id AND f.stage=1 AND f.kind=t.tab
            WHERE s.tab=?"""
    if query and query!='""':
        if indexed:
            sql+=' AND (instr(t.search,?)>0 OR instr(lower(s.artist),?)>0)'
            args.extend((_norm(query),artist_label(_norm(query))))
        else:
            sql+=' AND instr(t.search,?)>0'
            args.append(_norm(query))
    sql+=filters
    args.extend(params)
    if favorite_user is not None:
        sql+=' AND EXISTS (SELECT 1 FROM favorites fav WHERE fav.user=? AND fav.id=t.id)'
        args.append(favorite_user)
    if match:
        # Same complete credits/title only. No heuristic edition stripping.
        sql+=(" AND s.title=? AND s.artist=?" if indexed else
              " AND json_extract(t.meta,'$.title')=? AND json_extract(t.meta,'$.artist')=?")
        args.extend((match['title'],artist_label(match['artist']) if indexed else match['artist']))
    order = ' ORDER BY s.title COLLATE NOCASE,s.id' if indexed else _ORDER
    if indexed and tab=='video' and not random:
        import mv_sections
        mv_sections.install(db)
        if mv_lang:
            sql+=' AND mv_lang(s.id)=?'
            args.append(mv_lang)
        order=' ORDER BY mv_sort(s.id),s.artist COLLATE NOCASE,s.rowid'
    sql+=(' ORDER BY random()' if random else order)+' LIMIT ? OFFSET ?'
    for row in db.execute(sql,(*args,count,start)):
        item=_item(row,studio)
        if item:
            yield item


def _rows(*args, **kwargs):
    return list(_iter_rows(*args, **kwargs))


def _projected_batch(db,tab,keys,filters='',params=()):
    """Resolve a bounded set of projection rowids in the caller's read snapshot."""
    sql="""SELECT s.rowid AS pos,t.id,t.tab,t.meta,t.cover_key,f.size
           FROM xb_song s NOT INDEXED
           CROSS JOIN tracks t ON t.id=s.id AND t.tab=s.tab
           CROSS JOIN files f ON f.id=t.id AND f.stage=1 AND f.kind=t.tab
           WHERE s.tab=? AND s.rowid IN ("""+','.join('?' for _ in keys)+')'
    found={r['pos']:r for r in db.execute(sql+filters,(tab,*keys,*params))}
    # SQLite returns rowid order. Restore the requested order before LIMIT.
    return [found[k] for k in keys if k in found]


def _song_page(db,start,count,query='',artist='',genre='',studio=False):
    if not studio or query not in ('','""') or artist or genre or not _projected(db):
        return _rows(db,'audio',start,count,query,artist,genre,studio=studio)
    keys=listen_order.home_positions(db,start,count)
    if not keys:return []
    return [item for row in _projected_batch(db,'audio',keys) if (item:=_item(row,True))]


def _random_songs(db,count,studio):
    """Sample without replacement, with a single read snapshot for all probes."""
    if not studio or not _projected(db):
        return _rows(db,'audio',0,count,random=True,studio=studio)
    # Separate extrema can each use a single B-tree seek. Don't join every
    # song to tracks/files and sort the whole library to play a few songs.
    lo,hi=db.execute("""SELECT (SELECT min(rowid) FROM xb_song),
                              (SELECT max(rowid) FROM xb_song)""").fetchone()
    if lo is None:return []
    rows=[]
    span=hi-lo+1
    picks=random.sample(range(lo,hi+1),min(span,3*count+16)) if span<2**63 else []
    offset=0
    while len(rows)<count and offset<len(picks):
        batch=picks[offset:offset+count-len(rows)+4]
        rows.extend(_projected_batch(db,'audio',batch))
        offset+=len(batch)
    if len(rows)<count and len(picks)<span:
        # Very sparse rowids or mostly non-audio. Walk just the covering tab
        # index, keeping eight bytes per remaining candidate, never full docs.
        tried=set(picks)
        pool=array('q',(k for k, in db.execute(
            "SELECT rowid FROM xb_song WHERE tab='audio'") if k not in tried))
        while pool and len(rows)<count:
            batch=[]
            for _ in range(min(len(pool),max(16,count-len(rows)))):
                i=random.randrange(len(pool))
                batch.append(pool[i])
                pool[i]=pool[-1]
                pool.pop()
            rows.extend(_projected_batch(db,'audio',batch))
    return [item for row in rows[:count] if (item:=_item(row,True))]


def _video_page(db,start,count,lang):
    """Order the narrow projection first, opening track docs only in batches."""
    import mv_sections
    mv_sections.install(db)
    sql="SELECT s.rowid FROM xb_song s WHERE s.tab='video'"
    if lang:sql+=' AND mv_lang(s.id)=?'
    sql+=' ORDER BY mv_sort(s.id),s.artist COLLATE NOCASE,s.rowid'
    ordered=db.execute(sql,(lang,) if lang else ())
    return list(_ordered_items(db,'video',ordered,start,count))


def _ordered_items(db,tab,ordered,start,count,filters='',params=()):
    """Filter carriers before paging and validate metadata after paging."""
    while keys:=[r[0] for r in ordered.fetchmany(max(48,count))]:
        for row in _projected_batch(db,tab,keys,filters,params):
            if start:
                start-=1
                continue
            item=_item(row,True)
            if item:yield item
            count-=1
            if not count:return


def _directory(db,query,initial,start,count,kind,sort):
    """Share the indexed web directory; only explicit native options reach this query."""
    from fast_api import artist_tier,groups
    from aiohttp import web
    if kind not in ('solo','band','ensemble','all') or sort not in ('name','popular','count'):
        raise web.HTTPBadRequest()
    if initial and not re.fullmatch('[A-Z#]',initial):
        raise web.HTTPBadRequest()
    if not query and not initial and kind!='all':
        # The native response has no tab totals. Use the same covering
        # xb_browse_artist index and ranking, without a second DISTINCT scan.
        order='count DESC,name'
        if sort in ('popular','name'):
            db.create_function('xb_known',1,artist_tier,deterministic=True)
            order='xb_known(name) DESC,count DESC,name COLLATE NOCASE,name'
            if sort=='name':order="initial='#',initial,"+order
        rows=db.execute("""SELECT name,abbr AS initial,artist_type,count(*) AS count,
                           min(CASE WHEN cover THEN id END) AS cover_id
                           FROM xb_artist_members WHERE tab='audio' AND artist_type=?
                           GROUP BY name ORDER BY """+order+' LIMIT ? OFFSET ?',(kind,count,start))
    else:
        q=SimpleNamespace(tab='audio',mv_lang='',q=_norm(query),initial=initial,artist='',album='',
                          year_filter=False,id='',work='',favorite=False,filters={},limit=count,start=start,
                          order='asc' if sort=='name' else 'desc',sort=sort)
        rows=groups(db,q,'','artists',kind)['artists']
    return [dict(id=r['name'],name=r['name'],initial=r['initial'],artist_type=r['artist_type'],
                 count=r['count'],coverArt='mf-'+r['cover_id'] if r['cover_id'] else '')
            for r in rows]


def _artists(db,query,initial,start,count,studio=False):
    if studio:
        from library_api import artist_visible
    sql="""SELECT a.name,count(*) AS n,min(CASE WHEN t.cover_key IS NOT NULL THEN a.id END) AS cover
           FROM artists a JOIN tracks t ON a.id=t.id AND t.tab='audio'
           JOIN files f ON f.id=t.id AND f.stage=1 AND f.kind='audio'
           WHERE json_extract(t.meta,'$.review')=0
           GROUP BY a.name ORDER BY a.name COLLATE NOCASE, a.name"""
    args=()
    ranked = studio and _projected(db) and db.execute("SELECT 1 FROM sqlite_master WHERE name='xb_artist_members'").fetchone()
    if ranked:
        sql="""SELECT a.name,count(*) AS n,min(CASE WHEN a.cover THEN a.id END) AS cover,
                  min(CASE a.artist_type WHEN 'solo' THEN 0 WHEN 'band' THEN 1 ELSE 2 END) AS rank_group
               FROM xb_artist_members a WHERE a.tab='audio'"""
        if initial:
            sql+=' AND a.abbr=?'
            args=(initial,)
        sql+=' GROUP BY a.name ORDER BY rank_group,n DESC,a.name COLLATE NOCASE,a.name'
    elif studio and _projected(db):
        sql="""SELECT a.name,count(*) AS n,min(CASE WHEN s.cover THEN a.id END) AS cover
               FROM xb_credits a JOIN xb_song s ON a.id=s.id AND s.tab='audio'
               JOIN files f ON f.id=s.id AND f.stage=1 AND f.kind='audio'"""
        if initial:
            sql+=' WHERE a.abbr=?'
            args=(initial,)
        sql+=' GROUP BY a.name ORDER BY a.name COLLATE NOCASE, a.name'
    term=artist_label(_norm(query)) if ranked else _norm(query)
    rows=[]
    for r in db.execute(sql,args):
        if studio and not ranked and not artist_visible(r['name']):
            continue
        if not r['name'] or (term and term not in _norm(r['name'])):
            continue
        letter=_initial(r['name'])
        if initial and initial!=letter:
            continue
        if start>0:
            start-=1
            continue
        rows.append(dict(id=r['name'],name=r['name'],initial=letter,count=r['n'],
                         coverArt='mf-'+r['cover'] if r['cover'] else ''))
        if len(rows)==count:
            break
    return rows


def _genres(db,studio=False):
    sql=f"""SELECT {_STUDIO_GENRE if studio else _GENRE} AS label,count(*) AS n FROM tracks t JOIN files f
            ON f.id=t.id AND f.stage=1 AND f.kind='audio'
            WHERE t.tab='audio' AND json_extract(t.meta,'$.review')=0
            GROUP BY label ORDER BY n DESC,label LIMIT 500"""
    if studio and _projected(db):
        sql=f"""SELECT {_INDEX_GENRE} AS label,count(*) AS n FROM xb_song s
                JOIN tracks t ON t.id=s.id AND t.tab=s.tab
                JOIN files f ON f.id=s.id AND f.stage=1 AND f.kind='audio'
                WHERE s.tab='audio' GROUP BY label ORDER BY n DESC,label LIMIT 500"""
    return [dict(id=r['label'],name=r['label'],count=r['n']) for r in db.execute(sql) if r['label']]


def _structured(db,item):
    row=db.execute("""SELECT l.doc,t.lyric_status FROM lyrics l JOIN tracks t ON t.id=l.id
                      WHERE t.tab='audio' AND t.id=? AND t.lyric_status IN ('synced','static')""",
                   (item['id'],)).fetchone()
    if not row or not row['doc'] or len(row['doc'])>900000:
        return []
    doc=json.loads(row['doc'])
    lines=doc.get('lines')
    if (doc.get('status')!=row['lyric_status'] or not isinstance(lines,list) or not 0<len(lines)<=10000):
        return []
    synced=doc['status']=='synced'
    values=[]
    previous=-1
    for line in lines:
        if not isinstance(line,dict) or not isinstance(line.get('text'),str):
            return []
        part=dict(value=line['text'])
        if synced:
            at=line.get('start_ms')
            if type(at)!=int or not previous<=at<1000*item['duration'] or at<0:
                return []
            previous=part['start']=at
        values.append(part)
    return [dict(displayTitle=item['title'],displayArtist=item['artist'],synced=synced,
                 lang=doc.get('lang','und'),offset=0,line=values)]



def attach(app,db,verify,send_stream,roles=None,writer=None):
    """Mount the exact Android endpoints. The parent handles Host/origin checks."""
    from aiohttp import web
    # Only this lab's read-only connection (or the synthetic test fixture).
    main=db.execute('PRAGMA database_list').fetchone()[2]
    if (not db.execute('PRAGMA query_only').fetchone()[0]
            or main not in ('','/data/full.sqlite') or not callable(verify) or not callable(send_stream)):
        raise RuntimeError('A read-only lab with authenticated streaming is required')
    editable=writer is not None
    if editable:
        if (not callable(roles) or writer.execute('PRAGMA database_list').fetchone()[2]!=main
                or writer.execute('PRAGMA query_only').fetchone()[0]):
            raise RuntimeError('Studio requires separate authorized snapshot connections')
        _st = dict(writer.execute("SELECT k,v FROM state WHERE k IN ('purpose','paused')"))
        if _st.get('purpose') not in ('isolated-listen-065', 'music-library'):
            raise RuntimeError('Studio requires an independent catalog snapshot')
        from library_api import genre_is_suspect
        def trusted(raw):
            meta=json.loads(raw)
            tag=(meta.get('genre') or '').strip()
            return '' if genre_is_suspect(tag,meta) else tag
        db.create_function('studio_genre',1,trusted,deterministic=True)
        if _projected(writer):
            writer.execute("""CREATE INDEX IF NOT EXISTS xb_native_title
                              ON xb_song(tab,title COLLATE NOCASE,id)""")
    directory_enabled=bool(editable and _projected(db) and db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='xb_artist_members' AND type='table'").fetchone())
    def read_directory(fn,args,kwargs):
        # The production handle is shared with playback. Keep expensive grouping
        # off its event loop and never cross a thread with an SQLite connection.
        from libdb import connect
        with closing(connect(True)) as reader:
            reader.execute('BEGIN')
            return fn(reader,*args,**kwargs)
    async def run_read(valid,fn,*args,**kwargs):
        if main:
            data=await asyncio.to_thread(read_directory,fn,args,kwargs)
        else:
            data=fn(db,*args,**kwargs)
        if not valid():raise web.HTTPUnauthorized()
        return data
    # Only public, unsearched directory windows can enter this app-local
    # cache. A new writer commit (including review changes) invalidates them.
    windows=OrderedDict()
    locks=[asyncio.Lock() for _ in range(16)]
    def revision():
        return writer.total_changes,db.execute('PRAGMA data_version').fetchone()[0]
    async def public_window(valid,fn,*args):
        from browse_cache import MAX_PAGE,encode
        key=(fn,*args)
        async with locks[hash(key)%len(locks)]:
            if not valid():raise web.HTTPUnauthorized()
            rev=revision()
            hit=windows.get(key)
            if hit and hit[0]==rev and hit[1]>time.monotonic():
                windows.move_to_end(key)
                return hit[2]
            rows=await run_read(valid,fn,*args)
            if rev==revision() and len(encode(rows))<=MAX_PAGE:
                windows[key]=(rev,time.monotonic()+12,rows)
                windows.move_to_end(key)
                if len(windows)>32:windows.popitem(last=False)
            return rows
    sessions=_Sessions()
    authz={}

    def response(data):
        return web.json_response(data,headers=_HEADERS)

    def allow(req):
        if not _local(req.remote):
            raise web.HTTPForbidden()

    def auth(req,rest=False):
        allow(req)
        mapping,keys=(req.query,('u','s','t')) if rest else (req.headers,('X-ND-Authorization',))
        if any(len(mapping.getall(k,()))!=1 for k in keys):
            raise web.HTTPUnauthorized()
        found=sessions.lookup(req,rest)
        if not found:
            raise web.HTTPUnauthorized()
        if roles is None:return found
        user,check=found
        key=req.query.get('t') if rest else req.headers.get('X-ND-Authorization','')[7:]
        snapshot=authz.get(key)
        def valid():return snapshot is not None and roles(user)==snapshot and check()
        if not valid():raise web.HTTPUnauthorized()
        return user,valid

    async def login(req):
        allow(req)
        if req.content_type!='application/json':
            raise web.HTTPUnsupportedMediaType()
        try:
            data=await req.json()
        except (UnicodeError,ValueError,RecursionError,LookupError):
            raise web.HTTPBadRequest()
        if not isinstance(data,dict):
            raise web.HTTPBadRequest()
        user,pw=data.get('username'),data.get('password')
        if any(not isinstance(s,str) or not 1<=len(s)<=160 or re.search('[\ud800-\udfff]',s)
               for s in (user,pw)):
            raise web.HTTPUnauthorized()
        if await verify(req,user,pw) is not True:
            raise web.HTTPUnauthorized()
        issued=sessions.issue(user,req.remote)
        if directory_enabled:issued['directoryFilters']=1
        if roles is not None:
            current=set(sessions.alive) | {entry[4] for entry in sessions.alive.values()}
            for key in set(authz)-current:authz.pop(key,None)
            for key in ('token','subsonicToken'):authz[issued[key]]=roles(user)
        return response(issued)

    def value(req,key,default='',limit=220):
        entries=req.query.getall(key,())
        if len(entries)>1 or (entries and (len(entries[0])>limit or '\0' in entries[0])):
            raise web.HTTPBadRequest()
        return entries[0] if entries else default

    def number(req,key,default,low=0,high=10000000):
        data=value(req,key,str(default),8)
        if not re.fullmatch('[0-9]+',data) or not low<=int(data)<=high:
            raise web.HTTPBadRequest()
        return int(data)

    def page(req):
        start=number(req,'_start',0)
        stop=number(req,'_end',start+60,start+1,start+300)
        return start,stop-start,value(req,'title')

    def one(key,tab='audio'):
        if not _ID.fullmatch(key):
            raise web.HTTPNotFound()
        row=db.execute(_BASE+' AND t.id=?',(tab,key)).fetchone()
        entry=_item(row,editable) if row else None
        if not entry:
            raise web.HTTPNotFound()
        return entry

    def with_stars(user,rows):
        if editable and rows:
            slots=','.join('?' for _ in rows)
            ids={r[0] for r in db.execute(
                f'SELECT id FROM favorites WHERE user=? AND id IN ({slots})',
                (user, *(row['id'] for row in rows)))}
            for row in rows:
                row['starred']=row['id'] in ids
        return rows

    async def songs(req):
        user,valid=auth(req)
        start,count,query=page(req)
        rows=await run_read(valid,_song_page,start,count,query,
                            value(req,'sunrainArtist'),value(req,'sunrainGenre'),studio=editable)
        return response(with_stars(user,rows))

    async def artists(req):
        _,valid=auth(req)
        start,count,query=page(req)
        initial=value(req,'initial','',1)
        if directory_enabled and ('artist_type' in req.query or 'sort' in req.query):
            fn,options=_directory,(value(req,'artist_type','solo'),value(req,'sort','popular'))
        else:
            fn,options=_artists,(editable,)
        if directory_enabled and not query and start+count<=300 and (not initial or re.fullmatch('[A-Z#]',initial)):
            window=await public_window(valid,fn,'',initial,0,300,*options)
            rows=window[start:start+count]
        else:
            rows=await run_read(valid,fn,query,initial,start,count,*options)
        return response(dict(artists=rows))

    async def genres(req):
        auth(req)
        return response(dict(genres=_genres(db,editable)))

    async def videos(req):
        _,valid=auth(req)
        start,count,query=page(req)
        ident=value(req,'song')
        lang=value(req,'mv_lang','',8)
        if lang and (not directory_enabled or lang not in ('zh','en','other','unknown')):
            raise web.HTTPBadRequest()
        match=one(ident) if ident else None
        if directory_enabled and not match and not query and start+count<=300:
            rows=await public_window(valid,_video_page,start,count,lang)
        else:
            rows=[] if match and not match['artist'] else await run_read(
                valid,_rows,'video',start,count,query,match=match,studio=editable,mv_lang=lang)
        return response(dict(videos=rows))

    async def video_stream(req):
        _,valid=auth(req)
        value=req.match_info['video']
        if not value.startswith(_VIDEO_PREFIX):
            raise web.HTTPNotFound()
        key=value[len(_VIDEO_PREFIX):]
        one(key,'video')
        return await send_stream(req,key,valid)

    async def report(req):
        actor,valid=auth(req)
        if not editable:
            raise web.HTTPForbidden()
        if req.content_type!='application/json':
            raise web.HTTPUnsupportedMediaType()
        try:
            body=await req.json()
        except (ValueError,UnicodeError,RecursionError,LookupError):
            raise web.HTTPBadRequest()
        if not valid():
            raise web.HTTPUnauthorized()
        if (not isinstance(body,dict) or set(body)-{'id','revision','note'}
                or not isinstance(body.get('id'),str)):
            raise web.HTTPBadRequest()
        one(body['id'])
        import studio
        try:
            result=studio.report(writer,actor,body)
        except studio.Conflict:
            raise web.HTTPConflict()
        except LookupError:
            raise web.HTTPNotFound()
        except (ValueError,TypeError):
            raise web.HTTPBadRequest()
        # The 0.5.0 client expects a personal/library scope. A report may
        # suppress this user's display, never the library's approved lyrics.
        return response(dict(result,scope='personal'))

    async def rest(req):
        user,valid=auth(req,True)
        method=req.match_info['method']
        def result(**values):
            envelope=dict(version='1.16.1',status='failed' if 'error' in values else 'ok',
                          type='sunrain',**values)
            return response({'subsonic-response':envelope})
        if method in ('star','unstar'):
            if not editable:
                return result(error=dict(code=50,message='Read only'))
            # 0.5.0 implements Subsonic favorites over GET. Never use a user
            # supplied as a query parameter to choose the owner of a write.
            if req.method!='GET' or value(req,'username',user)!=user:
                raise web.HTTPForbidden()
            key=value(req,'id')
            one(key)
            with writer:
                if method=='star':
                    writer.execute('INSERT OR IGNORE INTO favorites(user,id) VALUES(?,?)',(user,key))
                else:
                    writer.execute('DELETE FROM favorites WHERE user=? AND id=?',(user,key))
            return result()
        if method=='getUser':
            if value(req,'username',user)!=user:
                raise web.HTTPForbidden()
            return result(user=dict(username=user,adminRole=False))
        if method=='search3':
            start=number(req,'songOffset',0)
            count=number(req,'songCount',60,1,300)
            rows=await run_read(valid,_song_page,start,count,value(req,'query'),studio=editable)
            return result(searchResult3=dict(song=with_stars(user,rows)))
        if method=='getRandomSongs':
            rows=await run_read(valid,_random_songs,number(req,'size',60,1,300),editable)
            return result(randomSongs=dict(song=with_stars(user,rows)))
        if method=='getStarred2':
            if not editable:
                return result(starred2=dict(song=[]))
            # Android expects the complete unpaginated list. Stream bounded
            # chunks so a large favorite library never becomes a second catalog.
            res=web.StreamResponse(headers={**_HEADERS,'Content-Type':'application/json; charset=utf-8'})
            await res.prepare(req)
            buf=bytearray(b'{"subsonic-response":{"version":"1.16.1","status":"ok","type":"sunrain","starred2":{"song":[')
            first=True
            for row in _iter_rows(db,'audio',0,-1,studio=True,favorite_user=user):
                if not first:
                    buf.extend(b',')
                first=False
                row['starred']=True
                buf.extend(json.dumps(row,ensure_ascii=False,separators=(',',':')).encode())
                if len(buf)>=65536:
                    await res.write(bytes(buf))
                    buf.clear()
            buf.extend(b']}}}')
            await res.write(bytes(buf))
            return res
        key=value(req,'id')
        if method=='getCoverArt':
            if not key.startswith('mf-'):
                raise web.HTTPNotFound()
            ident,tab=key[3:],'audio'
            # A 24-digit audio ID may itself begin with the video prefix.
            if len(ident)==len(_VIDEO_PREFIX)+24 and ident.startswith(_VIDEO_PREFIX):
                ident,tab=ident[len(_VIDEO_PREFIX):],'video'
            if not one(ident,tab)['hasCoverArt']:
                raise web.HTTPNotFound()
            image=db.execute("""SELECT a.bytes FROM artwork a JOIN tracks t ON a.k=t.cover_key
                               JOIN files f ON f.id=t.id AND f.stage=1 AND f.kind=t.tab
                               WHERE t.tab=? AND t.id=? AND json_type(t.meta,'$.review')='false'""",
                             (tab,ident)).fetchone()
            if not image or not image[0]:
                raise web.HTTPNotFound()
            return web.Response(body=image[0],content_type='image/jpeg',headers=_HEADERS)
        if method=='getSong':
            return result(song=with_stars(user,[one(key)])[0])
        if method=='getLyricsBySongId':
            return result(lyricsList=dict(structuredLyrics=_structured(db,one(key))))
        if method=='stream':
            song=one(key)
            if value(req,'format','raw') not in ('raw',song['suffix']):
                raise web.HTTPNotAcceptable()
            return await send_stream(req,key,valid)
        raise web.HTTPNotFound()

    app.router.add_post('/auth/login',login)
    app.router.add_post('/studio/api/lyrics/report',report)
    app.router.add_get('/api/song',songs)
    app.router.add_get('/studio/api/artists',artists)
    app.router.add_get('/studio/api/genres',genres)
    app.router.add_get('/studio/api/videos',videos)
    app.router.add_get('/studio/api/videos/{video}/stream',video_stream)
    app.router.add_get('/rest/{method}.view',rest)
