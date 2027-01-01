"""Bounded library responses for the read-only media service."""
import asyncio, json, time, random
from collections import Counter
from contextlib import closing
from aiohttp import web
from libdb import connect
import artist_sections,mv_sections
from artist_identity import initial, artist_label, for_listener
from library_api import (Query, ID, UNKNOWN, FACETS, ROLE_LABELS, EXPLORE_AXES,
    number, facet_rows)

def marks(seq):return ','.join('?' for _ in seq)
def val(db,sql,args=()):return db.execute(sql,args).fetchone()[0]
def where(q,user,resource,skip=None):
    parts=['s.tab=?'];args=[q.tab]
    def add(condition,*vals):
        parts.append(condition);args.extend(vals)
    if q.mv_lang and skip!='mv_lang':add('mv_lang(s.id)=?',q.mv_lang)
    if q.q and resource!='artists':
        # Keep original text searchable (including titles and filenames). Only
        # the display credit has a second, simplified spelling.
        add('(instr(s.search,?)>0 OR instr(lower(s.artist),?)>0)',q.q,artist_label(q.q))
    if q.initial and resource!='artists':add('s.id IN (SELECT id FROM xb_artist_members WHERE tab=? AND abbr=?)',q.tab,q.initial)
    if q.artist:
        name=artist_label(q.artist.strip()) if q.tab!='review' else q.artist
        add('(s.id IN (SELECT id FROM xb_artist_members WHERE tab=? AND name=?) OR s.artist=?)',q.tab,name,name)
    if q.album:add('s.album=?','' if q.album==UNKNOWN else q.album)
    if q.year_filter:add('s.year BETWEEN ? AND ?',q.low,q.high)
    if q.id and resource!='works':add('s.id=?',q.id)
    if q.work:add('s.work=?',q.work)
    if q.favorite:add('s.id IN (SELECT id FROM favorites WHERE user=?)',user)
    for axis,values in q.filters.items():
        if axis!=skip:
            add('s.id IN (SELECT id FROM facet_member WHERE tab=? AND axis=? AND value IN ('+marks(values)+'))',q.tab,axis,*values)
    return ' AND '.join(parts),args

def axis_data(c,q,user):
    counts={k:Counter() for k in FACETS}
    clause,a=where(q,user,'facets')
    def fill(only=None):
        wh,args=where(q,user,'facets',only)
        if wh=='s.tab=?':
            rows=c.execute('SELECT axis,value,n FROM facet_count WHERE tab=? AND n>0',args)
        else:
            rows=c.execute("""SELECT f.axis,f.value,count(*) FROM xb_song s CROSS JOIN facet_member f ON s.id=f.id
                           WHERE """+wh+(' AND f.axis=?' if only else '')+' GROUP BY f.axis,f.value',args+([only] if only else []))
        for k,v,n in rows:
            if k in counts and (k==only if only else k not in q.filters):counts[k][v]=n
    fill()
    for k in q.filters:fill(k)
    total=sum(counts['form'].values()) if 'form' not in q.filters else val(c,'SELECT count(*) FROM xb_song s WHERE '+clause,a)
    return dict(total=total,forms=sorted(counts['form']),scenes=dict(counts['scene']),
                facets={k:facet_rows(k,counts[k]) for k in FACETS})

def public(c,rows,user):
    rows=list(rows)
    if not rows:return []
    out=[]
    ids=[r['id'] for r in rows]
    fav={r[0] for r in c.execute('SELECT id FROM favorites WHERE user=? AND id IN ('+marks(ids)+')',[user,*ids])}
    sizes={}
    for tab in {r['tab'] for r in rows}:
        buckets=list({r['bucket'] for r in rows if r['tab']==tab})
        sizes.update({(tab,key):n for key,n in c.execute(
            'SELECT bucket,count(*) FROM xb_song WHERE tab=? AND bucket IN ('+marks(buckets)+') GROUP BY bucket',
            [tab,*buckets])})
    for r in rows:
        count=sizes.get((r['tab'],r['bucket']),1)
        out.append(dict(for_listener(json.loads(r['doc'])),favorite=r['id'] in fav,version_count=count,versions_verified=bool(r['verified'])))
    return out

