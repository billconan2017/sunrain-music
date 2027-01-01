# SPDX-License-Identifier: GPL-3.0-only
"""Web artist directory. Keep compilation credits distinct from performers."""
from functools import lru_cache
from itertools import groupby
from pathlib import PurePosixPath
import re
import unicodedata

from artist_identity import credits, initial, artist_label, simplified, for_listener
from library_api import artist_visible


TYPES = ('solo','band','ensemble')
LABELS = {'band':'乐队与组合','ensemble':'团体与合辑'}
_COMPILATION = re.compile(
    r'(?:.{0,24}(?:群星|合辑|合輯|合集|合选集)|(?:华语|华人|港台|欧美|日韩)?众(?:星|歌手)|'
    r'various(?:\s+artists?)?|v\.?\s*a\.?|compilation|群星(?:演唱|合唱))',re.I)
_COLLECTIVE = re.compile(
    r'合唱[团队組组團隊]|歌舞[团剧劇團队隊]|交响|交響|管弦|军乐[团队]|軍樂[團隊]|'
    r'民乐[团队]|民樂[團隊]|文工[团團]|艺术[团團]|藝術團|歌剧院|歌劇院|戏曲团|剧团|'
    r'(?<![a-z])(?:choir|chorus|chorale|orchestra|symphony|philharmonic|ensemble)(?![a-z])', re.I)
_MUSIC_GROUP = re.compile(r'乐团|樂團|合奏[团队]|演奏[团队]|室内乐|国乐[团队]|民族乐[团队]|'
                          r'爱乐乐队|管乐队|管樂隊|弦乐队|弦樂隊|合唱組合|合唱组合')
_BAND = re.compile(r'乐队|樂隊|组合|組合|男[团團]|女[团團]|(?:兄弟|姐妹|姐弟|人组|搭档)$|'
                   r'(?<![a-z])(?:band|duo|trio|quartet|quintet)(?![a-z])',re.I)
_REJECT = re.compile(r'(?:\d{1,4}\s*(?:bpm|拍)|bpm\s*\d{1,4}|散曲|无人声|原唱|伴奏|'
                     r'未知演唱者|不明|未知歌者|无名氏|其他|卡拉ok|n/a|null|none|'
                     r'[\d\W_]+|[\d.、_\s-]+(?:歌手|专辑)|(?:未知|不明|无名)(?:艺人|音乐人)|'
                     r'.+(?:传世经典|作品集?|专辑歌曲|经典歌曲精选))',re.I)
_AD = re.compile(r'https?[:：]|www\.|[.](?:com|net|cn|org)\b|公众号|加群|微信|�|锟斤拷',re.I)


def normal(name):
    return ' '.join(unicodedata.normalize('NFKC',name or '').casefold().split())


def _compact(name):
    return re.sub(r'[\s._·-]+','',normal(name))


# Named acts which have no generic group suffix, or use "乐团" for a pop band.
_BANDS = {_compact(n) for n in (
    '五月天 凤凰传奇 飞儿乐团 FIR飞儿乐团 FIR 信乐团 爱乐团 神马乐团 苏打绿 告五人 '
    '黑鸭子 八只眼 草蜢 羽泉 房东的猫 小虎队 草东没有派对 万能青年旅店 动力火车 '
    '牛奶咖啡 水木年华 玖月奇迹 自然卷 飞轮海 半吨兄弟 鲍家街43号 大嘴巴 大庆小芳 '
    '南拳妈妈 达明一派 纵贯线 优客李林 零点乐队 逃跑计划 旅行团 二手玫瑰 痛仰 '
    '新裤子 五条人 海龟先生 声音碎片 好妹妹 棉花糖 BY2 少女时代 高耀太 防弹少年团 '
    'BEYOND S.H.E TFBOYS F4 Twins Cookies Westlife U2 Vicetone WINNER TXT StrayKids '
    '时代少年团 火箭少女101 R1SE SNH48 AKB48 NCT EXO-M EXO-K SuperJunior GirlsGeneration '
    'Twice T-ara BTS BLACKPINK EXO BIGBANG Coldplay Queen OneRepublic ABBA LinkinPark '
    'Maroon5 TheBeatles TheRollingStones TheChainsmokers BackstreetBoys ImagineDragons '
    'TheCranberries OneDirection Eagles TheEagles AC/DC BeeGees GunsNRoses PinkFloyd '
    'MichaelLearnsToRock MLTR Boyzone SpiceGirls Oasis 五月天Mayday Mayday 西城男孩 '
    '披头士 滚石乐队 烟鬼组合 后街男孩 酷玩乐队 羽·泉'
).split()}


