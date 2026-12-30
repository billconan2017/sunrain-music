# SPDX-License-Identifier: GPL-3.0-only
"""File index and copy-only imports, with explicit opt-in for verified source edits."""
import time
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
from dataclasses import replace
from pathlib import Path

from mutagen import MutagenError
import tagcore
import inplace
from review_core import REQUIRED, blocking
from review_store import ReviewStore, require_identity, validate_fields


def segment(text, fallback):
    name = re.sub(r'[\x00-\x1f\\/:*?"<>|]', '_', text).strip(' .')
    name = name.encode('utf8')[:95].decode('utf8', 'ignore').strip(' .')
    if not name or name.startswith(('#', '@')) or name.casefold() in {'con','prn','aux','nul'}:
        return fallback
    return name


from indexer import index, identity, plain
from identify import audio_db, choose, fill
from localtags import album_key,hints,embedded,write_extras,suitable,proposed,norm
from enrichment import enrich
from exact import compare
from extended import refine
from localtags import embedded_lyrics
from musictext import repair


class Library:
    identity=staticmethod(identity)
    def __init__(self, roots, out):
        self.inplace = os.environ.get('SUNRAIN_INPLACE') == 'true'
        self.roots = {k:p.resolve(strict=True) for k,p in roots.items()}
        if self.inplace:
            for key, root in self.roots.items():
                if (root != roots[key].absolute() or
                        any(root.is_relative_to(other) for label, other in self.roots.items() if label != key)):
                    raise RuntimeError('原位写入要求独立、无链接的源目录')
        self.out = out.resolve(strict=True)
        self.imports = self.out / 'imports'
        # An optional, externally prepared view. Never create it or register
        # its files as imports. The original index and fingerprints stay raw.
        self.tag_view = self.imports / '.tag-view'
        self._tag_cache = {}
        self.tmp = self.out / 'tmp'
        for directory in (self.imports,self.tmp):
            directory.mkdir(mode=0o750, exist_ok=True)
            if directory.resolve() != directory:
                raise RuntimeError('输出目录不能是链接')
        if any(self.out.is_relative_to(r) or r.is_relative_to(self.out) for r in self.roots.values()):
            raise RuntimeError('源目录与输出目录必须独立')
        self.lock = threading.RLock()
        self.items = {}
        self.errors = 0
        self.db = sqlite3.connect(self.out / 'catalog.sqlite3', timeout=60, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tags (id TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS copies (id TEXT PRIMARY KEY, dest TEXT UNIQUE NOT NULL);
        """)

        self.cache=self.out/'stage-v2'
        self.cache.mkdir(exist_ok=True)
        self.view=self.out/'view'
        self.view.mkdir(exist_ok=True)
        if self.view.resolve()!=self.view or self.cache.resolve()!=self.cache:
            raise RuntimeError('索引目录不能是链接')
        self.db.execute('CREATE TABLE IF NOT EXISTS links (rel TEXT PRIMARY KEY, target TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS merge (id TEXT PRIMARY KEY, winner TEXT NOT NULL)')
        self.indexing=True
        self.duplicates=self.originals=self.dedup_pending=0
        self.artists={}
        self.alternates={}
        self.db.execute('CREATE TABLE IF NOT EXISTS saved_metadata (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        self.reviews = ReviewStore(self.db)
        self._all_items = {}
        if self.inplace:
            self.db.execute('CREATE TABLE IF NOT EXISTS batch_writes (id TEXT PRIMARY KEY, job TEXT NOT NULL)')
        self.last=0
        self.scanlock=threading.RLock()

    def _publish(self,rel,src):
        path=self.view/rel
        if path.parent.resolve()!=path.parent or not path.parent.is_relative_to(self.view):
            raise ValueError('展示目录无效')
        if path.is_symlink() and os.readlink(path)==str(src):return
        if path.is_symlink():
            target=self.db.execute('SELECT target FROM links WHERE rel=?',(str(rel),)).fetchone()
            if not target or os.readlink(path)!=target[0]:raise FileExistsError
        elif path.exists():raise FileExistsError
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.tmp) as tmp:
            link=Path(tmp)/'link'
            link.symlink_to(src)
            os.replace(link,path)
        self.db.execute('INSERT OR REPLACE INTO links VALUES(?,?)',(str(rel),str(src)))

    def _notify_player(self, item, src):
        """An in-place tag edit changes the target, not the watched view directory."""
        if item['_review'].status != 'approved':
            return
        rel = self._relative(item)
        link = self.view / rel
        try:
            if (not link.parent.is_relative_to(self.view) or link.parent.resolve() != link.parent
                    or not link.is_symlink() or os.readlink(link) != str(src)):
                return
            # Cause a filesystem event in the display tree only. Keep the audio
            # link stable and let the player's watcher coalesce bursts of edits.
            with tempfile.NamedTemporaryFile(dir=link.parent, prefix='.sunrain-update-', suffix='.tmp'):
                pass
        except (OSError, RuntimeError) as error:
            # The song is already committed. Don't retry a successful write.
            print('Player refresh notification failed:', type(error).__name__, flush=True)

    def _overlay_names(self):
        """One directory pass per bulk operation, no stat per unrelated song."""
        try:
            if not stat.S_ISDIR(self.tag_view.lstat().st_mode) or self.tag_view.resolve(strict=True) != self.tag_view:
                return set()
            with os.scandir(self.tag_view) as files:
                names = {f.name for f in files if f.is_file(follow_symlinks=False)}
        except (OSError, RuntimeError):
            return set()
        for name in self._tag_cache.keys() - names:
            del self._tag_cache[name]
        return names

    def _source(self, key):
        info, src, root = self.items[key]
        try:
            if (not plain(src, root) or key != self.identity(info['path'], src.stat())
                    or self._version(src) != info['_scanVersion']):
                raise ValueError('文件已变化，请稍后刷新')
            if not self.inplace:
                imported = self._imported(key)
                if (self._version(imported) if imported else None) != info.get('_importVersion'):
                    raise ValueError('整理副本已变化，请稍后刷新')
        except (OSError, ValueError, RuntimeError):
            self._stale(info)
            raise ValueError('文件已变化，请重新扫描') from None
        return info, src

    @staticmethod
    def _relative(item):
        label, suffix = item['path'].split('/', 1)
        rel = Path('原曲库' if label == '已刮削' else label) / suffix
        return rel.with_suffix('.wma') if item.get('extension') == '.wma' else rel

    def _withdraw(self, rel, target=None):
        """Retire only a managed, unchanged display link. Never unlink its target."""
        if target is None:
            row = self.db.execute('SELECT target FROM links WHERE rel=?', (str(rel),)).fetchone()
            if not row:return
            target = row[0]
        p = self.view / rel
        if p.parent.resolve() != p.parent or not p.is_relative_to(self.view):return
        if p.is_symlink() and os.readlink(p) == target:
            p.unlink()

    def _stale(self, item):
        # An observed change revokes access at once. The next scan persists the
        # new file identity and issues a fresh review token, never a path-only pass.
        item['_review'] = replace(item['_review'], status='pending', version='',
                                  reason='文件已变化，请重新扫描', draft={})
        self._withdraw(self._relative(item))

    @staticmethod
    def _version(path):
        st = path.lstat()
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    def _overlay(self, key, imported, names=None):
        """Bind a correction to the exact file it was derived from, never to an older edition."""
        if names is not None and not names:
            return None
        item, source, _ = self.items[key]
        ext = (imported or source).suffix.lower()
        if ext not in ('.mp3', '.flac'):
            return None
        try:
            base_id = key if imported is None else self.identity(item['path'], imported.stat())
            name = base_id + ext
            if names is not None and name not in names:
                return None
            path = self.tag_view / name
            if not stat.S_ISREG(path.lstat().st_mode) or not plain(path, self.imports):
                return None
            self._source(key)
            if imported is not None and not plain(imported, self.imports):
                return None
            version = self._version(path)
            cached = self._tag_cache.get(name)
            if not cached or cached[0] != version:
                tags = tagcore.read_tags(path)
                if blocking(tags) or abs(tags['duration'] - item['duration']) > 1 or self._version(path) != version:
                    return None
                cached = self._tag_cache[name] = (version, tags)
            return path, cached[1]
        except (OSError, ValueError, RuntimeError, MutagenError):
            # A partial, stale or unreadable correction must not hide the original.
            return None

    @staticmethod
    def _curated(item, tags):
        out = dict(item)
        for field in tagcore.SCHEMA:
            if tags.get(field):
                out[field] = tags[field]
                out.pop('predicted' + field[0].upper() + field[1:], None)
        for field in ('cover', 'lyrics'):
            out[field] = bool(item.get(field) or tags.get(field))
        return out

    def _imported(self, key):
        op = self.db.execute('SELECT dest FROM copies WHERE id=?', (key,)).fetchone()
        if op:
            path = self.imports / op[0]
            if path.is_file() and plain(path, self.imports):
                return path
        return None

    def _show(self,key,names=None):
        item,src,_=self.items[key]
        if item['_review'].status != 'approved':
            raise ValueError('未审核的曲目不能发布')
        overlay = None
        if not self.inplace:
            imported = self._imported(key)
            overlay = self._overlay(key, imported, names)
            src = overlay[0] if overlay else imported or src
        expected = item.get('_importVersion') or item['_scanVersion']
        try:
            if (item['_review'].status != 'approved' or
                    not overlay and self._version(src) != expected):
                raise ValueError('发布前文件已变化，请重新扫描')
        except (ValueError,OSError):
            self._stale(item)
            raise
        rel=self._relative(item)
        self._publish(rel,src)
        return str(rel)

    def _apply(self,items,hidden,errors,pending):
        albums={}
        for t,p,_ in items.values():
            if t['_review'].status != 'approved':continue
            a=album_key(t)
            if a and t['cover']:albums.setdefault(a,p)
        visible={k:entry for k,entry in items.items() if k not in hidden}
        # A readable credit on another encoding is a stronger hint than a filename.
        credits={}
        alternates={}
        for loser,winner in hidden.items():
            t=hints(items[loser][0])
            if t.get('cover') or t.get('lyrics'):
                alternates.setdefault(winner,[]).append(items[loser])
            if t['title'] and t['artist']:
                credits.setdefault(winner,{})[norm(t['title']),norm(t['artist'])]=t
        for winner,choices in credits.items():
            if len(choices)!=1 or winner not in visible:continue
            t=visible[winner][0]
            known=hints(t)
            ref=next(iter(choices.values()))
            if all(not known[k] or norm(known[k])==norm(ref[k]) for k in ('title','artist')):
                for k in ('title','artist'):
                    if not known[k]:t['predicted'+k.capitalize()]=ref[k]
        with self.lock, self.db:
            self._all_items=items
            self.items=visible
            self.artists=albums
            self.alternates=alternates
            self.errors=errors
            self.duplicates=len(hidden)
            self.originals=len(items)
            self.dedup_pending=len(pending)
            self.db.execute('DELETE FROM merge')
            self.db.executemany('INSERT INTO merge VALUES (?,?)',hidden.items())
            names = set() if self.inplace else self._overlay_names()
            published = {k: entry for k, entry in visible.items() if entry[0]['_review'].status == 'approved'}
            active=set()
            for k,(item,_,_) in published.items():
                try:active.add(self._show(k,names))
                except (ValueError, OSError):
                    if item['_review'].version:raise
            for item,src,root in published.values():
                if item['_review'].status!='approved':continue
                for side in item.get('_adjacent',[]):
                    label,suffix=item['path'].split('/',1)
                    rel=Path('原曲库' if label=='已刮削' else label)/Path(suffix).parent/side
                    if str(rel) not in active and plain(src.parent/side,root):
                        self._publish(rel,src.parent/side)
                        active.add(str(rel))
            # Retire our own old display links only; never touch the targets.
            for rel,target in self.db.execute('select rel,target from links').fetchall():
                if rel in active:continue
                self._withdraw(rel,target)
                self.db.execute('DELETE FROM links WHERE rel=?',(rel,))
            self.last=time.monotonic()
            self.indexing=False

    def refresh(self,compute=False):
        if not self.scanlock.acquire(False):return
        self.indexing=True
        try:
            data,errors=index(self.roots,self.cache/'index.db')
            if not data and errors:raise RuntimeError('无法读取源目录')
            with self.lock, self.db:
                if not self.inplace:
                    # Read registered copies themselves. A saved display tag is
                    # not evidence that a replacement still has that identity.
                    for key, dest in self.db.execute('SELECT id,dest FROM copies'):
                        if key not in data:continue
                        path = self.imports / dest
                        if not path.is_file() or not plain(path, self.imports):continue
                        item = data[key][0]
                        version = self._version(path)
                        prior = self.items.get(key)
                        try:
                            if prior and prior[0].get('_importVersion') == version:
                                tags = prior[0]['_importTags']
                            else:
                                tags = tagcore.read_tags(path)
                            if self._version(path) != version or abs(item['duration'] - tags['duration']) > 1:
                                raise ValueError('整理副本版本不符')
                        except (ValueError, MutagenError, OSError):
                            tags = {}
                        item.update(_importTags=tags, _importVersion=version)
                changed = self.reviews.scan(data)
                # Do not leave previous links live during fingerprint computation.
                for item,_,_ in data.values():
                    if item['_review'].status != 'approved':
                        self._withdraw(self._relative(item))
                if changed:
                    fp=audio_db(self.cache/'fp.db')
                    try:
                        with fp:
                            for table in ('chroma','content_hash','entire_song'):
                                if fp.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                                    fp.executemany(f'DELETE FROM {table} WHERE id=?', ((k,) for k in changed))
                    finally:fp.close()
            self._select(data,errors,compute)
        finally:
            self.indexing=False
            self.scanlock.release()

    def _select(self, data, errors, compute):
        # Rejects and unreviewed tracks never compete with approved encodings
        # and cannot donate credits, covers, lyrics, or sidecars.
        approved = {k: (self._curated(item, item['_importTags']) if '_importTags' in item else item, path, root)
                    for k, (item,path,root) in data.items() if item['_review'].status == 'approved'}
        db=audio_db(self.cache/'fp.db')
        try:
            if compute:compare(approved,db)
            hidden,work=choose(approved,db)
            if compute and work:
                self.dedup_pending=len(work)
                fill(db,work,1,lambda n:setattr(self,'dedup_pending',len(work)-n))
                hidden,work=choose(approved,db)
            if not work:refine(approved,db,hidden,compute)
            self._apply(data,hidden,errors,work)
        finally:db.close()

    def listing(self, batch_id=None):
        with self.lock:
            done={i:self.imports/dest for i,dest in self.db.execute('SELECT id,dest FROM copies')
                  if i in self.items and (self.imports/dest).is_file()}
            finished = set()
            if self.inplace and batch_id:
                finished = {k for k, in self.db.execute('SELECT id FROM batch_writes WHERE job=?', (batch_id,))}
            names = self._overlay_names()
            rows=[]
            for k,(item,_,_) in self.items.items():
                decision = item['_review']
                tags = item.get('_importTags', item)
                display = {key:v for key,v in item.items() if not key.startswith('_')}
                if self.inplace:
                    display['imported'] = k in finished
                    if k in done or k + item['extension'] in names:
                        display['readonly'] = True
                else:
                    display['imported']=k in done
                    if '_importTags' in item:
                        display=self._curated(display,tags)
                    overlay = self._overlay(k, done.get(k), names)
                    if overlay:
                        tags = overlay[1]
                        display = self._curated(display, tags)
                row = hints(display)
                row.update(decision.describe(tags))
                if not row['published']:
                    row['reviewOriginal'] = {f:tags.get(f,'') for f in tagcore.SCHEMA}
                    if decision.status == 'manual':
                        row = {f:v for f,v in row.items() if not f.startswith('predicted')}
                    row.update(decision.draft)
                rows.append(row)
            published = sum(row['published'] for row in rows)
            return dict(tracks=rows,errors=self.errors,indexing=self.indexing,inplace=self.inplace,
                        published=published,reviewPending=len(rows)-published,
                        reviewManual=sum(row['reviewStatus']=='manual' for row in rows),
                        duplicates=self.duplicates,originals=self.originals,dedupPending=self.dedup_pending)

    def resolve(self,k,fields,cover,lyrics,tags):
        item,_=self.lookup(k)
        if item['_review'].status != 'approved':
            raise ValueError('请先审核曲目')
        clean=hints(item)
        clean.update({name:v.strip() for name,v in fields.items() if isinstance(v,str) and v.strip()})
        clean=hints(clean)
        original=clean
        clean=proposed(clean,tags)
        guessed={name:clean[name] for name in ('title','artist') if not original.get(name) and clean.get(name)}
        art=None
        text=''
        for donor,p,base in self.alternates.get(k,[]):
            if not p.is_file() or not plain(p,base) or identity(donor['path'],p.stat())!=donor['id']:continue
            other=hints(donor)
            if any(clean.get(f) and other.get(f) and norm(clean[f])!=norm(other[f]) for f in ('artist','title')):continue
            if cover and not art and not item['cover'] and donor['cover'] and (
                    not clean.get('album') or album_key(other)==album_key(clean)):
                art=embedded(p,p.stat().st_mtime_ns)
            if lyrics and not text and not item['lyrics'] and donor['lyrics'] and abs(donor['duration']-item['duration'])<.35:
                text=embedded_lyrics(p)
        art_source='本地同一录音' if art else '本地同歌手、同专辑'
        if cover and not item.get('cover') and not art:
            sibling=self.artists.get(album_key(clean))
            if sibling:
                try:art=embedded(sibling,sibling.stat().st_mtime_ns)
                except OSError:pass
        if suitable(clean):
            result=enrich(clean,want_cover=bool(cover and not art),want_lyrics=bool(lyrics and not text),want_tags=tags)
        else:
            result={'fields':{},'sources':{},'lyrics':'','cover':None,'notes':['版本不明确、串烧或标签不全，跳过网络查询']}
        if guessed:
            if result['fields'] or result['lyrics']:
                result['fields'].update(guessed)
                result['sources']['identity']='本地线索与曲库时长复核'
            else:
                return dict(fields={},lyrics='',cover=None,sources={},notes=['候选歌手或曲名未通过在线复核'])
        if art:
            result['cover']=art
            result['sources']['cover']=art_source
        if text:
            result['lyrics']=text
            result['sources']['lyrics']='本地同一录音'
        if tags and (result['fields'] or result['cover'] or result['lyrics']):
            for field in ('title','artist','album','albumArtist','composer'):
                value=original.get(field)
                raw=item.get(field)
                if value and raw and value!=raw and not fields.get(field) and ',' not in raw:
                    if repair(raw,field,item['path'],item.get('artist',''))==value:
                        result['fields'].setdefault(field,value)
        return result

    def lookup(self,key):
        with self.lock:
            info,src = self._source(key)
            if self.inplace:
                return info, src
            imported = self._imported(key)
            overlay = self._overlay(key, imported)
            if overlay:
                return self._curated(info, overlay[1]), overlay[0]
            if imported:
                return self._curated(info, info['_importTags']), imported
            return info,src

    def review_input(self, key, *, allow_manual=False):
        """Administrator candidate query input. Predictions here are never saved."""
        with self.lock:
            info, _ = self.lookup(key)
            decision = info['_review']
            if decision.status == 'manual' and not allow_manual:
                raise ValueError('已退回，请手填曲名和歌手后重新提交')
            row = hints({k:v for k,v in info.items() if not k.startswith('_')})
            row.update(decision.draft)
            if decision.status == 'manual':
                return {k:v for k,v in row.items() if not k.startswith('predicted')}
            return proposed(row, True)

    def review(self, key, action, version, fields=None, reason=''):
        """Apply an authenticated admin decision using the listing's reviewVersion.

        reject removes a track from playback, resubmit stores hand-entered
        corrections without touching audio, approve verifies and publishes them.
        """
        with self.scanlock, self.lock:
            if self.indexing or self.dedup_pending:
                raise ValueError('请等待曲库扫描和声音比对完成')
            item, _ = self._source(key)
            self.reviews.check(item, version)
            decision = item['_review']
            edits = validate_fields(fields, tagcore.SCHEMA)
            if action == 'reject' and decision.status in ('approved','pending'):
                if edits or not isinstance(reason,str) or not reason.strip() or len(reason)>160 or any(
                        0xd800 <= ord(c) <= 0xdfff for c in reason):
                    raise ValueError('退回时请只填写原因（最多 160 字）')
                with self.db:
                    self.reviews.save(item, 'manual', reason.strip())
                    self._withdraw(self._relative(item))
            elif action == 'resubmit' and decision.status == 'manual':
                original = item.get('_importTags',item)
                if not edits.keys() & (set(REQUIRED) | set(blocking(original))):
                    raise ValueError('请手工填写曲名、歌手或需修正的标签')
                require_identity({k:edits.get(k, original.get(k)) for k in REQUIRED})
                with self.db:
                    self.reviews.save(item, 'pending', decision.reason, edits)
            elif action == 'approve' and decision.status == 'pending':
                edits = {**decision.draft, **edits}
                current, _ = self.lookup(key)
                require_identity({**current, **edits})
                edits = {k:v for k,v in edits.items() if v != current.get(k)}
                if edits:
                    if self.inplace:
                        _, key = self._write_original(key, edits, None, None, None)
                    elif '_importVersion' in item:
                        self._correct_import(key, edits)
                    else:
                        self._make_copy(key, edits, None, None, publish=False)
                    item = self.items[key][0]
                else:
                    # A replaced but well-tagged file can be confirmed without
                    # rewriting it. A suggestion alone is never merged here.
                    self._source(key)
                    with self.db:
                        self.reviews.save(item, 'approved')
            else:
                raise ValueError('当前审核状态不允许此操作')
            if action == 'approve' or decision.status == 'approved':
                self._select(self._all_items, self.errors, True)
            return dict(id=key, path=item['path'], reviewStatus=item['_review'].status,
                        published=key in self.items and item['_review'].status=='approved')

    def _correct_import(self, key, edits):
        """On re-review edit the existing managed copy, never the source or an overlay."""
        item, source, root = self.items[key]
        path = self._imported(key)
        if not path or path != self.lookup(key)[1] or not item.get('_importTags'):
            raise ValueError('整理副本无法核验，请先检查文件')
        imported = dict(item['_importTags'], path=item['path'], extension=path.suffix.lower(),
                        id=identity(item['path'], path.stat()))
        with inplace.stage(path, self.imports, imported, edits, None, None) as (tags, saved):
            require_identity(tags)
            self._source(key)
        version = self._version(path)
        if version[:4] != (saved.st_dev, saved.st_ino, saved.st_size, saved.st_mtime_ns):
            raise ValueError('整理副本再次变化，请重新扫描')
        metadata = {f:tags[f] for f in (*tagcore.SCHEMA, 'cover', 'lyrics', 'duration')}
        updated = dict(item, _importTags=metadata, _importVersion=version)
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO saved_metadata VALUES(?,?)',
                            (key, json.dumps(metadata)))
            self.reviews.save(updated, 'approved')
        self.items[key] = self._all_items[key] = (updated, source, root)

    def _write_original(self, key, fields, art, lyrics, batch_id):
        # Match refresh's lock order. Never publish a stale scan over a fresh edit.
        with self.scanlock, self.lock, self.db:
            info, src = self._source(key)
            root = self.items[key][2]
            if self.indexing or self.dedup_pending:
                raise ValueError('请等待曲库扫描和声音比对完成')
            overlay = self.tag_view / (key + src.suffix.lower())
            if self._imported(key) or overlay.exists() or overlay.is_symlink() or self.tag_view.is_symlink():
                raise ValueError('仍有整理副本，请先完成迁移')
            if not any(str(fields.get(f) or '').strip() and str(fields[f]).strip() != info.get(f)
                       for f in tagcore.SCHEMA) and not art and not lyrics:
                return None, key
            with inplace.stage(src, root, info, fields, art, lyrics) as (tags, saved):
                require_identity(tags)
                new_key = identity(info['path'], saved)
                # Pre-seed only the exact staged identity. If interrupted before
                # rename, the original ID remains live and is retried on resume.
                fp = audio_db(self.cache/'fp.db')
                try:
                    with fp:
                        for table, column in (('chroma', 'fp'), ('content_hash', 'digest'), ('entire_song', 'fp')):
                            if fp.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                                fp.execute(f'INSERT OR REPLACE INTO {table} SELECT ?,{column} FROM {table} WHERE id=?',
                                           (new_key, key))
                finally:
                    fp.close()
                if batch_id:
                    self.db.execute('INSERT OR REPLACE INTO batch_writes VALUES(?, ?)', (new_key, batch_id))
                    self.db.commit()
            new_version = self._version(src)
            if new_version[:4] != (saved.st_dev, saved.st_ino, saved.st_size, saved.st_mtime_ns):
                raise ValueError('写回后源文件再次变化，请重新扫描')
            updated = dict(info, **tags, id=new_key, bytes=saved.st_size, _scanVersion=new_version)
            self.reviews.save(updated, 'approved')
            for field in ('cover', 'lyrics'):
                updated[field] = info[field] or tags[field]
            for field in ('title', 'artist'):
                if tags[field]:
                    updated.pop('predicted' + field.capitalize(), None)
            del self.items[key]
            self.items[new_key] = (updated, src, root)
            del self._all_items[key]
            self._all_items[new_key] = self.items[new_key]
            if key in self.alternates:
                self.alternates[new_key] = self.alternates.pop(key)
            old_album = album_key(info)
            if self.artists.get(old_album) == src:
                del self.artists[old_album]
            if updated['cover'] and album_key(updated):
                self.artists.setdefault(album_key(updated), src)
            self.db.execute('UPDATE merge SET winner=? WHERE winner=?', (new_key, key))
            self._notify_player(updated, src)
            return info['path'], new_key

    def copy(self,key,fields,art=None,lyrics=None,*,batch_id=None):
        with self.scanlock, self.lock:
            if self.items[key][0]['_review'].status != 'approved':
                raise ValueError('请先审核曲目')
            if self.inplace:
                return self._write_original(key, fields, art, lyrics, batch_id)[0]
            return self._make_copy(key, fields, art, lyrics, publish=True)

    def _make_copy(self,key,fields,art,lyrics,*,publish):
        with self.lock, self.db:
            info,src = self.lookup(key)
            if info.get('readonly'):raise ValueError('此格式仅支持播放')
            prior = self.db.execute('SELECT dest FROM copies WHERE id=?',(key,)).fetchone()
            if prior and (self.imports/prior[0]).exists():
                raise FileExistsError
            if shutil.disk_usage(self.tmp).free < src.stat().st_size + 128*1024**2:
                raise ValueError('整理目录空间不足')
            before = self._version(src)
            with tempfile.TemporaryDirectory(dir=self.tmp) as sandbox:
                tmp = Path(sandbox)/('staged'+src.suffix.lower())
                shutil.copyfile(src,tmp)
                if self.lookup(key)[1] != src or self._version(src) != before:
                    raise ValueError('文件已变化，请稍后刷新')
                original = tagcore.read_tags(tmp)
                tagcore.write_tags(tmp,fields)
                write_extras(tmp,art,lyrics)
                new = tagcore.read_tags(tmp)
                require_identity(new)
                if (art and not new['cover']) or (lyrics and not new['lyrics']):
                    raise ValueError('封面或歌词复核失败')
                if abs(new['duration']-original['duration'])>1 or any(original[k] and not new[k] for k in ('cover','lyrics')):
                    raise ValueError('校验失败，未发布副本')
                for field in tagcore.SCHEMA:
                    value = str(fields.get(field) or '').strip()
                    if value and (value if field!='track' else str(int(value.split('/')[0]))) != new[field]:
                        raise ValueError('写入后的标签校验失败：'+field)
                artist = segment(new['artist'],'未知歌手')
                album = segment(new['album'],'未分类专辑')
                title = segment(new['title'],segment(self.items[key][1].stem,'未命名'))
                parent = self.imports
                for name in (segment(new['albumArtist'],artist),album):
                    parent /= name
                    parent.mkdir(mode=0o750,exist_ok=True)
                    if parent.resolve() != parent or not parent.is_dir():
                        raise ValueError('目录不可用')
                dest = parent / (artist+' - '+title+tmp.suffix)
                relative = dest.relative_to(self.imports).as_posix()
                if dest.exists() or dest.is_symlink():
                    raise FileExistsError
                self.db.execute('INSERT INTO copies VALUES(?,?) ON CONFLICT(id) DO UPDATE SET dest=excluded.dest',(key,relative))
                display={k:v for k,v in new.items() if k not in ('duration','cover','lyrics') and v}
                display.update(cover=bool(info['cover'] or new['cover']),lyrics=bool(info['lyrics'] or new['lyrics']))
                self.db.execute('INSERT OR REPLACE INTO saved_metadata VALUES(?,?)',(key,json.dumps(display)))
                # Publish only the fully written private copy, never link to the source.
                os.chmod(tmp,0o640)
                with tmp.open('rb') as ready:
                    os.fsync(ready.fileno())
                original_item, source, root = self.items[key]
                if (not plain(source, root) or self._version(source)!=original_item['_scanVersion']
                        or self._version(src)!=before):
                    raise ValueError('文件已变化，请重新扫描')
                os.link(tmp,dest)
                identity = self._version(tmp)[:2]
                try:
                    tmp.unlink()
                    updated = dict(original_item, _importTags=new, _importVersion=self._version(dest))
                    if updated['_importVersion'][:2] != identity:
                        raise ValueError('整理副本已变化')
                    self.reviews.save(updated, 'approved')
                    self.items[key] = self._all_items[key] = (updated, source, root)
                    if publish:self._show(key)
                    self.db.commit()
                except Exception:
                    self.items[key] = self._all_items[key] = (original_item, source, root)
                    if not dest.is_symlink() and dest.exists() and self._version(dest)[:2] == identity:
                        dest.unlink()
                    raise
                return relative
