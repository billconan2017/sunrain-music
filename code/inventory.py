from libdb import *
from collections import Counter
import os,re,unicodedata
A=set('mp3 flac wav wave ape m4a m4b aac wma ogg opus oga dsf dff aiff aif tak tta alac mp2 mka wv amr ac3 dts ncm kgm kwm qmc qmcflac qmc0'.split())
V=set('mp4 m4v mkv webm mov avi mpeg mpg flv ts vob wmv 3gp m2ts rmvb dat mts f4v'.split())
I={'jpg','png','jpeg','webp'}
def norm(n):return unicodedata.normalize('NFC',n.casefold())
def index():
    low_priority()
    guard()
    db=connect()
    setup(db)
    # Existing libraries are indexed once. Set SUNRAIN_INCREMENTAL=1 to walk
    # again and insert only paths that are not present; existing IDs/sigs stay.
    if state(db,'indexed') and os.environ.get('SUNRAIN_INCREMENTAL')!='1':
        print('already indexed; set SUNRAIN_INCREMENTAL=1 to add new files',flush=True)
        return
    counts=Counter()
    exts=Counter()
    with db:
        put(db,phase='正在清点目录',started=int(time.time()))
        log(db,'inventory')
    def event(kind,path):
        counts[kind]+=1
        db.execute('insert into exceptions(kind,path) values(?,?)',(kind,ascii(path) if not path.isprintable() else path))
    todo=['视频','音频'] if os.getenv('XB_ROOTS') else ['']
    while todo:
        rel=todo.pop()
        files={}
        try:
            with access(rel,folder=True) as fd,os.scandir(fd) as it:
                for entry in it:
                    n=entry.name
                    p=(rel+'/' if rel else '')+n
                    if n.startswith(('.','#')) or (n.startswith('@') and not (n.rsplit('.',1)[-1].lower() in A|V|I|{'lrc','cue'} and entry.is_file(follow_symlinks=False))) or n.endswith(('.!qB','.bc!','.aria2','.part','.downloading','.tmp','.baiduyun.downloading')):
                        counts['temporary']+=1
                        continue
                    if '\\' in n or not n.isprintable() and re.search('[\ud800-\udfff]',n):
                        event('name',p);continue
                    try:s=entry.stat(follow_symlinks=False)
                    except OSError:event('stat',p);continue
                    if stat.S_ISDIR(s.st_mode):todo.append(p);continue
                    if not stat.S_ISREG(s.st_mode):event('link',p);continue
                    ext=n.rsplit('.',1)[-1].casefold()
                    exts[ext if len(ext)<=10 else 'other']+=1
                    if ext not in A|V|I|{'lrc','cue'}:continue
                    files[n]=(ext,signature(s),p)
        except Changed:raise
        except OSError:event('read_dir',rel);continue
        side={}
        stems=Counter(norm(n.rsplit('.',1)[0]) for n,(ext,_,_) in files.items() if ext in A|V)
        for n,(ext,s,p) in files.items():
            if ext not in I|{'lrc','cue'}:continue
            stem=norm(n.rsplit('.',1)[0])
            if ext=='lrc':
                if not stems[stem] and re.search(r'\.[a-z]{2,3}(?:[-_][a-z0-9]{2,8}){0,3}$',stem):
                    stem=stem.rsplit('.',1)[0]
                if stems[stem]!=1:continue
            side.setdefault(stem,[]).append((p,s))
        rows=[]
        for n,(ext,s,p) in files.items():
            if ext not in A|V:continue
            kind='audio' if ext in A else 'video'
            if os.getenv('XB_ROOTS') and (not s[2] or (kind=='audio')!=p.startswith('音频/')):
                event('wrong_root',p);continue
            counts[kind]+=1
            counts['bytes']+=s[2]
            stem=norm(n.rsplit('.',1)[0])
            attachments=sorted(side.get(stem,[]))[:12]
            for prefix in ['cover','folder','front','album']:
                for x in side.get(prefix,[]):
                    if x not in attachments and x[0].rsplit('.',1)[-1].casefold() in I:attachments.append(x)
            if not any(f.rsplit('.',1)[1].lower() in I for f,_ in attachments):
                covers=[(p2,s2) for nm,(ext2,s2,p2) in files.items() if ext2 in I and norm(nm.rsplit('.',1)[0]) in ('front','cover','folder','album','专辑封面','封面','正面')]
                attachments.extend(sorted(covers)[:2])
            attachments=attachments[:16]
            key=digest([p,s[:5]])[:24]
            rows.append((key,p,pack(s),pack(attachments),digest([key,attachments]),kind,ext,s[2]))
        with db:
            db.executemany('insert or ignore into files(id,path,sig,attachments,ver,kind,ext,size) values(?,?,?,?,?,?,?,?)',rows)
            counts['dirs']+=1
            if counts['dirs']%100==0:put(db,partial=counts['audio']+counts['video'])
    guard()
    with db:
        put(db,purpose='music-library',phase='清点完成，等待识别',counts=pack(counts),extensions=pack(dict(exts.most_common(40))),indexed=int(time.time()))
        log(db,'indexed',pack(counts))
    print(dict(counts),exts.most_common(25),flush=True)
if __name__=='__main__':index()

