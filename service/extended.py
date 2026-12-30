"""Check all sections of remaining same-credit songs with different leading/trailing silence."""
import collections, os, sqlite3, struct, subprocess, json
from localtags import norm,hints,valid,proposed
from identify import quality
from indexer import identity,plain

def _read(key,entry):
    t,p,root=entry
    try:
        if not plain(p,root):return b''
        proc=subprocess.run([os.getenv('FPCALC','/usr/local/bin/fpcalc'),'-json','-raw','-length','610',str(p)],
                         stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=50)
        raw=json.loads(proc.stdout)['fingerprint']
        if not 300<len(raw)<5100 or len(set(raw))<70:return b''
        if not 0.94*t['duration'] < (len(raw)*.12384+2.6) < 1.06*t['duration']:return b''
        if identity(t['path'],p.stat())!=key:return b''
        return struct.pack('<%dI'%len(raw),*(u&0xffffffff for u in raw))
    except (ValueError,OSError,TypeError,KeyError,subprocess.SubprocessError):return b''

def whole_song(a,b):
    # Align up to ~6 seconds of lead-in. Demand near-matches in every quarter.
    n=min(len(a),len(b))//4
    if n<300 or abs(len(a)-len(b))>55*4:return False
    for lag in sorted(range(-48,49),key=abs):
        start=max(0,lag)*4; other=max(0,-lag)*4
        length=min(len(a)-start,len(b)-other)
        if length<.91*max(len(a),len(b)):continue
        whole=int.from_bytes(a[start:start+length],'little') ^ int.from_bytes(b[other:other+length],'little')
        if whole.bit_count()>.09*length*8:continue
        width=length*2
        mask=(1<<width)-1
        if all(((whole>>(width*part))&mask).bit_count() <= .115*width for part in range(4)):
            return True
    return False

def refine(items,db,hidden,compute=True):
    db.execute('CREATE TABLE IF NOT EXISTS entire_song (id TEXT PRIMARY KEY,fp BLOB NOT NULL)')
    lookup=collections.defaultdict(list)
    for k,(t,_,_) in items.items():
        if k in hidden or not 50<=t['duration']<=600:continue
        v=proposed(hints(t),True)
        if not valid(v['artist']) or not valid(v['title']):continue
        lookup[norm(v['artist']),norm(v['title'])].append(k)
    pairs=[]
    for values in lookup.values():
        if len(values)<2:continue
        values.sort(key=lambda k:quality(items[k][0]),reverse=True)
        for i,a in enumerate(values):
            for b in values[i+1:]:
                if abs(items[a][0]['duration']-items[b][0]['duration'])<=6:
                    pairs.append((a,b))
    fp={}
    for key in dict.fromkeys(k for pair in pairs for k in pair):
        row=db.execute('select fp from entire_song where id=?',(key,)).fetchone()
        if row:fp[key]=row[0]
        elif compute:
            fp[key]=_read(key,items[key])
            if fp[key]:
                with db:db.execute('insert or replace into entire_song values(?,?)',(key,fp[key]))
    for a,b in pairs:
        if a not in hidden and b not in hidden and whole_song(fp.get(a,b''),fp.get(b,b'')):
            hidden[b]=a
    for k,winner in hidden.items():
        if winner in hidden:hidden[k]=hidden[winner]
