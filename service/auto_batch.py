# SPDX-License-Identifier: GPL-3.0-only
"""A resumable second pass for pending tracks. Keep an audit trail, never copy audio."""
import json
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from mutagen import MutagenError

import tagcore
from recognize import Matcher
from review_store import require_identity
from review_core import screen
from localtags import suitable, hints
from recognition_catalog import simple_title, catalogue_title, lookup
from enrichment import _key, _matches
from localtags import valid


def setup(lib):
    with lib.lock, lib.db:
        lib.db.execute("""CREATE TABLE IF NOT EXISTS recognition_log(
            job TEXT, path TEXT, before_id TEXT, after_id TEXT, stamp INTEGER,
            original TEXT, edits TEXT, evidence TEXT, enriched INTEGER DEFAULT 0,
            added_cover INTEGER DEFAULT 0, added_lyrics INTEGER DEFAULT 0,
            PRIMARY KEY(job,path))""")


def apply(lib, key, version, edits, source, job):
    if not lib.inplace or not edits:
        raise ValueError('需要原位写入模式和可验证的匹配结果')
    with lib.scanlock,lib.lock:
        row,_=lib._source(key)
        lib.reviews.check(row,version)
        decision=row['_review']
        if decision.status!='pending' or decision.draft or 'garbled' in screen(row).values():
            raise ValueError('曲目已经变更或需要人工审核')
        require_identity({**row, **edits})
        old=json.dumps({f:row.get(f,'') for f in tagcore.SCHEMA},ensure_ascii=False)
        new=json.dumps(edits,ensure_ascii=False)
        with lib.db:
            lib.db.execute('''INSERT OR REPLACE INTO recognition_log
              (job,path,before_id,stamp,original,edits,evidence) VALUES(?,?,?,?,?,?,?)''',
              (job,row['path'],key,int(time.time()),old,new,source))
        _,newkey=lib._write_original(key,edits,None,None,None)
        with lib.db:
            lib.db.execute('UPDATE recognition_log SET after_id=? WHERE job=? AND path=?',
                           (newkey,job,row['path']))
        return newkey


def publish(lib):
    # Re-evaluate quality only after both identity and writeback have passed.
    with lib.scanlock:
        lib._select(lib._all_items,lib.errors,True)


def _extras(lib,key):
    row,_=lib.lookup(key)
    item=hints(row)
    if not suitable(item):
        return None
    # A verified album can narrow art and lyric lookups. Reject alternate
    # editions and collections rather than selecting a search result by rank.
    album=''
    if (not row.get('album') or screen(row).get('album')=='placeholder') and catalogue_title(
            item['title'],item['duration']):
        close=[r for r in lookup(lib.cache,item['title'],True)
               if _matches(dict(item,album=''),r['title'],r['artist'],r['album'],r['duration'])
               and abs(r['duration']-item['duration'])<=1.1 and valid(r['album'])
               and not screen(r).get('album')]
        if close and len({_key(r['album']) for r in close})==1:
            album=close[0]['album']
    result=lib.resolve(key,{'album':album} if album else {},True,True,True)
    if album:result['fields'].setdefault('album',album)
    return result