def groups(c,q,user,kind,artist_type='solo'):
    wh,args=where(q,user,kind)
    if kind=='artists':
        if wh=='s.tab=?':
            base=' FROM xb_artist_members a WHERE a.tab=?'
        else:
            base=' FROM xb_song s JOIN xb_artist_members a ON s.id=a.id WHERE '+wh
        if q.q:base+=' AND instr(a.lookup,?)>0';args.append(artist_label(q.q))
        if q.initial:base+=' AND a.abbr=?';args.append(q.initial)
        counts=dict.fromkeys(artist_sections.TYPES,0)
        counts.update(c.execute('SELECT a.artist_type,count(distinct a.name)'+base+' GROUP BY a.artist_type',args))
        total=sum(counts.values()) if artist_type=='all' else counts[artist_type]
        if artist_type!='all':
            base+=' AND a.artist_type=?';args.append(artist_type)
        sql="""SELECT a.name name,a.abbr initial,a.name artist,max(a.role) role,'' year,
               a.artist_type,count(*) count,coalesce(min(CASE WHEN a.cover THEN a.id END),'') cover_id
               """+base+' GROUP BY a.name'
    else:
        sql="""SELECT s.album name,'' initial,CASE WHEN min(s.artist)=max(s.artist) THEN max(s.artist) ELSE '群星' END artist,
                    '' role,CASE WHEN min(nullif(s.year,0))=max(s.year) THEN cast(max(s.year) as text) ELSE '' END year"""
        sql+=""",count(*) count,coalesce(min(CASE WHEN s.cover THEN s.id END),'') cover_id
            FROM xb_song s WHERE """+wh+" AND s.album<>'' GROUP BY s.album"
    if q.sort in ('count','default'):order='count '+('asc' if q.order=='asc' else 'desc')+',name'
    elif q.sort=='year':order="year='',year "+('desc' if q.order=='desc' else 'asc')+',name'
    else:order="initial='#',initial,name collate nocase "+('desc' if q.order=='desc' else 'asc')
    if kind=='artists':
        rows=[dict(r) for r in c.execute('SELECT * FROM ('+sql+') ORDER BY '+order+' LIMIT ? OFFSET ?',args+[q.limit,q.start])]
        return dict(artists=rows,total=total,artist_counts=counts,artist_type=artist_type)
    rows=[dict(r) for r in c.execute('SELECT *,count(*) over() AS n FROM ('+sql+') ORDER BY '+order+' LIMIT ? OFFSET ?',args+[q.limit,q.start])]
    total=rows[0]['n'] if rows else (val(c,'SELECT count(*) FROM ('+sql+')',args) if q.start else 0)
    for r in rows:
        r.pop('n')
        if not r['initial']:r['initial']=initial(r['name'])
    return {kind:rows,'total':total}

def library(c,req,res):
    q=Query(req);user=req['user']
    if q.tab=='review' and res not in ('tracks','facets'):raise web.HTTPForbidden()
    result=dict(user=user,page=q.page,limit=q.limit)
    if q.tab=='video':
        mv_sections.install(c)
        if res=='facets':
            wh,args=where(q,user,res,'mv_lang')
            counts=dict.fromkeys(mv_sections.GROUPS,0)
            counts.update(c.execute('SELECT mv_lang(s.id),count(*) FROM xb_song s WHERE '+wh+' GROUP BY 1',args))
            result['mv_counts']=counts
    if res=='facets':return dict(result,**axis_data(c,q,user))
    result['forms']=[r[0] for r in c.execute("SELECT value FROM facet_count WHERE tab=? AND axis='form' AND n>0 ORDER BY value",(q.tab,))]
    if res in ('albums','artists'):
        section=req.query.get('artist_type','solo')
        if section not in (*artist_sections.TYPES,'all'):raise web.HTTPBadRequest()
        return dict(result,**groups(c,q,user,res,section))
    wh,args=where(q,user,res)
    ids=None
    if 'ids' in req.query:
        ids=list(dict.fromkeys(req.query['ids'].split(',')))
        if len(ids)>100 or not all(ID.fullmatch(i) for i in ids):raise web.HTTPBadRequest()
        wh+=' AND s.id IN ('+marks(ids)+')';args+=ids
    if res=='works' and q.id:
        e=c.execute('SELECT bucket,work,verified FROM xb_song WHERE id=? AND tab=?',(q.id,q.tab)).fetchone()
        if e is None:raise web.HTTPNotFound()
        result.update(work_id=e[1],verified=bool(e[2]))
        wh+=' AND s.bucket=?';args.append(e[0])
    sql=' FROM xb_song s WHERE '+wh
    if res=='works' and not q.id:
        grouped='SELECT min(s.id) id,group_concat(s.id) ids,count(*) n'+sql+' GROUP BY s.work'
        result['total']=val(c,'SELECT count(*) FROM ('+grouped+')',args)
        rows=list(c.execute('SELECT * FROM ('+grouped+') LIMIT ? OFFSET ?',args+[q.limit,q.start]))
        result['works']=[dict(public(c,[c.execute('SELECT * FROM xb_song WHERE id=?',(key,)).fetchone()],user)[0],
                         ids=group.split(','),count=count) for key,group,count in rows]
        return result
    if q.sort=='default':order='s.rowid '+('desc' if (q.order=='desc')!=(q.filters.get('scene')=={'recent'}) else 'asc')
    elif q.sort in ('title','artist','album','year','duration'):
        order=('s.year=0,' if q.sort=='year' else '')+'s.'+q.sort+' COLLATE NOCASE '+('desc' if q.order=='desc' else 'asc')+',s.rowid'
    else:raise web.HTTPBadRequest()
    if q.sort=='default' and q.tab=='video':
        order='mv_sort(s.id),s.artist COLLATE NOCASE,s.rowid'
    total=val(c,'SELECT count(*)'+sql,args)
    if ids is not None:
        by_id={r['id']:r for r in c.execute('SELECT s.*'+sql,args)}
        rows=[by_id[k] for k in ids if k in by_id][q.start:q.start+q.limit]
    else:
        rows=c.execute('SELECT s.*'+sql+' ORDER BY '+order+' LIMIT ? OFFSET ?',args+[q.limit,q.start])
    items=public(c,rows,user)
    result.update(tracks=items,total=total,has_more=q.start+len(items)<total)
    if res=='queue':result['ids']=[r['id'] for r in items]
    return result

