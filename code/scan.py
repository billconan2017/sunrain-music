"""One catalog pass over the frozen inventory, restartable on the next pending row."""
import re,io,os,unicodedata,math,sys
from libdb import *
from extract import extract
from catalog import thumb
def art(db,pic):
    if not pic:return None
    key=hashlib.sha256(pic).hexdigest()
    db.execute('insert or ignore into artwork values(?,?)',(key,pic))
    return key
def norm(s):return ' '.join(unicodedata.normalize('NFKC',s).lower().split())
def read(row):
    p=row['path'];sig=json.loads(row['sig']);files=json.loads(row['attachments'])
    if time.time()-sig[3]/1e9<45:raise Changed('new')
    aux=[];pictures=[];bad=False
    for f,s in files:
        ext=f.rsplit('.',1)[-1].lower()
        try:
            if ext in ('lrc','cue'):
                if s[2]>512*1024:bad=True;continue
                with access(f,s) as fp:aux.append((Path(f).name,fp.read(s[2])))
            elif 512<s[2]<12*1024**2:pictures.append((f,s))
        except (Changed,OSError):bad=True
    with access(p,sig) as fp:meta,lyric,pic=extract(p,fp,aux,row['ver'])
    if bad:lyric={'status':'review','reason':'unstable_attachment','lines':[]}
    if pic:meta['cover_source']='内嵌封面'
    else:
        for f,s in pictures:
            same=norm(Path(f).stem)==norm(Path(p).stem)
            if not same and (not meta.get('album') or norm(meta['album']) not in norm(Path(p).parent.name)):continue
            try:
                with access(f,s) as fp:pic=thumb(fp.read(s[2]))
                if pic:meta['cover_source']='同名附件' if same else '专辑目录';break
            except (OSError,Changed):pass
    if meta['kind']!=row['kind']:
        meta.update(kind=row['kind'],review=True,reason='载体需核对')
    if not meta.get('title'):meta.update(title=Path(p).stem[:220],review=True,reason=meta.get('reason') or '缺少歌名')
    return meta,lyric,pic
def fallback(r,reason):
    meta=dict(kind=r['kind'],format=r['ext'],title=Path(r['path']).stem[:200],artist='',album='',review=True,reason=reason,form='待判定',duration=0,genre='',tags=[])
    return meta,dict(status='review',reason='unavailable',lines=[]),None
