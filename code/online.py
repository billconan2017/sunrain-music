"""One low-priority scanner owns all SQLite changes; at most one outbound request."""
import concurrent.futures,json,time,sqlite3,logging
from contextlib import closing
from pathlib import Path
import cover_review, reindex, scan
from libdb import state,put,log,pack,digest,access,guard,connect,Changed,DATA
from remote_assets import eligible,Paused,Temporary,Fetch
from aiohttp import web

def setup(c):
    cover_review.setup(c)
    c.executescript("""
        CREATE TABLE IF NOT EXISTS xb_remote(
            id TEXT, kind TEXT, status TEXT, priority INTEGER, due INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0,
            provider TEXT DEFAULT '', reason TEXT DEFAULT '', ts INTEGER DEFAULT 0, PRIMARY KEY(id,kind));
        CREATE INDEX IF NOT EXISTS xb_remote_pick ON xb_remote(status,priority DESC,due);
        CREATE INDEX IF NOT EXISTS xb_remote_due ON xb_remote(status,due);
        CREATE INDEX IF NOT EXISTS xb_remote_count ON xb_remote(status,kind,id);
        CREATE TABLE IF NOT EXISTS xb_online_log(id TEXT,kind TEXT,ts INTEGER,provider TEXT,record_id TEXT,
            revision TEXT,prior_meta TEXT,prior_doc TEXT,prior_key TEXT,PRIMARY KEY(id,kind,revision));
        CREATE INDEX IF NOT EXISTS xb_checked ON files(checked) WHERE checked>0;
    """)

def allowed(c):
    return state(c,'online_enabled')=='1'

def check():
    with closing(connect(True)) as r:
        if not allowed(r) or state(r,'paused') or (DATA/'pause').exists():raise Paused()
    with open('/proc/meminfo') as f:mem={p.split(':')[0]:int(p.split()[1]) for p in f}
    if mem['MemAvailable']*10<=mem['MemTotal']:raise Paused()
    try:guard()
    except (Changed,OSError):raise Paused()

def status(c):
    counts={(a,b):n for a,b,n in c.execute('SELECT status,kind,count(*) FROM xb_remote GROUP BY status,kind')}
    def count(k):return sum(n for (s,_),n in counts.items() if s==k)
    enabled=allowed(c)
    left=count('pending')+count('retry')
    phase='已暂停' if not enabled else '资源保护暂停' if state(c,'paused') else (
        '联网补全中' if count('pending') else '等待重试' if left else '等待本地检查')
    return dict(enabled=enabled,phase=phase,checked=sum(counts.values())-left-count('skip')-count('local'),pending=left,
        lyrics=counts.get(('applied','lyrics'),0),covers=counts.get(('applied','cover'),0),
        lyric_review=c.execute('SELECT count(*) FROM studio_flags WHERE has_candidate=1').fetchone()[0],
        cover_review=c.execute('SELECT count(*) FROM xb_cover_review').fetchone()[0],
        retry=count('retry'),skipped=count('skip'),last_error=state(c,'net_error') if count('retry') else '')

def attach(app,c):
    setup(c);cover_review.attach(app,c)
    async def toggle(req):
        if not req.get('admin'):raise web.HTTPForbidden()
        v=req['body'].get('enabled')
        if type(v)!=bool:raise web.HTTPBadRequest()
        with c:
            put(c,online_enabled=int(v),online_paused='' if v else 'manual')
            log(c,'online_toggle',req['user']+' '+str(v))
        return web.json_response(status(c))
    app.router.add_post('/api/admin/online',toggle)

BASE="""SELECT t.id,t.meta,t.tab,t.cover_key,t.has_candidate,t.lyric_status,
               f.path,f.ver,f.sig,f.stage,f.checked,f.attachments,l.doc,
               d.id AS edited FROM tracks t JOIN files f USING(id)
               JOIN lyrics l USING(id) LEFT JOIN studio_decision d USING(id)
               WHERE t.id=? AND NOT EXISTS(SELECT 1 FROM xb_todo WHERE id=t.id)"""
