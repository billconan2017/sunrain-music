# SPDX-License-Identifier: GPL-3.0-only
"""Local operator API for evidence-backed filename reviews.

Take a snapshot with pending(db). Pass preview(db, changes) up to 50 records
with id, stamp, patch and evidence. Review its items and omitted list first.
Only publish(db, plan) writes, in a single undoable Studio batch. No network
requests, source writes, paths supplied by callers, or model credentials.

For individually verified credits, use pending(db, verified=True) and provide
verified=True on EACH selected item, with both artist and title in patch.
This does not bypass a lock, a draft, or a conflicting credit. An old track
number in place of a title also requires a corroborating catalog object.
"""
import hashlib
import json
import math
import re
import secrets
import time
from pathlib import PurePosixPath

import archive_metadata
import artist_identity
import extract
import libdb
import online
import studio
from review_core import blocking
from review_store import validate_fields


_SELECT = studio.SELECT + """, f.checked,f.sig,f.attachments,f.ext,f.error,
   l.doc,l.candidate,t.cover_key,
   EXISTS(SELECT 1 FROM xb_todo WHERE id=t.id) AS queued,
   EXISTS(SELECT 1 FROM xb_failed WHERE id=t.id) AS failed,
   EXISTS(SELECT 1 FROM studio_reports WHERE id=t.id AND done=0) AS reported
   """ + studio.BASE + ' JOIN lyrics l ON l.id=t.id '
_ALLOWED = ('title','artist','album','composer','language','year','genre','form')
_UNSAFE = re.compile(r'://|www\.|/volume\d+/|[a-z]:\\|(?:passkey|token|password)\s*=', re.I)
_PREFIX = re.compile(r'^\d{1,4}[.、_ ]+')
_CREDIT = re.compile(r'\s*[-–—－]\s*')
_VERSION = re.compile(r'(?:live(?:版)?|演唱会(?:版)?|现场(?:版)?|翻唱(?:版)?|伴奏(?:版)?|'
                      r'原声版|国语版|粤语版|中文版|remix|dj版|加速版|减速版|不插电版)')
_PROMO = re.compile(r'(?:https?://|www\.|\.(?:com|cn|net|org|top|vip)(?![a-z])|公众号|加群|微信群|'
                    r'免费下载|(?:车载|hifi|无损|高端).{0,10}音质.{0,25}(?:随行|驾驶|关注))',re.I)
_BRACKET = re.compile(r'\[[^\[\]]+\]|【[^【】]+】|\([^()]+\)')
_AD_REASON = '含推广或付费链接，需核对来源'
_INDEX = re.compile(r'^\d{1,3}(?:[.、_ ]+[-－—–]?|[-－—–])\s*')
_LABEL = r'(?:(?:audio\s*)?track|音轨|曲目|轨道)[\s_.-]*'
_TRACK = re.compile(_LABEL+r'\d{1,3}|0\d{1,2}|(\d{1,3})[\s_.-]+'+_LABEL+r'\1',re.I)


def _digest(value):
    return hashlib.sha256(studio.pack(value).encode()).hexdigest()


def _why(row, m, verified=False):
    if row['tab']!='review' or row['state']!='pending' or row['revision'] or row['comment'] or m.get('locks'):
        return '已有决定、备注或锁定字段'
    if (row['kind'] not in studio.FORMS or m.get('kind')!=row['kind'] or m.get('id')!=row['id']
            or not m.get('review') or row['form']!=m.get('form') or not row['ver'] or not row['sig']):
        return '文件或曲目身份异常'
    duration=m.get('duration')
    if (row['stage']!=1 or not row['checked'] or row['error'] or row['queued'] or row['failed']
            or type(duration) not in (float,int) or not math.isfinite(duration) or duration<10):
        return '需先完成本地读取并核对文件可用性'
    if (row['has_candidate'] or row['candidate'] is not None or row['reported']
            or row['lyric_status'] not in ('none','review') or m.get('lyric_status')!=row['lyric_status']
            or not m.get('lyric_revision') or m.get('candidate_revision')):
        return '已有歌词、反馈或候选需要核对'
    doc=json.loads(row['doc'] or '{}')
    if doc.get('lines') or doc.get('status')!=row['lyric_status']:
        return '歌词版本需单独核对'
    reason=m.get('reason','')
    if (re.search('推广|付费|载体需核对|时长过短|文件损坏',reason)
            and not (verified and reason==_AD_REASON)):
        return '需要检查来源或文件完整性'
    return ''