@lru_cache(maxsize=32768)
def classify(name, role='', *, simplify=True):
    """Classify one credit, never assign the role of a co-performer to it."""
    if simplify:
        name = simplified(name)
    n = normal(name)
    if not n or len(n)>120 or _REJECT.fullmatch(n) or _AD.search(n):
        return ''
    if _COMPILATION.fullmatch(n):
        return 'ensemble'
    if not artist_visible(name):
        return ''
    if _COLLECTIVE.search(n):
        return 'ensemble'
    if _compact(n) in _BANDS:
        return 'band'
    if _MUSIC_GROUP.search(n) or _compact(n) in ('bandari','班得瑞','bandari班得瑞'):
        return 'ensemble'
    # reindex.ORG labels trailing 团/组 at the full-credit level. Apply
    # that fallback to each normalized member, even on a joint credit or
    # if the original traditional spelling did not receive the group role.
    if _BAND.search(n) or role=='团体' or (simplify and n.endswith(('团','组'))):
        return 'band'
    return 'solo'


def _compilation_label(db,key,artist):
    if artist:
        return artist if _COMPILATION.fullmatch(normal(artist)) else ''
    # The old scanner dropped placeholders. Recover only an explicit, complete
    # filename credit, never the name of a compilation directory.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='files'").fetchone():
        return ''
    row = db.execute('SELECT path FROM files WHERE id=?',(key,)).fetchone()
    if not row:
        return ''
    stem = re.sub(r'^\d{1,4}[.、_ ]+\s*','',PurePosixPath(row[0]).stem)
    prefix, sep, _ = re.sub(r'[－—–]', '-', stem).partition('-')
    return prefix.strip() if sep and _COMPILATION.fullmatch(normal(prefix)) else ''


def _rows(db,key,tab,artist,role,cover,people, *, simplify=True):
    if tab not in ('audio','video'):
        return
    names = set(name for name in people if name)
    if simplify:
        label=artist_label(artist)
        if artist and artist.endswith('-'):
            row=db.execute("SELECT json_extract(doc,'$.title') FROM xb_song WHERE id=?",(key,)).fetchone()
            if row:label=for_listener(dict(artist=artist,title=row[0]))['artist']
        if label!=artist:
            names.clear()  # Split the cleaned credit, never a fragment of a leaked title.
        artist=label
    if not names:
        label = _compilation_label(db,key,artist)
        if label:
            names.add(label)
        elif artist:
            names.update(name for _,name in credits(artist))
    if simplify:
        names={part for name in names for part in artist_label(name).split('、') if part}
    for name in names:
        own_role = role if normal(artist)==normal(name) else ''
        section = classify(name,own_role,simplify=simplify)
        if section:
            label = (own_role or '个人') if section=='solo' else '团体'
            yield (key,name,tab,initial(name),section,label,int(bool(cover)),normal(name))


_INSERT = 'INSERT OR REPLACE INTO xb_artist_members VALUES(?,?,?,?,?,?,?,?)'


def update(db,key,tab,track,people):
    # A legacy DB can be touched by an independent writer just before the
    # one-time upgrade. The new index is created and backfilled atomically.
    if not db.execute("""SELECT 1 FROM sqlite_master
                         WHERE type='table' AND name='xb_artist_members'""").fetchone():
        return
    db.execute('DELETE FROM xb_artist_members WHERE id=?',(key,))
    if track:
        db.executemany(_INSERT,_rows(db,key,tab,track.get('artist') or '',
                       track.get('artist_role') or '',track.get('cover'),people))


def setup(db):
    """Upgrade old projections once. Stream narrow columns, without loading docs."""
    if db.execute("""SELECT count(*) FROM sqlite_master WHERE type='table'
                     AND name IN ('xb_song','xb_credits')""").fetchone()[0] != 2:
        return  # A new library will create this index in projected.setup().
    if db.execute("""SELECT 1 FROM sqlite_master
                     WHERE type='table' AND name='xb_artist_members'""").fetchone():
        return
    with db:
        if not db.in_transaction:
            db.execute('BEGIN IMMEDIATE')
        if db.execute("""SELECT 1 FROM sqlite_master
                         WHERE type='table' AND name='xb_artist_members'""").fetchone():
            return
        db.execute("""CREATE TABLE xb_artist_members(
            id TEXT,name TEXT,tab TEXT,abbr TEXT,artist_type TEXT,role TEXT,cover INTEGER,
            lookup TEXT,PRIMARY KEY(id,name)) WITHOUT ROWID""")
        rows = db.execute("""SELECT s.id,s.tab,s.artist,s.role,s.cover,a.name
            FROM xb_song s LEFT JOIN xb_credits a ON a.id=s.id
            WHERE s.tab IN ('audio','video') ORDER BY s.rowid""")
        def members():
            for key, group in groupby(rows,lambda row:row[0]):
                first = next(group)
                names = [first[5],*(row[5] for row in group)]
                yield from _rows(db,key,*first[1:5],names)
        db.executemany(_INSERT,members())
        db.execute('CREATE INDEX xb_artist_name ON xb_artist_members(tab,name,id)')
        db.execute('CREATE INDEX xb_artist_abbr ON xb_artist_members(tab,abbr,name,id)')
        db.execute('CREATE INDEX xb_artist_type ON xb_artist_members(tab,artist_type,name,id)')


