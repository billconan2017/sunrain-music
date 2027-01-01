"""Shared database and no-follow, no-atime media readers for the private full lab."""
import os,sqlite3,json,stat,hashlib,contextlib,time
from pathlib import Path
DATA=Path('/data')
LIB=Path('/library')
DB=DATA/'full.sqlite'
def pack(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(obj):return hashlib.sha256(pack(obj).encode()).hexdigest()
def connect(ro=False):
    db=sqlite3.connect('file:'+str(DB)+('?mode=ro' if ro else '?mode=rwc'),uri=True,timeout=15)
    db.row_factory=sqlite3.Row
    db.execute('pragma cache_size=-8192')
    db.execute('pragma temp_store=memory')
    if ro:db.execute('pragma query_only=1')
    else:db.execute('pragma synchronous=NORMAL')
    return db
def setup(db):
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript("""
    CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY,v TEXT);
    CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,path TEXT UNIQUE,sig TEXT,attachments TEXT,ver TEXT,
      kind TEXT,ext TEXT,size INTEGER,stage INTEGER DEFAULT 0,error TEXT DEFAULT '', checked INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS pending ON files(stage);
    CREATE TABLE IF NOT EXISTS tracks(id TEXT PRIMARY KEY,tab TEXT,form TEXT,search TEXT,meta TEXT,
      lyric_status TEXT,cover_key TEXT,has_candidate INTEGER DEFAULT 0,remote INTEGER DEFAULT 0,
      attempts INTEGER DEFAULT 0,due INTEGER DEFAULT 0,note TEXT DEFAULT '');
    CREATE INDEX IF NOT EXISTS by_tab ON tracks(tab,form);
    CREATE INDEX IF NOT EXISTS by_state ON tracks(tab,lyric_status);
    CREATE INDEX IF NOT EXISTS inbox ON tracks(remote,due);
    CREATE TABLE IF NOT EXISTS lyrics(id TEXT PRIMARY KEY,doc TEXT,candidate TEXT);
    CREATE TABLE IF NOT EXISTS artwork(k TEXT PRIMARY KEY,bytes BLOB);
    CREATE TABLE IF NOT EXISTS exceptions(id INTEGER PRIMARY KEY,kind TEXT,path TEXT);
    CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,ts INTEGER,event TEXT,info TEXT);
    """)
def state(db,k,default=''):
    r=db.execute('select v from state where k=?',(k,)).fetchone()
    return r[0] if r else default
def put(db,**kw):db.executemany('insert or replace into state values(?,?)',[(k,str(v)) for k,v in kw.items()])
def log(db,event,info=''):db.execute('insert into audit(ts,event,info) values(?,?,?)',(int(time.time()),event,str(info)[:200]))
def signature(s):return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_atime_ns]
class Changed(Exception):pass
FLAGS=os.O_RDONLY|os.O_NOFOLLOW|os.O_NOATIME|os.O_CLOEXEC
DIR=FLAGS|os.O_DIRECTORY
def _open(path,flags,dir_fd=None):
    """O_NOATIME needs CAP_FOWNER; containers with cap_drop ALL get EPERM.
    Degrade to a plain read-only open instead of failing the whole file."""
    try:
        return os.open(path,flags,dir_fd=dir_fd) if dir_fd is not None else os.open(path,flags)
    except PermissionError:
        if flags&os.O_NOATIME:
            plain=flags&~os.O_NOATIME
            return os.open(path,plain,dir_fd=dir_fd) if dir_fd is not None else os.open(path,plain)
        raise
def guard():
    if os.getenv('XB_ROOTS'):
        sysroots=json.loads(os.environ['XB_ROOTS'])
        if sorted(sysroots)!=['视频','音频']:raise Changed('wrong roots')
        for sub,expected in sysroots.items():
            s=os.stat(LIB/sub,follow_symlinks=False)
            if not stat.S_ISDIR(s.st_mode) or [s.st_dev,s.st_ino]!=expected:raise Changed('wrong source')
            if not os.statvfs(LIB/sub).f_flag & os.ST_RDONLY:raise Changed('writable source')
        return sysroots['音频'][0]
    if not os.statvfs(LIB).f_flag&os.ST_RDONLY:raise Changed('writable')
    st=os.stat(LIB,follow_symlinks=False)
    if not stat.S_ISDIR(st.st_mode) or [st.st_dev,st.st_ino]!=json.loads(os.environ['LAB_ROOT']):raise Changed('disconnected')
    return st.st_dev
@contextlib.contextmanager
def access(path='',sig=None,folder=False):
    dev=guard()
    fd=_open(LIB,DIR)
    try:
        if path:
            components=path.split('/')
            if os.getenv('XB_ROOTS') and components[0] not in ('音频','视频'):raise Changed('outside')
            for i,p in enumerate(components):
                if not p or p.startswith(('.','#')) or (p.startswith('@') and (folder or i<len(components)-1)) or '\\' in p:raise Changed('invalid')
                sub=_open(p,DIR if folder or i<len(components)-1 else FLAGS|os.O_NONBLOCK,fd)
                os.close(fd)
                fd=sub
                if os.fstat(fd).st_dev!=dev:raise Changed('submount')
        if folder:yield fd
        else:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or signature(st)[:5]!=sig[:5]:raise Changed('stale')
            with os.fdopen(fd,'rb',closefd=False) as f:yield f
            if signature(os.fstat(fd))[:5]!=sig[:5]:raise Changed('modified')
    finally:os.close(fd)
def _cg(name):
    for base in ('/sys/fs/cgroup/','/sys/fs/cgroup/memory/','/sys/fs/cgroup/cpu,cpuacct/'):
        try:
            with open(base+name) as f:return f.read().strip()
        except OSError:continue
    return ''
def activity():
    """Load of *this container*, not of the NAS that hosts it.

    /proc/meminfo and /proc/stat always describe the host. Inside a small
    container they report the whole machine, so a busy NAS used to look like a
    busy scanner and the governor paused forever. cgroup v2 (v1 fallback) gives
    the limits that actually apply here; /proc is only the last resort.
    """
    now=time.monotonic()*1_000_000
    cpu=0
    for line in _cg('cpu.stat').splitlines():
        if line.startswith('usage_usec '):
            try:cpu=int(line.split()[1])
            except ValueError:cpu=0
    if not cpu:
        try:cpu=int(_cg('cpuacct.usage'))//1000
        except (TypeError,ValueError):cpu=0
    limit,cur=_cg('memory.max'),_cg('memory.current')
    if not limit:
        limit,cur=_cg('memory.limit_in_bytes'),_cg('memory.usage_in_bytes')
    try:
        limit,cur=int(limit),int(cur)
    except (TypeError,ValueError):
        limit=cur=0
    if not (0<limit<2**60 and cur>=0):
        m={p.split(':')[0]:int(p.split()[1]) for p in open('/proc/meminfo') if ':' in p}
        limit,cur=m['MemTotal']*1024,m['MemTotal']*1024-m['MemAvailable']*1024
    ram=100*cur/limit
    total=int(now)
    return total,total-cpu,ram
def low_priority():
    os.nice(12)
    try:
        import ctypes,platform
        if platform.machine()=='x86_64':ctypes.CDLL(None).syscall(251,1,0,3<<13)
    except Exception:pass