def artist(c,req):
    tab=req.query.get('tab','audio');name=req.query.get('name','').strip()
    if not name or len(name)>120 or tab not in ('audio','video'):raise web.HTTPBadRequest()
    name=artist_label(name)
    lim=number(req.query.get('limit','60'),1,100)
    base=' FROM xb_artist_members a JOIN xb_song s ON s.id=a.id WHERE a.name=? AND a.tab=?'
    args=[name,tab]
    n,role,lo,hi,sync,covers,section=c.execute("SELECT count(*),max(a.role),min(nullif(s.year,0)),max(s.year),sum(s.lyric='synced'),sum(s.cover),a.artist_type"+base,args).fetchone()
    if not n:raise web.HTTPNotFound()
    albums=[dict(r) for r in c.execute("""SELECT coalesce(nullif(s.album,''),'未知专辑') name,max(s.year) year,count(*) count,
        coalesce(min(CASE WHEN s.cover THEN s.id END),'') cover_id"""+base+' GROUP BY s.album ORDER BY year DESC,count DESC',args)]
    rows=c.execute('SELECT s.*'+base+' ORDER BY s.year DESC,s.title LIMIT ?',args+[lim])
    counts={k:Counter() for k in ('genre','decade','lang')}
    for axis,v,num in c.execute("""SELECT f.axis,f.value,count(*) FROM xb_artist_members a JOIN facet_member f ON a.id=f.id
          WHERE a.name=? AND a.tab=? AND f.tab=a.tab AND f.axis IN ('genre','decade','lang') GROUP BY f.axis,f.value""",args):counts[axis][v]=num
    return dict(name=name,artist_type=section,role=role,role_label=artist_sections.LABELS.get(section,ROLE_LABELS.get(role,role)),count=n,album_count=len(albums),synced=sync,covers=covers,
        years=[lo,hi] if lo else [],genres=facet_rows('genre',counts['genre']),decades=facet_rows('decade',counts['decade']),
        langs=facet_rows('lang',counts['lang']),albums=albums,tracks=public(c,rows,req['user']),more=n>lim)