def needed(r,m,kind):
    locks=set(m.get('locks') or ())
    if r['tab']!='audio' or not r['checked'] or r['stage']!=1 or not eligible(m) or kind in locks:return False
    if r['edited'] and not locks:return False
    if kind=='lyrics' and r['edited'] and locks-{'cover'}:return False
    if kind=='lyrics':
        return not r['has_candidate'] and r['lyric_status'] in ('review','none') and bool(m.get('lyric_revision'))
    return not r['cover_key']

def enqueue(c,k,urgent=False):
    r=c.execute(BASE,(k,)).fetchone()
    if not r or r['tab']!='audio' or r['stage']!=1 or not r['checked']:return
    m=json.loads(r['meta'])
    for kind in ('lyrics','cover'):
        if (kind=='lyrics' and r['lyric_status'] in ('synced','static')) or (kind=='cover' and r['cover_key']):continue
        valid=needed(r,m,kind)
        pri=100 if urgent else 20
        c.execute("INSERT OR IGNORE INTO xb_remote(id,kind,status,priority) VALUES(?,?,?,?)",
                  (k,kind,'pending' if valid else 'skip',pri))

def mark(c,k,kind,status,provider='',reason='',delay=0):
    now=int(time.time())
    c.execute("""UPDATE xb_remote SET status=?,provider=?,reason=?,ts=?,due=?,attempts=attempts+1
              WHERE id=? AND kind=?""",(status,provider,reason,now,now+delay,k,kind))
    if status=='retry':put(c,net_error=reason)

def current_file(r,kind):
    """Validate the inventory outside the SQLite write transaction."""
    try:
        with access(r['path'],json.loads(r['sig'])):pass
        if kind=='lyrics':
            for path,sig in json.loads(r['attachments']):
                if path.casefold().endswith('.lrc'):
                    with access(path,sig):pass
    except (Changed,OSError):return False
    return True

def save(c,k,kind,original,data,snapshot,unchanged):
    # Call only inside the short commit transaction after all network I/O.
    r=c.execute(BASE,(k,)).fetchone()
    if (not r or r['meta']!=original or not needed(r,json.loads(original),kind)
            or any(r[field]!=snapshot[field] for field in ('path','ver','sig','attachments'))):
        mark(c,k,kind,'skip',reason='changed');return
    if not data:
        mark(c,k,kind,'missing',reason='no_match');return
    m=json.loads(original)
    if not unchanged:
        mark(c,k,kind,'skip',reason='stale');return
    exact=data['grade']=='exact'
    if kind=='lyrics' and r['lyric_status']!='none':exact=False
    provider=data['provider']
    revision=digest([k,r['ver'],kind,provider,data['record_id'],m['lyric_revision']])
    if kind=='lyrics':
        doc=dict(data,id=k,basis=m['lyric_revision'],revision=revision,reason='network',lang=m.get('language') or 'und')
        if exact:
            m.update(lyric_source=provider,lyric_revision=revision,lyric_status=doc['status'])
            c.execute("UPDATE lyrics SET doc=? WHERE id=? AND candidate IS NULL",(pack(doc),k))
            c.execute("UPDATE tracks SET lyric_status=?,meta=? WHERE id=?",(doc['status'],pack(m),k))
        else:
            m.update(candidate_revision=revision,candidate_provider=provider,candidate_status=doc['status'])
            c.execute("UPDATE lyrics SET candidate=? WHERE id=?",(pack(doc),k))
            c.execute("UPDATE tracks SET has_candidate=1,meta=? WHERE id=?",(pack(m),k))
    else:
        art=scan.art(c,data['pic']);basis=cover_review.basis(m)
        if cover_review.decided(c,k,basis,art) or c.execute("SELECT 1 FROM xb_cover_review WHERE id=?",(k,)).fetchone():
            mark(c,k,kind,'skip',reason='reviewed');return
        if exact:
            m.update(cover=True,cover_source=provider)
            c.execute("UPDATE tracks SET cover_key=?,meta=? WHERE id=? AND cover_key IS NULL",(art,pack(m),k))
        else:
            c.execute("INSERT INTO xb_cover_review VALUES(?,?,?,?,?,?,?,?,?)",
                (k,revision,basis,art,provider,data['match_title'],data['match_artist'],data['match_album'],data['reason']))
    c.execute("INSERT INTO xb_online_log VALUES(?,?,?,?,?,?,?,?,?)",
       (k,kind,int(time.time()),provider,str(data['record_id']),revision,original,r['doc'] if kind=='lyrics' else None,r['cover_key']))
    if kind=='lyrics' or exact:reindex.project(c,k)
    mark(c,k,kind,'applied' if exact else 'candidate',provider)
    log(c,'online_'+kind,k+' '+('auto' if exact else 'review')+' '+provider)

