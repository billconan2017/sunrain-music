"""Standalone Xibao Music web server. The media library is mounted read-only."""
from aiohttp import web
import asyncio,secrets,time,os,re,json,hashlib,hmac,sqlite3,logging,ipaddress
from pathlib import Path
from urllib.parse import unquote
from collections import deque
from libdb import connect,access,guard,Changed,state
import unicodedata
CONFIG=Path('/config')
STUDIO=True
ORIGIN=os.environ['LAB_ORIGIN']
COOKIE='xb_listener_1'
if STUDIO:
    STATIC={'/':'listen.html',**{'/'+n:n for n in (
        'sunrain.js','listen.css','icons.js','studio.js','studio.css','scenes.js',
        'deck.js','deck-engine.js','deck.css','accounts-ui.js')}}
TYPES={'mp3':'audio/mpeg','flac':'audio/flac','mp4':'video/mp4','avi':'video/x-msvideo','dat':'video/mpeg','mpg':'video/mpeg','wav':'audio/wav','ogg':'audio/ogg','wma':'audio/x-ms-wma','ape':'audio/ape','m4a':'audio/mp4'}
def scan_window(db,summary,rt,wall):
    """Ten elapsed minutes. Ignore externally registered videos and stale workers."""
    start=wall-600
    recent=db.execute("""SELECT count(*) FROM files
        WHERE checked>0 AND checked>? AND checked<=? AND kind='audio'""",(start,wall)).fetchone()[0]
    fresh=0<=wall-int(rt.get('heartbeat') or 0)<60
    remaining=max(0,summary['files']-summary['done'])
    # A full first interval and enough observations prevent unstable startup ETAs.
    mature=recent>=20 and db.execute("SELECT 1 FROM files WHERE checked>0 AND checked<=? LIMIT 1",(start,)).fetchone()
    running=fresh and not summary['paused']
    return dict(window_s=600,audio_per_min=recent/10,heartbeat_ok=fresh,
                remaining_min=(remaining*10+recent-1)//recent if mature and running and remaining else None)

def reply(**x):return web.json_response(x)
def span(value,size):
    if not value:return 0,size-1
    m=re.fullmatch(r'bytes=([0-9]{0,18})-([0-9]{0,18})',value)
    if not m or not any(m.groups()):raise ValueError
    a,b=m.groups()
    if not a:return (max(size-int(b),0),size-1) if int(b)>0 else fail()
    left=int(a);right=min(size-1,int(b)) if b else size-1
    if left>right:raise ValueError
    return left,right
def fail():raise ValueError
async def headers(req,res):
    res.headers.update({'Cache-Control':'no-store','Referrer-Policy':'no-referrer',
        'X-Content-Type-Options':'nosniff','Cross-Origin-Resource-Policy':'same-origin',
        'X-Frame-Options':'DENY','Permissions-Policy':'microphone=(),camera=(),geolocation=()',
        'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'self'"})
def allowed(remote):
    try:
        ip=ipaddress.ip_address(remote)
        # 局域网自建服务：放行私网/回环，兼容 Docker 端口代理把来源改写成网关地址的情况
        return ip.is_loopback or ip.is_private or remote==os.environ.get('LAB_DOCKER_GATEWAY')
    except ValueError:return False
TYPES.update({'opus':'audio/ogg','aac':'audio/aac','mkv':'video/x-matroska','webm':'video/webm','mov':'video/quicktime','m4v':'video/mp4'})
def build():
    guard()
    db=connect(True)
    db.execute('select count(*) from files').fetchone()
    writer=store=None
    if STUDIO:
        from listener_store import ListenerStore
        # Never run the editor on an unmarked scanner database, even if its mount is writable.
        # music-library: 本项目正式目录，允许与扫描器并行（扫描由 Governor 按负载自行限流）。
        if state(db,'purpose') not in ('isolated-listen-065','music-library'):
            raise RuntimeError('An independent catalog is required')
        writer=connect()
        store=ListenerStore(writer,CONFIG,Path('/data'))
    sessions={};attempts={};gate=asyncio.Semaphore(2); streams=asyncio.Semaphore(6)
    def role(user):
        return store.roles.get(user) if store else (False,1)
    def isvalid(token):
        entry=sessions.get(token)
        return entry and entry[0]>time.monotonic() and role(entry[1])==entry[2]
    def session(req):
        token=req.cookies.get(COOKIE,'')
        if not isvalid(token):raise web.HTTPUnauthorized()
        _,user,authz=sessions[token]
        if unquote(req.headers.get('X-Sunrain-User',user))!=user:raise web.HTTPConflict()
        req['user']=user
        req['admin']=authz[0]
        return token
    @web.middleware
    async def policy(req,handler):
        if req.path=='/health' and ipaddress.ip_address(req.remote).is_loopback:
            try:guard();db.execute('select 1 from files limit 1').fetchone()
            except (Changed,OSError,sqlite3.Error):raise web.HTTPServiceUnavailable()
            return reply(ok=True)
        if not allowed(req.remote) or 'http://'+req.host!=ORIGIN:raise web.HTTPForbidden()
        if req.headers.get('Origin',ORIGIN)!=ORIGIN or req.headers.get('Sec-Fetch-Site')=='cross-site':
            raise web.HTTPForbidden()
        if req.headers.get('Referer') and not req.headers['Referer'].startswith(ORIGIN+'/'):raise web.HTTPForbidden()
        is_native=req.path.startswith(('/rest/','/studio/api/')) or req.path in (
            '/api/song','/auth/login','/auth/refresh','/auth/logout')
        if not is_native:
            if req.method=='POST':
                if req.headers.get('Origin')!=ORIGIN or req.content_type!='application/json':raise web.HTTPForbidden()
                if req.path!='/api/register':
                    try:body=await req.json()
                    except (ValueError,UnicodeError):raise web.HTTPBadRequest()
                    if not isinstance(body,dict):raise web.HTTPBadRequest()
                    req['body']=body
            if req.path not in STATIC and req.path not in ('/api/login','/api/register'):
                req['token']=session(req)
        try:
            if STUDIO and req.path.startswith('/api/'):guard()
            return await handler(req)
        except (Changed,OSError,sqlite3.Error):
            raise web.HTTPServiceUnavailable()
    app=web.Application(middlewares=[policy],client_max_size=8192)
    app.on_response_prepare.append(headers)
    played_jobs={}
    async def on_play(key):
        try:
            await asyncio.to_thread(local_jobs.boost_played,key)
        except Exception:
            logging.warning('Could not prioritize artwork and lyrics',exc_info=True)
        finally:
            played_jobs.pop(key,None)
    async def close(app):
        if played_jobs:await asyncio.gather(*list(played_jobs.values()),return_exceptions=True)
        db.close()
        if writer:writer.close()
    app.on_cleanup.append(close)
    async def static(req):
        f=STATIC[req.path]
        return web.Response(body=(Path('/lab/ui')/f).read_bytes(),content_type={'html':'text/html','js':'text/javascript','css':'text/css'}[f.rsplit('.',1)[1]],charset='utf-8')
    async def verify(req,username,password):
        now=time.monotonic()
        q=attempts.setdefault(req.remote,deque())
        while q and now-q[0]>60:q.popleft()
        if len(q)>=10:raise web.HTTPTooManyRequests()
        q.append(now)
        body={'username':username,'password':password}
        if not isinstance(body.get('password'),str) or len(body['password'])>160:raise web.HTTPUnauthorized()
        async with gate:
            await store.verify(username,password)
            q.clear()
            return True
    async def login(req):
        body=req["body"]
        await verify(req,body.get("username"),body.get("password"))
        now=time.monotonic()
        for key in list(sessions):
            if sessions[key][0]<=now or key==req.cookies.get(COOKIE) or len(sessions)>=48:del sessions[key]
        user=body['username']
        token=secrets.token_urlsafe(32);sessions[token]=(now+12*3600,user,role(user))
        res=reply(user=user,admin=role(user)[0])
        res.set_cookie(COOKIE,token,httponly=True,samesite='Strict',path='/api',max_age=43200)
        return res
    async def logout(req):
        sessions.pop(req['token'],None)
        res=reply(ok=True);res.del_cookie(COOKIE,path='/api')
        return res
    async def password(req):
        if req.query_string:
            raise web.HTTPBadRequest()
        res=await store.change_password(req)
        if res.status==200:
            for token,entry in list(sessions.items()):
                if entry[1]==req['user']:
                    sessions.pop(token,None)
            res.del_cookie(COOKIE,path='/api')
        return res
    async def me(req):return reply(user=req['user'],admin=req['admin'])
    cached={}
    def stats():
        now=time.monotonic()
        if now<cached.get('next',0):return cached['value']
        rt=dict(db.execute('select k,v from state'))
        s=dict(files=db.execute('select count(*) from files').fetchone()[0],audio=0,video=0,review=0,
               done=0,synced=0,static=0,candidate=0,covers=0,errors=0,phase=rt.get('phase','清点目录'))
        for r in db.execute("select tab,count(*),sum(lyric='synced'),sum(lyric='static'),sum(cover) from xb_song group by tab"):
            s[r[0]]=r[1]
            if r[0]!='review':
                s['synced']+=r[2];s['static']+=r[3];s['covers']+=r[4]
        s.update(done=int(rt.get('deep_done',0)),classified=int(rt.get('classified',0)),
                 errors=db.execute('select count(*) from xb_failed').fetchone()[0]+db.execute('select count(*) from exceptions').fetchone()[0],
                 online_done=0,online_pending=0,online_failed=0,snapshot=False,
                 paused=bool(rt.get('paused')),pause_reason=rt.get('paused',''),parser_ver=rt.get('parser_ver',''),
                 cpu=rt.get('host_cpu','—'),ram=rt.get('host_memory','—'),recheck=0)
        if s['paused']:s['phase']={'memory':'内存保护 · 等待降到 86% 以下','cpu':'等待处理器空闲','source':'检查只读挂载','manual':'手动暂停'}.get(s['pause_reason'],'暂停')
        if STUDIO:
            s['window']=scan_window(db,s,rt,int(time.time()))
        cached.update(next=now+6,value=s)
        return s
    async def progress(req):
        if STUDIO and not req['admin']:raise web.HTTPForbidden()
        s=dict(stats())
        if STUDIO:
            net=online.status(db)
            s.update(online=net,online_done=net['checked'],online_pending=net['pending'],online_failed=net['retry'],candidate=net['lyric_review'])
        return reply(**s)
    def params(req):
        try:page=int(req.query.get('page','1'));limit=int(req.query.get('limit','60'))
        except ValueError:raise web.HTTPBadRequest()
        q=unicodedata.normalize('NFKC',req.query.get('q','').strip()).lower()
        if len(q)>180 or not 1<=page<=1000000 or not 1<=limit<=100:raise web.HTTPBadRequest()
        return page,limit,q
    async def artists(req):
        page,limit,q=params(req)
        where='where instr(lower(a.name),?)>0' if q else ''
        vals=(q,) if q else ()
        total=db.execute('select count(distinct a.name) from artists a '+where,vals).fetchone()[0]
        rows=db.execute('select a.name,count(*),max(case when t.cover_key is not null then t.id end) from artists a join tracks t on t.id=a.id '+where+
            ' group by a.name order by count(*) desc,a.name limit ? offset ?',vals+(limit,(page-1)*limit))
        return reply(artists=[dict(name=n,count=c,cover_id=k) for n,c,k in rows],total=total,page=page,limit=limit,stats=stats(),forms=[])
    async def tracks(req):
        guard()
        page,limit,q=params(req)
        tab=req.query.get('tab','audio')
        if tab not in {'audio','review','video'}:raise web.HTTPBadRequest()
        sql=' from tracks where tab=?'
        args=[tab]
        if q:sql+=' and instr(search,?)>0';args.append(q)
        if req.query.get('artist'):
            sql+=' and id in (select id from artists where name=?)';args.append(req.query['artist'])
        f=req.query.get('filter')
        if f=='candidate':sql+=' and has_candidate=1'
        elif f in ('none','static','synced','review'):sql+=' and lyric_status=?';args.append(f)
        forms=[v[0] for v in db.execute('select distinct form'+sql,args)]
        if req.query.get('form'):sql+=' and form=?';args.append(req.query['form'])
        total=db.execute('select count(*)'+sql,args).fetchone()[0]
        rows=db.execute('select meta'+sql+' order by rowid limit ? offset ?',args+[limit,(page-1)*limit])
        listing=[json.loads(x[0]) for x in rows]
        return reply(tracks=listing,total=total,forms=forms,stats=stats(),limit=limit,page=page,user=req['user'])
    def resolve(key):
        if not re.fullmatch('[a-f0-9]{24}',key):raise web.HTTPNotFound()
        r=db.execute("""select f.path,f.sig,f.ver,t.meta,t.cover_key from files f join tracks t on f.id=t.id
             where t.id=? and t.tab in ('audio','video') and f.kind=t.tab and f.stage=1
             and json_extract(t.meta,'$.review')=0""",(key,)).fetchone()
        if r is None:raise web.HTTPNotFound()
        return r
    async def lyrics(req):
        k=req.match_info['key']
        record=resolve(k)
        with access(record['path'],json.loads(record['sig'])):pass
        t=json.loads(record['meta'])
        doc=json.loads(db.execute('select doc from lyrics where id=?',(k,)).fetchone()[0])
        return reply(id=k,status=doc['status'],lines=doc['lines'],offset_ms=0,revision=t.get('lyric_revision',''),user=req['user'])
    async def candidate(req):
        if STUDIO and not req['admin']:raise web.HTTPForbidden()
        k=req.match_info['key']
        r=resolve(k)
        t=json.loads(r['meta'])
        with access(r['path'],json.loads(r['sig'])):pass
        raw=db.execute('select candidate from lyrics where id=?',(k,)).fetchone()[0]
        if not raw:raise web.HTTPNotFound()
        c=json.loads(raw)
        if c['basis']!=t['lyric_revision'] or c['id']!=k or t['lyric_status'] in ('synced','static'):raise web.HTTPNotFound()
        return reply(user=req['user'],match_note=c.get('match_note',''),**{f:c[f] for f in ('id','status','lines','provider','revision','record_id','offset_ms')})
    # Keep cold cover reads off the event loop and leave room for streaming.
    art_slots=asyncio.Semaphore(2)
    def load_art(key):
        rd=connect(True)
        try:
            return rd.execute("""SELECT a.bytes FROM tracks t JOIN files f ON f.id=t.id
                JOIN artwork a ON a.k=t.cover_key
                WHERE t.id=? AND t.tab IN ('audio','video') AND f.kind=t.tab
                  AND f.stage=1 AND json_extract(t.meta,'$.review')=0""",(key,)).fetchone()
        finally:rd.close()
    async def cover(req):
        key=req.match_info['key']
        if not re.fullmatch('[a-f0-9]{24}',key):raise web.HTTPNotFound()
        async with art_slots:data=await asyncio.to_thread(load_art,key)
        if not data:raise web.HTTPNotFound()
        return web.Response(body=data[0],content_type='image/jpeg')
    async def stream(req):
        return await send_stream(req,req.match_info['key'],lambda:isvalid(req['token']))
    async def preview(req):
        # A review row is never added to the public streaming resolver.
        if not req['admin']:raise web.HTTPForbidden()
        key=req.match_info['key']
        if not re.fullmatch('[a-f0-9]{24}',key):raise web.HTTPNotFound()
        record=db.execute("""SELECT f.path,f.sig,f.ver,t.meta FROM files f JOIN tracks t USING(id)
            WHERE f.id=? AND f.stage=1 AND f.kind IN ('audio','video') AND t.tab IN ('review',f.kind)
              AND json_extract(t.meta,'$.kind')=f.kind AND json_extract(t.meta,'$.id')=f.id
              AND NOT EXISTS (SELECT 1 FROM studio_decision d WHERE d.id=f.id AND d.state='rejected')""",(key,)).fetchone()
        if record is None:raise web.HTTPNotFound()
        return await send_stream(req,key,lambda:isvalid(req['token']),record)
    async def send_stream(req,key,valid,record=None):
        if record is None:record=resolve(key)
        t=json.loads(record['meta']);path=record['path'];sig=json.loads(record['sig'])
        size=sig[2];rh=req.headers.get('Range')
        try:start,stop=span(rh,size)
        except ValueError:raise web.HTTPRequestRangeNotSatisfiable(headers={'Content-Range':'bytes */'+str(size)})
        h={'Content-Type':TYPES.get(t['format'],'application/octet-stream'),'Accept-Ranges':'bytes','Content-Length':str(stop-start+1)}
        h["ETag"]=chr(34)+record["ver"]+chr(34)
        if rh:h['Content-Range']=f'bytes {start}-{stop}/{size}'
        async with streams:
            with access(path,sig) as f:
                if not valid():raise web.HTTPUnauthorized()
                res=web.StreamResponse(status=206 if rh else 200,headers=h)
                f.seek(start);await res.prepare(req)
                if req.method=='HEAD':return res
                if STUDIO:
                    activity.touch(t.get('duration'))
                    pulse=time.monotonic()+30
                # Native players skip the web client's /api/prepare call. Do not
                # block their first bytes, or schedule jobs for seeks and previews.
                if (STUDIO and start==0 and req.path.startswith('/rest/') and t.get('kind')=='audio'
                        and key not in played_jobs and len(played_jobs)<6):
                    played_jobs[key]=asyncio.create_task(on_play(key))
                remaining=stop-start+1
                while remaining:
                    if not valid():
                        req.transport.close();return res
                    block=await asyncio.to_thread(f.read,min(remaining,131072))
                    if not block:
                        req.transport.close();return res
                    try:await res.write(block)
                    except (ConnectionError,RuntimeError):return res
                    if STUDIO and time.monotonic()>=pulse:
                        activity.touch()
                        pulse=time.monotonic()+30
                    remaining-=len(block)
                return res
    for path in STATIC:app.router.add_get(path,static)
    for path,func in [('me',me),('status',progress),('artists',artists),('tracks',tracks),('stream/{key}',stream),('cover/{key}',cover),('lyrics/{key}',lyrics),('candidate/{key}',candidate)]:
        if STUDIO and path in {'artists','tracks'}:continue
        app.router.add_get('/api/'+path,func)
    if STUDIO:
        import library_api,studio
        app.router.add_get('/api/studio/preview/{key}',preview)
        app.router.add_post('/api/password',password)
        store.attach(app)
        studio.attach(app,writer)
        import fast_api,local_jobs
        fast_api.attach(app,writer)
        local_jobs.attach_actions(app,writer)
        import online
        activity=online.attach(app,writer)
    for path,func in [('login',login),('logout',logout)]:
        app.router.add_post('/api/'+path,func)
    if os.environ.get('LAB_NATIVE')=='1':
        import mobile_routes
        device_db=store.registrations.path.with_name('device_sessions.sqlite3') if store else None
        mobile_routes.attach(app,db,verify,send_stream,roles=role if STUDIO else None,
                             writer=writer,store=store,device_db=device_db)
    return app
if __name__=='__main__':
    guard()
    logging.basicConfig(level=logging.WARNING)
    web.run_app(build(),host='0.0.0.0',port=8080,access_log=None,print=None,shutdown_timeout=4)

