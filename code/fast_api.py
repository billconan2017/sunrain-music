"""Bounded library responses for the read-only media service."""
import asyncio, json, time, random
from collections import Counter
from contextlib import closing
from aiohttp import web
from libdb import connect
import artist_sections,mv_sections,browse_cache,genre_groups
import listen_order
from artist_identity import initial, artist_label, for_listener
from library_api import (Query, ID, UNKNOWN, FACETS, ROLE_LABELS, EXPLORE_AXES,
    number, facet_rows)


# Editorial tiers for browsing, not an online play chart. Within each tier
# order by the number of tracks in this library, then stable spelling.
_STANDARD = """周杰伦 陈奕迅 林俊杰 刘德华 张学友 王菲 孙燕姿 邓丽君 Beyond 五月天 周华健 蔡依林 张国荣 林忆莲
张惠妹 许嵩 薛之谦 梁静茹 谢霆锋 陈慧娴 S.H.E 邓紫棋 G.E.M. 凤凰传奇 陶喆 王力宏 张信哲 任贤齐
伍佰 吴克群 李宗盛 罗大佑 朴树 汪峰 许巍 周深 毛不易 李荣浩 王杰 齐秦 张韶涵 刀郎
郭富城 黎明 梅艳芳 张宇 那英 谭咏麟 容祖儿 黄家驹 蔡琴 莫文蔚 郑秀文 费玉清 张雨生 林志炫
周传雄 刘若英 周笔畅 林宥嘉 萧敬腾 汪苏泷 张靓颖 徐佳莹 张碧晨 杨千嬅 张杰 光良 郑钧 陈小春
古巨基 陈晓东 童安格 王心凌 梁咏琪 潘玮柏 李健 徐小凤 张敬轩 小虎队 苏打绿 Twins F.I.R. 飞儿乐团
逃跑计划 陈绮贞 蔡健雅 田馥甄 杨宗纬 李克勤 张震岳 张柏芝 陈百强 林子祥 叶倩文 黄凯芹 黄品源 刘欢
孟庭苇 黄莺莺 费翔 韩红 孙楠 杨坤 韩宝仪 凤飞飞 田震 东来东往 郑源 庾澄庆 许冠杰 郑中基
杜德伟 潘美辰 阿杜 陈慧琳 王铮亮 许茹芸 黄绮珊 蔡徐坤 张含韵 郑智化 谢安琪 冯提莫 大张伟 高进
范玮琪 陈楚生 李玟 金海心 梁博 许飞 谭维维 张清芳 杨丞琳 齐豫 欧阳菲菲 郁可唯 赵雷 陈粒
许美静 徐良 汪明荃 李玉刚 李宇春 袁娅维 吴青峰 徐誉滕 金志文 海来阿木 程响 胡彦斌 黄小琥 梁汉文
邰正宵 戴佩妮 崔健 黄贯中 苏有朋 汤宝如 黄安 黄龄 萧亚轩 周蕙 郭静 孙悦 伍思凯 郑伊健
戴荃 阿桑 杨钰莹 张远 韩磊 赵传 曹格 信乐团 许绍洋 任素汐 水木年华 动力火车 筷子兄弟 南拳妈妈
纵贯线 冷漠 告五人 草蜢 黑豹乐队 新裤子 许靖韵 周柏豪 周兴哲 腾格尔 张明敏 成龙 Adele Beyoncé
Madonna Rihanna Eminem Coldplay Queen Westlife Linkin_Park Michael_Jackson Taylor_Swift Bruno_Mars Lady_Gaga Justin_Bieber The_Beatles Maroon_5
Ed_Sheeran Jay_Chou Celine_Dion Britney_Spears Whitney_Houston Avril_Lavigne Backstreet_Boys ABBA BTS BLACKPINK BigBang 久石让 坂本龙一 宇多田光
中岛美雪 滨崎步 米津玄师 泽野弘之 ZARD Enya Bandari Yanni Richard_Clayderman Kenny_G"""
_TOP = """周杰伦 陈奕迅 林俊杰 刘德华 张学友 王菲 孙燕姿 邓丽君 Beyond 五月天 周华健 蔡依林 张国荣 张惠妹
许嵩 薛之谦 梁静茹 S.H.E 邓紫棋 G.E.M._邓紫棋 凤凰传奇 陶喆 王力宏 吴克群 张信哲 任贤齐 伍佰 李宗盛
朴树 王心凌 张韶涵 刀郎 周深 毛不易 李荣浩 Michael_Jackson Taylor_Swift Adele"""
def _rank_key(name):
    return ''.join(ch for ch in name.casefold() if ch.isalnum())