def supplement(batch,job):
    lib=batch.lib
    with lib.lock:
        planned=list(lib.db.execute('SELECT path,after_id FROM recognition_log WHERE job=? AND after_id IS NOT NULL AND enriched=0 ORDER BY stamp,path',(job,)))
        plans=[(p,k) for p,k in planned if k in lib.items and lib.items[k][0]['_review'].status=='approved']
        total,covers,lyrics=lib.db.execute('SELECT count(*),coalesce(sum(added_cover),0),coalesce(sum(added_lyrics),0) FROM recognition_log WHERE job=? AND after_id IS NOT NULL',(job,)).fetchone()
    done=total-len(plans)
    # Try ordinary studio recordings first. Never search for a component
    # song of a long mix. No audio is sent to a catalogue.
    batch.update(status='running',phase='enrich',total=total,processed=done,recognized=total,
                 covers=covers,lyrics=lyrics,current='',message='补全已识别歌曲的专辑、封面和歌词')
    pending=deque()
    it=iter(plans)
    errors=batch.get()['errors']
    with ThreadPoolExecutor(max_workers=4) as pool:
        while not batch.stop.is_set():
            while len(pending)<4:
                pair=next(it,None)
                if pair is None:break
                p,k=pair
                pending.append((p,k,pool.submit(_extras,lib,k)))
            if not pending:break
            p,k,f=pending.popleft()
            batch.update(current=Path(p).name,save=False)
            changed_cover=changed_lyrics=0
            try:
                result=f.result()
                if batch.stop.is_set():break
                if result and any(result.get(v) for v in ('fields','cover','lyrics')):
                    with lib.scanlock,lib.lock:
                        row,_=lib.lookup(k)
                        if row['_review'].status!='approved':raise ValueError('曲目状态已经变化')
                        fields={name:val for name,val in result['fields'].items()
                                if name in ('album','albumArtist','year','track','composer')
                                and (not row.get(name) or (name=='album' and screen(row).get('album')=='placeholder'))}
                        art=None if row['cover'] else result['cover']
                        text=None if row['lyrics'] else result['lyrics']
                        if fields or art or text:
                            lib.copy(k,fields,art,text,batch_id=job)
                            changed_cover=int(bool(art))
                            changed_lyrics=int(bool(text))
                            covers+=changed_cover
                            lyrics+=changed_lyrics
            except (ValueError,KeyError,MutagenError):
                errors+=1
            with lib.lock,lib.db:
                lib.db.execute('UPDATE recognition_log SET enriched=1,added_cover=?,added_lyrics=? WHERE job=? AND path=?',
                               (changed_cover,changed_lyrics,job,p))
            done+=1
            batch.update(processed=done,errors=errors,covers=covers,lyrics=lyrics,save=done%4==0)
        for _,_,f in pending:f.cancel()


def recognize(batch,opt):
    lib=batch.lib
    if not lib.inplace or not opt.get('_inplaceJob') or opt['dryRun']:
        raise ValueError('识别任务需要单独确认')
    setup(lib)
    job=opt['_inplaceJob']
    with lib.lock:
        items=dict(lib.items)
        targets={k:t for k,(t,_,_) in items.items() if t['_review'].status=='pending'
                 and (opt['scope']=='全部' or t['path'].startswith(opt['scope']+'/'))}
    matcher=Matcher(items,lib.cache)
    total=len(targets)
    count=lib.db.execute('SELECT count(*) FROM recognition_log WHERE job=? AND after_id IS NOT NULL',(job,)).fetchone()[0]
    batch.update(status='running',pendingAuto=True,phase='match',total=total,recognized=count,
                 processed=0,current='',message='核对本地录音、署名和曲目时长')
    done=errors=changed=0
    try:
        deferred=[]
        def consider(key,row,online=False):
            nonlocal done,errors,changed,count
            try:
                plan=matcher.propose(row,online=online)
                if (not plan and not online and row.get('duration',0)>=65 and not row.get('readonly')
                        and not row['_review'].draft and not row.get('artist') and simple_title(row)
                        and 'garbled' not in screen(row).values()):
                    deferred.append((key,row))
                    return
                if plan and not batch.stop.is_set():
                    edits,why=plan
                    apply(lib,key,row['_review'].version,edits,why,job)
                    count+=1
                    changed+=1
            except (ValueError,KeyError,MutagenError):
                errors+=1
            done+=1
            batch.update(processed=done,recognized=count,imported=count,tags=count,errors=errors,
                         skipped=done-changed-errors,save=done%20==0,current=Path(row['path']).name)
        checkpoint=0
        for k,t in sorted(targets.items(),key=lambda it:it[1]['bytes']):
            if batch.stop.is_set():break
            if changed-checkpoint>=120 or (not checkpoint and changed and t['bytes']>=40*1024*1024):
                publish(lib)
                checkpoint=changed
            consider(k,t)
        if changed!=checkpoint:
            publish(lib)
        checkpoint=count
        for k,t in deferred:
            if batch.stop.is_set():break
            consider(k,t,True)
        if count!=checkpoint:publish(lib)
        if not batch.stop.is_set():supplement(batch,job)
    finally:
        if changed or count:
            lib.refresh(True)
    batch.update(status='cancelled' if batch.stop.is_set() else 'done',current='',
                 message='已停止，保留核验通过的更改。' if batch.stop.is_set() else
                 '识别完成，未能可靠匹配的曲目保留在待审核。')
    batch.restart.unlink(missing_ok=True)
