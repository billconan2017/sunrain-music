# SPDX-License-Identifier: GPL-3.0-only
"""Admin-only review of already staged JPEG artwork. No network or media writes."""
from contextlib import contextmanager
import hashlib
import io
import json
import math
import re
import secrets
import time
import unicodedata

from aiohttp import web
from PIL import Image

from artist_identity import credits
import reindex
import studio


_REVISION = re.compile(r'[A-Za-z0-9_-]{1,128}')
_MARKERS = (
    r'现场|現場|演唱[会會]|(?<![a-z])live(?![a-z])',
    r'(?<![a-z])(?:dj|remix|rmx)(?![a-z])|混音|电音版',
    r'翻唱|(?<![a-z])cover(?![a-z])',
    r'伴奏|卡拉\s*ok|karaoke',
    r'纯音乐|纯演奏|器乐|instrumental',
    r'变速变调|加速版|慢速版|升调版|降调版|sped up|slowed|nightcore',
    r'串烧|串燒|megamix|non[ -]?stop',
    r'不插电|unplugged|acoustic',
    r'重制版|remaster(?:ed)?',
    r'粤语版|粵語版|cantonese version',
    r'国语版|國語版|mandarin version',
)


def basis(m):
    """Bind the candidate to this recording, independently of lyric changes."""
    identity = {k: m.get(k) or '' for k in (
        'title','artist','album','format','form','version_id','recording_id','audio_version')}
    identity['version_id'] = identity['version_id'] or m.get('id') or ''
    identity['duration'] = float(m.get('duration') or 0)
    versions = m.get('version') or ()
    identity['version'] = sorted(set(versions)) if isinstance(versions, (list, tuple)) else versions
    identity['tags'] = sorted(set(m.get('tags') or ()) & {
        '现场','DJ','混音','翻唱','伴奏','纯音乐','器乐','变速变调','合唱','原唱','独唱','录音室'})
    return hashlib.sha256(studio.pack(identity).encode()).hexdigest()


