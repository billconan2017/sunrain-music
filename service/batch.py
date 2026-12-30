"""One administrator-controlled job per instance; preflight has no provider requests."""
import json
import os
import secrets
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from localtags import suitable,valid,proposed


def empty():
    return dict(status='idle',scope='全部',dryRun=True,total=0,processed=0,eligible=0,skipped=0,
                imported=0,errors=0,covers=0,lyrics=0,tags=0,bytes=0,current='',message='',notes=[])


class Batch:
    def __init__(self,lib):
        self.lib=lib
        self.lock=threading.RLock()
        self.stop=threading.Event()
        self.state=empty()
        self.state['inplace']=self.lib.inplace
        self.file=lib.out/'batch-state.json'
        self.restart=lib.out/'batch-resume.json'
        self.pending=None
        if self.file.is_file():
            loaded=json.loads(self.file.read_text(encoding='utf8'))
            self.state.update(loaded)
            if loaded.get('inplace', False) is not self.lib.inplace:
                self.state=empty()
                self.state['inplace']=self.lib.inplace
                return
            if self.busy() or (self.state['status']=='cancelled' and self.restart.is_file()):
                if self.state['status']!='cancelling' and not self.state['dryRun'] and self.restart.is_file():
                    saved=json.loads(self.restart.read_text(encoding='utf8'))
                    # A request to produce copies never authorizes editing originals.
                    if bool(saved.get('_inplaceJob')) == self.lib.inplace:
                        self.pending=saved
                self.update(status='cancelled',message='等待曲库就绪后续跑' if self.pending else '服务已重启，请重新确认整理选项。',current='')

    def resume(self):
        with self.lock:
            if self.pending and not self.lib.indexing and not self.lib.dedup_pending:
                options=self.pending
                self.pending=None
                self.start(options, resume_id=options.get('_inplaceJob'))

    def busy(self):
        with self.lock:return self.state['status'] in ('indexing','running','cancelling')

    def get(self):
        with self.lock:return dict(self.state)

    def update(self,save=True,**kw):
        with self.lock:
            self.state.update(kw)
            if save:
                tmp=self.file.with_suffix('.new')
                tmp.write_text(json.dumps(self.state,ensure_ascii=False),encoding='utf8')
                os.replace(tmp,self.file)
            return dict(self.state)

    def start(self,options,*,resume_id=None):
        if not isinstance(options,dict) or options.get('scope') not in ('全部',*self.lib.roots):
            raise ValueError('请选择曲库')
        for flag in ('tags','cover','lyrics','onlyMissing','dryRun'):
            if type(options.get(flag)) is not bool:raise ValueError('请明确选择整理选项')
        if not any(options[k] for k in ('tags','cover','lyrics')):raise ValueError('请至少选择一项')
        if 'pendingAuto' in options and type(options['pendingAuto']) is not bool:
            raise ValueError('识别选项无效')
        if options.get('pendingAuto') and (not self.lib.inplace or options.get('inplace') is not True
                or options['dryRun'] or not all(options[k] for k in ('tags','cover','lyrics','onlyMissing'))):
            raise ValueError('批量识别只接受已确认的原位补全操作')
        with self.lock:
            if self.busy():raise ValueError('请等待当前任务完成，或先取消')
            if self.lib.indexing or (not options['dryRun'] and self.lib.dedup_pending):
                raise ValueError('正在进行曲库扫描或声音比对，请完成后再执行。')
            self.pending=None
            self.stop.clear()
            options=dict(options)
            options.pop('_inplaceJob',None)
            if not options['dryRun']:
                if self.lib.inplace:
                    options['_inplaceJob']=resume_id or secrets.token_hex(16)
                    with self.lib.lock, self.lib.db:
                        self.lib.db.execute('DELETE FROM batch_writes WHERE job<>?', (options['_inplaceJob'],))
                tmp=self.restart.with_suffix('.tmp')
                tmp.write_text(json.dumps(options),encoding='utf8')
                os.replace(tmp,self.restart)
            self.state=empty()
            state=self.update(status='indexing',scope=options['scope'],dryRun=options['dryRun'],inplace=self.lib.inplace,
                              options={k:options[k] for k in ('onlyMissing','tags','cover','lyrics')},
                              pendingAuto=bool(options.get('pendingAuto')),recognized=0,phase='match' if options.get('pendingAuto') else '')
            self.thread=threading.Thread(target=self.run,args=(options,),daemon=True,name='music-curation')
            self.thread.start()
            return state

    def cancel(self):
        with self.lock:
            self.pending=None
            self.restart.unlink(missing_ok=True)
            if self.busy():
                self.stop.set()
                return self.update(status='cancelling',message='等待当前操作结束，不再处理下一首。')
            return self.get()

    def _plan(self,t,opt):
        if t['imported'] or t.get('readonly'):return '跳过'
        missing=((opt['tags'] and not all(t.get(k) for k in ('artist','title','album','year','track','albumArtist')))
                 or (opt['cover'] and not t['cover']) or (opt['lyrics'] and not t['lyrics']))
        if opt['onlyMissing'] and not missing:return '跳过'
        v=proposed(t,opt['tags'])
        if not v.get('title') or not v.get('artist') or (
            (not t.get('title') or not t.get('artist')) and not suitable(v)):
            return '歌手或歌名需确认'
        return ''

    def _queue(self,items,opt):
        # Bounded lookups overlap independent providers. Only the caller publishes files.
        size=1 if opt['dryRun'] else min(5,max(1,int(os.getenv('SUNRAIN_LOOKUPS','1'))))
        work=iter(items)
        queue=deque()
        with ThreadPoolExecutor(max_workers=size) as pool:
            while not self.stop.is_set():
                while len(queue)<size:
                    t=next(work,None)
                    if t is None:break
                    reason=self._plan(t,opt)
                    future=None
                    if not reason and not opt['dryRun']:
                        future=pool.submit(self.lib.resolve,t['id'],{},opt['cover'],opt['lyrics'],opt['tags'])
                    queue.append((t,reason,future))
                if not queue:return
                yield queue.popleft()
            for _,_,f in queue:
                if f:f.cancel()

    def run(self,opt):
        try:
            if opt.get('pendingAuto'):
                from auto_batch import recognize
                return recognize(self,opt)
            listing=self.lib.listing(batch_id=opt.get('_inplaceJob')) if self.lib.inplace else self.lib.listing()
            items=[t for t in listing['tracks'] if t.get('published') and
                   (opt['scope']=='全部' or t['path'].startswith(opt['scope']+'/'))]
            count={k:0 for k in ('processed','skipped','eligible','bytes','errors','imported','covers','lyrics','tags')}
            dry=opt['dryRun']
            self.update(total=len(items),status='running')
            notes=[]
            if not dry:
                items.sort(key=lambda t:(t['id'] not in self.lib.alternates,not (t['artist'] and t['title'] and t['album']),t['cover'] and t['lyrics']))
            for t,reason,future in self._queue(items,opt):
                if self.stop.is_set():break
                name=t.get('title') or t['path'].split('/')[-1]
                def note(reason):
                    notes.append(name[:42]+' · '+reason[:80])
                try:
                    if reason:
                        count['skipped']+=1
                        if reason!='跳过':note(reason)
                        continue
                    uncertain=not t.get('title') or not t.get('artist')
                    count['eligible']+=1
                    if self.lib.inplace:
                        count['bytes']=max(count['bytes'],t['bytes'])
                    else:
                        count['bytes']+=t['bytes']
                    if dry:continue
                    self.update(current=name,save=False)
                    result=future.result()
                    if self.stop.is_set():break
                    fields,cover,lyrics=(result[k] for k in ('fields','cover','lyrics'))
                    if uncertain and not fields or (opt['onlyMissing'] or self.lib.inplace) and not (fields or cover or lyrics):
                        count['skipped']+=1
                        note('、'.join(result['notes']) or '没有可补充的数据')
                        continue
                    if self.lib.inplace:
                        if not self.lib.copy(t['id'],fields,cover,lyrics,batch_id=opt['_inplaceJob']):
                            count['skipped']+=1
                            note('标签没有变化')
                            continue
                    else:
                        self.lib.copy(t['id'],fields,cover,lyrics)
                    count['imported']+=1
                    count['tags']+=bool(fields)
                    count['covers']+=bool(cover)
                    count['lyrics']+=bool(lyrics)
                    note(('已写回 · ' if self.lib.inplace else '已导入 · ')+('、'.join(dict.fromkeys(result['sources'].values())) or '原始标签'))
                except FileExistsError:
                    count['skipped']+=1
                    note('同名目标已存在')
                except Exception as exc:
                    count['errors']+=1
                    note(str(exc)[:60] if isinstance(exc,ValueError) else '未完成，请检查文件')
                    if isinstance(exc,OSError) or count['errors']>=20:
                        raise RuntimeError('写入或读取异常，已停止') from exc
                finally:
                    count['processed']+=1
                    self.update(**count,notes=notes[-8:],save=(not dry and count['processed']%5==0))
            if self.stop.is_set():
                self.update(current='',status='cancelled',message='已取消，已写回的歌曲保留更改。' if self.lib.inplace else '已取消，完成的副本保留。')
            else:
                msg='预览完成，未提交查询或写入歌曲。实际命中数取决于来源和版本匹配。' if dry else '已完成。已有版本、同名副本和未匹配项目不会被覆盖。'
                if self.lib.inplace and not dry:
                    msg='整理完成。已通过复核的更改写入原文件，未匹配或无变化的项目已跳过。'
                self.update(status='done',current='',message=msg)
                self.restart.unlink(missing_ok=True)
        except Exception as exc:
            print('Batch error:',type(exc).__name__,getattr(exc,'sqlite_errorname',''),flush=True)
            if isinstance(exc,sqlite3.OperationalError) and getattr(exc,'sqlite_errorcode',None) in (
                    sqlite3.SQLITE_LOCKED,sqlite3.SQLITE_BUSY):
                self.update(status='failed',current='',message='曲库正被占用，请关闭外部数据库访问后续跑。已写回的歌曲保留更改。')
                return
            self.update(status='failed',current='',message='任务已中止，请检查存储空间和文件状态。'+
                        ('已写回的歌曲保留更改。' if self.lib.inplace else '原文件未修改。'))
