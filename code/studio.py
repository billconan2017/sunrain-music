# SPDX-License-Identifier: GPL-3.0-only
"""Review a snapshot. The only writable resource is the injected SQLite database."""
import hashlib
import json
import re
import secrets
import time
import unicodedata
from pathlib import PurePosixPath

from review_core import blocking
from reindex import is_numeric_match, refresh_one, review_detail
from review_store import require_identity, validate_fields

KEY = re.compile('[0-9a-f]{24}')
FIELDS = ('title', 'artist', 'album', 'composer', 'year', 'language', 'genre', 'form', 'tags')
FORMS = {'audio': ('单曲', '连续串烧', '联唱', '混搭', '整轨录音', '伴奏', '非音乐音频', '待判定'),
         'video': ('MV', '歌词视频', '现场视频', '连续串烧视频', '纪录片', '访谈', '待判定视频')}
VALID = ('accept', 'reject', 'edit', 'reopen', 'reindex', 'hide_lyrics', 'verify_lyrics',
         'confirm_candidate', 'dismiss_candidate')
BASE = """ FROM tracks t JOIN files f ON f.id=t.id
    LEFT JOIN studio_decision d ON d.id=t.id """
SELECT = """SELECT t.id,t.tab,t.meta,t.form,t.search,t.lyric_status,t.has_candidate,
    f.path,f.ver,f.kind,f.stage,coalesce(d.revision,0) AS revision,
    coalesce(d.state,case when t.tab='review' then 'pending' else 'published' end) AS state,
    d.note AS comment,d.original """
REPORT = """ EXISTS (SELECT 1 FROM studio_reports p WHERE p.id=t.id AND p.done=0) """
PENDING = "t.tab='review' AND coalesce(d.state,'pending')='pending'"
PUBLISHED = "t.tab IN ('audio','video')"
# Evaluate these once when a track changes. Listing can then aggregate
# narrow rows without decoding metadata, loading lyrics or caching stale counts.
_FLAGS = {
    'suspect': """json_extract(t.meta,'$.genre') IN ('Blues','5051245_501192') AND
        NOT EXISTS (SELECT 1 FROM json_each(t.meta,'$.locks') WHERE value='genre')""",
    'prefix': """json_extract(t.meta,'$.artist') GLOB '[0-9]*'
        AND json_extract(t.meta,'$.reason')='文件名与内嵌歌手不一致'""",
    'short': "json_extract(t.meta,'$.short_flag')=1",
    'inferred': "json_array_length(t.meta,'$.inferred')>0",
    **{'needs_'+k: "json_extract(t.meta,'$.needs_"+k+"')=1" for k in ('language','year','genre')}
}
_FLAG_JOIN = ' JOIN studio_flags g ON g.id=t.id '
FILTERS = {'pending': PENDING, 'pending_audio': PENDING+" AND f.kind='audio'",
           'pending_mv': PENDING+" AND f.kind='video'", 'prefix': PENDING+' AND g.prefix',
           'unresolved': PENDING+' AND NOT g.prefix',
           'rejected': "d.state='rejected'", 'published': PUBLISHED,
           'reported': REPORT, 'online': "t.has_candidate=1",
           'missing': "t.tab='audio' AND t.id IN (SELECT id FROM xb_remote WHERE status='missing')",
           **{k: PUBLISHED+' AND g.'+k for k in _FLAGS if k!='prefix'},
           'lyrics': "t.lyric_status IN ('synced','static')", 'all': '1'}
LABELS = {'title':'曲名', 'artist':'歌手', 'album':'专辑', 'composer':'作曲',
          'albumArtist':'专辑歌手', 'language':'语种', 'year':'年份', 'genre':'风格'}
ISSUES = {'missing':'缺失', 'invalid':'无效', 'garbled':'编码异常', 'placeholder':'疑似占位文字'}


class Conflict(ValueError):
    """A newer review or a reused request key made this operation unsafe."""


