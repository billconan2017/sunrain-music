# SPDX-License-Identifier: GPL-3.0-only
"""Shared authenticated mobile routes. Keep the core media reader independent."""
import asyncio,json,re,secrets,sqlite3,time
from collections import OrderedDict
from contextlib import closing
import native
from artist_identity import artist_label
from device_sessions import DeviceSessions, fingerprint


def _folders(db,studio):
    if not studio or not db.execute("SELECT 1 FROM sqlite_master WHERE name='facet_count'").fetchone():
        return native._genres(db,studio)
    rows=db.execute("""SELECT value,n FROM facet_count
        WHERE tab='audio' AND axis='source' AND n>0 AND value NOT IN ('','__unknown__') ORDER BY value""")
    def order(r):
        m=re.match(r'^(\d+)\s+',r[0])
        return (int(m[1]) if m else 10**9,r[0])
    return [dict(id='source:'+key,name=re.sub(r'^\d+\s+','',key),count=n)
            for key,n in sorted(rows,key=order)]


def _folder_page(db,start,count,query,artist,genre,studio):
    if not studio or not genre.startswith('source:'):
        return native._song_page(db,start,count,query,artist,genre,studio=studio)
    key=genre[7:]
    if not key or key=='__unknown__':return []
    if artist or (query and query!='""'):
        filters=""" AND EXISTS(SELECT 1 FROM facet_member p WHERE p.tab='audio'
                      AND p.axis='source' AND p.value=? AND p.id=s.id)"""
        params=[key]
        if artist:
            filters+=" AND EXISTS(SELECT 1 FROM xb_artist_members a WHERE a.tab='audio' AND a.id=s.id AND a.name=?)"
            params.append(artist_label(artist))
        ordered=(native._song_matches(db,query) if query and query!='""' else
                 db.execute("SELECT rowid FROM xb_song WHERE tab='audio' ORDER BY id"))
        return list(native._ordered_items(db,'audio',ordered,start,count,filters,params))
    # Seek a single indexed source and only hydrate the page, in stable ID order.
    sql="""SELECT t.id,t.tab,t.meta,t.cover_key,f.size FROM facet_member p
        CROSS JOIN tracks t ON t.id=p.id AND t.tab='audio'
        CROSS JOIN files f ON f.id=p.id AND f.kind='audio' AND f.stage=1
        WHERE p.tab='audio' AND p.axis='source' AND p.value=?
        ORDER BY p.id LIMIT ? OFFSET ?"""
    return [item for r in db.execute(sql,(key,count,start)) if (item:=native._item(r,True))]


def _personal(db,user,view,target,start,count):
    from aiohttp import web
    def entries(which,owner):
        base,field,scope,order={
            'favorites':('favorites','id','user','p.rowid DESC'),
            'recent':('history','id','user','p.at DESC,p.rowid DESC'),
            'list':('list_tracks','track','list_id','p.rowid')
        }[which]
        # Only projected, available audio may appear in any private queue.
        sql=f"""SELECT p.{field} FROM {base} p
              CROSS JOIN xb_song s ON s.tab='audio' AND s.id=p.{field}
              CROSS JOIN files f ON f.id=s.id AND f.stage=1 AND f.kind='audio'
              WHERE p.{scope}=? ORDER BY {order}"""
        if which=='recent':sql+=' LIMIT 200'
        return [r[0] for r in db.execute(sql,(owner,))]
    if not view:
        return dict(favorites=entries('favorites',user),recent=entries('recent',user),
                    lists=[dict(id=key,name=name,ids=entries('list',key)) for key,name in
                           db.execute("SELECT list_id,name FROM lists WHERE owner=? ORDER BY list_id",(user,))])
    if view not in ('favorites','recent','list'):raise web.HTTPBadRequest()
    if view=='list' and not db.execute("SELECT 1 FROM lists WHERE owner=? AND list_id=?",(user,target)).fetchone():
        raise web.HTTPNotFound()
    ids=entries(view,target if view=='list' else user)
    page=ids[start:start+count]
    rows=db.execute(native._BASE+" AND t.id IN ("+','.join('?' for _ in page)+")",('audio',*page)) if page else ()
    items={r['id']:item for r in rows if (item:=native._item(r,True))}
    return dict(songs=[items[k] for k in page if k in items],total=len(ids))


