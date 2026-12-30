# SPDX-License-Identifier: GPL-3.0-only
"""Listener routes. Navidrome authenticates the request and delivers every song."""
import asyncio
import base64
from contextlib import closing
from collections import Counter
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import parse_qs

from aiohttp import web, ClientTimeout
from enrichment import _key, _artists
from playback_guard import DATABASE

BEARER = 'X-ND-Authorization'
PLAYER = 'http://player:4533'
STORE = '/store/song-feedback.db'
NO_STORE = {'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}
GROUPS = [
    ('mix','DJ 串烧',r'串烧|串燒|连版|連版|megamix|mixtape'),
    ('dance','电子舞曲',r'dj|舞曲|慢摇|混音|电音|remix|club|dance|electro|house|trance|edm|disco'),
    ('live','现场版',r'现场|演唱会|(?<![a-z])live(?![a-z])'),
    ('instrumental','纯音乐',r'纯音乐|instrumental|轻音乐|古筝|钢琴曲|萨克斯|钢琴独奏'),
    ('duet','情歌对唱',r'情歌对唱|男女对唱|情歌對唱'),
    ('prairie','草原民歌',r'草原歌曲|草原金曲|草原风|民族歌曲|民歌|民族音乐'),
    ('folk','民谣',r'民谣|民謠|folk|country'),
    ('rock','摇滚',r'摇滚|搖滾|rock|metal|punk'),
    ('rap','说唱',r'说唱|嘻哈|hip[ -]?hop|\brap\b'),
    ('rnb','R&B / 灵魂乐',r'rhythm and blues|r&b|rnb|soul'),
    ('opera','戏曲',r'戏曲|粤剧|京剧|越剧|黄梅戏'),
    ('jazz','爵士 / 蓝调',r'爵士|jazz|blues'),
    ('classical','古典',r'古典|classical|交响'),
    ('ost','影视原声',r'原声带|影视|电影主题曲|片头曲|片尾曲|插曲|\bost\b|soundtrack'),
    ('guofeng','国风',r'国风|國風|古风|古風'),
    ('vocal','发烧人声',r'发烧人声|發燒人聲|a cappella|acapella'),
    ('cantonese','粤语',r'粤语|粵語|粤曲|cantopop'),
    ('pop','流行',r'流行|mandopop|pop|国语经典|新歌榜'),
    ('international','外语歌曲',r'欧美|国外新歌|外语歌曲|日韩歌曲|英文歌曲'),
    ('charts','网络热歌',r'抖音|网络热歌|快手热歌|原创新歌榜|原创音乐榜'),
]
LABELS = {k:n for k,n,_ in GROUPS}
LABELS['other']='未分类'
RULES = [(k,re.compile(pattern,re.I)) for k,_,pattern in GROUPS]


def classify(row):
    # Respect explicit tags, then version credits and finally the user's folders.
    # Untrusted tag text never becomes a new menu item.
    try:
        genres=json.loads(row['tags'] or '{}').get('genre',[])
    except (ValueError,TypeError,AttributeError):
        genres=[]
    actual=' '.join(str(t.get('value','')) for t in genres if isinstance(t,dict)) if isinstance(genres,list) else ''
    if re.search(r'www\.|\.com|https?:|下载|[^\x00-\x7f]{0,1}[\u0080-\u00ff]{3}',actual,re.I):
        actual=''
    # Legacy encoders commonly filled in ID3 genre zero (Blues) for every
    # song on a disc. Prefer an explicit style folder over that default.
    tag=(actual+' '+(row['genre'] or '')).strip()
    clues = [' '.join((row['title'] or '',row['artist'] or '',Path(row['path']).stem)),
             '' if tag.casefold()=='blues' else tag, row['album'] or '', str(Path(row['path']).parent),tag]
    for i,clue in enumerate(clues):
        for k,test in RULES:
            if k=='mix' and i>=2 and 'duration' in row.keys() and (row['duration'] or 0)<600:
                continue
            if i==0 and k not in ('mix','dance','live','instrumental','ost','cantonese'):
                continue
            if test.search(clue):
                return k
    return 'other'


async def authenticated(req):
    token = req.headers.get(BEARER,'')
    if not token.startswith('Bearer ') or len(token)>6000:
        raise web.HTTPUnauthorized()
    if req.headers.get('Sec-Fetch-Site')=='cross-site':
        raise web.HTTPForbidden()
    # Never grant a role from client-provided claims. Ask the player first and
    # get current permissions and library membership from the player's own DB.
    async with req.app['session'].get(PLAYER+'/api/song?_start=0&_end=1&missing=false',
            headers={BEARER:token,'Accept-Encoding':'identity'},
            allow_redirects=False, timeout=ClientTimeout(total=8)) as r:
        if r.status!=200 or not isinstance(await r.json(),list):
            raise web.HTTPUnauthorized()
        headers=dict(NO_STORE)
        if r.headers.get(BEARER):headers[BEARER]=r.headers[BEARER]
    try:
        claims=json.loads(base64.urlsafe_b64decode(token.split('.')[1]+'==='))
        return (str(claims['uid']),str(claims['sub'])),headers
    except (ValueError,IndexError,KeyError,TypeError):
        raise web.HTTPUnauthorized()


def user(db,identity):
    row=db.execute('SELECT id,user_name,is_admin FROM user WHERE id=? AND user_name=?',identity).fetchone()
    if not row:raise web.HTTPUnauthorized()
    return row


def browse(identity,group=None,query=None,dbfile=DATABASE):
    with closing(sqlite3.connect(dbfile,uri=True,timeout=3)) as db:
        db.row_factory=sqlite3.Row
        uid,_,admin=user(db,identity)
        sql=('SELECT m.id,m.path,m.title,m.artist,m.album,m.genre,m.tags,m.duration '
             'FROM media_file m WHERE m.missing=0 AND (? OR m.library_id IN '
             '(SELECT library_id FROM user_library WHERE user_id=?))')
        args=[admin,uid]
        if query and query.get('starred')=='true':
            sql+=' AND EXISTS(SELECT 1 FROM annotation a WHERE a.item_id=m.id AND a.user_id=? AND a.starred=1)'
            args.append(uid)
        rows=list(db.execute(sql,args))
    if not group:
        counts=Counter(classify(r) for r in rows)
        return [{'id':k,'name':v,'count':counts[k]} for k,v in LABELS.items() if counts[k]]
    if group not in LABELS:raise web.HTTPBadRequest()
    term=_key(query.get('title','')[:120])
    key=query.get('_sort','title')
    if key not in ('title','artist','duration'):key='title'
    rows=[r for r in rows if classify(r)==group and
          (not term or any(term in _key(r[k]) for k in ('artist','title','album')))]
    rows.sort(key=lambda r:(r['duration'] if key=='duration' else _key(r[key]),r['id']),
              reverse=query.get('_order')=='DESC')
    return [r['id'] for r in rows]


async def genres(req):
    identity,headers=await authenticated(req)
    rows=await asyncio.to_thread(browse,identity)
    return web.json_response({'genres':rows},headers=headers)


async def subset(req):
    identity,headers=await authenticated(req)
    q=dict(req.query)
    try:
        start=max(0,int(q.get('_start','0')))
        end=min(start+128,max(start+1,int(q.get('_end',start+60))))
    except ValueError:
        raise web.HTTPBadRequest()
    ids=await asyncio.to_thread(browse,identity,q['sunrainGenre'],q)
    page=ids[start:end]
    headers['X-Total-Count']=str(len(ids))
    data=[]
    if page:
        params=[('id',k) for k in page]+[('missing','false'),('_start','0'),('_end',str(len(page)))]
        async with req.app['session'].get(PLAYER+'/api/song',params=params,
                headers={BEARER:req.headers[BEARER],'Accept-Encoding':'identity'},
                allow_redirects=False,timeout=ClientTimeout(total=18)) as response:
            if response.status!=200:raise web.HTTPBadGateway()
            result={t['id']:t for t in await response.json() if t.get('id') in page}
            data=[result[k] for k in page if k in result]
    from displaytags import _rewrite
    from playback_guard import withdrawn
    raw=json.dumps(data,ensure_ascii=False).encode()
    body=await asyncio.to_thread(_rewrite,'song',raw,withdrawn)
    return web.Response(body=body or raw,content_type='application/json',headers=headers)


def fingerprint(raw):
    return hashlib.sha256((raw or '').encode()).hexdigest()


def feedback_db():
    con=sqlite3.connect(STORE,timeout=5)
    con.execute('CREATE TABLE IF NOT EXISTS feedback (owner TEXT,song TEXT,revision TEXT,'
                'created INTEGER,PRIMARY KEY(owner,song))')
    con.execute('CREATE TABLE IF NOT EXISTS corrected (song TEXT PRIMARY KEY,revision TEXT,body TEXT)')
    return con


def report(identity,song):
    with closing(sqlite3.connect(DATABASE,uri=True,timeout=3)) as db:
        uid,username,admin=user(db,identity)
        row=db.execute('SELECT lyrics FROM media_file WHERE id=? AND missing=0 AND '
             '(? OR library_id IN (SELECT library_id FROM user_library WHERE user_id=?))',
             (song,admin,uid)).fetchone()
        if not row:raise web.HTTPNotFound()
    with closing(feedback_db()) as db,db:
        db.execute('INSERT OR REPLACE INTO feedback VALUES(?,?,?,?)',
                   ('' if admin else username.casefold(),song,fingerprint(row[0]),int(time.time())))
    return 'library' if admin else 'personal'


async def report_lyrics(req):
    identity,headers=await authenticated(req)
    if req.content_type!='application/json':
        raise web.HTTPUnsupportedMediaType()
    try:
        data=await req.json()
    except ValueError:
        raise web.HTTPBadRequest()
    if not isinstance(data,dict) or not isinstance(data.get('id'),str) or not 1<=len(data['id'])<=120:
        raise web.HTTPBadRequest()
    scope=await asyncio.to_thread(report,identity,data['id'])
    return web.json_response({'ok':True,'scope':scope},headers=headers)


def usable(version,title,artist,duration):
    if not isinstance(version,dict):return False
    singer,name=version.get('displayArtist'),version.get('displayTitle')
    if name and (not isinstance(name,str) or _key(name)!=_key(title)):return False
    if singer and (not isinstance(singer,str) or _artists(singer)!=_artists(artist)):return False
    lines=version.get('line')
    if not isinstance(lines,list) or not lines:return False
    if not version.get('synced'):return True
    offset=version.get('offset') or 0
    if type(offset) not in (int,float) or abs(offset)>15000:return False
    prev=-1
    for line in lines:
        start=line.get('start') if isinstance(line,dict) else None
        if type(start) not in (int,float) or start-offset<prev or start-offset>duration*1000+1500:
            return False
        prev=start-offset
    return prev>0 and (duration<100 or prev>=duration*430)


def filter_lyrics(data,song,username):
    envelope=data.get('subsonic-response',{})
    if envelope.get('status')!='ok':return data
    versions=(envelope.get('lyricsList') or {}).get('structuredLyrics',[])
    if not isinstance(versions,list):versions=[versions]
    envelope['lyricsList']={'structuredLyrics':[]}
    with closing(sqlite3.connect(DATABASE,uri=True,timeout=3)) as db:
        row=db.execute('SELECT title,artist,duration,lyrics FROM media_file WHERE id=? AND missing=0',(song,)).fetchone()
    if not row:return data
    valid=[v for v in versions if usable(v,*row[:3])]
    if Path(STORE).is_file():
        with closing(feedback_db()) as db:
            if db.execute('SELECT 1 FROM feedback WHERE song=? AND owner IN (?,?) AND revision=?',
                          (song,'',username.casefold(),fingerprint(row[3]))).fetchone():
                return data
            if not valid:
                patch=db.execute('SELECT body FROM corrected WHERE song=? AND revision=?',
                                 (song,fingerprint(row[3]))).fetchone()
                if patch:
                    candidate=json.loads(patch[0])
                    if usable(candidate,*row[:3]):valid.append(candidate)
    envelope['lyricsList']['structuredLyrics']=valid
    return data


async def lyric_response(req,body,upstream):
    # Only apply the filter after the player's normal Subsonic authentication.
    args=parse_qs((body or b'').decode('utf8'))
    song=req.query.get('id') or args.get('id',[''])[0]
    username=req.query.get('u') or args.get('u',[''])[0]
    result=await asyncio.to_thread(filter_lyrics,await upstream.json(),song,username)
    return web.json_response(result,headers=NO_STORE)