def pack(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def norm(value):
    return ' '.join(unicodedata.normalize('NFKC', value).lower().split())


def setup(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS studio_decision(
          id TEXT PRIMARY KEY, revision INTEGER NOT NULL, state TEXT NOT NULL,
          note TEXT NOT NULL, original TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS studio_batches(
          batch TEXT PRIMARY KEY, created INTEGER NOT NULL, actor TEXT NOT NULL,
          action TEXT NOT NULL, count INTEGER NOT NULL, note TEXT NOT NULL,
          undone_by TEXT, request TEXT UNIQUE NOT NULL, digest TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS studio_changes(
          batch TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
          before TEXT NOT NULL, PRIMARY KEY(batch,id));
        CREATE TABLE IF NOT EXISTS studio_reports(
          id TEXT NOT NULL, actor TEXT NOT NULL, created INTEGER NOT NULL,
          note TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(id,actor));
    """)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tracks'").fetchone():
        return
    # Both the scanner and editor use this DB. Triggers update the flags in
    # the same transaction, including bulk edits, rollback and undo.
    flags = ','.join(k+' INTEGER NOT NULL' for k in _FLAGS)
    values = ','.join('coalesce(('+expr+'),0)' for expr in _FLAGS.values())
    projection = 't.id,t.tab,t.has_candidate,t.lyric_status,' + values
    new = projection.replace('t.', 'NEW.')
    assignments = ','.join(k+'=excluded.'+k for k in ('tab','has_candidate','lyric_status',*_FLAGS))
    upsert = f'INSERT INTO studio_flags VALUES({new}) ON CONFLICT(id) DO UPDATE SET {assignments}'
    db.executescript(f"""
        CREATE TABLE IF NOT EXISTS studio_flags(
          id TEXT PRIMARY KEY,tab TEXT,has_candidate INTEGER,lyric_status TEXT,{flags});
        CREATE TRIGGER IF NOT EXISTS studio_flag_insert AFTER INSERT ON tracks BEGIN
          {upsert};
        END;
        CREATE TRIGGER IF NOT EXISTS studio_flag_update
          AFTER UPDATE OF meta,tab,has_candidate,lyric_status ON tracks BEGIN
          {upsert};
        END;
        CREATE TRIGGER IF NOT EXISTS studio_flag_delete AFTER DELETE ON tracks BEGIN
          DELETE FROM studio_flags WHERE id=OLD.id;
        END;
        INSERT INTO studio_flags SELECT {projection} FROM tracks t
          WHERE NOT EXISTS (SELECT 1 FROM studio_flags g WHERE g.id=t.id);
    """)


def one(db, key):
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise ValueError('记录编号无效')
    row = db.execute(SELECT+BASE+' WHERE t.id=?', (key,)).fetchone()
    if row is None:
        raise LookupError
    return row


def _compare(meta, path):
    """Only suggest the opposite half when a stored credit or title anchors the pair."""
    title, artist = meta.get('title') or '', meta.get('artist') or ''
    stem = PurePosixPath(path).stem
    parts = re.split(r'\s+[-－—–]\s+',stem)
    if len(parts)==1:
        parts = re.split(r'[-－—–]',stem)
    if len(parts)!=2 or not all(x.strip() for x in parts):
        return {}, ''
    a,b = (part.strip() for part in parts)
    candidates = {}
    for credit,name in ((a,b),(b,a)):
        if title and norm(name)==norm(title):
            if norm(credit)==norm(artist):
                return {}, '文件名与记录中的署名、曲名一致'
            candidates['artist'] = credit
        if artist and norm(credit)==norm(artist) and norm(name)!=norm(title):
            candidates['title'] = name
    suggestions={}
    for k,v in candidates.items():
        if k in meta.get('locks',[]) or k in blocking({k:v}):
            continue
        source='文件名'
        if k=='artist' and norm(PurePosixPath(path).parent.name)==norm(v):
            source='文件名和上级目录一致'
        suggestions[k]=dict(value=v,reason=source)
    why='；'.join(f"{LABELS[k]} · 记录「{meta.get(k) or '空'}」与文件名「{v}」不同"
                 for k,v in candidates.items())
    return suggestions, why


def _explain(row, m):
    if row['state']!='pending':
        return ''
    if is_numeric_match(m,row['path']):
        return f"署名「{m['artist']}」含数字，保留前缀后与文件名相符"
    errors=blocking(m)
    if errors:
        return '；'.join(LABELS.get(k,k)+' · '+ISSUES.get(v,v) for k,v in errors.items())
    reason=m.get('reason','')
    if '不一致' in reason:
        return _compare(m,row['path'])[1] or reason
    return reason


def describe(row):
    m = json.loads(row['meta'])
    return dict(id=row['id'], revision=row['revision'], state=row['state'],
                title=m['title'], artist=m['artist'], album=m.get('album', ''),
                reason=_explain(row,m), comment=row['comment'] or '',
                duration=m.get('duration',0), short_flag=bool(m.get('short_flag')),
                inferred=m.get('inferred',[]),
                language=m.get('language',''), year=m.get('year',''), tags=m.get('tags',[]),
                kind=row['kind'], preview=(row['state']!='rejected' and row['stage']==1
                    and row['kind'] in ('audio','video') and row['tab'] in ('review',row['kind'])
                    and m.get('kind')==row['kind'] and m.get('id')==row['id']),
                genre=m.get('genre', ''), form=row['form'], format=m.get('format', ''),
                locks=m.get('locks', []), lyrics=row['lyric_status'], candidate=bool(row['has_candidate']),
                file=PurePosixPath(row['path']).name)


def detail(db, key):
    r = one(db, key)
    meta = json.loads(r['meta'])
    extra=review_detail(db,key)
    initial = extra.get('imported') or json.loads(r['original'] or r['meta'])
    reports = [dict(x) for x in db.execute(
        'SELECT note,created FROM studio_reports WHERE id=? AND done=0 ORDER BY created DESC LIMIT 10', (key,))]
    def values(m):
        return {k: '、'.join(m.get('tags') or ()) if k=='tags' else m.get(k, '') for k in FIELDS}
    suggestions = extra.get('suggestions',{}).copy()
    if r['state']=='pending':
        suggestions.update(_compare(meta,r['path'])[0])
    return dict(describe(r), reports=reports, source=meta.get('lyric_source', ''),
                suggestions={k:v for k,v in suggestions.items()
                             if k in FIELDS and k not in meta.get('locks',[])},
                candidate_revision=meta.get('candidate_revision'),basis=meta.get('lyric_revision'),
                fields=values(meta), original=values(initial), original_reason=initial.get('reason', ''),
                forms=FORMS[r['kind']], folder=PurePosixPath(r['path']).parent.name)


def listing(db, params):
    section = params.get('state', 'pending')
    if section not in FILTERS:
        raise ValueError('审核分组无效')
    term = norm(params.get('q', ''))
    page = int(params.get('page', '1'))
    limit = int(params.get('limit', '20'))
    if not (1 <= page <= 100000 and 1 <= limit <= 50 and len(term) <= 180):
        raise ValueError('查询条件无效')
    filters = FILTERS if db.execute("SELECT 1 FROM sqlite_master WHERE name='xb_remote'").fetchone() else dict(FILTERS,missing='0')
    totals = ','.join('count(CASE WHEN ('+v.replace('g.', 't.')+') THEN 1 END)'
                      for v in filters.values())
    counts = dict(zip(FILTERS, db.execute('SELECT '+totals+BASE.replace(
        'FROM tracks t', 'FROM studio_flags t')).fetchone()))
    clause = BASE + _FLAG_JOIN + ' WHERE (' + filters[section] + ')'
    args = ()
    if term:
        clause += ' AND (instr(t.search,?)>0 OR instr(lower(f.path),?)>0)'
        args = (term, term)
    total = db.execute('SELECT count(*)'+clause, args).fetchone()[0] if term else counts[section]
    rows = db.execute(SELECT+clause+' ORDER BY t.rowid LIMIT ? OFFSET ?',
                      (*args, limit, (page-1)*limit))
    return dict(items=[describe(x) for x in rows], counts=counts, total=total, page=page, limit=limit)


def history(db, params=None):
    page=int((params or {}).get('page','1'))
    if not 1<=page<=100000:raise ValueError('页码无效')
    limit=30
    total=db.execute('SELECT count(*) FROM studio_batches').fetchone()[0]
    rows = db.execute("""SELECT batch,actor,created,action,count,note,undone_by,
        (SELECT json_extract(c.before,'$.meta.title') FROM studio_changes c
        WHERE c.batch=b.batch LIMIT 1) AS title FROM studio_batches b ORDER BY b.rowid DESC LIMIT ? OFFSET ?""",(limit,(page-1)*limit))
    return dict(items=[dict(r) for r in rows],page=page,limit=limit,total=total)


def numeric_preview(db):
    """Revalidate the same material under a write transaction before applying it.

    Only unlock a false conflict. Never invent or alter artist/title from a batch.
    Neither an opaque client list nor a signature supplied by the client is trusted.
    """
    rows=db.execute(SELECT+BASE+_FLAG_JOIN+' WHERE '+FILTERS['prefix']+' ORDER BY t.id LIMIT 1001')
    entries, omitted, stamp = [], [], []
    for r in rows:
        m=json.loads(r['meta'])
        item=dict(id=r['id'],revision=r['revision'],title=m['title'],artist=m['artist'],
                  file=PurePosixPath(r['path']).name)
        why=''
        if not is_numeric_match(m,r['path']):
            why='完整署名或曲名与文件名不符'
        elif m.get('locks') or r['comment']:
            why='已有人工锁定或备注'
        elif blocking(m) or m.get('id')!=r['id'] or m.get('kind')!='audio' or r['kind']!='audio':
            why='署名、曲名或记录信息需核对'
        elif r['stage']!=1 or m.get('form')!='单曲' or not (m.get('duration') or 0)>0:
            why='文件或形态需核对'
        elif r['has_candidate'] or r['lyric_status'] not in ('none','review'):
            why='歌词需单独核实'
        if why:
            omitted.append(dict(item,why=why))
        else:
            entries.append(item)
        stamp.append([item,r['ver'],r['meta'],r['lyric_status'],why])
    if len(stamp)>1000:
        raise ValueError('超过单批 1000 条上限，请分批人工核实')
    return dict(items=entries,omitted=omitted,count=len(entries),
                preview_digest=hashlib.sha256(pack(stamp).encode()).hexdigest())


def memo(body):
    return validate_fields({'note': body.get('note', '')}, ['note']).get('note', '')


def report(db, actor, body):
    key = body.get('id')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = one(db, key)
        if row['tab'] != 'audio' or row['lyric_status'] not in ('synced', 'static'):
            raise LookupError
        if 'revision' in body and body['revision'] != json.loads(row['meta']).get('lyric_revision'):
            raise Conflict('歌词已更新，请重新打开播放页')
        db.execute("""INSERT INTO studio_reports VALUES(?,?,?,?,0)
            ON CONFLICT(id,actor) DO UPDATE SET note=excluded.note,created=excluded.created,done=0""",
                   (key, actor, time.time_ns(), memo(body) or '用户反馈歌词不匹配'))
    return dict(ok=True)


def _snapshot(db, row):
    """No attachment data. The locked decision's first import remains immutable."""
    r = dict(row)
    key = r['id']
    r['meta'] = json.loads(r['meta'])
    r['original'] = r['original'] or row['meta']
    r['members'] = [s[0] for s in db.execute('SELECT name FROM artists WHERE id=?', (key,))]
    r['lyric'] = list(db.execute('SELECT doc,candidate FROM lyrics WHERE id=?', (key,)).fetchone())
    r['reports'] = [list(x) for x in db.execute(
        'SELECT actor,created FROM studio_reports WHERE id=? AND done=0', (key,))]
    return r


def _write(db, d, revision):
    key = d['id']
    db.execute("""UPDATE tracks SET tab=?,form=?,search=?,meta=?,lyric_status=?,has_candidate=?
        WHERE id=?""", (d['tab'], d['form'], d['search'], pack(d['meta']), d['lyric_status'],
                       d['has_candidate'], key))
    db.execute('UPDATE lyrics SET doc=?,candidate=? WHERE id=?', (*d['lyric'], key))
    db.execute('DELETE FROM artists WHERE id=?', (key,))
    db.executemany('INSERT INTO artists(name,id) VALUES(?,?)', ((n, key) for n in d['members']))
    db.execute("""INSERT INTO studio_decision VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
        revision=excluded.revision,state=excluded.state,note=excluded.note""",
               (key, revision, d['state'], d['comment'] or '', d['original']))
    refresh_one(db,key)


def _rebuild(d):
    """Only deterministic projections from stored fields. Never infer a missing fact."""
    m = d['meta']
    d['form'] = m['form']
    d['search'] = norm(' '.join(str(m.get(k, '')) for k in (*FIELDS, 'albumArtist') if k!='tags')+
                       ' '+' '.join(m.get('tags', [])))
    members = [m['artist']] + re.split(r'\s*[&、;/；]\s*', m['artist'])
    d['members'] = list(dict.fromkeys(n.strip() for n in members if n.strip())) if d['tab']=='audio' else []


def _hide(d, why):
    m = d['meta']
    d['lyric_status'] = m['lyric_status'] = 'none'
    m['lyric_revision'] = secrets.token_hex(32)
    for field in ('lyric_source', 'candidate_revision', 'candidate_status', 'candidate_provider', 'match_note'):
        m.pop(field, None)
    d['has_candidate'] = 0
    d['lyric'] = [pack(dict(status='none', lines=[], reason=why)), None]


def _candidate(d, action, body, single):
    """Review exactly the revision shown in this dialog, never client-provided text."""
    m = d['meta']
    c = json.loads(d['lyric'][1] or '{}')
    if (not single or d['tab']!='audio' or d['state']!='published' or not d['has_candidate']
            or d['lyric_status'] not in ('none','review') or c.get('id')!=d['id']
            or not c.get('basis') or not c.get('revision')
            or c['basis']!=m.get('lyric_revision') or c['basis']!=body.get('basis')
            or c['revision']!=m.get('candidate_revision') or c['revision']!=body.get('candidate_revision')):
        raise Conflict('候选或录音已更新，请重新核对')
    if action=='dismiss_candidate':
        # The unpublished offer has its own lifecycle. Keep the current local
        # document, its review status, and its revision exactly as they were.
        for k in ('candidate_status','candidate_revision','candidate_provider','match_note'):
            m.pop(k,None)
        d['has_candidate'] = 0
        d['lyric'][1] = None
        return
    language = validate_fields({'language':body.get('language')}, ['language']).get('language','')
    if (not language or len(language)>60 or language.lower() in ('und','unknown','未知','无语言内容','zxx')
            or m['form']!='单曲' or '纯音乐' in m.get('tags', [])):
        raise ValueError('请核对单曲演唱语种，确认后再发布')
    locks = set(m.get('locks', []))
    if 'lyrics' in locks or ('language' in locks and m.get('language')!=language):
        raise Conflict('歌词或语种已锁定，请先复查')
    lines = c.get('lines')
    if (c.get('status') not in ('synced','static') or not isinstance(lines,list)
            or not 1<=len(lines)<=3000 or len(d['lyric'][1])>900000):
        raise ValueError('候选歌词格式无效')
    previous = -1
    for line in lines:
        if not isinstance(line,dict) or not isinstance(line.get('text'),str) or len(line['text'])>1024:
            raise ValueError('候选歌词内容无效')
        if c['status']=='synced':
            at = line.get('start_ms')
            if type(at)!=int or not 0<=at<m['duration']*1000 or at<previous:
                raise ValueError('候选时间轴与曲目不符')
            previous=at
    c['lang']=language
    m.update(language=language,lyric_status=c['status'],lyric_revision=c['revision'],
             lyric_source=c.get('provider','LRCLIB'),locks=sorted(locks|{'language','lyrics'}))
    for k in ('candidate_status','candidate_revision','candidate_provider','match_note'):
        m.pop(k,None)
    d.update(has_candidate=0,lyric_status=c['status'],lyric=[pack(c),None])
    _rebuild(d)


def _apply(db, d, action, patch, locks, note):
    m = d['meta']
    s = d['state']
    if action == 'reindex':
        _rebuild(d)
        return
    if action in ('verify_lyrics', 'hide_lyrics'):
        if s != 'published' or d['lyric_status'] not in ('synced','static'):
            raise ValueError('请选择已发布且有歌词的歌曲')
        if action == 'hide_lyrics':
            _hide(d, 'manual_hide')
        m['locks'] = sorted(set(m.get('locks', [])) | {'lyrics'})
        db.execute('UPDATE studio_reports SET done=1 WHERE id=?', (d['id'],))
    elif action == 'reject':
        if s != 'pending':
            raise ValueError('仅可驳回待审核记录')
        d['state'] = 'rejected'
    elif action == 'reopen':
        if s != 'rejected':
            raise ValueError('仅可恢复已驳回记录')
        d['state'] = 'pending'
    else:
        if s == 'rejected' or action == 'accept' and s != 'pending':
            raise ValueError('审核状态不允许此操作')
        changes = validate_fields(patch, FIELDS)
        # Explicit blanks clear optional fields without removing an absent key by accident.
        changes.update({k: '' for k in patch if k not in changes})
        for k in changes:
            if len(changes[k]) > (100 if k in ('genre', 'language') else 220):
                raise ValueError('填写内容过长')
        if 'year' in changes and changes['year'] and not re.fullmatch(r'[12][0-9]{3}', changes['year']):
            raise ValueError('年份应为四位数字')
        if 'form' in changes and changes['form'] not in FORMS[d['kind']]:
            raise ValueError('内容形态无效')
        if 'tags' in changes:
            tags = list(dict.fromkeys(tag.strip() for tag in re.split('[,，、;；]',changes['tags']) if tag.strip()))
            if len(tags)>16 or any(len(tag)>24 for tag in tags):
                raise ValueError('最多 16 个标签，每个最多 24 字')
            for pair in (('原唱','翻唱'), ('独唱','合唱'), ('现场','录音室'), ('加速','减速'), ('升调','降调')):
                if set(pair).issubset(tags):
                    raise ValueError('标签冲突，请核对'+ '、'.join(pair))
            changes['tags'] = tags
        if '纯音乐' in changes.get('tags',m.get('tags', [])):
            if changes.get('language') not in (None, '', '无语言内容', 'zxx'):
                raise ValueError('纯音乐的语种应为无语言内容')
            if 'tags' in changes or 'language' in changes:
                if ('language' not in changes and 'language' in m.get('locks', [])
                        and m.get('language') not in ('无语言内容','zxx')):
                    raise ValueError('语种已锁定，请同时改为无语言内容')
                changes['language'] = '无语言内容'
        identity = any(m.get(k, '')!=v for k,v in changes.items()
                       if k in ('title','artist','language','form')) or bool(
                           (set(m.get('tags', [])) ^ set(changes.get('tags', m.get('tags', []))))
                           & {'翻唱','原唱','现场','录音室','加速','减速','升调','降调','混音','变速变调','纯音乐','伴奏','DJ'})
        m.update(changes)
        if locks is not None:
            if not isinstance(locks, list) or not all(isinstance(k,str) and k in FIELDS for k in locks):
                raise ValueError('锁定字段无效')
            keep = set(m.get('locks', [])) - set(FIELDS)
            m['locks'] = sorted(keep | set(locks) | set(changes))
        else:
            m['locks'] = sorted(set(m.get('locks', [])) | set(changes))
        if action == 'accept' or s == 'published':
            if d['stage']!=1 or m.get('kind')!=d['kind'] or m.get('id')!=d['id'] or not (m.get('duration') or 0)>0:
                raise ValueError('当前文件不可发布')
            # A confirmed compilation credit imported by the snapshot migration is valid
            # for subsequent edits. Users still cannot submit a placeholder as a singer.
            if not (s=='published' and m.get('artist')=='群星' and 'artist' not in changes
                    and blocking(m)=={'artist':'placeholder'}):
                require_identity(m)
            if m['form'] in ('待判定','待判定视频'):
                raise ValueError('请先确定内容形态')
            if action == 'accept':
                d['state'] = 'published'
                d['tab'] = d['kind']
                m.update(review=False, reason='')
                m['locks'] = sorted(set(m['locks']) | {'artist','title','form'})
            if identity and d['has_candidate']:
                raise ValueError('请先核对或放弃候选歌词，再修改录音信息')
            if identity or d['lyric_status']=='review' and action=='accept':
                _hide(d, 'identity_changed')
                db.execute('UPDATE studio_reports SET done=1 WHERE id=?', (d['id'],))
        _rebuild(d)
    if note:
        d['comment'] = note


def change(db, actor, body, key=None, undo=False):
    action = 'undo' if undo else body.get('action')
    request = body.get('request_id')
    if not isinstance(request, str) or not re.fullmatch('[a-zA-Z0-9_-]{8,100}', request):
        raise ValueError('需要有效的操作编号')
    digest = hashlib.sha256(pack([actor, body, key, undo]).encode()).hexdigest()
    note = memo(body)
    batch = secrets.token_hex(12)
    with db:
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT batch,count,digest FROM studio_batches WHERE request=?', (request,)).fetchone()
        if existing:
            if existing[2]!=digest:
                raise Conflict('请勿重复使用操作编号')
            return dict(ok=True,batch=existing[0],count=existing[1],replayed=True)
        if undo:
            target = body.get('batch')
            if not isinstance(target,str) or not KEY.fullmatch(target):
                raise ValueError('无效的批次')
            row = db.execute('SELECT undone_by,action FROM studio_batches WHERE batch=?', (target,)).fetchone()
            if not row:
                raise LookupError
            if row[0] or row[1]=='undo':
                raise Conflict('这项操作已撤销')
            # Each snapshot may include a long timed lyric document.
            items = list(db.execute('SELECT id,revision FROM studio_changes WHERE batch=?', (target,)))
            db.execute('UPDATE studio_batches SET undone_by=? WHERE batch=?', (batch,target))
        elif action=='accept_numeric':
            if key is not None or set(body)-{'action','note','request_id','preview_digest'}:
                raise ValueError('只能确认已预览的数字署名分组')
            plan=numeric_preview(db)
            if not plan['count'] or body.get('preview_digest')!=plan['preview_digest']:
                raise Conflict('可确认的署名已变化，请重新预览')
            items=plan['items']
            note=note or '保留完整数字署名，曲名与署名均已核对文件名'
        else:
            items = [{'id': key, 'revision': body.get('revision')}] if key is not None else body.get('items')
            if (action not in VALID or not isinstance(items,list) or not 1<=len(items)<=50
                or any(not isinstance(i,dict) or not isinstance(i.get('id'),str) or type(i.get('revision'))!=int for i in items)
                or len(set(i['id'] for i in items))!=len(items)):
                raise ValueError('每次请选择 1 至 50 条不同记录')
            if key is None and (body.get('locks') is not None or body.get('patch') or action=='edit'):
                raise ValueError('编辑及锁定请逐条确认')
            if action=='reject' and not note:
                raise ValueError('请填写驳回理由')
        for item in items:
            r = one(db,item['id'])
            if r['revision']!=item['revision']:
                raise Conflict('记录已有新决定，本批未更改。请刷新后重新核对')
            old = _snapshot(db,r)
            revision = r['revision']+1
            db.execute('INSERT INTO studio_changes VALUES(?,?,?,?)', (batch,r['id'],revision,pack(old)))
            if undo:
                d = json.loads(db.execute(
                    'SELECT before FROM studio_changes WHERE batch=? AND id=?',
                    (target, item['id'])).fetchone()[0])
                if old['ver']!=d['ver']:
                    raise Conflict('媒体版本已变化，不能撤销')
                db.executemany('UPDATE studio_reports SET done=0 WHERE id=? AND actor=? AND created=?',
                               ((r['id'],a,ts) for a,ts in d['reports']))
            else:
                d = old
                patch = body.get('patch', {})
                if not isinstance(patch,dict):
                    raise ValueError('填写内容无效')
                if action in ('confirm_candidate','dismiss_candidate'):
                    _candidate(d,action,body,key is not None)
                else:
                    _apply(db,d,'accept' if action=='accept_numeric' else action,
                           patch,body.get('locks'),note)
            _write(db,d,revision)
        db.execute('INSERT INTO studio_batches VALUES(?,?,?,?,?,?,NULL,?,?)',
                   (batch,int(time.time()),actor,action,len(items),note,request,digest))
        db.execute('INSERT INTO audit(ts,event,info) VALUES(?,?,?)', (int(time.time()),'studio_'+action,
                   pack(dict(actor=actor,batch=batch,count=len(items),target=target if undo else None))))
        return dict(ok=True,batch=batch,count=len(items))


def attach(app, db):
    from aiohttp import web
    setup(db)

    import asyncio
    from contextlib import closing
    from libdb import connect
    readers=asyncio.Semaphore(2)
    def page_read(path,query):
        with closing(connect(True)) as rd:
            rd.execute('BEGIN')
            return (history if path=='/history' else listing)(rd,query)

    def route(method, path, fn, admin=True):
        async def endpoint(req):
            if not req.get('user'):
                raise web.HTTPUnauthorized()
            if admin and req.get('admin') is not True:
                raise web.HTTPForbidden()
            try:
                if method=='GET' and path in ('','/history'):
                    async with readers:
                        return web.json_response(await asyncio.to_thread(page_read,path,dict(req.query)))
                return web.json_response(fn(req))
            except Conflict as err:
                return web.json_response({'message':str(err)},status=409)
            except ValueError as err:
                return web.json_response({'message':str(err)},status=400)
            except LookupError:
                raise web.HTTPNotFound()
        app.router.add_route(method, '/api/review'+path, endpoint)

    route('GET','', lambda r: listing(db,r.query))
    route('GET','/history', lambda r: history(db,r.query))
    route('GET','/numeric-preview', lambda r: numeric_preview(db))
    route('GET','/{id}', lambda r: detail(db,r.match_info['id']))
    route('POST','/report',lambda r: report(db,r['user'],r['body']),False)
    route('POST','/bulk',lambda r: change(db,r['user'],r['body']))
    route('POST','/undo',lambda r: change(db,r['user'],r['body'],undo=True))
    route('POST','/{id}/resolve',lambda r: change(db,r['user'],r['body'],r.match_info['id']))
