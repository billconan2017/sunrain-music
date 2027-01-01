"""Single-writer local extraction, with restartable checkpoints in the private catalog."""
from libdb import *
import online
import fcntl,archive_metadata,scan,reindex,projected,studio
from time import monotonic,sleep

def host():
    with open('/proc/meminfo') as f:m={a.split(':')[0]:int(a.split()[1]) for a in f}
    with open('/proc/stat') as f:a=list(map(int,f.readline().split()[1:9]))
    return sum(a),a[3]+a[4],100*(1-m['MemAvailable']/m['MemTotal']),a[4]

class Gate:
    def __init__(self):
        self.last=host();self.check=0;self.busy=0;self.memory=False
        self.io=0.;self.load=0.;self.playing_until=0.
        self.period=None
    def pressure(self):
        # /proc/stat is host-wide. Yield on disk pressure even if CPU looks idle.
        if self.io>=32 or self.load>=65 or self.last[2]>=88:return 2
        if self.io>=8 or self.load>=50 or monotonic()<self.playing_until:return 1
        return 0
    def rates(self,c):
        now=monotonic()
        if self.period and now-self.period[0]<30:return {}
        current=(now,int(state(c,'classified','0')),int(state(c,'deep_done','0')))
        prior=self.period
        self.period=current
        if prior is None:return dict(seed_per_min='',deep_per_min='',rate_window_s=0)
        elapsed=now-prior[0]
        return dict(seed_per_min=round(max(0,current[1]-prior[1])*60/elapsed,1),
                    deep_per_min=round(max(0,current[2]-prior[2])*60/elapsed,1),
                    rate_window_s=round(elapsed))
    def wait(self,c):
        if monotonic()<self.check:return False
        paused=False
        while True:
            t,i,r,w=host();u,j,_,v=self.last;self.last=t,i,r,w
            if t-u>40:
                self.load=max(0,min(100,100*(1-(i-j)/(t-u))))
                self.io=.65*self.io+.35*max(0,min(100,100*(w-v)/(t-u)))
            load=self.load
            self.memory=r>=90 or (self.memory and r>=86)
            self.busy=min(4,self.busy+1) if load>=70 else (0 if load<58 else self.busy)
            reason='manual' if (DATA/'pause').exists() else 'memory' if self.memory else 'cpu' if self.busy>=4 else ''
            try:guard()
            except (OSError,Changed):reason='source'
            with c:put(c,host_memory=round(r,2),host_cpu=round(load,1),paused=reason,pause_reason=reason,
                       host_iowait=round(self.io,1),scan_pressure=self.pressure(),
                       heartbeat=int(time.time()),**self.rates(c))
            if not reason:break
            paused=True
            sleep(4)
        self.check=monotonic()+0.85
        return paused

def store(c,r,m,l,pic,deep=False,error=''):
    k=r['id']
    if deep:
        if c.execute("select 1 from studio_decision where id=? union all select 1 from tracks where id=? and (json_array_length(meta,'$.locks')>0 or has_candidate=1)",(k,k)).fetchone():
            c.execute("insert or replace into xb_failed values(?,?)",(k,'manual'));return False
        c.execute("delete from class_index where id=?",(k,))
        m['metadata_source']='local'
    if m['review']:l=dict(status='review',reason='unconfirmed',lines=[])
    elif m['form']!='单曲' or '纯音乐' in m['tags']:l=dict(status='none',reason='skip',lines=[])
    tab='review' if m['review'] else m['kind']
    m.update(id=k,cover=bool(pic),lyric_status=l['status'],lyric_revision=digest([r['ver'],l]))
    if m.get('bits_per_sample'):m['bit_depth']=m['bits_per_sample']
    if m.get('bitrate') and tab=='audio':m.update(bitrate_kbps=round(m['bitrate']/1000),bitrate_estimated=False)
    c.execute("""insert into tracks(id,tab,form,search,meta,lyric_status,cover_key) values(?,?,?,'',?,?,?)
      on conflict(id) do update set tab=excluded.tab,form=excluded.form,meta=excluded.meta,
        lyric_status=excluded.lyric_status,cover_key=excluded.cover_key""",
        (k,tab,m['form'],pack(m),l['status'],scan.art(c,pic)))
    c.execute('insert or replace into lyrics(id,doc) values(?,?)',(k,pack(l)))
    c.execute('update files set stage=?,error=?,checked=? where id=?',(2 if error else 1,error,int(time.time()) if deep else 0,k))
    if error:c.execute('insert or replace into xb_failed values(?,?)',(k,error))
    reindex.project(c,k,{},False)
    return True

