# SPDX-License-Identifier: GPL-3.0-only
"""Single LAN endpoint for music playback, curation and account requests."""
import asyncio
import json
import contextlib
import re
import sqlite3
import time
from pathlib import Path

from aiohttp import web, ClientSession, ClientTimeout, ClientError, DummyCookieJar
from yarl import URL
from accounts import Registrations, RegistrationError
from library import Library
from batch import Batch
from indexer import ROOTS
from localtags import hints
from tagcore import search_tags
from displaytags import display_prefix
from playback_guard import guard_request, withdrawn
from song_browser import genres, report_lyrics, subset, lyric_response
from admin_review import review_request, validate_fields, GATE

BACKEND = 'http://player:4533'
BUILD = Path('/app/ui')
BEARER = 'X-ND-Authorization'
NO_STORE = {'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}
CAP = asyncio.Semaphore(2)
REFRESH = asyncio.Lock()
last_load = 0.0


def failed(status, message):
    return web.json_response({'error':message, 'message':message}, status=status, headers=NO_STORE)


async def admin_headers(req):
    """Check the live user role using Navidrome's admin-only library endpoint."""
    token = req.headers.get(BEARER, '')
    if not token.startswith('Bearer ') or not token[7:].strip() or len(token)>6000:
        return failed(401,'请先登录')
    if req.headers.get('Sec-Fetch-Site') == 'cross-site':
        return failed(403,'请从本机音乐管理页面打开')
    try:
        async with req.app['session'].get(BACKEND+'/api/library',headers={BEARER:token,'Accept-Encoding':'identity'},
                    allow_redirects=False,timeout=ClientTimeout(total=8)) as resp:
            if resp.status == 401:
                return failed(401,'登录已过期')
            if resp.status != 200 or not isinstance(await resp.json(),list):
                return failed(403,'此操作仅限管理员')
            headers = dict(NO_STORE)
            if resp.headers.get(BEARER):
                headers[BEARER] = resp.headers[BEARER]
    except (ClientError, TimeoutError, ValueError) as exc:
        print('Admin check:',type(exc).__name__,flush=True)
        return failed(503,'播放端尚未就绪，请稍后刷新')
    return headers


async def registrations(req):
    public = req.match_info.route.name == 'register'
    headers = NO_STORE if public else await admin_headers(req)
    if isinstance(headers, web.Response):
        return headers
    queue = req.app['registrations']
    try:
        if public:
            data = await queue.submit(req)
            return web.json_response(data, status=202, headers=headers)
        data = await queue.review(req, BACKEND, BEARER)
        return web.json_response(data, headers=headers)
    except RegistrationError as exc:
        return failed(exc.status, str(exc))
    except (OSError, sqlite3.Error):
        return failed(503, '申请记录读写失败，请核对用户列表和存储状态')


def registration_routes(app):
    app.router.add_post('/studio/api/register', registrations, name='register')
    app.router.add_get('/studio/api/registrations', registrations, allow_head=False)
    app.router.add_post(r'/studio/api/registrations/{id:[0-9]+}/{action:approve|reject}', registrations)


async def studio(req):
    global last_load
    headers = await admin_headers(req)
    if isinstance(headers, web.Response):
        return headers
    lib=req.app['lib']
    key=req.match_info.get('key')
    run=asyncio.to_thread
    try:
        job=req.app['batch']
        if req.path.endswith('/batch/cancel'):
            data=job.cancel()
        elif req.path.endswith('/batch'):
            if req.method=='GET':
                data=job.get()
            elif req.content_type!='application/json':
                return failed(415,'需要 JSON')
            else:
                options=await req.json()
                if not isinstance(options,dict) or options.get('inplace',False) is not lib.inplace:
                    return failed(409,'整理方式已变化，请刷新页面再确认')
                data=job.start(options)
        elif key and req.path.endswith(('/review','/preview')):
            return await review_request(req,lib,job,key,headers)
        elif not key:
            if not job.busy() and not lib.indexing and time.monotonic()-lib.last>75:
                req.app['refresh'].set()
            data=await run(lib.listing)
        elif req.path.endswith('/candidates'):
            item=hints(await run(lib.review_input,key))
            if req.method=='POST':
                if req.content_type!='application/json':
                    return failed(415,'需要 JSON')
                fields=validate_fields(await req.json())
                item.update({k:v for k,v in fields.items() if v})
            if not item['title']:
                raise ValueError('请先填写曲名')
            async with CAP:
                candidates=await run(search_tags,item['title'],item['artist'])
            data={'candidates':candidates}
        else:
            if req.content_type!='application/json':
                return failed(415,'请使用 JSON 提交')
            body=await req.json()
            if not isinstance(body,dict) or body.get('inplace',False) is not lib.inplace:
                return failed(409,'整理方式已变化，请刷新页面再确认')
            fields=body.get('fields') if isinstance(body,dict) else None
            fields=validate_fields(fields)
            if job.busy() or lib.dedup_pending or lib.indexing:
                return failed(409,'正在检查曲库或运行批量任务，请稍后保存' if lib.inplace else '正在检查曲库或运行批量任务，请稍后导入')
            art=lyr=None
            extra=''
            if body.get('cover') is True or body.get('lyrics') is True:
                async with CAP:
                    add=await run(lib.resolve,key,fields,body.get('cover') is True,body.get('lyrics') is True,False)
                art,lyr=add['cover'],add['lyrics']
                extra=' '.join(add['notes'])
                if art:extra+=' 已补封面。'
                if lyr:extra+=' 已补歌词。'
            result=await run(lib.copy,key,fields,art,lyr)
            if getattr(lib, 'inplace', False) and result is None:
                data = {'path': '', 'message': '标签没有变化，原文件保持不变'}
            else:
                message = '已更新原曲标签，扫描后即可显示。' if getattr(lib, 'inplace', False) else '已保存副本，扫描后播放器只展示整理后的版本。'
                data = {'path': result, 'message': message + extra}
        return web.json_response(data,headers=headers)
    except KeyError:
        return failed(404,'曲目不存在，请刷新列表')
    except FileExistsError:
        return failed(409,'已整理或目标同名，未覆盖任何文件')
    except ValueError as error:
        return failed(400,str(error)[:120])
    except OSError:
        return failed(500,'文件无法读写，请确认原曲目录权限和磁盘空间' if lib.inplace else '文件无法读写，请确认测试目录和磁盘空间')
    except Exception as exc:
        print('Studio error:',type(exc).__name__,flush=True)
        return failed(500,'本次操作未完成，请检查文件格式')


async def index(req):
    # Use the original dynamic configuration and native first-login flow.
    async with req.app['session'].get(BACKEND+'/app/',allow_redirects=False,
             headers={'Accept-Encoding':'identity'},timeout=ClientTimeout(total=8)) as upstream:
        if upstream.status!=200:
            raise web.HTTPServiceUnavailable()
        original=await upstream.text()
    template=(BUILD/'index.html').read_text(encoding='utf-8')
    for var in ('APP_CONFIG','SHARE_INFO'):
        pattern = r'<script>\s*window\.__'+var+r'__\s*=.*?</script>'
        part=re.search(pattern,original,re.S)
        if not part or not re.search(pattern,template,re.S):
            raise web.HTTPServiceUnavailable(text='前端与播放内核模板不一致')
        template=re.sub(pattern,lambda _:part[0],template,flags=re.S)
    template=re.sub(r'{{\s*\.Version\s*}}','0.58.0',template)
    template=re.sub(r'{{\s*\.Share\w+\s*}}','',template)
    return web.Response(text=template,content_type='text/html',headers=NO_STORE)


async def handler(req):
    if req.path in ('/android','/android/Sunrain-Music.apk') and req.method in ('GET','HEAD'):
        apk=Path('/store/Sunrain-Music-0.3.2.apk')
        if not apk.is_file():
            apk=Path('/store/Sunrain-Music-0.3.1.apk')
        if not apk.exists():
            apk=Path('/store/Sunrain-Music-0.3.0.apk')
        if not apk.exists():
            apk=Path('/store/Sunrain-Music-0.2.1.apk')
        if not apk.exists():
            apk=Path('/store/Sunrain-Music-0.2.0.apk')
        if apk.is_symlink() or not apk.is_file():raise web.HTTPNotFound()
        return web.FileResponse(apk,headers={'Content-Type':'application/vnd.android.package-archive',
            'Content-Disposition':f'attachment; filename="{apk.name}"','Cache-Control':'no-cache'})
    if req.path=='/':
        raise web.HTTPFound('/app/listen.html')
    if req.path in ('/app','/app/index.html'):
        raise web.HTTPFound('/app/')
    if req.path in ('/app/','/app/review.html','/app/accounts.html'):
        if req.method not in ('GET','HEAD'):
            raise web.HTTPMethodNotAllowed(req.method,['GET','HEAD'])
        if not req.headers.get(BEARER):
            return web.Response(text=GATE,content_type='text/html',headers=NO_STORE)
        verified=await admin_headers(req)
        if isinstance(verified,web.Response):
            return verified
        verified['X-Sunrain-Admin']='ok'
        if req.path=='/app/':
            page=await index(req)
            page.headers.update(verified)
            return page
        return web.Response(body=(BUILD/req.path[5:]).read_bytes(),content_type='text/html',
                            charset='utf-8',headers=verified)
    if req.path.startswith('/app/'):
        target=(BUILD / req.path[5:]).resolve()
        if not target.is_relative_to(BUILD) or not target.is_file() or target.name in ('index.html','accounts.html','review.html'):
            raise web.HTTPNotFound()
        return web.FileResponse(target,headers={'Cache-Control':'no-cache' if target.suffix in ('.js','.html','.webmanifest') else 'public,max-age=3600'})
    if not req.path.startswith(('/api/','/auth/','/rest/','/backgrounds/','/share/','/public/')) and req.path!='/ping':
        raise web.HTTPNotFound()
    # The isolated player is initialized before exposing this service.
    if req.path.rstrip('/').casefold() == '/auth/createadmin':
        raise web.HTTPForbidden()
    if req.method=='GET' and req.path=='/api/song' and req.query.get('sunrainGenre'):
        return await subset(req)
    allowed={'accept','accept-language','content-type','range','if-range','if-modified-since','if-none-match',
             'authorization','x-nd-authorization','x-nd-client-unique-id','user-agent','last-event-id'}
    hdr={k:v for k,v in req.headers.items() if k.lower() in allowed}
    hdr['Accept-Encoding']='identity'
    body=await req.read() if req.can_read_body else None
    await guard_request(req,body)
    uri=URL(BACKEND+req.raw_path,encoded=True)
    if uri.origin()!=URL(BACKEND):
        raise web.HTTPBadRequest()
    async with req.app['session'].request(req.method,uri,headers=hdr,data=body,allow_redirects=False) as upstream:
        if (req.path.lower().removesuffix('.view')=='/rest/getlyricsbysongid' and
                upstream.status==200 and upstream.content_type=='application/json'):
            return await lyric_response(req,body,upstream)
        bypass={'transfer-encoding','connection','keep-alive','upgrade','proxy-authenticate','trailer',
                'access-control-allow-origin','access-control-allow-credentials','set-cookie'}
        headers={k:v for k,v in upstream.headers.items() if k.lower() not in bypass}
        if req.path.startswith(('/auth/','/api/')):
            headers.update(NO_STORE)
        try:
            prefix=await display_prefix(req,upstream,headers,withdrawn)
        except (OSError,sqlite3.Error):
            return failed(503,'播放索引暂不可用')
        out=web.StreamResponse(status=upstream.status,headers=headers)
        try:
            await out.prepare(req)
            if prefix:
                await out.write(prefix)
            async for part in upstream.content.iter_any():
                await out.write(part)
            await out.write_eof()
        except (ConnectionResetError,BrokenPipeError,asyncio.CancelledError):
            upstream.close()
        return out


async def health(_):
    return web.json_response({'status':'ok'})


async def index_loop(app):
    while True:
        app['refresh'].clear()
        try:
            if not app['batch'].busy():
                await asyncio.to_thread(app['lib'].refresh,True)
                app['batch'].resume()
        except Exception as exc:
            print('Scan error',type(exc).__name__,flush=True)
        try:await asyncio.wait_for(app['refresh'].wait(),timeout=900)
        except asyncio.TimeoutError:pass


async def lifetime(app):
    app['lib']=Library(ROOTS,Path('/store'))
    app['registrations']=Registrations(Path('/store'))
    app['batch']=Batch(app['lib'])
    app['refresh']=asyncio.Event()
    async with ClientSession(cookie_jar=DummyCookieJar(),auto_decompress=False,trust_env=False,
                             timeout=ClientTimeout(total=None,sock_connect=8)) as session:
        app['session']=session
        task=asyncio.create_task(index_loop(app))
        yield
        app['batch'].stop.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):await task