def pending(db, *, verified=False):
    """Read-only. Include blockers so the caller can account for every item."""
    if type(verified) is not bool:
        raise ValueError('核对标记必须为布尔值')
    result=[]
    for row in db.execute(_SELECT + ' WHERE '+studio.PENDING+' ORDER BY t.id'):
        m=json.loads(row['meta'])
        path=PurePosixPath(row['path'])
        why=_why(row,m,verified)
        result.append(dict(id=row['id'],ver=row['ver'],stamp=_digest(dict(row)),
                           file=path.name,folder=path.parent.name,kind=row['kind'],
                           singer_folder=archive_metadata.context(row['path'])[2],
                           duration=m.get('duration',0),reason=m.get('reason',''),
                           eligible=not why,why=why,
                           **{k:m.get(k,'') for k in _ALLOWED}))
    return result


def _normal(value):
    return artist_identity.simplified(studio.norm(value or ''))


def _strip_promo(text):
    return _BRACKET.sub(lambda m: '' if _PROMO.search(m[0]) else m[0],text).strip()


def _filename_proof(stem, artist, title, old_artist, old_title, kind):
    """Limit corrections to a complete filename pair, not a substring search."""
    clean=_strip_promo(stem)
    no_num=_PREFIX.sub('',clean)
    pairs=[_CREDIT.split(v) for v in (clean,no_num)]
    pair=any(p in ([title,artist],[artist,title]) for p in pairs)
    possible=set()
    if not pair:return possible
    if (kind=='video' and clean!=no_num and pairs[1]==[title,artist]
            and old_title==artist and artist!=title):
        # Numbered MV titles can carry uploader tags in place of the performer.
        possible.add('title')
        if (not old_artist or _PROMO.search(old_artist) or artist_identity.is_placeholder(old_artist)
                or re.fullmatch(r'[\u3400-\u9fff]{2,6}(?:音乐|影音|视频|工作室)',old_artist)):
            possible.add('artist')
    if _PROMO.search(old_artist) and (_strip_promo(old_artist) in ('',artist)
                                     or re.search(r'音质.{0,25}(?:随行|驾驶)',old_artist)):
        possible.add('artist')
    if _strip_promo(old_title)==title:
        possible.add('title')
    base=_PREFIX.sub('',_strip_promo(old_title))
    if _CREDIT.split(base) in ([title,artist],[artist,title]):
        possible.add('title')
    version=re.fullmatch(r'(.+?)\s*[\[(【]([^()\[\]【】]+)[\])】]',title)
    if version and version[1].strip()==base and _VERSION.fullmatch(version[2].strip()):
        possible.add('title')
    return possible


def legacy_readings(value):
    """Possible reversible readings, never an automatic choice of encoding."""
    # Work from the original spelling. NFKC and lower() can destroy bytes.
    if not isinstance(value,str) or value.isascii() or len(value)>512:
        return ()
    readings=[]
    for source in ('latin1','cp1252'):
        try:
            raw=value.encode(source)
        except UnicodeError:
            continue
        for codec in ('gbk','big5','utf8'):
            try:
                text=raw.decode(codec)
                if (text.encode(codec)==raw and re.search(r'[\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff]',text)
                        and text not in readings):
                    readings.append(text)
            except UnicodeError:
                continue
    return tuple(readings)


