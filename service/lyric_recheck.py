# SPDX-License-Identifier: GPL-3.0-only
"""Recheck rejected lyric versions. Never overwrite the user's lyric tags or sidecars."""
from contextlib import closing
import json
import re
import sqlite3
import time

from enrichment import _lyric_search, _ERRORS, _artists, _key
from lyric_review import review_lyrics
from song_browser import DATABASE, feedback_db, fingerprint, usable
from review_core import blocking


def replacement(text,title,artist,album,seconds):
    for kind,credit in re.findall(r'(?i)\[(ti|ar):([^\]]+)\]',text):
        if kind.lower()=='ti' and _key(credit)!=_key(title):return
        if kind.lower()=='ar' and _artists(credit)!=_artists(artist):return
    identity=repr((_key(title),_artists(artist)))
    edition=_key(album) or 'unmarked'
    parsed=review_lyrics(text,recording_id=identity,source_recording_id=identity,
                         version=edition,source_version=edition,duration_ms=round(seconds*1000))
    if parsed['status']!='synced':return
    result=dict(displayTitle=title,displayArtist=artist,synced=True,lang='und',offset=0,
                line=[dict(start=v['start_ms'],value=v['text']) for v in parsed['lines'] if v['text']])
    if len(result['line'])>=4 and usable(result,title,artist,seconds):return result


def recheck():
    with closing(sqlite3.connect(DATABASE,uri=True,timeout=4)) as db:
        rows=list(db.execute("SELECT id,title,artist,album,duration,lyrics FROM media_file "
                             "WHERE missing=0 AND length(lyrics)>10"))
    errors=found=flagged=attempted=0
    for song,title,artist,album,duration,raw in rows:
        try:
            versions=json.loads(raw)
            if any(usable(v,title,artist,duration) for v in versions):continue
            flagged+=1
            if not 50<=duration<=800 or blocking(dict(title=title,artist=artist)):continue
            if re.search(r'串烧|翻唱|伴奏|改编|remix|mixset|DJ版',title,re.I):continue
            if album in ('[Unknown Album]','未分类专辑','未知专辑','Unknown Album'):album=''
            with closing(feedback_db()) as fb:
                if fb.execute("SELECT 1 FROM feedback WHERE owner='' AND song=? AND revision=?",
                              (song,fingerprint(raw))).fetchone():continue
            attempted+=1
            text=_lyric_search(title,artist,album,duration,int(time.monotonic()//3600))
            if not text:continue
            patch=replacement(text,title,artist,album,duration)
            if not patch:continue
            with closing(feedback_db()) as fb,fb:
                fb.execute('INSERT OR REPLACE INTO corrected VALUES(?,?,?)',
                           (song,fingerprint(raw),json.dumps(patch,ensure_ascii=False)))
            found+=1
        except _ERRORS:
            errors+=1
        finally:
            if flagged and flagged%10==0 and flagged!=getattr(recheck,'last',0):
                recheck.last=flagged
                print('checked',flagged,'queries',attempted,'matched',found,'errors',errors,flush=True)
    print('finished',flagged,'queries',attempted,'matched',found,'errors',errors,flush=True)


if __name__=='__main__':
    recheck()