def read_result(r):
    err=''
    try:m,l,p=scan.read(r)
    except (Changed,OSError,ValueError,OverflowError) as e:
        m,l,p=scan.fallback(r,'文件状态或读取异常');err=type(e).__name__
    if m.get('duration',0)<=0:
        err=err or 'unsupported'
        if err=='unsupported' and r['ext'] in ('dat','mpg'):
            m.update(reason='旧式 MPEG 视频，网页兼容性待核实',review=True)
    return r,m,l,p,err

def commit_results(c,results):
    """Never claim work before reading. A rollback leaves the whole batch queued."""
    done=0
    with c:
        c.execute('BEGIN IMMEDIATE')
        for r,m,l,p,err in results:
            # Studio may edit metadata, promote a job or replace the inventory while we read.
            job=c.execute("""SELECT t.priority,f.checked FROM xb_todo t JOIN files f USING(id)
                           WHERE t.id=? AND f.ver=? AND f.sig=? AND f.path=? AND f.attachments=?""",
                          (r['id'],r['ver'],r['sig'],r['path'],r['attachments'])).fetchone()
            if not job:continue
            c.execute('delete from xb_todo where id=?',(r['id'],))
            if not store(c,r,m,l,p,True,err):continue
            online.enqueue(c,r['id'],job[0]>=90)
            if not job[1]:done+=1
        if done:put(c,deep_done=int(state(c,'deep_done','0'))+done)

def urgent(c):
    return c.execute('SELECT 1 FROM xb_todo WHERE priority>=90 LIMIT 1').fetchone() is not None

def read_batch(c,g,net=None):
    """A short read window, then one commit. Never sleep or do media I/O under a writer lock."""
    g.wait(c)
    limit=(6,5,2)[g.pressure()]
    rows=c.execute("""SELECT f.*,t.priority FROM xb_todo t CROSS JOIN files f ON f.id=t.id
                      ORDER BY t.priority DESC,t.rowid DESC LIMIT ?""",(limit,)).fetchall()
    if not rows:return False
    results=[];start=monotonic()
    for r in rows:
        if results and (monotonic()-start>=1 or urgent(c)):break
        if r['priority']>=90:g.playing_until=monotonic()+45
        results.append(read_result(r))
        if r['priority']>=90 or (DATA/'pause').exists():break
        if net and net.future and net.future.done():
            # The I/O worker can finish during a slow batch. Commit its result
            # between reads, never inside the local batch's write transaction.
            if g.wait(c):return True
            net.tick()
    # Re-check the mount and pause gate after slow media access. On a remount
    # or a manual pause discard the buffer and let the checkpoint drive a fresh read.
    try:guard()
    except (Changed,OSError):
        g.check=0;g.wait(c);return True
    if (DATA/'pause').exists():
        g.check=0;g.wait(c);return True
    if g.wait(c):return True
    commit_results(c,results)
    if not urgent(c):sleep((.055,.16,.45)[g.pressure()])
    return True

