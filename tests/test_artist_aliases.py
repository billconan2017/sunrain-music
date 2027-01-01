# SPDX-License-Identifier: GPL-3.0-only
"""Script variants share a directory entry, never an original recording."""
import json
import sqlite3
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from multidict import MultiDict
import artist_sections
from artist_identity import artist_label
import library_api
import native
import projected
import reindex

with patch.dict(sys.modules, libdb=SimpleNamespace(connect=None)):
    import fast_api


class Request(dict):
    pass


class ArtistAliasTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
            CREATE TABLE files(id TEXT PRIMARY KEY,path,stage,kind,size);
            CREATE TABLE tracks(id TEXT PRIMARY KEY,tab,meta,search,cover_key,form);
            CREATE TABLE favorites(user,id);
        """)
        for stmt in reindex.SCHEMA:
            self.db.execute(stmt)
        projected.setup(self.db)
        with self.db:
            for i,person in enumerate(('陳奕迅','陈奕迅','陳奕迅、陈奕迅','王菲 & 陳奕迅',
                                       '陳奕樂隊','AC/DC','華語群星')):
                self.add(i,person)
            self.add(7,'陳奕迅','video')
            self.add(8,'陳奕迅','review')
            self.db.execute("INSERT INTO favorites VALUES('listener',?)",(f'{0:024x}',))

    def add(self,i,name,tab='audio'):
        key=f'{i:024x}'
        m=dict(id=key,title='样本',artist=name,album='专辑',albumArtist=name,kind=tab,
               format='flac',review=tab=='review',form='单曲',tags=[],artist_role=reindex.artist_role(name,{}),
               locks=['artist'])
        row=dict(id=key,tab=tab,form=m['form'],meta=json.dumps(m),path='样本.flac',
                 lyric_status='none',cover_key=None,has_candidate=0)
        self.db.execute("INSERT OR REPLACE INTO files VALUES(?,?,1,?,123)",(key,row['path'],tab))
        self.db.execute("INSERT OR REPLACE INTO tracks VALUES(?,?,?,?,NULL,?)",
                        (key,tab,row['meta'],name.lower(),row['form']))
        projected.write_index(self.db,key,tab,library_api.entry(row))
        return key

    def api(self,resource='artists',*,admin=False,**query):
        req=Request(user='listener',admin=admin)
        req.query=MultiDict(query)
        return fast_api.build(self.db,req,resource)

    def test_web_directory_and_detail(self):
        self.assertEqual(artist_label('陳奕迅/陈奕迅'),'陈奕迅')
        self.assertEqual(artist_label('陳奕迅 & AC/DC'),'陈奕迅 & AC/DC')
        for query in ('陈奕迅','陳奕迅'):
            page=self.api(q=query)
            self.assertEqual(page['total'],1)
            self.assertEqual(page['artists'][0]['name'],'陈奕迅')
            self.assertEqual(page['artists'][0]['count'],4)
            self.assertEqual(self.api('tracks',q=query)['total'],4)
            self.assertEqual(self.api('tracks',artist=query)['total'],4)
            detail=self.api('artist',name=query)
            self.assertEqual(detail['name'],'陈奕迅')
            self.assertEqual(detail['count'],4)
            self.assertCountEqual([t['artist'] for t in detail['tracks']],['陈奕迅']*3+['王菲 & 陈奕迅'])
            self.assertEqual(self.api('artist',name=query,tab='video')['count'],1)
        self.assertEqual(self.api('tracks',favorite='1')['tracks'][0]['artist'],'陈奕迅')
        self.assertEqual(self.api('tracks',admin=True,tab='review')['tracks'][0]['artist'],'陳奕迅')
        self.assertEqual(self.api('artist',name='华语群星')['artist_type'],'ensemble')
        self.assertEqual(self.api('artist',name='AC/DC')['artist_type'],'band')
        self.assertEqual(self.api('artist',name='陈奕乐队')['artist_type'],'band')

    def test_group_spelling_and_joint_credit_share_one_page(self):
        with self.db:
            self.add(10,'晨曦演唱組')
            self.add(11,'晨曦演唱组')
            self.add(12,'王菲 & 晨曦演唱组')
        def check():
            page=self.api(q='晨曦',artist_type='all',limit='1')
            self.assertEqual(page['total'],1)
            self.assertEqual(page['artist_counts'],dict(solo=0,band=1,ensemble=0))
            self.assertEqual(page['artists'][0]['count'],3)
            self.assertEqual(self.api('artist',name='晨曦演唱組')['count'],3)
            self.assertEqual(self.api(q='晨曦',artist_type='all',limit='1',page='2')['artists'],[])
        check()
        artist_sections.migrate(self.db,simplify=False,pause=0)
        artist_sections.migrate(self.db,pause=0)
        check()
        self.assertEqual(artist_sections.migrate(self.db,pause=0)['changed'],0)

    def test_android_studio(self):
        for query in ('陈奕迅','陳奕迅'):
            artists=native._artists(self.db,query,'',0,70,studio=True)
            self.assertEqual([(a['name'],a['count']) for a in artists],[('陈奕迅',4)])
            for kwargs in (dict(query=query),dict(artist=query)):
                rows=native._rows(self.db,'audio',0,60,studio=True,**kwargs)
                self.assertEqual(len(rows),4)
                self.assertCountEqual([r['albumArtist'] for r in rows],['陈奕迅']*3+['王菲 & 陈奕迅'])
        match=dict(title='样本',artist='陈奕迅')
        self.assertEqual(len(native._rows(self.db,'video',0,60,studio=True,match=match)),1)

    def test_idempotent_upgrade_and_rollback(self):
        def evidence():
            return [list(map(tuple,self.db.execute('SELECT '+query))) for query in (
                'id,meta,search FROM tracks','id,doc,work,bucket FROM xb_song',
                '* FROM xb_credits','* FROM favorites')]
        before=evidence()
        def migrate(simplify):
            return artist_sections.migrate(self.db,simplify=simplify,pause=0,batch=2)
        self.assertGreater(migrate(False)['changed'],0)
        self.assertEqual(self.db.execute('SELECT artist FROM xb_song WHERE id=?',
                                         (f'{0:024x}',)).fetchone()[0],'陳奕迅')
        self.assertEqual(migrate(False)['changed'],0)
        self.assertGreater(migrate(True)['changed'],0)
        written=self.db.total_changes
        self.assertEqual(migrate(True),dict(examined=8,changed=0))
        self.assertEqual(self.db.total_changes,written)
        self.assertEqual(evidence(),before)
        self.assertEqual(self.api('artist',name='陈奕迅')['count'],4)
        with self.db:
            self.add(0,'張學友')
        self.assertEqual(self.api('artist',name='陈奕迅')['count'],3)
        self.assertEqual(self.api('artist',name='张学友')['count'],1)


if __name__=='__main__':
    unittest.main()
