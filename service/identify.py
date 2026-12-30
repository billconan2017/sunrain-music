"""Local Chromaprint indexing. No audio or fingerprint leaves the NAS."""
import collections, concurrent.futures, json, math, os, re, sqlite3, struct, subprocess, time
from pathlib import Path
from functools import lru_cache
from indexer import identity, plain, ROOTS

def fp_job(record):
    key,src=record
    try:
        p=subprocess.run([os.getenv('FPCALC','/usr/local/bin/fpcalc'),'-json','-raw','-length','48',str(src)],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=18)
        result=json.loads(p.stdout)
        raw=result['fingerprint']
        if not 40<=len(raw)<=450 or len(set(raw))<14:return key,b''
        return key,struct.pack('<%dI'%len(raw),*(v&0xffffffff for v in raw))
    except (OSError,ValueError,subprocess.SubprocessError,KeyError,TypeError):
        return key,b''

def audio_db(path):
    db=sqlite3.connect(path,timeout=40)
    db.execute('CREATE TABLE IF NOT EXISTS chroma (id TEXT PRIMARY KEY, fp BLOB NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS content_hash (id TEXT PRIMARY KEY, digest TEXT)')
    return db

def jobs(items,done):
    # Compare close durations across the whole library even if the filenames disagree.
    data=sorted((t['duration'],k) for k,(t,_,_) in items.items() if t['duration']>=10)
    kinds=collections.Counter(t.get('_sample','') for t,_,_ in items.values())
    work=[]
    for i,(secs,k) in enumerate(data):
        if k in done:continue
        t,source,_=items[k]
        repeated=t.get('_sample') and kinds[t['_sample']]>1
        if repeated or (i and secs-data[i-1][0]<=2.1) or (i+1<len(data) and data[i+1][0]-secs<=2.1):
            work.append((0 if repeated else 1,k,source))
    return [(k,source) for _,k,source in sorted(work,key=lambda x:x[0])]

def fill(db,work,threads=1,report=None):
    with concurrent.futures.ThreadPoolExecutor(max_workers=threads) as pool:
        for n in range(0,len(work),24):
            with db:db.executemany('INSERT OR REPLACE INTO chroma VALUES (?,?)',pool.map(fp_job,work[n:n+24]))
            if report:report(min(n+24,len(work)))

def quality(t):
    return (int(t.get('extension') in ('.flac','.ape','.wav')),min(t.get('channels',0),2),
            t.get('kbps',0),t.get('rate',0),int(bool(t.get('cover')))+int(bool(t.get('lyrics'))),
            int(t['path'].startswith('已刮削/')),int(bool(t.get('artist') and t.get('title'))))

@lru_cache(8192)
def bits(fp):
    return int.from_bytes(fp,'little')

@lru_cache(4096)
def mask(size):
    return (1<<size)-1

def similar(one,two,strong=False):
    if not one or not two:return False
    n=min(len(one),len(two))//4
    if n<40:return False
    if one==two:return True
    if n<170:return False
    # Offset tolerance for small MP3 encoder delays. Require agreement across both halves.
    a,b=bits(one),bits(two)
    for shift in (0,1,-1,2,-2,3,-3,4,-4,5,-5,6,-6,7,-7,8,-8,9,-9,10,-10):
        length=(n-abs(shift))*4
        diff=((a>>shift*32)^b if shift>=0 else a^(b>>(-shift*32))) & mask(length*8)
        if diff.bit_count() > (0.046 if strong else 0.090)*length*8:continue
        split=length*4
        if max((diff>>split).bit_count(), (diff&mask(split)).bit_count())<split*.114:
            return True
    return False

def choose(items,db):
    fp={k:v for k,v in db.execute('SELECT id,fp FROM chroma') if k in items}
    digests=dict(db.execute('SELECT id,digest FROM content_hash'))
    seen={}
    groups=collections.defaultdict(list)
    hidden={}
    def by_quality(k):
        return quality(items[k][0])
    for k in sorted(items,key=by_quality,reverse=True):
        t,p,_=items[k]; sec=t['duration']; same=None
        if digest:=digests.get(k):
            if digest in seen:
                first=seen[digest]
                hidden[k]=hidden.get(first,first)
                continue
            seen[digest]=k
        if not fp.get(k):continue
        for bucket in range(int(sec)-2,int(sec)+3):
            for prev in groups[bucket]:
                u=items[prev][0]; delta=abs(sec-u['duration'])
                sampled=t.get('_sample') and t['_sample']==u.get('_sample')
                if delta>2.0 or (sec>600 and (not sampled or delta>.25)):continue
                if delta>1.25 and not sampled:continue
                if similar(fp[k],fp[prev],strong=delta>.65):
                    same=prev;break
            if same:break
        if same:hidden[k]=same
        else:groups[int(sec)].append(k)
    return hidden,jobs(items,fp)

if __name__=='__main__':
    src=sqlite3.connect('file:/store/index.db?mode=ro',uri=True,timeout=40)
    db=audio_db('/store/fp.db')
    files={}
    for label,root in ROOTS.items():
        for directory,dirs,names in os.walk(root):
            base=Path(directory)
            dirs[:]=[d for d in dirs if not d.startswith(('.','@','#')) and not (base/d).is_symlink()]
            for name in names:
                p=base/name
                if p.suffix.lower() in ('.mp3','.flac','.ape','.wav') and plain(p,root):
                    files[identity(label+'/'+p.relative_to(root).as_posix(),p.stat())]=(p,root)
    for _ in range(80):
        items={k:(json.loads(t),*files[k]) for k,t in src.execute('select id,body from idx2') if k in files}
        work=jobs(items,{k for k, in db.execute('select id from chroma')})
        print('cached',len(items),'sources',len(files),'pending',len(work),flush=True)
        if work:fill(db,work,2)
        if len(items)>=len(files)-10:break
        time.sleep(12)