def _refresh_credit(db, key, simplify):
    # Always re-read the current row inside the short write transaction. The
    # scanner or a curator may have changed it since the preliminary SELECT.
    row=db.execute("""SELECT tab,artist,json_extract(doc,'$.artist'),role,cover,
                             title,json_extract(doc,'$.title')
                      FROM xb_song WHERE id=? AND tab IN ('audio','video')""",(key,)).fetchone()
    if not row:
        return False
    tab,shown,raw,role,cover,title,raw_title=row
    if not isinstance(raw,str):
        raise ValueError('Artist projection has no recoverable original credit')
    original=dict(artist=raw,title=raw_title)
    display=for_listener(original) if simplify else original
    modified=(display['artist'],display['title'])!=(shown,title)
    people=[r[0] for r in db.execute('SELECT name FROM xb_credits WHERE id=?',(key,))]
    before={tuple(r) for r in db.execute("SELECT * FROM xb_artist_members WHERE id=?",(key,))}
    after=set(_rows(db,key,tab,raw,role,cover,people,simplify=simplify))
    if modified:
        db.execute('UPDATE xb_song SET artist=?,title=? WHERE id=?',(display['artist'],display['title'],key))
    if before!=after:
        db.execute('DELETE FROM xb_artist_members WHERE id=?',(key,))
        db.executemany(_INSERT,after)
    return modified or before!=after


def migrate(db, *, simplify=True, batch=256, pause=.025):
    """Rebuild changed *display* credits only. No media reads or metadata edits.

    A fixed upper bound excludes later inserts, which already use the new
    projection. The next run can start at zero, including after interruption.
    Existing artist IDs, edit locks and original credit rows remain intact.
    """
    import time
    if db.in_transaction or not 1<=batch<=512:
        raise ValueError('Use a dedicated connection and a bounded read batch')
    high=db.execute('SELECT coalesce(max(rowid),0) FROM xb_song').fetchone()[0]
    cursor=changed=examined=0
    while cursor<high:
        # Materialize a small range, not an iterator that pins the WAL for
        # the entire pass. The normal upgrade need not parse every JSON doc.
        rows=list(db.execute("""SELECT rowid,id,artist FROM xb_song
            WHERE rowid>? AND rowid<=? AND tab IN ('audio','video')
            ORDER BY rowid LIMIT ?""",(cursor,high,batch)))
        if not rows:
            break
        examined+=len(rows)
        candidates={key for _,key,name in rows if artist_label(name)!=name or (name and name.endswith('-'))}
        end=rows[-1][0]
        if simplify:
            # Also cover credits recovered from a filename, e.g. a blank
            # primary artist with a traditional compilation prefix.
            candidates.update(k for k,name,section in db.execute("""SELECT s.id,a.name,a.artist_type
                FROM xb_song s CROSS JOIN xb_artist_members a ON a.id=s.id
                WHERE s.rowid>? AND s.rowid<=?""",(cursor,end))
                if artist_label(name)!=name or (section=='solo' and name.endswith(('团','组'))))
        else:
            candidates.update(k for k, in db.execute("""SELECT id FROM xb_song
                WHERE rowid>? AND rowid<=? AND tab IN ('audio','video')
                AND (artist='' OR artist IS NOT json_extract(doc,'$.artist'))""",(cursor,end)))
            candidates.update(k for k,name in db.execute("""SELECT s.id,a.name
                FROM xb_song s CROSS JOIN xb_credits a ON a.id=s.id
                WHERE s.rowid>? AND s.rowid<=?""",(cursor,end))
                if artist_label(name)!=name or name.endswith(('团','组')))
        pending=sorted(candidates)
        for offset in range(0,len(pending),32):
            with db:
                db.execute('BEGIN IMMEDIATE')
                for key in pending[offset:offset+32]:
                    changed+=int(_refresh_credit(db,key,simplify))
            if pause and offset+32<len(pending):
                time.sleep(pause)
        cursor=end
        if pause:
            time.sleep(pause)
    return dict(examined=examined,changed=changed)


if __name__=='__main__':
    import argparse
    import json
    from contextlib import closing
    import libdb
    args=argparse.ArgumentParser(description='Refresh the derived artist directory only')
    mode=args.add_mutually_exclusive_group(required=True)
    mode.add_argument('--upgrade',action='store_true')
    mode.add_argument('--rollback',action='store_true',help='Stop writers first and restore the old application after rollback')
    options=args.parse_args()
    if not libdb.DB.is_file():
        args.error('Existing database required')
    libdb.low_priority()
    with closing(libdb.connect()) as conn:
        print(json.dumps(migrate(conn,simplify=options.upgrade)),flush=True)
