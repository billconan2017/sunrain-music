# SPDX-License-Identifier: GPL-3.0-only
"""Short-lived public catalog pages. SQLite remains authoritative.

Optional Redis endpoint configured only on the web service. No broad Redis
client commands: a bounded RESP2 exchange for GET/SET with expiry. A local
hit avoids network IO; slow/unavailable backends immediately fall back.
"""
import asyncio
from collections import OrderedDict
import hashlib
import hmac
import json
import os
from pathlib import Path
import time

MAX_PAGE=240*1024
TTL=65
def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')

def command(*parts):
    out=[b'*%d\r\n'%len(parts)]
    for p in parts:
        if not isinstance(p,bytes):p=str(p).encode()
        out.extend([b'$%d\r\n'%len(p),p,b'\r\n'])
    return b''.join(out)

async def reply(reader):
    line=await reader.readuntil(b'\r\n')
    if line==b'+OK\r\n':return True
    if line==b'$-1\r\n':return None
    if not line.startswith(b'$'):raise ValueError('unexpected cache reply')
    size=int(line[1:-2])
    if not 0<size<=MAX_PAGE+32:raise ValueError('cache record too large')
    block=await reader.readexactly(size+2)
    if block[-2:]!=b'\r\n':raise ValueError('malformed cache record')
    return block[:-2]

class RedisPages:
    def __init__(self,options):
        self.host=options['host']
        self.port=int(options.get('port',6379))
        self.number=int(options['db'])
        self.secret=bytes.fromhex(options['signing_key'])
        if not self.host or not 0<=self.number<=65535 or len(self.secret)!=32:
            raise ValueError('bad cache settings')
        self.prefix='xibao:catalog:v2:'+hashlib.sha256(self.secret).hexdigest()[:14]+':'
        password=options.get('password','')
        name=options.get('username','')
        self.login=([command('AUTH',name,password) if name else command('AUTH',password)] if password else [])
        self.login.append(command('SELECT',self.number))
        self.offline_until=0
        self.slots=asyncio.Semaphore(3)

    async def call(self,*args):
        r,w=await asyncio.open_connection(self.host,self.port,limit=2048)
        try:
            w.write(b''.join(self.login)+command(*args))
            await w.drain()
            for _ in self.login:
                if await reply(r) is not True:raise ValueError('cache configuration')
            return await reply(r)
        finally:
            w.close()

    async def transfer(self,key,data=None):
        if time.monotonic()<self.offline_until or self.slots.locked():return None
        tag=(self.prefix+hashlib.sha256(encode(key)).hexdigest()).encode()
        def sign(b):return hmac.digest(self.secret,tag+b,'sha256')
        try:
            async with self.slots:
                if data is not None:
                    return await asyncio.wait_for(self.call('SET',tag,sign(data)+data,'EX',TTL),.12)
                raw=await asyncio.wait_for(self.call('GET',tag),.12)
            if isinstance(raw,bytes) and len(raw)>32 and hmac.compare_digest(raw[:32],sign(raw[32:])):
                return raw[32:]
        except (OSError,ValueError,asyncio.TimeoutError,asyncio.IncompleteReadError,asyncio.LimitOverrunError):
            self.offline_until=time.monotonic()+20
        return None

def configured():
    path=Path(os.environ.get('XB_CACHE_FILE','/config/browse-cache.json'))
    try:
        return RedisPages(json.loads(path.read_text(encoding='utf-8')))
    except (OSError,TypeError,ValueError,KeyError):
        return None

def shareable(res,params):
    # Restrict keys even on authenticated requests. Never cache review, search,
    # history, ID lists, arbitrary URL parameters, or personalized filters.
    p=dict(params)
    if len(params)!=len(p) or p.get('tab','audio')!='audio':return
    if res=='stats' and not p:return (res,)
    if res=='explore' and p=={'compact':'1'}:return (res,'compact')
    if res=='facets' and set(p)<={'tab'}:return (res,'audio')
    if res=='artist' and set(p)<={'tab','name','limit'} and p.get('name') and p.get('limit','60')=='60':
        return (res,p['name'])
    if p.get('page','1')!='1':return
    if res in ('tracks','queue') and set(p)<={'tab','page','limit','sort','order'}:
        if p.get('sort','default')=='default' and p.get('order','') in ('','asc') and p.get('limit','60')=='60':
            return (res,'audio')
    if res in ('artists','albums') and set(p)<={'tab','page','limit','sort','order','artist_type','initial'}:
        if p.get('limit') in ('12','48'):return (res,tuple(sorted(p.items())))

def sanitize(result):
    page={k:v for k,v in result.items() if k!='user'}
    if 'tracks' in page:
        page['tracks']=[{k:v for k,v in t.items() if k!='favorite'} for t in page['tracks']]
    return page

def personalize(db,page,res,user):
    # Only the feed and artist view carry per-user favorite bits. Recheck
    # published membership as part of this cheap indexed lookup.
    if 'tracks' in page and page['tracks']:
        ids=[item['id'] for item in page['tracks']]
        rows=list(db.execute("""SELECT s.id, f.id IS NOT NULL
            FROM xb_song s LEFT JOIN favorites f ON s.id=f.id AND f.user=?
            WHERE s.tab='audio' AND s.id IN ("""+','.join('?' for _ in ids)+')',[user,*ids]))
        flags=dict(rows)
        if len(flags)!=len(ids):return None
        for item in page['tracks']:item['favorite']=bool(flags[item['id']])
    if res not in ('stats','explore','artist'):page['user']=user
    return page

class Pages:
    def __init__(self):
        self.backend=configured()
        self.memory=OrderedDict()
        self.stripes=[asyncio.Lock() for _ in range(64)]
    def put(self,key,body,ttl=12):
        self.memory[key]=(time.monotonic()+min(12,ttl),body)
        self.memory.move_to_end(key)
        if len(self.memory)>48:self.memory.popitem(last=False)
    async def get(self,key):
        hit=self.memory.get(key)
        if hit and hit[0]>time.monotonic():return json.loads(hit[1]),'memory'
        if self.backend:
            raw=await self.backend.transfer(key)
            if raw:
                until,doc=json.loads(raw)
                remaining=until-time.time()
                if remaining>0:
                    self.put(key,encode(doc),remaining)
                    return doc,'redis'
        return None,'sqlite'
    async def save(self,key,result):
        page=sanitize(result)
        raw=encode([int(time.time())+TTL,page])
        if len(raw)>MAX_PAGE:return
        self.put(key,encode(page))
        if self.backend:await self.backend.transfer(key,raw)