_TIERS={_rank_key(word):tier for tier,words in [(1,_STANDARD),(2,_TOP)] for word in words.split()}
def artist_tier(name):
    return _TIERS.get(_rank_key(name),0)

def marks(seq):return ','.join('?' for _ in seq)
def val(db,sql,args=()):return db.execute(sql,args).fetchone()[0]

def genre_keys(c,values,tab='audio'):
    """Resolve once per request from the tiny summary, never from media tags."""
    rows=c.execute("SELECT value,n FROM facet_count WHERE tab=? AND axis='genre' AND n>0",(tab,))
    return genre_groups.raw_values(values,rows)

def _query(c,req,tab=None):
    q=Query(req)
    if tab:q.tab=tab
    if q.tab!='review' and 'genre' in q.filters:
        q.filters['genre']=genre_keys(c,q.filters['genre'],q.tab)
    return q

def _genre_filter(c,req,tab='audio'):
    """Endpoints without Query support the same OR semantics and safety limits."""
    values=req.query.getall('genre',[])
    if len(values)>24 or any(len(v)>320 or '\0' in v for v in values):
        raise web.HTTPBadRequest()
    wanted={v.strip() for v in values if v.strip()}
    return genre_keys(c,wanted,tab) if wanted else None

def _membership(tab,axis,values):
    # No match must return an empty result, never drop a requested filter.
    if not values:return 'SELECT NULL WHERE 0',[]
    if len(values)>400:
        # One group may include hundreds of old tags. Bind as data, not SQL.
        slots='SELECT value FROM json_each(?)'
        params=[json.dumps(list(values),ensure_ascii=False)]
    else:
        slots=marks(values)
        params=values
    return ('SELECT id FROM facet_member WHERE tab=? AND axis=? AND value IN ('+slots+')',
            [tab,axis,*params])

def _genre_value(label):
    return UNKNOWN if label==genre_groups.UNKNOWN else label

def _genre_rows(counts):
    return [dict(value=_genre_value(label),label=label,count=n)
            for label,n,_ in genre_groups.groups(counts.items())]

