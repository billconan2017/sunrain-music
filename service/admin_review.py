# SPDX-License-Identifier: GPL-3.0-only
"""HTTP helpers shared by the administrator console and the track queue."""
import asyncio
import os
import stat

from aiohttp import web

EDITABLE = {'title', 'artist', 'album', 'albumArtist', 'composer', 'track', 'year'}
MIME = {'.mp3':'audio/mpeg', '.flac':'audio/flac', '.wav':'audio/wav', '.ape':'audio/ape'}
PREVIEW_LIMIT = 8 * 1024 * 1024

# A browser navigation cannot attach the header kept by the native web UI.
# Resolve the live role before ever delivering the administrative document.
GATE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>曦宝music</title><body><p id="info">正在验证管理员身份…</p>
<script>
(async () => {
  if ((localStorage.getItem('locale') || '').startsWith('en')) {
    document.documentElement.lang = 'en'
    document.title = 'Xibao Music'
    document.getElementById('info').textContent = 'Verifying administrator access…'
  }
  const fallback = () => location.replace('/app/listen.html')
  const token = localStorage.getItem('token')
  if (!token || localStorage.getItem('is-authenticated') !== 'true') return fallback()
  const r = await fetch(location.pathname+'?gate=1', {
    cache:'no-store',redirect:'error',headers:{'X-ND-Authorization':'Bearer '+token}
  })
  if (r.status===401 || r.status===403) return fallback()
  if (!r.ok || r.headers.get('X-Sunrain-Admin') !== 'ok') throw Error()
  const html=await r.text()
  if (localStorage.getItem('token')!==token) return fallback()
  const renewed=r.headers.get('X-ND-Authorization')
  if (renewed) localStorage.setItem('token',renewed.replace(/^Bearer /i,''))
  document.open()
  document.write(html)
  document.close()
})().catch(()=>{document.getElementById('info').textContent='暂时不能打开管理页，请稍后刷新。'})
</script></body></html>"""


def validate_fields(raw):
    if not isinstance(raw,dict) or set(raw)-EDITABLE:
        raise ValueError('请核对标签字段')
    if any(not isinstance(v,str) or len(v)>512 or any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in v)
           for v in raw.values()):
        raise ValueError('字段过长或含有无效字符')
    return {k:v.strip() for k,v in raw.items()}


def preview(lib,key):
    item,src=lib.lookup(key)
    mime=MIME.get(src.suffix.lower())
    if not mime:
        raise ValueError('浏览器暂不支持此格式')
    with os.fdopen(os.open(src,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK),'rb') as handle:
        before=os.fstat(handle.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('文件类型不支持')
        if lib.inplace and item.get('_scanVersion') and tuple(item['_scanVersion']) != (
                before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns):
            raise ValueError('原文件已变化，请刷新后试听')
        data=handle.read(PREVIEW_LIMIT)
        if os.fstat(handle.fileno()).st_ctime_ns!=before.st_ctime_ns:
            raise ValueError('原文件已变化，请刷新后试听')
    return data,mime


async def review_request(req,lib,job,key,headers):
    if req.method == 'GET':
        data,mime=await asyncio.to_thread(preview,lib,key)
        return web.Response(body=data,content_type=mime,headers=headers)
    if req.content_type!='application/json':
        raise ValueError('需要 JSON')
    body=await req.json()
    if not isinstance(body,dict) or set(body)-{'action','version','fields','reason','inplace'}:
        raise ValueError('请求格式错误')
    if body.get('inplace') is not lib.inplace:
        return web.json_response({'message':'整理方式已改变，请先刷新'},status=409,headers=headers)
    action=body.get('action')
    version=body.get('version')
    reason=body.get('reason','')
    if action not in ('approve','reject','resubmit') or not isinstance(version,str) or not 1<=len(version)<=256:
        raise ValueError('审核动作或版本不正确')
    if not isinstance(reason,str) or len(reason)>160 or any(0xd800<=ord(c)<=0xdfff for c in reason):
        raise ValueError('退回原因请限制在 160 字以内')
    state=job.get() if job.busy() else {}
    enriching=state.get('pendingAuto') and state.get('phase')=='enrich'
    if (job.busy() and not enriching) or lib.indexing or lib.dedup_pending:
        return web.json_response({'message':'还在扫描或整理，请稍后再提交'},status=409,headers=headers)
    fields=validate_fields(body.get('fields',{}))
    if action=='reject' and (fields or not reason.strip()):
        raise ValueError('退回时请只填写原因')
    result=await asyncio.to_thread(lib.review,key,action,version,fields,reason.strip())
    return web.json_response(result,headers=headers)