def bootstrap(c,g):
    if state(c,'bootstrap')=='2':return
    # Establish a few browsable results in every shelf before traversing large artists.
    seen={}; chosen=[]
    for row in c.execute("select id,path,attachments from files where stage=0 and kind='audio' order by rowid"):
        part=row['path'].split('/')[1]
        n=seen.get(part,0)
        if n<10 or (n<15 and '.lrc' in row['attachments'].lower()):
            chosen.append(row['id']);seen[part]=n+1
    for k in chosen:
        g.wait(c)
        r=c.execute("select * from files where id=? and stage=0",(k,)).fetchone()
        if not r:continue
        with c:
            m=archive_metadata.seed(r['path'],r['kind'],r['ext'],r['size'])
            store(c,r,m,dict(status='none',lines=[],reason='pending'),None)
            c.execute('insert into xb_todo values(?,?)',(k,7 if '.lrc' in r['attachments'].lower() else 4))
            put(c,classified=int(state(c,'classified','0'))+1)
    with c:
        c.execute("""insert or ignore into xb_todo
                 select f.id,12 from files f join tracks t using(id)
                 where f.checked>0 and (f.ext in ('flac','ogg') or (f.kind='video' and t.tab='review'))""")
        c.execute("delete from xb_failed where id in (select id from xb_todo where priority=12)")
        put(c,bootstrap='2')

def main():
    low_priority()
    lock=(DATA/'scan.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    guard();c=connect();setup(c)
    c.execute('PRAGMA wal_autocheckpoint=4096')
    while not state(c,'indexed'):sleep(3)
    studio.setup(c)
    for sql in reindex.SCHEMA:c.execute(sql)
    projected.setup(c)
    net=online.Online(c)
    with c:
        put(c,parser_ver=reindex.PARSER_VER,phase='正在按来源目录归类',total=c.execute('select count(*) from files').fetchone()[0])
        log(c,'local_start')
    g=Gate()
    g.wait(c)
    bootstrap(c,g)
    if not state(c,'mv_layout_v2'):
        rows=list(c.execute("""SELECT t.id FROM tracks t JOIN files f USING(id)
            WHERE t.tab='video' AND f.path LIKE '视频/%MV/%'
              AND NOT EXISTS(SELECT 1 FROM studio_decision d WHERE d.id=t.id)"""))
        for i in range(0,len(rows),30):
            g.wait(c)
            with c:
                for row in rows[i:i+30]:reindex.project(c,row[0],{},False)
        with c:put(c,mv_layout_v2=1)
    if not state(c,'credit_check'):
        with c:
            c.execute("""insert or ignore into xb_todo select f.id,85 from files f join lyrics l using(id)
                join tracks t using(id) left join studio_decision s using(id)
                where f.checked>0 and s.id is null and (json_extract(l.doc,'$.reason')='legacy_credits_missing'
                or lower(f.path) like '%speed up%' or lower(t.meta) like '%speed up%' or f.ext in ('mpg','dat'))""")
            c.execute("delete from xb_failed where id in (select id from xb_todo where priority=85)")
            put(c,credit_check=1)
    with c:put(c,deep_done=c.execute('select count(*) from files where checked>0').fetchone()[0])
    g.period=None
    for kind in ('video','audio'):
        cursor='seed_'+kind;last=int(state(c,cursor,'0'))
        while True:
            g.wait(c);net.tick()
            if urgent(c):
                read_batch(c,g,net)
                g.wait(c);net.tick()
            rows=c.execute('select rowid,* from files where rowid>? and kind=? and stage=0 order by rowid limit 60',(last,kind)).fetchall()
            if not rows:break
            with c:
                for r in rows:
                    last=r['rowid']
                    m=archive_metadata.seed(r['path'],kind,r['ext'],r['size'])
                    store(c,r,m,dict(status='none',lines=[],reason='pending'),None)
                    priority=5 if '.lrc' in r['attachments'].lower() else 3 if kind=='video' or last%47==0 else 1
                    c.execute('insert into xb_todo values(?,?)',(r['id'],priority))
                n=int(state(c,'classified','0'))+len(rows)
                put(c,classified=n,**{cursor:last})
            if n%1200<60:print('indexed',n,flush=True)
            for _ in range(2):
                g.wait(c);net.tick()
                if not read_batch(c,g,net):break
            sleep(.024)
    with c:put(c,phase='限速读取本地封面与歌词',seeded=int(time.time()))
    while True:
        g.wait(c);net.tick()
        if not read_batch(c,g,net):break
    with c:
        put(c,phase='本地刮削已完成',finished=int(time.time()))
        log(c,'local_done')
    print('local done',flush=True)
    while True:
        g.wait(c);net.tick();net.wait()
if __name__=='__main__':main()