def where(q,user,resource,skip=None):
    parts=['s.tab=?'];args=[q.tab]
    def add(condition,*vals):
        parts.append(condition);args.extend(vals)
    if q.mv_lang and skip!='mv_lang':add('mv_lang(s.id)=?',q.mv_lang)
    if q.q and resource!='artists':
        # Keep original text searchable (including titles and filenames). Only
        # the display credit has a second, simplified spelling.
        alias=listen_order.search_alias(q.q) if q.tab=='audio' else q.q
        if alias!=q.q:
            add('(instr(s.search,?)>0 OR instr(lower(s.artist),?)>0 OR instr(lower(s.title),?)>0)',
                q.q,artist_label(q.q),alias)
        else:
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
            sql,params=_membership(q.tab,axis,values)
            add('s.id IN ('+sql+')',*params)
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
                facets={k:_genre_rows(counts[k]) if k=='genre' and q.tab!='review'
                        else facet_rows(k,counts[k]) for k in FACETS})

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
        info=for_listener(json.loads(r['doc']))
        if r['tab']=='audio':info=listen_order.display(info)
        if r['tab']!='review':
            info['genre']=genre_groups.genre_label(info.get('genre'))
            info['genre_unverified']=info['genre']==genre_groups.UNKNOWN
        out.append(dict(info,favorite=r['id'] in fav,version_count=count,versions_verified=bool(r['verified'])))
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
    if kind=='artists' and q.sort in ('popular','name'):
        c.create_function('xb_known',1,artist_tier,deterministic=True)
        order=('xb_known(name) '+('asc' if q.sort=='popular' and q.order=='asc' else 'desc')+
               ',count DESC,name COLLATE NOCASE,name')
        if q.sort=='name':
            order="initial='#',initial "+('DESC' if q.order=='desc' else 'ASC')+','+order
    elif q.sort=='popular':
        raise web.HTTPBadRequest()
    elif q.sort in ('count','default'):order='count '+('asc' if q.order=='asc' else 'desc')+',name'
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
    q=_query(c,req);user=req['user']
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
    if q.tab=='audio' and q.sort=='title':
        c.create_function('xb_title_sort',1,listen_order.sort_title,deterministic=True)
        order='xb_title_sort(s.title) '+('desc' if q.order=='desc' else 'asc')+',s.rowid'
    elif (q.tab=='audio' and q.sort=='default' and q.filters.get('source')
          and not (q.q or q.album or q.artist or q.filters.get('scene'))):
        # A directory's ingest order often starts with a run of track numbers.
        order='s.id '+('desc' if q.order=='desc' else 'asc')
    total=val(c,'SELECT count(*)'+sql,args)
    if ids is not None:
        by_id={r['id']:r for r in c.execute('SELECT s.*'+sql,args)}
        rows=[by_id[k] for k in ids if k in by_id][q.start:q.start+q.limit]
    elif (res in ('tracks','queue') and q.tab=='audio' and wh=='s.tab=?'
          and q.sort=='default' and q.order!='desc'):
        keys=listen_order.home_positions(c,q.start,q.limit)
        rows=[]
        for offset in range(0,len(keys),300):
            chunk=keys[offset:offset+300]
            found={r['pos']:r for r in c.execute(
                'SELECT rowid AS pos,* FROM xb_song WHERE tab=? AND rowid IN ('+marks(chunk)+')',
                ['audio',*chunk])}
            rows.extend(found[k] for k in chunk if k in found)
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
    constraint='a.name=? AND a.tab=?'
    args=[name,tab]
    keys=_genre_filter(c,req,tab)
    if keys is not None:
        sql,params=_membership(tab,'genre',keys)
        constraint+=' AND a.id IN ('+sql+')'
        args.extend(params)
    base=' FROM xb_artist_members a JOIN xb_song s ON s.id=a.id WHERE '+constraint
    n,role,lo,hi,sync,covers,section=c.execute("SELECT count(*),max(a.role),min(nullif(s.year,0)),max(s.year),sum(s.lyric='synced'),sum(s.cover),a.artist_type"+base,args).fetchone()
    if not n:raise web.HTTPNotFound()
    albums=[dict(r) for r in c.execute("""SELECT coalesce(nullif(s.album,''),'未知专辑') name,max(s.year) year,count(*) count,
        coalesce(min(CASE WHEN s.cover THEN s.id END),'') cover_id"""+base+' GROUP BY s.album ORDER BY year DESC,count DESC',args)]
    rows=c.execute('SELECT s.*'+base+' ORDER BY s.year DESC,s.title LIMIT ?',args+[lim])
    counts={k:Counter() for k in ('genre','decade','lang')}
    for axis,v,num in c.execute("""SELECT f.axis,f.value,count(*) FROM xb_artist_members a CROSS JOIN facet_member f ON a.id=f.id
          WHERE """+constraint+" AND f.tab=a.tab AND f.axis IN ('genre','decade','lang') GROUP BY f.axis,f.value",args):counts[axis][v]=num
    return dict(name=name,artist_type=section,role=role,role_label=artist_sections.LABELS.get(section,ROLE_LABELS.get(role,role)),count=n,album_count=len(albums),synced=sync,covers=covers,
        years=[lo,hi] if lo else [],genres=_genre_rows(counts['genre']),decades=facet_rows('decade',counts['decade']),
        langs=facet_rows('lang',counts['lang']),albums=albums,tracks=public(c,rows,req['user']),more=n>lim)

