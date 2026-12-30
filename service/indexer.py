"""Local-only tag cache. Keys change if a source is replaced, renamed or edited."""
import hashlib, json, os, re, sqlite3, stat, time, subprocess
from pathlib import Path
import mutagen
import tagcore

ROOTS = {'已刮削':Path('/source/ready'),'未刮削':Path('/source/inbox'),'车载音乐':Path('/source/car')}
ALLOWED = {'.mp3','.flac','.wav','.ape'}
def identity(display,info):
    return hashlib.sha256(f'{display}\0{info.st_size}\0{info.st_mtime_ns}\0{info.st_ino}'.encode()).hexdigest()

def plain(path,root):
    return path.is_relative_to(root) and path.resolve(strict=True)==path and stat.S_ISREG(path.lstat().st_mode)

def fields(path):
    audio=mutagen.File(path)
    if audio is None:
        raise ValueError('无法解析')
    i=audio.info
    info=dict(kbps=round(getattr(i,'bitrate',0)/1000),rate=getattr(i,'sample_rate',0),
              channels=getattr(i,'channels',0),duration=round(i.length,2),extension=path.suffix.lower())
    if path.suffix.lower() in ('.mp3','.flac'):
        info.update(tagcore.read_tags(path))
    else:
        audio=mutagen.File(path,easy=True)
        def read(k):
            try:
                v=audio.get(k,[])
                return str(v[0] if isinstance(v,list) and v else v or '')[:320]
            except Exception:return ''
        info.update(title=read('title'),artist=read('artist'),album=read('album'),albumArtist=read('albumartist'),
                    composer=read('composer'),track='',year=read('date')[:4],cover=False,lyrics=False,readonly=True)
    # Candidate key ignores variable ID3 metadata. Never use this sample alone to discard anything.
    size=path.stat().st_size
    offset=max(0,getattr(i,'frame_offset',0) or 0)
    with path.open('rb') as stream:
        if path.suffix.lower()=='.mp3' and not offset:
            b=stream.read(10)
            if b[:3]==b'ID3':
                offset=10+sum(n<<(7*(3-j)) for j,n in enumerate(b[6:10]))
        stream.seek(offset+min(65536,max(0,(size-offset)//8)))
        data=stream.read(32768)
        info['_sample']=hashlib.sha256(data).hexdigest() if len(set(data))>60 and len(data)==32768 else ''
        info['_offset']=offset
    return info

def probe(path):
    raw=subprocess.run([os.getenv('FPCALC','/usr/local/bin/fpcalc'),'-json','-length','15',str(path)],
        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=25)
    duration=float(json.loads(raw.stdout)['duration'])
    if not 0<duration<86400:raise ValueError('时长未知')
    with path.open('rb') as f:header=f.read(4)
    return dict(duration=round(duration,2),title='',artist='',album='',albumArtist='',composer='',track='',year='',
        extension='.wma' if header==bytes.fromhex('3026b275') else path.suffix.lower(),
        kbps=round(path.stat().st_size*.008/duration),rate=0,channels=0,readonly=True,
        cover=False,lyrics=False,_sample='',_offset=0)

def connect(dbfile):
    db=sqlite3.connect(dbfile,timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS idx2 (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
    return db

def index(roots,dbfile,report=None):
    result={};errors=[];db=connect(dbfile)
    try:
        for label,root in roots.items():
            if not root.is_dir():
                raise OSError('音乐库未挂载 '+label)
            for directory,dirs,files in os.walk(root,onerror=errors.append,followlinks=False):
                base=Path(directory)
                dirs[:]=sorted(d for d in dirs if not d.startswith(('.','#','@')) and not (base/d).is_symlink())
                adjacent={f.casefold():f for f in files if f.lower().endswith(('.lrc','.jpg','.png')) and not (base/f).is_symlink()}
                for name in sorted(files):
                    src=base/name
                    if name.startswith(('.','#','@')) or src.suffix.lower() not in ALLOWED:continue
                    try:
                        if not plain(src,root):continue
                        st=src.stat()
                        display=label+'/'+src.relative_to(root).as_posix()
                        key=identity(display,st)
                        row=db.execute('SELECT body FROM idx2 WHERE id=?',(key,)).fetchone()
                        revision=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
                        tags=json.loads(row[0]) if row else {}
                        if tuple(tags.get('_scanVersion',()))!=revision or 'composer' not in tags:
                            try:tags=fields(src)
                            except Exception:tags=probe(src)
                            now=src.stat()
                            if (now.st_dev,now.st_ino,now.st_size,now.st_mtime_ns,now.st_ctime_ns)!=revision:
                                raise OSError('文件正在变化，等待下次扫描')
                            tags['_scanVersion']=revision
                            db.execute('INSERT OR REPLACE INTO idx2 VALUES (?,?)',(key,json.dumps(tags,ensure_ascii=False)))
                        info=dict(tags,id=key,path=display,bytes=st.st_size,_scanVersion=revision)
                        if info['duration']<10:
                            info['durationWarning']=info['readonly']=True
                        lrc=adjacent.get((src.stem+'.lrc').casefold())
                        art=next((adjacent[f] for f in ('folder.jpg','folder.png','cover.jpg','cover.png') if f in adjacent),None)
                        if lrc:info['lyrics']=True
                        if art:info['cover']=True
                        info['_adjacent']=[f for f in (art,lrc) if f]
                        result[key]=(info,src,root)
                        if len(result)%100==0:
                            db.commit()
                            if report:report(len(result),len(errors))
                    except Exception as exc:errors.append(type(exc).__name__)
        db.commit()
        return result,len(errors)
    finally:db.close()

if __name__=='__main__':
    result,errors=index(ROOTS,Path('/store/index.db'),lambda n,e:print('index',n,e,flush=True))
    print('finished',len(result),errors,flush=True)
