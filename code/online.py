"""One low-priority writer. Night mode overlaps more independent network waits."""
import asyncio, concurrent.futures,json,time,sqlite3,logging,threading
from collections import deque
from contextlib import closing
from pathlib import Path
import cover_review, reindex, scan
from libdb import state,put,log,pack,digest,access,guard,connect,Changed,DATA
from remote_assets import eligible,Paused,Temporary,Cooling,Fetch
from aiohttp import web

def setup(c):
    cover_review.setup(c)
    c.executescript("""
        CREATE TABLE IF NOT EXISTS xb_remote(
            id TEXT, kind TEXT, status TEXT, priority INTEGER, due INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0,
            provider TEXT DEFAULT '', reason TEXT DEFAULT '', ts INTEGER DEFAULT 0, PRIMARY KEY(id,kind));
        CREATE INDEX IF NOT EXISTS xb_remote_pick ON xb_remote(status,priority DESC,due);
        CREATE INDEX IF NOT EXISTS xb_remote_due ON xb_remote(status,due);
        CREATE INDEX IF NOT EXISTS xb_kind_pending ON xb_remote(kind,priority DESC,due) WHERE status='pending';
        CREATE INDEX IF NOT EXISTS xb_kind_retry ON xb_remote(kind,due) WHERE status='retry';
        CREATE INDEX IF NOT EXISTS xb_remote_count ON xb_remote(status,kind,id);
        CREATE TABLE IF NOT EXISTS xb_online_log(id TEXT,kind TEXT,ts INTEGER,provider TEXT,record_id TEXT,
            revision TEXT,prior_meta TEXT,prior_doc TEXT,prior_key TEXT,PRIMARY KEY(id,kind,revision));
        CREATE TABLE IF NOT EXISTS xb_lyric_audit(id TEXT,revision TEXT,prior_candidate TEXT,PRIMARY KEY(id,revision));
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

class PlaybackWindow:
    """Share only a busy-until time. No account, path, or listening data."""
    def __init__(self):
        self.pending=0
        self.task=None
        self.last=0

    @staticmethod
    def _mark(until):
        with closing(connect()) as db, db:
            db.execute("PRAGMA busy_timeout=400")
            db.execute("""INSERT INTO state VALUES('stream_until',?)
                ON CONFLICT(k) DO UPDATE SET v=excluded.v
                WHERE CAST(v AS INTEGER)<CAST(excluded.v AS INTEGER)""",(str(until),))

    async def _send(self):
        try:
            while self.pending>self.last:
                until=self.pending
                await asyncio.to_thread(self._mark,until)
                self.last=until
        except (sqlite3.Error,OSError):
            logging.warning('Player activity marker unavailable')

    def touch(self,duration=0):
        # A phone may buffer the entire track in the first request.
        try:seconds=min(14400,max(0,int(float(duration or 0))))
        except (ValueError,TypeError,OverflowError):seconds=0
        until=int(time.time())+max(300,seconds+60)
        if until<=self.last+20:return
        self.pending=max(until,self.pending)
        if not self.task or self.task.done():
            self.task=asyncio.create_task(self._send())


def pace(c,now):
    """Estimate a first pass, independent of hit rate, artwork and old misses."""
    try:
        samples=json.loads(state(c,'lyric_pace','[]'))
        if not samples or not 0<=now-samples[-1][0]<=180:return {}
        first,last=samples[0],samples[-1]
        elapsed=last[0]-first[0]
        seen=first[1]-last[1]
        rate=round(seen*3600/elapsed) if elapsed>=600 and seen>=20 else None
        return dict(untried=last[1],per_hour=rate,window=elapsed,
                    hours=round(last[1]/rate,1) if rate and last[1] else None)
    except (ValueError,TypeError,IndexError,KeyError):return {}

def status(c):
    counts={(a,b):n for a,b,n in c.execute('SELECT status,kind,count(*) FROM xb_remote GROUP BY status,kind')}
    def count(k):return sum(n for (s,_),n in counts.items() if s==k)
    # Report active issues by task, never show a cover outage as a lyric failure.
    troubles={}
    if count('retry'):
        for kind,reason in c.execute("""SELECT kind,reason FROM xb_remote WHERE status='retry'
                         AND reason NOT IN ('local_check','') ORDER BY ts DESC"""):
            if kind in ('lyrics','cover'):troubles.setdefault(kind,reason)
    enabled=allowed(c)
    left=count('pending')+count('retry')
    phase='已暂停' if not enabled else '资源保护暂停' if state(c,'paused') else (
        '联网补全中' if count('pending') else '等待重试' if left else '等待本地检查')
    now=int(time.time())
    live=enabled and not state(c,'paused') and 0<=now-int(state(c,'heartbeat') or 0)<15
    return dict(enabled=enabled,phase=phase,checked=sum(counts.values())-left-count('skip')-count('local'),pending=left,
        speed=pace(c,now) if live else {},night_mode=state(c,'night_mode') if live else '',
        lyrics=counts.get(('applied','lyrics'),0),covers=counts.get(('applied','cover'),0),
        lyric_pending=counts.get(('pending','lyrics'),0),lyric_retry=counts.get(('retry','lyrics'),0),
        lyric_skipped=counts.get(('skip','lyrics'),0),cover_pending=counts.get(('pending','cover'),0),
        cover_retry=counts.get(('retry','cover'),0),
        lyric_missing=counts.get(('missing','lyrics'),0),
        lyric_auto_by_source=dict(c.execute("""SELECT provider,count(*) FROM xb_remote
                                          WHERE kind='lyrics' AND status='applied' GROUP BY provider""")),
        cover_auto_by_source=dict(c.execute("""SELECT provider,count(*) FROM xb_remote
                                          WHERE kind='cover' AND status='applied' GROUP BY provider""")),
        lyric_review=c.execute('SELECT count(*) FROM studio_flags WHERE has_candidate=1').fetchone()[0],
        cover_review=c.execute('SELECT count(*) FROM xb_cover_review').fetchone()[0],
        retry=count('retry'),skipped=count('skip'),problems=troubles,
        last_error=' · '.join(('歌词' if kind=='lyrics' else '封面')+'重试 '+reason
                              for kind,reason in troubles.items()))

def attach(app,c):
    setup(c);cover_review.attach(app,c)
    with c:put(c,stream_until=max(int(time.time())+300,int(state(c,'stream_until') or 0)))
    async def toggle(req):
        if not req.get('admin'):raise web.HTTPForbidden()
        v=req['body'].get('enabled')
        if type(v)!=bool:raise web.HTTPBadRequest()
        with c:
            put(c,online_enabled=int(v),online_paused='' if v else 'manual')
            log(c,'online_toggle',req['user']+' '+str(v))
        return web.json_response(status(c))
    app.router.add_post('/api/admin/online',toggle)
    return PlaybackWindow()

BASE="""SELECT t.id,t.meta,t.tab,t.cover_key,t.has_candidate,t.lyric_status,
               f.path,f.ver,f.sig,f.stage,f.checked,f.attachments,l.doc,l.candidate,
               EXISTS(SELECT 1 FROM studio_reports p WHERE p.id=t.id AND p.done=0) AS reported,
               d.id AS edited FROM tracks t JOIN files f USING(id)
               JOIN lyrics l USING(id) LEFT JOIN studio_decision d USING(id)
               WHERE t.id=? AND NOT EXISTS(SELECT 1 FROM xb_todo WHERE id=t.id)"""
def old_candidate(r,m):
    # A second opinion must belong to the same recording and unedited revision.
    if not r['has_candidate'] or not r['candidate'] or r['edited'] or r['reported']:return False
    try:prev=json.loads(r['candidate'])
    except (TypeError,ValueError):return False
    return (isinstance(prev,dict) and prev.get('provider') in ('LRCLIB','网易云音乐') and prev.get('grade')=='review'
            and prev.get('reason')=='network' and prev.get('id')==r['id']
            and prev.get('basis')==m.get('lyric_revision') and bool(prev.get('revision'))
            and prev['revision']==m.get('candidate_revision'))

def local_gate(r):
    try:doc=json.loads(r['doc'] or '{}')
    except (TypeError,ValueError):return False
    if not isinstance(doc,dict) or doc.get('lines'):return False
    if r['lyric_status']=='none':return doc.get('reason') in (None,'','no_sources')
    return r['lyric_status']=='review' and doc.get('reason') in (
        'legacy_credits_missing','ambiguous_encoding','timestamp_order','malformed_marker')

def upgrade_lyrics(c):
    """Queue one gentle second pass on old misses. Leave review data intact until success."""
    if state(c,'lyrics_v2'):return
    cursor=int(state(c,'lyrics_v2_cursor') or 0)
    rows=c.execute("""SELECT rowid,id,status FROM xb_remote WHERE rowid>? AND kind='lyrics'
                    AND ((status='candidate' AND provider='LRCLIB')
                    OR (status='missing' AND reason='no_match')) ORDER BY rowid LIMIT 48""",(cursor,)).fetchall()
    with c:
        c.execute('BEGIN IMMEDIATE')
        for pos,key,status_ in rows:
            r=c.execute(BASE,(key,)).fetchone()
            if not r or r['edited'] or r['reported']:continue
            m=json.loads(r['meta'])
            if not needed(r,m,'lyrics'):continue
            if status_=='candidate' and not old_candidate(r,m):continue
            priority=25
            if status_=='candidate':
                # Identity conflicts keep the original candidate for a human.
                if not local_gate(r):continue
                priority=40+10*(m.get('candidate_status')=='synced')+5*(r['lyric_status']=='none')
            c.execute("""UPDATE xb_remote SET status='pending',priority=?,due=0,reason='recheck'
                         WHERE rowid=? AND id=? AND kind='lyrics' AND status=?""",(priority,pos,key,status_))
        if rows:put(c,lyrics_v2_cursor=rows[-1][0])
        if len(rows)<48:put(c,lyrics_v2=1)

def second_pass(c):
    """One restartable pass over past misses. Never clear a candidate on failure."""
    if state(c,'assets_v3') or not state(c,'lyrics_v2'):return
    cursor=int(state(c,'assets_v3_cursor') or 0)
    before=int(state(c,'assets_v3_started') or time.time())
    rows=c.execute("""SELECT rowid,id,kind,status FROM xb_remote WHERE rowid>? AND ts<?
        AND ((status='missing' AND reason='no_match') OR
             (status='candidate' AND kind='lyrics' AND provider IN ('LRCLIB','网易云音乐')))
        ORDER BY rowid LIMIT 32""",(cursor,before)).fetchall()
    queue=[]
    for pos,key,kind,status_ in rows:
        r=c.execute(BASE,(key,)).fetchone()
        if not r or r['edited'] or r['reported']:continue
        m=json.loads(r['meta'])
        if not needed(r,m,kind) or (kind=='lyrics' and not local_gate(r)):continue
        if status_=='candidate' and not old_candidate(r,m):continue
        # Mix the second pass into the ordinary queue; playback keeps priority.
        queue.append((pos,key,kind,status_,before))
    with c:
        c.executemany("""UPDATE xb_remote SET status='pending',reason='second_opinion',due=0,
            priority=15 WHERE rowid=? AND id=? AND kind=? AND status=? AND ts<?""",queue)
        put(c,assets_v3_started=before)
        if rows:put(c,assets_v3_cursor=rows[-1][0])
        if len(rows)<32:put(c,assets_v3=1)

def needed(r,m,kind):
    locks=set(m.get('locks') or ())
    if r['tab']!='audio' or not r['checked'] or r['stage']!=1 or not eligible(m) or kind in locks:return False
    assisted=bool(m.get('assist_basis') and m['assist_basis']==m.get('lyric_revision'))
    if r['edited'] and not locks and not assisted:return False
    if kind=='lyrics' and r['edited'] and not assisted and locks-{'cover'}:return False
    if kind=='lyrics':
        return (not r['reported'] and r['lyric_status'] in ('review','none') and bool(m.get('lyric_revision'))
                and ((not r['has_candidate'] and r['candidate'] is None) or old_candidate(r,m)))
    return not r['cover_key']

def enqueue(c,k,urgent=False):
    r=c.execute(BASE,(k,)).fetchone()
    if not r or r['tab']!='audio' or r['stage']!=1 or not r['checked']:return
    m=json.loads(r['meta'])
    for kind in ('lyrics','cover'):
        if (kind=='lyrics' and r['lyric_status'] in ('synced','static')) or (kind=='cover' and r['cover_key']):continue
        valid=needed(r,m,kind)
        pri=100 if urgent else 20
        c.execute("""INSERT INTO xb_remote(id,kind,status,priority) VALUES(?,?,?,?)
                     ON CONFLICT(id,kind) DO UPDATE SET status=excluded.status,due=0,
                       priority=max(priority,excluded.priority),reason=''
                     WHERE xb_remote.status='retry' AND xb_remote.reason='local_check'""",
                  (k,kind,'pending' if valid else 'skip',pri))

def mark(c,k,kind,status,provider='',reason='',delay=0):
    now=int(time.time())
    c.execute("""UPDATE xb_remote SET status=?,provider=?,reason=?,ts=?,due=?,attempts=attempts+1
              WHERE id=? AND kind=?""",(status,provider,reason,now,now+delay,k,kind))
    if status=='retry':put(c,net_error=reason)

def defer(c,k,kind,reason,delay):
    """Neither a blocked provider nor an unfinished local job is a failed lookup."""
    now=int(time.time())
    c.execute("""UPDATE xb_remote SET status='retry',ts=?,due=?,reason=?
                 WHERE id=? AND kind=?""",(now,now+delay+1,reason,k,kind))

def changed(c,k,kind,current=None):
    if c.execute('SELECT 1 FROM xb_todo WHERE id=?',(k,)).fetchone():
        defer(c,k,kind,'local_check',30)
    elif (current and not current['edited'] and
          needed(current,json.loads(current['meta']),kind)):
        # The new local snapshot may already have committed while the old
        # lookup was in flight. Discard the response and fetch against it anew.
        defer(c,k,kind,'local_check',5)
    else:mark(c,k,kind,'skip',reason='changed')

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
    m=json.loads(original)
    if (not r or r['meta']!=original or not needed(r,m,kind)
            or (kind=='lyrics' and (r['doc']!=snapshot['doc'] or r['candidate']!=snapshot['candidate']))
            or any(r[field]!=snapshot[field] for field in ('path','ver','sig','attachments'))):
        changed(c,k,kind,r);return
    if kind=='lyrics' and r['has_candidate'] and (not data or data['grade']!='exact' or not local_gate(r)):
        mark(c,k,kind,'candidate',m.get('candidate_provider') or 'LRCLIB','kept_for_review');return
    if not data:
        mark(c,k,kind,'missing',reason='no_match');return
    if not unchanged:
        mark(c,k,kind,'skip',reason='stale');return
    exact=data['grade']=='exact'
    if kind=='lyrics' and not local_gate(r):
        exact=False
        data=dict(data,grade='review',match_note='本地歌词信息存在冲突，须人工核对')
    provider=data['provider']
    revision=digest([k,r['ver'],kind,provider,data['record_id'],m['lyric_revision']])
    if kind=='lyrics':
        revision=digest(['lyrics-v2',revision,data['status'],data['lines'],exact])
        doc=dict(data,id=k,basis=m['lyric_revision'],revision=revision,reason='network',lang=m.get('language') or 'und')
        if exact:
            if r['candidate']:
                c.execute('INSERT INTO xb_lyric_audit VALUES(?,?,?)',(k,revision,r['candidate']))
            for field in ('candidate_revision','candidate_provider','candidate_status','match_note'):
                m.pop(field,None)
            m.update(lyric_source=provider,lyric_revision=revision,lyric_status=doc['status'])
            c.execute("UPDATE lyrics SET doc=?,candidate=NULL WHERE id=?",(pack(doc),k))
            c.execute("UPDATE tracks SET has_candidate=0,lyric_status=?,meta=? WHERE id=?",(doc['status'],pack(m),k))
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
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='xb_av_identity'").fetchone():
            import listen_order
            listen_order.load_corrections(c)
        self.c=c;self.fetch=Fetch(check)
        self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=3,thread_name_prefix='text-art')
        self.future=None;self.next=0;self.fresh=0;self.primary=0
        self.extra=None;self.third=None
        self.quiet=deque(maxlen=140)
        self.observed=0;self.mode=None;self.sample_at=0;self.refill=False
        self.wakeup=threading.Event()
    def wait(self):
        # The future callback only wakes the owner. It never touches SQLite.
        self.wakeup.wait(.12 if self.refill else .45 if self.future or self.extra or self.third else 3)
        self.wakeup.clear()
    def sample(self,now):
        if now<self.sample_at:return
        self.sample_at=now+120
        c=self.c
        if not state(c,'remote_migrated'):return
        left=c.execute("""SELECT count(*) FROM xb_remote WHERE status='pending'
                          AND kind='lyrics' AND attempts=0""").fetchone()[0]
        try:
            samples=[[int(t),int(n)] for t,n in json.loads(state(c,'lyric_pace','[]'))
                     if 0<now-int(t)<=3600]
        except (ValueError,TypeError):samples=[]
        if samples and (left>samples[-1][1] or now-samples[-1][0]>240):samples=[]
        with c:put(c,lyric_pace=pack(samples[-30:]+[[now,left]]))

    def slots(self,now):
        c=self.c
        hour=time.localtime(now).tm_hour
        night=hour>=23 or hour<7
        cpu=float(state(c,'host_cpu') or 100)
        ram=float(state(c,'host_memory') or 100)
        io=float(state(c,'host_iowait') or 100)
        pressure=state(c,'scan_pressure')
        busy=(pressure not in ('0','1') or cpu>=62 or ram>=87 or io>=15
              or c.execute("SELECT 1 FROM xb_todo LIMIT 1").fetchone() is not None)
        playing=now<int(state(c,'stream_until') or 0)
        ready=(night and not busy and not playing and state(c,'stream_until')!=''
               and 0<=now-int(state(c,'heartbeat') or 0)<8 and ram<86 and io<10
               and not c.execute("SELECT 1 FROM xb_remote WHERE status='pending' AND priority>=90 LIMIT 1").fetchone())
        if not ready or not 0<=now-self.observed<=8:self.quiet.clear()
        if ready and self.observed!=now:self.quiet.append((now,cpu,io))
        self.observed=now
        while self.quiet and now-self.quiet[0][0]>128:self.quiet.popleft()
        boost=(ready and self.quiet and now-self.quiet[0][0]>=120
               and sum(s[1] for s in self.quiet)<50*len(self.quiet)
               and sum(s[2] for s in self.quiet)<6*len(self.quiet))
        mode=('播放优先' if playing else '负载保护' if busy else '夜间加速' if boost else
              '夜间等待空闲' if night else '常速')
        if self.mode!=mode:
            self.mode=mode
            with c:put(c,night_mode=mode)
        return 1 if busy or playing else 3 if boost else 2

    def next_job(self,blocked=(),exclude=None):
        if len(blocked)==2:return
        where=' AND kind=?' if blocked else ''
        params=('cover' if 'lyrics' in blocked else 'lyrics',) if blocked else ()
        if exclude:
            ids=(exclude,) if isinstance(exclude,str) else tuple(exclude)
            where+=' AND id NOT IN ('+','.join('?' for _ in ids)+')';params+=ids
        def head(extra=''):
            return self.c.execute("SELECT id,kind,attempts,priority,reason FROM xb_remote WHERE status='pending'"
                                  +extra+where+" ORDER BY priority DESC,due,rowid LIMIT 1",params).fetchone()
        pending=head()
        if pending and pending[3]==20 and pending[4]=='second_opinion':
            # Earlier deployments put all old misses ahead of every untried song.
            # Move only the queued background rechecks. Never lower a play request.
            with self.c:
                self.c.execute("""UPDATE xb_remote SET priority=15
                        WHERE status='pending' AND priority=20 AND reason='second_opinion'""")
            pending=head()
        # Leave a slot for the oldest due job even under sustained foreground demand.
        if not pending or self.fresh>=(8 if pending[3]>=90 else 3):
            retry=self.c.execute("SELECT id,kind,attempts,reason FROM xb_remote WHERE status='retry' AND due<=?"
                                 +where+" ORDER BY due,rowid LIMIT 1",(int(time.time()),*params)).fetchone()
            # A throttled fallback for artwork must not take every fourth slot.
            if retry and (not pending or self.fresh>=8 or not (retry[1]=='cover' and
                          (retry[3] or '').startswith('MusicBrainz'))):
                self.fresh=0
                return retry[:3]
        if pending:
            if 15<pending[3]<90:
                if self.primary>=4:
                    pending=head(' AND priority=15') or pending
                    self.primary=0
                if pending[3]>15:self.primary+=1
            self.fresh=min(8,self.fresh+1)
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
        # Only this thread reads and commits jobs. Completed network calls
        # carry immutable snapshots and are checked again inside save().
        active=[x for x in ((self.future,self.job) if self.future else None,self.extra,self.third) if x]
        active.sort(key=lambda x:not x[0].done())
        if active:self.future,self.job=active[0]
        self.extra=active[1] if len(active)>1 else None
        self.third=active[2] if len(active)>2 else None
        self.refill=False
        done=self.future is not None and self.future.done()
        if not done and time.monotonic()<self.next:return
        self.next=time.monotonic()+.11
        c=self.c
        try:
            if not allowed(c) or state(c,'paused') or (DATA/'pause').exists():
                self.quiet.clear()
                return
            if done:
                f=self.future;self.future=None
                k,kind,attempts,snapshot=self.job
                try:
                    data=f.result()
                    unchanged=not data or current_file(snapshot,kind)
                    with c:
                        c.execute('BEGIN IMMEDIATE')
                        if allowed(c) and not state(c,'paused'):save(c,k,kind,snapshot['meta'],data,snapshot,unchanged)
                except Paused:return
                except Cooling as e:
                    with c:defer(c,k,kind,str(e),e.delay)
                except Exception as e:
                    why=str(e) if isinstance(e,Temporary) else '来源数据需重试 '+type(e).__name__
                    with c:mark(c,k,kind,'retry',reason=why,delay=min(43200,240*2**min(8,attempts)))
            self.seed()
            upgrade_lyrics(c)
            if not self.future:second_pass(c)
            if not self.future and self.extra:
                self.future,self.job=self.extra
                self.extra,self.third=self.third,None
            now=int(time.time())
            limit=self.slots(now)
            self.sample(now)
            current=active[1:] if done else active
            if len(current)>=limit or any(f.done() for f,_ in current):return
            blocked=self.fetch.blocked()
            exclude=tuple(ticket[0] for _,ticket in current)
            # The extra night slot favors lyrics, without displacing a foreground job.
            if limit==3 and len(current)==2 and 'lyrics' not in blocked:
                job=self.next_job({'cover'},exclude)
            else:job=None
            if not job:job=self.next_job(blocked,exclude)
            if not job:return
            k,kind,attempts=job
            r=c.execute(BASE,(k,)).fetchone()
            if not r or not needed(r,json.loads(r['meta']),kind):
                with c:changed(c,k,kind)
                return
            m=json.loads(r['meta'])
            ticket=k,kind,attempts,r
            future=self.pool.submit(getattr(self.fetch,kind),m)
            if self.extra:self.third=future,ticket
            elif self.future:self.extra=future,ticket
            else:self.future,self.job=future,ticket
            self.refill=len(current)+1<limit
            future.add_done_callback(lambda _:self.wakeup.set())
        except Exception as e:
            c.rollback()
            self.next=time.monotonic()+12
            print('online scheduler',type(e).__name__,flush=True)