def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS xb_cover_review(
        id TEXT PRIMARY KEY,revision TEXT,basis TEXT,art TEXT,provider TEXT,
        match_title TEXT,match_artist TEXT,match_album TEXT,reason TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS xb_cover_decisions(
        id TEXT,basis TEXT,art TEXT,revision TEXT,action TEXT,actor TEXT,ts INTEGER,
        provider TEXT,match_title TEXT,match_artist TEXT,match_album TEXT,reason TEXT,
        batch TEXT,PRIMARY KEY(id,basis,art))""")
    # Studio restores metadata and checks the row revision and file version.
    # Restore the separate cover column before its normal reindex step, only
    # for an explicit undo of the approving batch. Shared JPEGs are untouched.
    if c.execute("""SELECT count(*) FROM sqlite_master WHERE type='table'
                    AND name IN ('tracks','studio_batches')""").fetchone()[0] == 2:
        c.execute("""CREATE TRIGGER IF NOT EXISTS xb_cover_undo AFTER UPDATE OF meta ON tracks
            WHEN OLD.cover_key IS NOT NULL AND NEW.cover_key=OLD.cover_key
            AND json_extract(OLD.meta,'$.cover_batch') IS NOT NULL
            AND json_extract(NEW.meta,'$.cover_batch') IS NULL
            AND EXISTS(SELECT 1 FROM studio_batches b
                WHERE b.batch=json_extract(OLD.meta,'$.cover_batch')
                AND b.action='approve_cover' AND b.undone_by IS NOT NULL)
            BEGIN
                UPDATE tracks SET cover_key=NULL WHERE id=NEW.id;
                INSERT OR IGNORE INTO xb_cover_review
                    SELECT id,lower(hex(randomblob(32))),basis,art,provider,match_title,
                           match_artist,match_album,reason FROM xb_cover_decisions
                    WHERE id=NEW.id AND art=OLD.cover_key AND action='approve'
                      AND batch=json_extract(OLD.meta,'$.cover_batch');
                DELETE FROM xb_cover_decisions WHERE id=NEW.id AND art=OLD.cover_key
                    AND action='approve' AND batch=json_extract(OLD.meta,'$.cover_batch');
            END""")


def decided(c, key, basis, art):
    return c.execute("""SELECT 1 FROM xb_cover_decisions
                        WHERE id=? AND basis=? AND art=?""", (key,basis,art)).fetchone() is not None


def _conflict(message):
    raise web.HTTPConflict(text=json.dumps({'message':message},ensure_ascii=False),
                           content_type='application/json')


def _admin(req):
    if not req.get('user'):
        raise web.HTTPUnauthorized()
    if req.get('admin') is not True:
        raise web.HTTPForbidden()


def _key(req):
    key = req.match_info['id']
    if not studio.KEY.fullmatch(key):
        raise web.HTTPNotFound()
    return key


def _jpeg(c, key, revision):
    row = c.execute("""SELECT a.bytes,q.art FROM xb_cover_review q JOIN artwork a ON a.k=q.art
        WHERE q.id=? AND q.revision=? AND length(a.bytes) BETWEEN 4 AND 4194304""",
        (key,revision)).fetchone()
    if not row or not isinstance(row[0], bytes):
        return None
    raw, art = row
    if not raw.endswith(b'\xff\xd9') or hashlib.sha256(raw).hexdigest() != art:
        return None
    try:
        with Image.open(io.BytesIO(raw),formats=['JPEG']) as image:
            if image.width * image.height > 4096 * 4096:
                return None
            image.verify()
    except (Image.DecompressionBombError, OSError, ValueError):
        return None
    return raw


def _normal(value):
    return ''.join(unicodedata.normalize('NFKC',value or '').casefold().split())


def _matches(m, q):
    # Deliberately retain qualifiers in the title and all credited performers.
    # An alternate album title can be reviewed, a different edition cannot.
    title = _normal(m.get('title'))
    if not title or title != _normal(q['match_title']):
        return False
    def names(value):
        return {_normal(name) for _,name in credits(value or '')}
    local = names(m.get('artist'))
    if not local or local != names(q['match_artist']):
        return False
    local_text = ' '.join([m['title'],m.get('album') or '',m.get('form') or '',
                           *(m.get('version') or ()),*(m.get('tags') or ())])
    other_text = ' '.join((q['match_title'],q['match_album'] or ''))
    return all(bool(re.search(p,local_text,re.I)) == bool(re.search(p,other_text,re.I))
               for p in _MARKERS)


@contextmanager
def _unchanged(path, signature):
    import libdb
    try:
        # access checks the inventory signature on both entry and exit.
        with libdb.access(path, json.loads(signature)):
            yield
    except (libdb.Changed, OSError):
        _conflict('文件已变化或暂时不可用，请重新核对')


def _approve(c, actor, q, now):
    key = q['id']
    row = studio.one(c,key)
    file = c.execute("""SELECT f.sig,t.cover_key FROM files f JOIN tracks t USING(id)
                        WHERE f.id=?""",(key,)).fetchone()
    m = json.loads(row['meta'])
    if (row['tab']!='audio' or row['kind']!='audio' or row['stage']!=1
            or row['state']!='published' or m.get('review') is not False
            or m.get('kind')!='audio' or m.get('id')!=key or m.get('form')!=row['form']
            or not isinstance(m.get('duration'),(float,int))
            or not math.isfinite(m['duration']) or m['duration']<=0):
        _conflict('当前音频尚未确认入库')
    if file['cover_key'] or m.get('cover') or m.get('cover_source') or 'cover' in (m.get('locks') or ()):
        _conflict('已有封面或封面已锁定，请重新核对')
    if q['basis'] != basis(m) or not _matches(m,q):
        _conflict('曲目、署名或录音版本不符，请重新核对')
    if not _jpeg(c,key,q['revision']):
        _conflict('候选图片已失效')
    batch = secrets.token_hex(12)
    revision = row['revision']+1
    with _unchanged(row['path'],file['sig']):
        snapshot = studio._snapshot(c,row)
        c.execute('INSERT INTO studio_changes VALUES(?,?,?,?)',
                  (batch,key,revision,studio.pack(snapshot)))
        c.execute("""INSERT INTO studio_batches VALUES(?,?,?,'approve_cover',1,?,NULL,?,?)""",
                  (batch,now,actor,'批准封面','cover_'+batch,q['revision']))
        c.execute("""INSERT INTO studio_decision VALUES(?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET revision=excluded.revision""",
                  (key,revision,row['state'],row['comment'] or '',row['original'] or row['meta']))
        m.update(cover=True,cover_source=q['provider'],cover_batch=batch,
                 locks=sorted(set(m.get('locks') or ()) | {'cover'}))
        c.execute("UPDATE tracks SET cover_key=?,meta=? WHERE id=?",
                  (q['art'],studio.pack(m),key))
        reindex.project(c,key)
    return batch


def _change(c, actor, key, body):
    if (not isinstance(body,dict) or set(body)!={'action','revision'} or
            body['action'] not in ('approve','dismiss') or not isinstance(body['revision'],str)
            or not _REVISION.fullmatch(body['revision'])):
        raise web.HTTPBadRequest()
    action, revision = body['action'], body['revision']
    with c:
        c.execute('BEGIN IMMEDIATE')
        q = c.execute('SELECT * FROM xb_cover_review WHERE id=? AND revision=?',
                      (key,revision)).fetchone()
        if not q or decided(c,key,q['basis'],q['art']):
            _conflict('候选已更新或已处理，请刷新')
        now = int(time.time())
        batch = _approve(c,actor,q,now) if action=='approve' else None
        c.execute("""INSERT INTO xb_cover_decisions
            SELECT id,basis,art,revision,?,?,?,provider,match_title,match_artist,
                   match_album,reason,? FROM xb_cover_review WHERE id=? AND revision=?""",
            (action,actor,now,batch,key,revision))
        c.execute('DELETE FROM xb_cover_review WHERE id=? AND revision=?',(key,revision))
        c.execute('INSERT INTO audit(ts,event,info) VALUES(?,?,?)',
                  (now,'cover_'+action,studio.pack(dict(id=key,actor=actor,revision=revision,
                                                       provider=q['provider'],batch=batch))))
    return dict(ok=True,id=key,action=action,batch=batch)


def attach(app, writer):
    setup(writer)

    async def listing(req):
        _admin(req)
        try:
            page, limit = int(req.query.get('page','1')), int(req.query.get('limit','12'))
        except ValueError:
            raise web.HTTPBadRequest()
        if not 1 <= page <= 100000 or not 1 <= limit <= 100:
            raise web.HTTPBadRequest()
        total = writer.execute('SELECT count(*) FROM xb_cover_review').fetchone()[0]
        rows = writer.execute("""SELECT q.id,q.revision,q.provider,q.match_title,q.match_artist,
            q.match_album,q.reason,t.meta FROM xb_cover_review q LEFT JOIN tracks t USING(id)
            ORDER BY q.rowid LIMIT ? OFFSET ?""",(limit,(page-1)*limit))
        items = []
        for row in rows:
            item = dict(row)
            m = json.loads(item.pop('meta') or '{}')
            item.update({k:m.get(k) or '' for k in ('title','artist','album')})
            items.append(item)
        return web.json_response(dict(items=items,total=total,page=page,limit=limit))

    async def picture(req):
        _admin(req)
        key, revision = _key(req), req.match_info['revision']
        raw = _jpeg(writer,key,revision) if _REVISION.fullmatch(revision) else None
        if not raw:
            raise web.HTTPNotFound()
        return web.Response(body=raw,content_type='image/jpeg',headers={'Cache-Control':'private, no-store'})

    async def change(req):
        _admin(req)
        try:
            return web.json_response(_change(writer,req['user'],_key(req),req.get('body')))
        except LookupError:
            _conflict('当前记录已变化，请刷新')

    app.router.add_get('/api/admin/covers', listing)
    app.router.add_get('/api/admin/covers/{id}/{revision}', picture)
    app.router.add_post('/api/admin/covers/{id}', change)