def build(c,req,res):
    if res=='artist':return artist(c,req)
    if res=='stats':
        n,al,sy,co,d=c.execute("SELECT count(*),count(distinct nullif(album,'')),sum(lyric='synced'),sum(cover),sum(duration) FROM xb_song WHERE tab='audio'").fetchone()
        return dict(total_songs=n,total_artists=val(c,"SELECT count(distinct name) FROM xb_artist_members WHERE tab='audio'"),total_albums=al,
                    synced_lyrics=sy or 0,with_cover=co or 0,total_hours=round((d or 0)/3600,1))
    if res=='genres':
        # Count a shared album only once even if it has several genre spellings.
        labels={}
        def shelf(raw):
            if raw not in labels:labels[raw]=genre_groups.genre_label(raw)
            return labels[raw]
        c.create_function('xb_genre',1,shelf,deterministic=True)
        return [dict(value=_genre_value(label),name=label,label=label,song_count=n,album_count=num)
                for label,n,num in c.execute("""SELECT xb_genre(genre) g,count(*),count(distinct album)
                    FROM xb_song WHERE tab='audio' GROUP BY g ORDER BY g=?,count(*) DESC,g""",
                    (genre_groups.UNKNOWN,))]
    if res=='enjoy':
        count=number(req.query.get('count','36'),1,100);seed=req.query.get('seed','')[:64]
        keys=_genre_filter(c,req)
        exclude=[k for k in req.query.get('exclude','').split(',') if ID.fullmatch(k)][:220]
        sql=" FROM xb_song WHERE tab='audio' AND id NOT IN ("+marks(exclude)+")";args=exclude[:]
        if keys is not None:
            subset,params=_membership('audio','genre',keys)
            sql+=' AND id IN ('+subset+')'
            args.extend(params)
        rng=random.Random(seed or int(time.time()//3600))
        # Seeded sampling over small IDs, never load the library documents.
        ids=[r[0] for r in c.execute('SELECT id'+sql,args)]
        items=public(c,(c.execute('SELECT * FROM xb_song WHERE id=?',(k,)).fetchone() for k in rng.sample(ids,min(len(ids),count))),req['user'])
        return dict(items=items,total=len(items),seed=seed or 'hourly',mode='genre' if keys is not None else 'daily_mix',message='已选取 %d 首歌曲'%len(items))
    if res=='explore':
        q=_query(c,req,'audio');q.limit=12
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
        covers={}
        for axis,value,key in art:
            if not key:continue
            if axis=='genre':value=_genre_value(genre_groups.genre_label(value))
            covers.setdefault((axis,value),key)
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
    listen_order.load_corrections(db)
    sem=asyncio.Semaphore(3)
    pages=browse_cache.Pages()
    def read(req,res):
        with closing(connect(True)) as c:
            c.execute('PRAGMA temp_store=FILE')
            c.execute('BEGIN')
            return build(c,req,res)
    def endpoint(res):
        async def get(req):
            if guard:guard()
            key=shared_summary_key(res,req.query) or browse_cache.shareable(res,req.query)
            if not key:
                async with sem:return web.json_response(await asyncio.to_thread(read,req,res))
            # Manual edits invalidate browse pages. Additive import batches use the short TTL.
            batch=db.execute("SELECT batch FROM studio_batches WHERE actor<>'AI 曲库核对' OR action<>'accept' ORDER BY rowid DESC LIMIT 1").fetchone() if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='studio_batches'").fetchone() else None
            key=('genre-v1',batch[0] if batch else '',*key)
            async with pages.stripes[hash(key)%len(pages.stripes)]:
                page,source=await pages.get(key)
                if page is not None:
                    doc=browse_cache.personalize(db,page,res,req['user'])
                    if doc is not None:
                        return web.json_response(doc,headers={'X-Browse-Cache':source})
                async with sem:
                    doc=await asyncio.to_thread(read,req,res)
                await pages.save(key,doc)
                return web.json_response(doc,headers={'X-Browse-Cache':'sqlite'})
        return get
    for res in ('tracks','queue','facets','artists','albums','works','artist','explore','stats','enjoy','genres'):
        app.router.add_get('/api/'+res,endpoint(res))