def attach(app,db,verify,send_stream,roles=None,writer=None,store=None,device_db=None):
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
        if native._projected(writer):
            writer.execute("""CREATE INDEX IF NOT EXISTS xb_native_title
                              ON xb_song(tab,title COLLATE NOCASE,id)""")
    directory_enabled=bool(editable and native._projected(db) and db.execute(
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
    sessions=native._Sessions()
    authz={}
    devices=(DeviceSessions(device_db) if editable and store is not None and device_db is not None else None)
    # Serialize a grant lookup and the corresponding short-session issue with
    # logout, so a delayed refresh cannot mint credentials after a revocation.
    device_lock=asyncio.Lock()

    def response(data):
        return web.json_response(data,headers=native._HEADERS)

    def allow(req):
        if not native._local(req.remote):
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

    def prune_roles():
        current=set(sessions.alive) | {entry[4] for entry in sessions.alive.values()}
        for key in set(authz)-current:authz.pop(key,None)

    def issue(req,user,digest=None):
        issued=sessions.issue(user,req.remote,digest)
        if directory_enabled:issued['directoryFilters']=1
        if digest is not None:issued['expiresIn']=native._TTL
        if roles is not None:
            prune_roles()
            for key in ('token','subsonicToken'):authz[issued[key]]=roles(user)
        return issued

    def account(user):
        # Also bind to this instance of the user: a new account can have
        # the same name and initial revision after rebuilding a library.
        row=writer.execute("""SELECT admin,revision,salt FROM listeners
                              WHERE user=? COLLATE BINARY AND enabled=1""",(user,)).fetchone()
        if row and roles(user)==(bool(row[0]),row[1]):
            return user,row[0],row[1],fingerprint(row[2])
        return None

    async def device_io(operation,*args):
        try:
            return await asyncio.to_thread(operation,*args)
        except (OSError,sqlite3.Error):
            # A temporary failure must never tell the phone to erase its grant.
            raise web.HTTPServiceUnavailable() from None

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
        if data.get('remember') is not True or devices is None:
            return response(issue(req,user))
        snapshot=account(user)
        if snapshot is None:raise web.HTTPUnauthorized()
        token=secrets.token_hex(32)
        digest=fingerprint(token)
        async with device_lock:
            if snapshot!=account(user):raise web.HTTPUnauthorized()
            await device_io(devices.add,digest,snapshot)
            if snapshot!=account(user):
                await device_io(devices.remove,digest)
                raise web.HTTPUnauthorized()
            return response(dict(issue(req,user,digest),deviceToken=token))

    async def device_key(req):
        allow(req)
        if req.query or req.headers.get('Content-Encoding'):
            raise web.HTTPBadRequest()
        if req.content_type!='application/json':
            raise web.HTTPUnsupportedMediaType()
        keys=req.headers.getall('X-Xibao-Device',())
        if (len(keys)!=1 or not native._TOKEN.fullmatch(keys[0]) or
                'Authorization' in req.headers or 'X-ND-Authorization' in req.headers):
            raise web.HTTPUnauthorized()
        try:
            body=await req.json()
        except (UnicodeError,ValueError,RecursionError,LookupError):
            raise web.HTTPBadRequest() from None
        if body!={}:raise web.HTTPBadRequest()
        return fingerprint(keys[0])

    async def refresh(req):
        digest=await device_key(req)
        async with device_lock:
            snapshot=await device_io(devices.lookup,digest)
            if snapshot is None:raise web.HTTPUnauthorized()
            user=snapshot[0]
            if account(user)!=snapshot:
                sessions.revoke_device(digest)
                prune_roles()
                await device_io(devices.remove,digest)
                raise web.HTTPUnauthorized()
            return response(issue(req,user,digest))

    async def logout(req):
        digest=await device_key(req)
        async with device_lock:
            await device_io(devices.remove,digest)
            sessions.revoke_device(digest)
            prune_roles()
        return response(dict(ok=True))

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
        if not native._ID.fullmatch(key):
            raise web.HTTPNotFound()
        row=db.execute(native._BASE+' AND t.id=?',(tab,key)).fetchone()
        entry=native._item(row,editable) if row else None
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
        rows=await run_read(valid,_folder_page,start,count,query,
                            value(req,'sunrainArtist'),value(req,'sunrainGenre'),studio=editable)
        return response(with_stars(user,rows))

    async def artists(req):
        _,valid=auth(req)
        start,count,query=page(req)
        initial=value(req,'initial','',1)
        if directory_enabled and ('artist_type' in req.query or 'sort' in req.query):
            fn,options=native._directory,(value(req,'artist_type','solo'),value(req,'sort','popular'))
        else:
            fn,options=native._artists,(editable,)
        if directory_enabled and not query and start+count<=300 and (not initial or re.fullmatch('[A-Z#]',initial)):
            window=await public_window(valid,fn,'',initial,0,300,*options)
            rows=window[start:start+count]
        else:
            rows=await run_read(valid,fn,query,initial,start,count,*options)
        return response(dict(artists=rows))

    async def genres(req):
        _,valid=auth(req)
        return response(dict(genres=await run_read(valid,_folders,editable)))

    async def mine(req):
        user,valid=auth(req)
        if not editable or store is None:raise web.HTTPNotFound()
        if req.method=='POST':
            if req.content_type!='application/json':raise web.HTTPUnsupportedMediaType()
            try:body=await req.json()
            except (ValueError,UnicodeError,RecursionError,LookupError):raise web.HTTPBadRequest()
            if not valid():raise web.HTTPUnauthorized()
            if (not isinstance(body,dict) or set(body)-{'action','id','name','list','enabled'}
                    or body.get('action') not in ('new','add','remove','played','favorite')):
                raise web.HTTPBadRequest()
            if body.get('id') is not None or body.get('action')!='new':
                if not isinstance(body.get('id'),str):raise web.HTTPBadRequest()
                one(body['id'])
            req['body']=body
            req['user']=user
            req['native_ack']=True
            return await store.mine(req)
        view=value(req,'view','',16)
        target=number(req,'list',0,1,99999999) if view=='list' else None
        start,count,_=page(req)
        data=await run_read(valid,_personal,user,view,target,start,count)
        if view:with_stars(user,data['songs'])
        return response(data)

    async def videos(req):
        _,valid=auth(req)
        start,count,query=page(req)
        ident=value(req,'song')
        lang=value(req,'mv_lang','',8)
        if lang and (not directory_enabled or lang not in ('zh','en','other','unknown')):
            raise web.HTTPBadRequest()
        match=one(ident) if ident else None
        if directory_enabled and not match and not query and start+count<=300:
            rows=await public_window(valid,native._video_page,start,count,lang)
        else:
            rows=[] if match and not match['artist'] else await run_read(
                valid,native._rows,'video',start,count,query,match=match,studio=editable,mv_lang=lang)
        return response(dict(videos=rows))

    async def video_stream(req):
        _,valid=auth(req)
        value=req.match_info['video']
        if not value.startswith(native._VIDEO_PREFIX):
            raise web.HTTPNotFound()
        key=value[len(native._VIDEO_PREFIX):]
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
            rows=await run_read(valid,native._song_page,start,count,value(req,'query'),studio=editable)
            return result(searchResult3=dict(song=with_stars(user,rows)))
        if method=='getRandomSongs':
            rows=await run_read(valid,native._random_songs,number(req,'size',60,1,300),editable)
            return result(randomSongs=dict(song=with_stars(user,rows)))
        if method=='getStarred2':
            if not editable:
                return result(starred2=dict(song=[]))
            # Android expects the complete unpaginated list. Stream bounded
            # chunks so a large favorite library never becomes a second catalog.
            res=web.StreamResponse(headers={**native._HEADERS,'Content-Type':'application/json; charset=utf-8'})
            await res.prepare(req)
            buf=bytearray(b'{"subsonic-response":{"version":"1.16.1","status":"ok","type":"sunrain","starred2":{"song":[')
            first=True
            for row in native._iter_rows(db,'audio',0,-1,studio=True,favorite_user=user):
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
            if len(ident)==len(native._VIDEO_PREFIX)+24 and ident.startswith(native._VIDEO_PREFIX):
                ident,tab=ident[len(native._VIDEO_PREFIX):],'video'
            if not one(ident,tab)['hasCoverArt']:
                raise web.HTTPNotFound()
            image=db.execute("""SELECT a.bytes FROM artwork a JOIN tracks t ON a.k=t.cover_key
                               JOIN files f ON f.id=t.id AND f.stage=1 AND f.kind=t.tab
                               WHERE t.tab=? AND t.id=? AND json_type(t.meta,'$.review')='false'""",
                             (tab,ident)).fetchone()
            if not image or not image[0]:
                raise web.HTTPNotFound()
            return web.Response(body=image[0],content_type='image/jpeg',headers=native._HEADERS)
        if method=='getSong':
            return result(song=with_stars(user,[one(key)])[0])
        if method=='getLyricsBySongId':
            return result(lyricsList=dict(structuredLyrics=native._structured(db,one(key))))
        if method=='stream':
            song=one(key)
            if value(req,'format','raw') not in ('raw',song['suffix']):
                raise web.HTTPNotAcceptable()
            return await send_stream(req,key,valid)
        raise web.HTTPNotFound()

    app.router.add_post('/auth/login',login)
    if devices is not None:
        app.router.add_post('/auth/refresh',refresh)
        app.router.add_post('/auth/logout',logout)
    app.router.add_post('/studio/api/lyrics/report',report)
    app.router.add_get('/api/song',songs)
    app.router.add_get('/studio/api/artists',artists)
    app.router.add_get('/studio/api/genres',genres)
    if editable and store is not None:
        app.router.add_get('/studio/api/mine',mine)
        app.router.add_post('/studio/api/mine',mine)
    app.router.add_get('/studio/api/videos',videos)
    app.router.add_get('/studio/api/videos/{video}/stream',video_stream)
    app.router.add_get('/rest/{method}.view',rest)