def build(c,req,res):
    if res=='artist':return artist(c,req)
    if res=='stats':
        n,al,sy,co,d=c.execute("SELECT count(*),count(distinct nullif(album,'')),sum(lyric='synced'),sum(cover),sum(duration) FROM xb_song WHERE tab='audio'").fetchone()
        return dict(total_songs=n,total_artists=val(c,"SELECT count(distinct name) FROM xb_artist_members WHERE tab='audio'"),total_albums=al,
                    synced_lyrics=sy or 0,with_cover=co or 0,total_hours=round((d or 0)/3600,1))
    if res=='genres':
        return [dict(value=k,name=k,label='未核实' if k==UNKNOWN else k,song_count=n,album_count=num) for k,n,num in c.execute(
           "SELECT genre,count(*),count(distinct album) FROM xb_song WHERE tab='audio' GROUP BY genre ORDER BY count(*) desc") for k in [k or UNKNOWN]]
    if res=='enjoy':
        count=number(req.query.get('count','36'),1,100);seed=req.query.get('seed','')[:64]
        genre=req.query.get('genre','')[:60];exclude=[k for k in req.query.get('exclude','').split(',') if ID.fullmatch(k)][:220]
        sql=" FROM xb_song WHERE tab='audio' AND id NOT IN ("+marks(exclude)+")";args=exclude[:]
        if genre:sql+=' AND genre=?';args.append('' if genre==UNKNOWN else genre)
        rng=random.Random(seed or int(time.time()//3600))
        # Seeded sampling over small IDs, never load the library documents.
        ids=[r[0] for r in c.execute('SELECT id'+sql,args)]
        items=public(c,(c.execute('SELECT * FROM xb_song WHERE id=?',(k,)).fetchone() for k in rng.sample(ids,min(len(ids),count))),req['user'])
        return dict(items=items,total=len(items),seed=seed or 'hourly',mode='genre' if genre else 'daily_mix',message='已选取 %d 首歌曲'%len(items))
    if res=='explore':
        q=Query(req);q.tab='audio';q.limit=12
        axes=axis_data(c,q,req['user']);board=[]
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='xb_card_art'").fetchone():
            # One seek per visible category instead of walking every song for each axis.
            art=c.execute("""SELECT f.axis,f.value,(SELECT a.id FROM xb_card_art a
                       WHERE a.axis=f.axis AND a.value=f.value ORDER BY a.id LIMIT 1)
                       FROM facet_count f WHERE f.tab='audio' AND f.n>0 AND
                       f.axis IN ('source','genre','decade','lang','scene')""")
        else:
            art=c.execute("""SELECT f.axis,f.value,min(s.id) FROM xb_song s CROSS JOIN facet_member f ON s.id=f.id
                         WHERE s.tab='audio' AND s.cover=1 AND f.tab=s.tab GROUP BY f.axis,f.value""")
        covers={(axis,value):key for axis,value,key in art if key}
        for axis,title in (('source','按来源目录'),*EXPLORE_AXES):
            items=axes['facets'][axis]
            for item in items:item['cover_id']=covers.get((axis,item['value']),'')
            board.append(dict(axis=axis,title=title,items=items))
        result=dict(total=axes['total'],groups=board)
        if req.query.get('compact')!='1':
            result.update({k:groups(c,q,req['user'],k)[k] for k in ('artists','albums')})
        return result
    return library(c,req,res)

def shared_summary_key(res,params):
    # No personalized queries, arbitrary filters, unpublished tabs or duplicate keys.
    if res=='stats' and not params:return ('stats',)
    if res not in ('albums','artists') or len(params)!=len(set(params.keys())):return
    p=dict(params)
    if p.get('limit') not in ('12','48') or p.get('tab','audio')!='audio':return
    if p.pop('page','1')!='1':return
    if p.get('sort','count')!='count' or p.get('order','desc')!='desc':return
    if res=='artists' and p.pop('artist_type','solo')!='solo':return
    if set(p)-{'tab','limit','sort','order'}:return
    return (res,int(p['limit']))

def attach(app,db,guard=None):
    artist_sections.setup(db)
    db.execute('CREATE INDEX IF NOT EXISTS xb_av_identity ON xb_song(tab,title,artist)')
    sem=asyncio.Semaphore(3)
    cards={};locks={}
    def read(req,res):
        with closing(connect(True)) as c:
            c.execute('PRAGMA temp_store=FILE')
            c.execute('BEGIN')
            return build(c,req,res)
    def endpoint(res):
        async def get(req):
            if guard:guard()
            # Only shared, published summaries. No favorites or personalized data in this cache.
            key=shared_summary_key(res,req.query)
            if not key:
                async with sem:return web.json_response(await asyncio.to_thread(read,req,res))
            async with locks.setdefault(key,asyncio.Lock()):
                if key not in cards or cards[key][0]<=time.monotonic():
                    async with sem:
                        result=await asyncio.to_thread(read,req,res)
                    cards[key]=(time.monotonic()+20,{k:v for k,v in result.items() if k!='user'})
                doc=dict(cards[key][1])
                if res!='stats':doc['user']=req['user']
                return web.json_response(doc)
        return get
    for res in ('tracks','queue','facets','artists','albums','works','artist','explore','stats','enjoy','genres'):
        app.router.add_get('/api/'+res,endpoint(res))