class Online:
    def __init__(self,c):
        setup(c)
        self.c=c;self.fetch=Fetch(check)
        self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='text-art')
        self.future=None;self.next=0;self.fresh=0
    def next_job(self):
        # A limited provider should not block new lookups from another one.
        # Always service foreground requests first. Use all slots if only retries remain.
        pending=self.c.execute("""SELECT id,kind,attempts,priority FROM xb_remote WHERE status='pending'
                                ORDER BY priority DESC,due,rowid LIMIT 1""").fetchone()
        if not pending or (pending[3]<90 and self.fresh>=3):
            retry=self.c.execute("""SELECT id,kind,attempts FROM xb_remote WHERE status='retry' AND due<=?
                                   ORDER BY due,rowid LIMIT 1""",(int(time.time()),)).fetchone()
            if retry:
                self.fresh=0
                return retry
        if pending:
            self.fresh=min(3,self.fresh+1)
            return pending[:3]
    def seed(self):
        c=self.c
        if state(c,'remote_migrated'):return
        rows=list(c.execute("""SELECT f.id FROM files f WHERE f.checked>0 AND f.kind='audio'
                            AND f.stage=1 AND NOT EXISTS(SELECT 1 FROM xb_remote j WHERE j.id=f.id)
                            AND NOT EXISTS(SELECT 1 FROM xb_todo t WHERE t.id=f.id) LIMIT 45"""))
        with c:
            c.execute('BEGIN IMMEDIATE')
            for r in rows:
                enqueue(c,r[0])
                if not c.execute('select 1 from xb_remote where id=?',(r[0],)).fetchone():
                    c.execute("INSERT OR IGNORE INTO xb_remote(id,kind,status) VALUES(?,'local','local')",(r[0],))
            if len(rows)<45:put(c,remote_migrated=1)
    def tick(self):
        if time.monotonic()<self.next:return
        self.next=time.monotonic()+.24
        c=self.c
        try:
            if not allowed(c) or state(c,'paused'):return
            self.seed()
            if self.future:
                if not self.future.done():return
                f=self.future;self.future=None
                k,kind,attempts,snapshot=self.job
                try:
                    data=f.result()
                    unchanged=not data or current_file(snapshot,kind)
                    with c:
                        c.execute('BEGIN IMMEDIATE')
                        if allowed(c):save(c,k,kind,snapshot['meta'],data,snapshot,unchanged)
                except Paused:return
                except Exception as e:
                    why=str(e) if isinstance(e,Temporary) else '来源数据需重试 '+type(e).__name__
                    with c:mark(c,k,kind,'retry',reason=why,delay=min(43200,240*2**min(8,attempts)))
            job=self.next_job()
            if not job:return
            k,kind,attempts=job
            r=c.execute(BASE,(k,)).fetchone()
            if not r or not needed(r,json.loads(r['meta']),kind):
                with c:mark(c,k,kind,'skip',reason='changed')
                return
            m=json.loads(r['meta'])
            self.job=k,kind,attempts,r
            self.future=self.pool.submit(getattr(self.fetch,kind),m)
        except Exception as e:
            c.rollback()
            self.next=time.monotonic()+12
            print('online scheduler',type(e).__name__,flush=True)
