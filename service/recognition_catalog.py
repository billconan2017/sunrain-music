# SPDX-License-Identifier: GPL-3.0-only
"""Rate-limited text catalogue for tracks whose performer is not yet known."""
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode
from enrichment import _fetch, _rows, _key, _artists, _VERSION, _ERRORS
from review_core import blocking, screen


def simple_title(item):
    name = Path(item['path']).stem.strip()
    name = re.sub(r'^\s*\d{1,3}[.、_\s-]+', '', name).strip()
    title = (item.get('title') or name).strip()
    if _key(title)!=_key(name):
        return ''
    return catalogue_title(title,item['duration'])


def catalogue_title(title,duration):
    if not (65 <= duration <= 700 and 2 <= len(title) <= 36):
        return ''
    if not (re.fullmatch(r'[\w ··，。、！!?？,\'’]+', title)
            and not screen({'title':title,'artist':'示例歌手'}) and not _VERSION.search(title)):
        return ''
    if re.search(r'[0-9]{5}|DJ|串烧|舞曲|QQ|网红|下载|车载|纯音|铃声|歌曲|混音|^track|^[\d_ ]+$',title,re.I):
        return ''
    return title


def lookup(cache, title, online=False):
    """Only retain catalogue identities, not content, filenames or local paths."""
    if not title:
        return []
    with closing(sqlite3.connect(cache/'search-info.db', timeout=12)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS names (title TEXT PRIMARY KEY, ts INTEGER, results TEXT)')
        last = db.execute('SELECT ts,results FROM names WHERE title=?', (title,)).fetchone()
        if last and time.time()-last[0] < 86400*14:
            return json.loads(last[1])
        if not online:
            return []
        try:
            rows = _fetch('lrc', 'https://lrclib.net/api/search?'+urlencode({'track_name':title}))
        except _ERRORS:
            return []
        results = []
        for row in _rows(rows):
            singer, name, album, duration = (row.get(k) for k in ('artistName','trackName','albumName','duration'))
            if not (type(duration) in (int,float) and 0<duration<1000 and
                    all(isinstance(s,str) and len(s)<160 for s in (singer,name,album))):
                continue
            if _key(title)!=_key(name) or _VERSION.search(album):
                continue
            entry = dict(title=name.strip(), artist=singer.strip(), album=album.strip(), duration=duration)
            if not blocking(entry):
                results.append(entry)
        with db:
            db.execute('INSERT OR REPLACE INTO names VALUES(?,?,?)',(title,int(time.time()),json.dumps(results)))
        return results


def unique_name(item, cache, online=False):
    title = simple_title(item)
    if not title or len(_key(title)) < 3:
        return None
    rows = lookup(cache, title, online)
    close = [r for r in rows if abs(r['duration']-item['duration']) <= 2.5]
    if not close or len({_artists(r['artist']) for r in close}) != 1:
        return None
    best = min(close, key=lambda r:abs(r['duration']-item['duration']))
    if abs(best['duration']-item['duration']) > 1.1:
        return None
    if item.get('album') and 'album' not in screen(item) and _key(item['album']) != _key(best['album']):
        return None
    result=dict(title=title,artist=best['artist'])
    if best['album'] and 'album' not in screen(best) and len({_key(r['album']) for r in close})==1 and (
            not item.get('album') or 'album' in screen(item)):
        result['album']=best['album']
    return result