def _check_catalog(catalog, artist, title, duration):
    """Check a single operator-supplied unique hit, without contacting a service."""
    if (not isinstance(catalog,dict) or
            set(catalog)!={'provider','record_id','artist','title','duration','unique'}
            or catalog['unique'] is not True):
        raise ValueError('需要唯一的外部曲库匹配记录')
    provider=catalog['provider']
    record=catalog['record_id']
    if (not isinstance(provider,str) or not re.fullmatch(r'[\w. +\-]{2,48}',provider)
            or not provider.strip() or _PROMO.search(provider)
            or type(record) not in (str,int) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',str(record))):
        raise ValueError('需要曲库名称和条目编号，不接受网址')
    values=validate_fields({k:catalog[k] for k in ('artist','title')},('artist','title'))
    if _normal(values.get('artist'))!=artist or _normal(values.get('title'))!=title:
        raise ValueError('外部曲库的歌手或歌名不完全一致')
    seconds=catalog['duration']
    if type(seconds) not in (int,float) or not 10<=seconds<=86400 or abs(duration-seconds)>1.5:
        raise ValueError('外部曲库的时长不符')


def _verified_proof(path, m, new, patch, item):
    """Require independent evidence for exceptional repairs on a named recording."""
    if not {'artist','title'}<=patch.keys():
        raise ValueError('逐项核对需要明确提交歌手和曲名')
    for key in ('title','artist','album','albumArtist','composer','genre'):
        text=_normal(new.get(key))
        if _PROMO.search(text) or extract._AD.search(text) or extract._NOTICE.search(text):
            raise ValueError('核对后仍含推广或付费提示 · '+key)
    artist,title=_normal(new['artist']),_normal(new['title'])
    external='catalog' in item
    if external:
        _check_catalog(item['catalog'],artist,title,m['duration'])
    name=PurePosixPath(path)
    stem=_strip_promo(_normal(name.stem))
    names={stem,_INDEX.sub('',stem)}
    singer=_normal(archive_metadata.context(path)[2])
    folder=artist==singer if singer else artist==_normal(name.parent.name)
    # Preserve hyphens inside an artist or title. Both credits must match
    # completely, including live, remix and other edition suffixes.
    pair=any(re.fullmatch(re.escape(a)+_CREDIT.pattern+re.escape(b),s)
             or s==a+'《'+b+'》' for s in names for a,b in ((artist,title),(title,artist)))
    old_artist,old_title=_normal(m.get('artist')),_normal(m.get('title'))
    if not pair and not (title in names and (folder or (external and artist==old_artist))):
        raise ValueError('文件名和歌手目录未完整印证歌手与曲名')
    if not (folder or artist==old_artist or title==old_title or external):
        raise ValueError('文件名缺少独立的署名或标题佐证')
    if singer and not folder:
        # Some overseas shelves combine the Latin name and its Chinese name.
        bilingual=(re.fullmatch(r'[a-z][a-z .-]*',artist)
                   and re.fullmatch(re.escape(artist)+r'\s*[\u3400-\u9fff]+',singer))
        if not (bilingual and pair and old_artist==artist):
            raise ValueError('歌手目录与核对署名冲突')
    proofs=set()
    for key,old,value in (('artist',old_artist,artist),('title',old_title,title)):
        if not old or value==old:
            continue
        if key=='title' and _TRACK.fullmatch(old.strip('[]【】 ')):
            if not external:
                raise ValueError('音轨序号不能替代曲名，需要曲库核对时长和署名')
        elif value in {_normal(s) for s in legacy_readings(m.get(key))}:
            pass
        elif value==_INDEX.sub('',_strip_promo(old)) or value==_strip_promo(old):
            pass
        elif key=='artist' and (_strip_promo(old)=='' or artist_identity.is_placeholder(old)):
            pass
        else:
            raise ValueError('原有署名或标题无法逐字验证 · '+key)
        proofs.add(key)
    return proofs


def _validate(row, item):
    m=json.loads(row['meta'])
    verified=item.get('verified') is True
    why=_why(row,m,verified)
    if why:
        raise studio.Conflict(why)
    if _digest(dict(row))!=item.get('stamp'):
        raise studio.Conflict('文件、元数据或歌词版本已变化')
    extra={}
    if verified:
        extra['verified']=True
        if 'catalog' in item:extra['catalog']=item['catalog']
    if set(item)!={'id','stamp','patch','evidence',*extra} or not isinstance(item['patch'],dict):
        raise ValueError('需要编号、快照、字段和核对依据')
    note=studio.memo(dict(note=item['evidence']))
    if not 2<=len(note)<=180 or _UNSAFE.search(note):
        raise ValueError('请写明核对依据，不粘贴链接或路径')
    patch=validate_fields(item['patch'],_ALLOWED)
    if ('album' in item['patch'] and item['patch']['album']=='' and
            _PROMO.search(_normal(m.get('album')))):
        patch['album']=''
    # A source watermark can occupy the entire genre field. Never discard a
    # mixed value like "Rock [example.com]", and never guess a replacement.
    clear_ad_genre = (verified and item['patch'].get('genre')=='' and
                      re.fullmatch(r'\[?(?:[a-z0-9-]+\.)+(?:com|cn|net|org|top|vip)'
                                   r'(?:收藏|分享)?\]?',_normal(m.get('genre'))))
    if clear_ad_genre:
        patch['genre']=''
    if set(patch)!=set(item['patch']):
        raise ValueError('不能清空已有字段')
    if any(_UNSAFE.search(v) or len(v)>(100 if k in ('genre','language') else 220)
           for k,v in patch.items()):
        raise ValueError('字段过长或包含路径、链接')
    if 'year' in patch and not re.fullmatch('[12][0-9]{3}',patch['year']):
        raise ValueError('年份应为四位数字')
    new=dict(m,**patch)
    if (new.get('form') not in studio.FORMS[row['kind']]
            or new['form'] in ('待判定','待判定视频')):
        raise ValueError('需要与载体一致的有效形态')
    if ('纯音乐' in new.get('tags',[]) and new.get('language') not in (None,'','无语言内容','zxx')):
        raise ValueError('纯音乐与语种冲突')
    if blocking(new) or artist_identity.is_placeholder(new.get('artist')):
        raise ValueError('歌手、歌名或其他署名仍有乱码、空值或占位')
    # Never replace reliable credits merely because a similarly named work exists.
    # An exact swapped pair, a whole filename in the wrong field and a proven
    # numbering prefix can be normalized without dropping a recording version.
    stem=_normal(PurePosixPath(row['path']).stem)
    old_artist,old_title=_normal(m.get('artist')),_normal(m.get('title'))
    artist,title=_normal(new['artist']),_normal(new['title'])
    swapped=old_artist==title and old_title==artist and artist in stem and title in stem
    bad=blocking(m)
    if verified:
        proofs=_verified_proof(row['path'],m,new,patch,item)
    else:
        proofs=_filename_proof(stem,artist,title,old_artist,old_title,row['kind'])
        if ('title' in patch and old_title!=title and _TRACK.fullmatch(old_title.strip('[]【】 '))):
            raise ValueError('音轨序号需逐项核对外部曲库')
        for field in ('artist','title'):
            if (field in patch and _normal(m.get(field))!=_normal(patch[field])
                    and legacy_readings(m.get(field))):
                raise ValueError('旧编码需逐项核对完整文件名和署名')
    for key,value in patch.items():
        old=_normal(m.get(key))
        if key in proofs or (key=='genre' and clear_ad_genre):continue
        if key in ('artist','title') and _PROMO.search(old) and old!=_normal(value):
            raise ValueError('推广文字缺少完整文件名佐证 · '+key)
        if key=='album' and _PROMO.search(old) and _normal(value) in ('',_strip_promo(old)):continue
        if not old or old==_normal(value) or key in bad or key in (m.get('inferred') or ()):
            continue
        if key=='form' and old in ('待判定','待判定视频'):continue
        if key=='artist' and (artist_identity.is_placeholder(old)
                or artist_identity.artist_label(old)==artist_identity.artist_label(artist)):continue
        if key in ('artist','title'):
            if swapped or (old==stem and artist in stem and title in stem):continue
            if old in stem and re.sub(r'^\d{1,3}[.、_ ]+','',old)==_normal(value):continue
        raise ValueError('已有字段存在冲突 · '+key)
    return dict(id=row['id'],stamp=item['stamp'],patch=patch,evidence=note,**extra)


def _get(db, key):
    row=db.execute(_SELECT+' WHERE t.id=?',(key,)).fetchone()
    if row is None:
        raise studio.Conflict('记录不存在或缺少歌词状态')
    return row


def preview(db, changes):
    """Validate proposed changes against the current database without holding locks."""
    if not isinstance(changes,list) or not 1<=len(changes)<=50:
        raise ValueError('一批需要 1 至 50 条记录')
    accepted,omitted,seen=[],[],set()
    for item in changes:
        key=item.get('id') if isinstance(item,dict) else None
        if not isinstance(key,str) or not studio.KEY.fullmatch(key) or key in seen:
            raise ValueError('记录编号无效或重复')
        seen.add(key)
        try:
            accepted.append(_validate(_get(db,key),item))
        except ValueError as exc:
            omitted.append(dict(id=key,why=str(exc)))
    return dict(items=accepted,omitted=omitted,digest=_digest(accepted),count=len(accepted))


def _observe(row, patch):
    """Verify the original inventory and re-evaluate local text under its new credit.

    The first scan intentionally suppressed lyrics while identity was uncertain.
    Verification and tag reads always happen outside the write transaction.
    """
    path=PurePosixPath(row['path'])
    meta=dict(json.loads(row['meta']),**patch,review=False)
    with libdb.access(row['path'],json.loads(row['sig'])) as fp:
        if row['kind']!='audio' or meta['form']!='单曲' or '纯音乐' in meta.get('tags',[]):
            return dict(status='none',lines=[],reason='skip')
        stream=extract._Stream(fp)
        ext=row['ext']
        obj=(extract._container(stream,ext) if ext in ('mka','mkv','webm','avi')
             else extract._READERS.get(ext,extract.mutagen.File)(stream))
        if round(float(obj.info.length),3)!=round(meta['duration'],3):
            raise studio.Conflict('时长发生变化')
        sources,_=extract._embedded(obj)
    attachments=[]
    for relative,sig in json.loads(row['attachments']):
        leaf=PurePosixPath(relative)
        if leaf.suffix.lower() not in ('.lrc','.cue'):continue
        if leaf.parent!=path.parent or sig[2]>extract._MAX_TEXT:
            raise studio.Conflict('需单独检查歌词附件')
        with libdb.access(relative,sig) as fp:
            attachments.append((leaf.name,fp.read(sig[2])))
    if extract._attachments(path,attachments,meta['duration'],sources):
        raise studio.Conflict('整轨附件与单曲冲突')
    return extract._lyrics(meta,sources,row['ver'])


def _prepare(db, items):
    observations={}
    for item in items:
        key=item['id']
        row=_get(db,key)
        _validate(row,item)
        try:
            observations[key]=_observe(row,item['patch'])
        except Exception as exc:
            raise studio.Conflict('请隔离并复核文件 '+key+' · '+type(exc).__name__) from exc
    return observations


def _queue(db,key):
    """Re-activate only skipped, never attempted lookups now made eligible."""
    row=db.execute(online.BASE,(key,)).fetchone()
    if not row:return
    meta=json.loads(row['meta'])
    online.enqueue(db,key)
    for kind in ('lyrics','cover'):
        if online.needed(row,meta,kind):
            db.execute("""UPDATE xb_remote SET status='pending',priority=30,due=0
                     WHERE id=? AND kind=? AND status='skip' AND attempts=0 AND reason=''""",(key,kind))


def _publish_one(db,batch,item,lyrics):
    key=item['id']
    row=_get(db,key)
    _validate(row,item)
    before=studio._snapshot(db,studio.one(db,key))
    revision=row['revision']+1
    db.execute('INSERT INTO studio_changes VALUES(?,?,?,?)',(batch,key,revision,studio.pack(before)))
    note=item['evidence']
    if 'catalog' in item:
        c=item['catalog']
        note+=f" · {c['provider']} #{c['record_id']} · {c['duration']}s"
    studio._apply(db,before,'accept',item['patch'],None,note)
    m=before['meta']
    m['lyric_revision']=_digest([row['ver'],lyrics,m['artist'],m['title'],m['form'],batch])
    before['lyric_status']=m['lyric_status']=lyrics['status']
    before['lyric']=[studio.pack(lyrics),None]
    if lyrics['status'] in ('synced','static'):
        m['lyric_source']='本地歌词'
    elif row['kind']=='audio':
        m['assist_basis']=m['lyric_revision']
    studio._write(db,before,revision)
    if row['kind']=='audio':_queue(db,key)


def publish(db, plan, actor='AI 文件名核对'):
    """Apply the exact accepted preview, or leave the entire batch unchanged."""
    if db.in_transaction:
        raise RuntimeError('请使用独立连接提交核对批次')
    items=plan.get('items')
    if (not isinstance(items,list) or not 1<=len(items)<=50 or len(items)!=plan.get('count')
            or plan.get('digest')!=_digest(items)):
        raise studio.Conflict('没有可入库条目或预览已变化')
    if not isinstance(actor,str) or not actor.strip() or len(actor)>80:
        raise ValueError('核对人无效')
    digest=_digest([actor,items])
    request='assist_'+digest

    def replay():
        row=db.execute('SELECT batch,count,undone_by FROM studio_batches WHERE request=?',(request,)).fetchone()
        if not row:return
        if row[2]:raise studio.Conflict('该批次已经撤销')
        return dict(ok=True,batch=row[0],count=row[1],replayed=True)

    previous=replay()
    if previous:return previous
    check=preview(db,items)
    if check['digest']!=plan['digest']:
        raise studio.Conflict('待审数据变化，请重新预览')
    observed=_prepare(db,items)
    batch=secrets.token_hex(12)
    with db:
        db.execute('BEGIN IMMEDIATE')
        previous=replay()
        if previous:return previous
        for item in items:
            _publish_one(db,batch,item,observed[item['id']])
        now=int(time.time())
        db.execute('INSERT INTO studio_batches VALUES(?,?,?,?,?,?,NULL,?,?)',
                   (batch,now,actor,'accept',len(items),'文件名辅助核对，可撤销',request,digest))
        db.execute('INSERT INTO audit(ts,event,info) VALUES(?,?,?)',
                   (now,'studio_assist',studio.pack(dict(batch=batch,actor=actor,count=len(items)))))
    return dict(ok=True,batch=batch,count=len(items),replayed=False)
