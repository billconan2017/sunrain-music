# SPDX-License-Identifier: GPL-3.0-only
"""Versioned database-only projection for the paused, isolated listening catalog.

No filesystem traversal, decoder, lyric download or network access. Rebuilds
derive from the immutable import plus any newer editorial decisions. Per-row
updates use the caller's transaction. The CLI defaults to a private preview.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import time

from library_api import entry, genre_is_suspect, lang_code, norm
from archive_metadata import context, enrich
from artist_identity import is_placeholder

PARSER_VER = '0.9.0-1'
FIELDS = ('title', 'artist', 'album', 'form', 'language', 'year', 'genre', 'tags')
YEAR = re.compile(r'(?<!\d)(19[5-9]\d|20[01]\d|202[0-6])(?!\d)')
SPAN = re.compile(r'(?<!\d)((?:19|20)\d{2})\s*[-–—~至到]\s*((?:19|20)\d{2})(?!\d)')
CN_DECADE = re.compile(r'(?<![0-9])([0-9]{2})\s*年代|([五六七八九])十年代|([二三四])十年代')
HAN = re.compile(r'[\u3400-\u9fff]')
OTHER = re.compile(r'[\u3040-\u30ff\uac00-\ud7af]')
TOPICS = {'military': '军歌', 'red': '经典红歌', 'running': '跑步音乐'}
LANGUAGES = [('粤语|粵語|粤唱|cantonese', '粤语'), ('国语|普通话|普通話|mandarin', '普通话'),
             ('英语|英文版|英语版|english version', '英语'), ('日语|日文版|日本語', '日语'),
             ('韩语|韩文版|韓語', '韩语'), ('藏语', '藏语'), ('闽南语', '闽南语')]
STYLES = [
    ('戏曲', r'京剧|越剧|黄梅戏|豫剧|评剧|秦腔|川剧|昆曲|花鼓戏|二人转|戏曲|戏歌'),
    ('影视原声', r'影视金曲|影视原声|电影原声|电视剧原声|电影主题曲|电视剧主题曲|主题曲|插曲|片尾曲|original soundtrack|\bOST\b'),
    ('民乐', r'民乐|古筝|二胡|琵琶|唢呐|笛子独奏|民族器乐'),
    ('纯音乐', r'器乐|轻音乐|钢琴曲|小提琴独奏'),
    ('古风', r'古风系列|古风版|国风音乐'),
    ('爵士', r'爵士乐|\bjazz\b'),
    ('说唱', r'说唱|嘻哈|\bhip[ -]?hop\b'),
    ('乡村', r'乡村音乐|\bcountry music\b'),
    ('民谣', r'民谣|吉他弹唱'),
    ('儿歌', r'儿歌|少儿歌曲|儿童歌曲|童谣|童声'),
    ('民歌', r'民歌|山歌|小调|牧歌|号子|民谣金曲|folk songs'),
    ('摇滚', r'摇滚|\brock (?:songs|music)\b'),
    ('电子', r'电音|电子舞曲|电子音乐|舞曲串烧|Dance & Trance|Trance Running|\bEDM\b|\bDJ\b|remix'),
    ('流行', r'流行歌曲|流行金曲|华语流行|欧美流行|流行音乐|\bpop songs\b'),
    ('军旅', r'军歌|军旅|军人|战斗精神|队列歌曲|战歌|进行曲|组歌|当兵|战友|军营|军号'),
    ('红色经典', r'红色经典|红歌|革命歌曲|革命金曲|抗战歌曲|颂歌|赞歌')]
# A rendering is not a genre: it belongs on its own axis, next to the genre shelf.
VERSIONS = [
    ('伴奏', r'伴奏|卡拉\s*ok|karaoke'),
    ('翻唱', r'翻唱|(?<![a-z])cover(?![a-z])'),
    ('现场', r'现场|現場|演唱[会會]|(?<![a-z])live(?![a-z])'),
    ('DJ 混音', r'(?<![a-z])dj(?![a-z])|remix|混音|电音版'),
    ('合唱', r'合唱|齐唱|领唱|对唱|合唱团|\bduet\b'),
    ('器乐', r'纯音乐|器乐|独奏|钢琴曲|演奏曲|\binstrumental\b')]
ORG = re.compile(r'乐团|乐队|合唱团|合唱队|艺术团|歌舞团|文工团|管弦|交响|组合|团$|组$')
PLAYER = re.compile(r'钢琴|小提琴|二胡|古筝|琵琶|笛子|唢呐|萨克斯|演奏')


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def exact_credit(meta, path):
    def clean(s):
        return re.sub(r'\s*[-—–－]\s*', '-', norm(s))
    artist, title = meta.get('artist'), meta.get('title')
    return bool(artist and title and clean(PurePosixPath(path).stem) == clean(artist + '-' + title))


def is_numeric_match(meta, path):
    return bool(re.fullmatch(r'[0-9]{1,3}\s+bpm', norm(meta.get('artist') or ''))
                and exact_credit(meta, path))


def ready(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='class_index'").fetchone()


def review_detail(db, key):
    if not ready(db):
        return {}
    row = db.execute('SELECT evidence,original FROM class_index WHERE id=?', (key,)).fetchone()
    if not row:
        return {}
    return dict(suggestions=json.loads(row[0]), imported=json.loads(row[1]))


def refresh_one(db, key):
    """Recalculate projections for just the edited key, never the source media."""
    if ready(db):
        project(db, key)


def topic_of(path):
    folders = PurePosixPath(path).parts[:-1]
    for name in reversed(folders):
        if re.search(r'军歌|军旅歌曲', name):
            return 'military'
        if re.search(r'经典红歌|红色经典|革命歌曲', name):
            return 'red'
        if re.search(r'跑步音乐|健身跑步|^跑步$|^07 运动与跑步$', name):
            return 'running'
    return ''


def _annotation(text):
    """Read the time label a folder or album title already carries.

    A label such as "2005影视金曲十四首", "1978-2000" or "70年代" is an explicit
    annotation, so one occurrence is enough. It is still an annotation, not a
    proven release date, and the caller records that distinction.
    """
    if not text:
        return None
    span = SPAN.search(text)
    if span:
        low, high = int(span.group(1)), int(span.group(2))
        if 1950 <= low < high <= 2026:
            return dict(year=span.group(1), low=low, high=high, label=span.group(0), span=True)
    decades = CN_DECADE.search(text)
    if decades:
        raw = decades.group(1)
        if raw:
            # "70年代" / "90 年代" name the decade directly, not a century offset.
            year = 1900 + int(raw) if int(raw) >= 30 else 2000 + int(raw)
        else:
            chinese = {'二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
            year = 1900 + chinese[decades.group(2) or decades.group(3)] * 10
        if 1950 <= year <= 2026:
            return dict(year=str(year), low=year, high=year + 9, label=decades.group(0), span=True)
    years = YEAR.findall(text)
    if len(years) == 1:
        return dict(year=years[0], low=int(years[0]), high=int(years[0]), label=years[0], span=False)
    return None


def evidence_year(album, folder):
    """Prefer the folder shelf name; fall back to the printed album title."""
    for part in (folder, album):
        if re.search(r'更新|新歌榜|排行榜|全部歌曲|带歌词|热歌榜',part or ''):
            continue
        found = _annotation(part)
        if found:
            return found
    return None


def _shelf_year(path):
    shelf, folders, _, _, raw_album = context(path)
    if shelf == '06 经典老歌':
        return folders if CN_DECADE.search(folders) else ''
    if shelf.startswith(tuple('%02d ' % i for i in range(1,17))) or shelf in ('新MV','经典MV','随专辑视频'):
        return raw_album
    return PurePosixPath(path).parent.name


def year_hint(m, path):
    folder = PurePosixPath(path).parent
    album = m.get('album') or ''
    if not album or norm(album) == norm(m.get('title', '')):
        album = ''
    found = evidence_year(album, _shelf_year(path))
    year = found['year'] if found else ''
    return str(folder), year, ('album:' + norm(album) if album else '')


def decades_of(found):
    """Every decade the annotation covers, so a 1978-2000 set lands on four shelves."""
    if not found:
        return []
    low = max(1950, found['low']) // 10 * 10
    high = min(2026, found['high']) // 10 * 10
    return [str(d) for d in range(low, high + 1, 10)]



def year_keys(m, path):
    """Two independent voting keys: the folder and the printed album title."""
    folder,year,album_key=year_hint(m,path)
    keys=[(folder,year)]
    if album_key and year:
        keys.append((album_key,year))
    return keys


def version_guess(m, path=''):
    """How the recording is delivered, not what genre it belongs to."""
    tags={norm(t) for t in (m.get('tags') or [])}
    text=' '.join(str(m.get(k,'') or '') for k in ('title','album','form'))
    if path and context(path)[0] == '08 器乐与纯音乐':
        text += ' 器乐'
    if '合唱团' in (m.get('artist') or ''):
        text += ' 合唱'
    found=[]
    for label,pattern in VERSIONS:
        if re.search(pattern,text,re.I) or norm(label) in tags or (label=='DJ 混音' and 'dj' in tags):
            found.append(label)
    return found or ['常规版本']


def artist_role(name, m):
    n=norm(name)
    if is_placeholder(n):
        return ''
    if m.get('composer') and norm(m['composer'])==n:
        return '作曲'
    if ORG.search(str(name)):
        return '团体'
    if PLAYER.search(str(name)):
        return '演奏'
    return '个人'


def lang_guess(m, path, lyric_lang, topic):
    title, credit, album = (m.get(k,'') for k in ('title','artist','album'))
    folder=PurePosixPath(path).parent.name
    trusted=lang_code(lyric_lang or '')
    hints={label for regex,label in LANGUAGES if re.search(regex, ' '.join((folder,title,PurePosixPath(path).stem,album)),re.I)}
    if context(path)[0] == '13 闽南歌曲':
        hints.add('闽南语')
    if len(hints)>1:
        return '', '出现多个语种标记', False
    if '纯音乐' in m.get('tags',[]) or m.get('form')=='伴奏':
        return ('','纯音乐与现有歌词冲突',False) if trusted or hints else ('无语言内容','已有纯音乐或伴奏标记',True)
    if re.search('乐团(?!.*合唱)|器乐|军乐队|民乐队|纯音乐|进行曲|伴奏|交响|钢琴曲|instrumental|无人声',credit+' '+title+' '+album,re.I) and not trusted:
        return '', '可能是器乐，需试听', False
    if hints:
        value=hints.pop()
        chinese={'粤语','普通话','闽南语'}
        if trusted and not (trusted==lang_code(value) or (trusted=='zh' and value in chinese)):
            return '', '歌词与语种说明冲突', False
        return value, '曲名、文件名或目录中的明确语种标注', True
    if trusted in ('zh','cmn','yue','ja','ko','en'):
        if (trusted=='zh' and OTHER.search(title)) or (trusted in ('en','ja','ko') and topic in ('red','military') and HAN.search(title)):
            return '', '已有歌词语种与标题或归档矛盾',False
        return {'zh':'中文','cmn':'普通话','yue':'粤语','ja':'日语','ko':'韩语','en':'英语'}[trusted], '已挂载歌词的语言标记，未细分方言', True
    if OTHER.search(title+album) or re.search(r'藏文|蒙语|维语|双语|多语|翻译',title+album):
        return '', '语种待听辨', False
    # A Chinese title alone is insufficient. Never turn broad Chinese into Mandarin.
    if len(HAN.findall(title))>=2:
        if re.search('中文节奏|华语歌曲|国语歌曲',folder) or re.search('华语',m.get('genre','')):
            return '中文','中文归档与中文曲名相符，未细分方言',True
        if topic in ('red','military') and HAN.search(credit) and (HAN.search(album) or re.search('合唱|演唱|歌唱|军歌',credit+title)):
            return '中文','中文曲名、署名及专辑或演唱标记与军歌/红歌归档相符，语种为推断',True
    return '', '证据不足',False


def style_guess(m, topic, path=''):
    """The broad shelf taxonomy includes two explicit collection-based categories."""
    if '纯音乐' in m.get('tags',[]):
        return '纯音乐','已有纯音乐标记'
    shelf,folders,_,_,_=context(path)
    text=' '.join(m.get(k,'') or '' for k in ('title','album'))
    if shelf in ('16 主题精选','07 运动与跑步','10 影视与游戏'):
        text+=' '+folders
    for genre, pattern in STYLES:
        if re.search(pattern, text, re.I):
            return genre,'专辑、专题目录或版本中有明确的类别词'
    by_shelf={'08 器乐与纯音乐':'纯音乐','09 古风':'古风','10 影视与游戏':'影视与游戏原声',
              '11 动漫与ACG':'动漫与ACG','12 电子音乐':'电子'}
    if shelf in by_shelf:
        return by_shelf[shelf],'目录标注的宽类，未核实具体曲风'
    if 'DJ' in m.get('tags',[]):
        return '电子','明确的 DJ 或混音标记'
    if topic in ('red','military'):
        return ('军旅' if topic=='military' else '红色经典'), '按原目录归入宽类，未核实具体曲风'
    if re.search(r'[\(（].*(?:remix|dj版|电音版)',m.get('title',''),re.I):
        return '电子','曲名有明确混音版本标记'
    return '', ''


def classify(m, path, size, lyric_lang, year_votes, recent):
    """Infer independent, revisable display fields. Source values remain in class_index."""
    locks=set(m.get('locks',[]))
    evidence={}
    topic=topic_of(path)
    inferred=[]
    for key in ('recent','topic','topic_key','short_flag','bitrate_kbps','bitrate_estimated',
                'version','artist_role','album_source','year_span','year_decades','year_source'):
        m.pop(key,None)
    if m.get('kind') in ('audio','video'):
        evidence.update(enrich(m,path))
        inferred.extend(evidence)
        m['version']=version_guess(m,path)
        role=artist_role(m.get('artist') or '',m)
        if role:
            m['artist_role']=role
    if m.get('kind')=='audio':
        if topic:
            m.update(topic_key=topic,topic=TOPICS[topic])
        if recent:
            m['recent']=True
        duration=m.get('duration') or 0
        if 0<duration<100:
            m['short_flag']=True
        bitrate=m.get('bitrate') or 0
        if isinstance(bitrate,(float,int)) and bitrate>0:
            m.update(bitrate_kbps=round(bitrate/1000 if bitrate>5000 else bitrate),bitrate_estimated=False)
        elif size and duration>0:
            # File size includes artwork and tags. This is an estimate, never an audio measurement.
            rate=size*8/1000/duration
            if m.get('format','').lower()=='mp3' and 8<=rate<=400:
                m.update(bitrate_kbps=min(320,round(rate)),bitrate_estimated=True)
        def propose(k, value, reason, use):
            if k in locks or not value:
                return
            evidence[k]=dict(value=value,reason=reason,applied=use)
            if use:
                m[k]=value
                inferred.append(k)
        if not lang_code(m.get('language','')):
            propose('language',*lang_guess(m,path,lyric_lang,topic))
        if not m.get('year'):
            folder_label=_shelf_year(path)
            found=evidence_year(m.get('album') or '',folder_label)
            # A year inside the song title ("2002年的第一场雪") says nothing about the shelf.
            if found and found['label'] not in (m.get('title') or ''):
                decade_list=decades_of(found)
                where='目录名' if _annotation(folder_label) else '专辑名'
                why='%s标注「%s」，按标注归入%s（是标注时间，不是首发年份）'%(
                    where,found['label'],'、'.join(d+' 年代' for d in decade_list))
                propose('year',found['year'],why,True)
                if m.get('year')==found['year']:
                    m['year_source']=where
                    if found['span']:
                        m['year_span']=found['label']
                    if decade_list:
                        m['year_decades']=decade_list
        if not m.get('genre') or genre_is_suspect(m['genre'],m):
            value,why=style_guess(m,topic,path)
            propose('genre',value,why,True)
        if topic and 'tags' not in locks:
            tags=list(m.get('tags') or [])
            tag='跑步' if topic=='running' else TOPICS[topic]
            if tag not in tags and len(tags)<16:
                m['tags']=tags+[tag]
                evidence['tags']=dict(value=m['tags'],reason='目录或版本标记',applied=True)
                if 'tags' not in inferred:
                    inferred.append('tags')
    m['inferred']=inferred
    for field in ('genre','language','year'):
        m['needs_'+field]=bool(not m.get(field) or (field=='genre' and genre_is_suspect(m[field],m)))
    return evidence


SCHEMA = [
    """CREATE TABLE IF NOT EXISTS class_index(
        id TEXT PRIMARY KEY,parser_ver TEXT NOT NULL,original TEXT NOT NULL,
        evidence TEXT NOT NULL,projected TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS class_year(
        folder TEXT,year TEXT,n INTEGER NOT NULL,PRIMARY KEY(folder,year))""",
    """CREATE TABLE IF NOT EXISTS facet_member(
        id TEXT,tab TEXT,axis TEXT,value TEXT,PRIMARY KEY(id,tab,axis,value))""",
    """CREATE TABLE IF NOT EXISTS facet_count(
        tab TEXT,axis TEXT,value TEXT,n INTEGER NOT NULL CHECK(n>=0),PRIMARY KEY(tab,axis,value))""",
    """CREATE TRIGGER IF NOT EXISTS fac_add AFTER INSERT ON facet_member BEGIN
        INSERT INTO facet_count VALUES(NEW.tab,NEW.axis,NEW.value,1)
        ON CONFLICT(tab,axis,value) DO UPDATE SET n=n+1;
        END""",
    """CREATE TRIGGER IF NOT EXISTS fac_del AFTER DELETE ON facet_member BEGIN
        UPDATE facet_count SET n=n-1 WHERE tab=OLD.tab AND axis=OLD.axis AND value=OLD.value;
        DELETE FROM facet_count WHERE tab=OLD.tab AND axis=OLD.axis AND value=OLD.value AND n=0;
        END""",
]


def project(db, key, votes=None, recent=None):
    row=db.execute("""SELECT t.id,t.tab,t.form,t.meta,t.lyric_status,t.cover_key,t.has_candidate,
                     f.path,f.size,f.kind,f.stage,idx.original,idx.projected,
                     CASE WHEN t.lyric_status IN ('synced','static') THEN json_extract(l.doc,'$.lang') END lang
                     FROM tracks t JOIN files f USING(id) LEFT JOIN lyrics l USING(id)
                     LEFT JOIN class_index idx USING(id) WHERE t.id=?""",(key,)).fetchone()
    if not row:
        raise LookupError('Missing snapshot row')
    m=json.loads(row['meta'])
    original=row['original'] or row['meta']
    raw=json.loads(original)
    for k in m.get('inferred',[]):
        if k in FIELDS and k not in m.get('locks',[]):
            m[k]=raw.get(k,[] if k=='tags' else '')
    if m.get('album_source')=='folder' and 'album' not in m.get('locks',[]):
        m['album']=raw.get('album','')
    if votes is None:
        folder,y,album_key=year_hint(m,row['path'])
        votes={}
        for k in ((folder,y),(album_key,y) if album_key else None):
            if k:
                count=db.execute('SELECT n FROM class_year WHERE folder=? AND year=?',k).fetchone()
                votes[k]=count[0] if count else 0
    if recent is None:
        recent=bool(m.get('recent'))
    info=classify(m,row['path'],row['size'],row['lang'],votes,recent)
    meta=dump(m)
    projection=dump({k:m.get(k) for k in m['inferred']})
    db.execute("""INSERT INTO class_index VALUES(?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET parser_ver=excluded.parser_ver,evidence=excluded.evidence,
        projected=excluded.projected WHERE parser_ver!=excluded.parser_ver OR
        evidence!=excluded.evidence OR projected!=excluded.projected""",(key,PARSER_VER,original,dump(info),projection))
    search=norm(' '.join(str(m.get(k,'') or '') for k in ('title','artist','album','composer','year','language','genre','form','albumArtist'))+' '+' '.join(m.get('tags') or []))
    form=m.get('form') or row['form']
    db.execute('UPDATE tracks SET meta=?,search=?,form=? WHERE id=? AND (meta<>? OR search<>? OR form<>?)',
               (meta,search,form,key,meta,search,form))
    item=entry(dict(row,meta=meta,form=form))
    active=item and (row['tab']=='review' or (row['kind']==row['tab'] and row['stage']==1))
    new={(key,row['tab'],axis,v) for axis,values in item.facets.items() for v in values} if active else set()
    old=set(map(tuple,db.execute('SELECT * FROM facet_member WHERE id=?',(key,))))
    db.executemany('DELETE FROM facet_member WHERE id=? AND tab=? AND axis=? AND value=?',sorted(old-new))
    db.executemany('INSERT INTO facet_member VALUES(?,?,?,?)',sorted(new-old))
    from projected import write_index
    write_index(db,key,row['tab'],item if active else None)