@web.middleware
async def handle_failure(req,handler):
    try:
        return await handler(req)
    except (ClientError,TimeoutError):
        return failed(502,'播放服务尚未就绪')


if __name__=='__main__':
    app=web.Application(middlewares=[handle_failure],client_max_size=1024*1024)
    app.cleanup_ctx.append(lifetime)
    app.router.add_get('/studio/health',health)
    registration_routes(app)
    app.router.add_get('/studio/api/genres',genres,allow_head=False)
    app.router.add_post('/studio/api/lyrics/report',report_lyrics)
    app.router.add_get('/studio/api/batch',studio,allow_head=False)
    app.router.add_post('/studio/api/batch',studio)
    app.router.add_post('/studio/api/batch/cancel',studio)
    app.router.add_get('/studio/api/tracks',studio,allow_head=False)
    app.router.add_get('/studio/api/tracks/{key}/candidates',studio,allow_head=False)
    app.router.add_post('/studio/api/tracks/{key}/candidates',studio)
    app.router.add_get('/studio/api/tracks/{key}/preview',studio,allow_head=False)
    app.router.add_post('/studio/api/tracks/{key}/review',studio)
    app.router.add_post('/studio/api/tracks/{key}/import',studio)
    app.router.add_route('*','/{path:.*}',handler)
    web.run_app(app,host='0.0.0.0',port=8080,access_log=None,handler_cancellation=True)
