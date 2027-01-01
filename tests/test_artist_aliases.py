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

    def add(self,i,name,tab='audio',title='样本'):
        key=f'{i:024x}'
        m=dict(id=key,title=title,artist=name,album='专辑',albumArtist=name,kind=tab,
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

    def test_explicit_aliases_and_han_joint_credits(self):
        self.assertEqual(artist_label('S.H.E'),'S.H.E')
        self.assertEqual(artist_label('AC/DC'),'AC/DC')
        self.assertEqual(artist_label('G.E.M.'),'G.E.M.')
        self.assertEqual(artist_label('G_E_M_ 鄧紫棋'),'邓紫棋')
        self.assertEqual(artist_label('黃明志_G.E.M.鄧紫棋'),'黄明志、邓紫棋')
        self.assertEqual(artist_label('F.I.R.飛兒樂團'),'飞儿乐团')
        self.assertEqual(artist_label('演唱者 - 样本 (Live) ('),'演唱者')
        self.assertEqual(artist_label('演唱者-样本 (游戏'),'演唱者')
        self.assertEqual(artist_label('A-B-C ('),'A-B-C (')
        self.assertEqual(artist_label('阿依·达娜'),'阿依·达娜')
        self.assertEqual(artist_label('范晓萱 - Live (版)'),'范晓萱 - Live (版)')
        with self.db:
            for n,credit in enumerate(('G.E.M. 鄧紫棋','G.E.M.邓紫棋','邓紫棋',
                                      '陳奕迅.葉倩文','陈奕迅．叶倩文。','叶倩文.',
                                      '王菲 & G.E.M. 邓紫棋','陈亦迅'),20):
                self.add(n,credit)
        for alias in ('G.E.M. 邓紫棋','G.E.M.鄧紫棋','邓紫棋'):
            self.assertEqual(self.api('artist',name=alias)['count'],4)
            self.assertEqual(self.api(q=alias)['artists'][0]['name'],'邓紫棋')
            self.assertEqual(len(native._rows(self.db,'audio',0,70,artist=alias,studio=True)),4)
        self.assertEqual(self.api('artist',name='陈奕迅')['count'],6)
        self.assertEqual(self.api('artist',name='陈亦迅')['count'],1)
        self.assertEqual(self.api('artist',name='葉倩文')['count'],3)
        self.assertEqual(self.api('tracks',id=f'{23:024x}')['tracks'][0]['artist'],'陈奕迅、叶倩文')

    def test_theme_credit_needs_paired_context(self):
        with self.db:
            key=self.add(65,'演唱者-样本甲-',title='某电影主题曲')
            other=self.add(66,'甲-乙-',title='普通样本')
        self.assertEqual(self.api('artist',name='演唱者')['count'],1)
        self.assertEqual(self.api('tracks',id=key)['tracks'][0]['title'],'样本甲 (某电影主题曲)')
        self.assertEqual(self.api('tracks',id=other)['tracks'][0]['artist'],'甲-乙-')
        artist_sections.migrate(self.db,simplify=False,pause=0)
        artist_sections.migrate(self.db,pause=0)
        self.assertEqual(self.api('artist',name='演唱者')['count'],1)
        self.assertEqual(artist_sections.migrate(self.db,pause=0)['changed'],0)

    def test_fix_already_simplified_index_and_keep_raw_fields(self):
        wrong='周杰伦 - 一路向北 ('
        with self.db:
            key=self.add(30,wrong,title='头文字D电影插曲)')
            duet=self.add(31,'陈奕迅.叶倩文')
            self.add(32,'周杰伦')
            self.add(33,'G.E.M.邓紫棋')
            self.db.execute("INSERT INTO favorites VALUES('listener',?)",(key,))
        artist_sections.migrate(self.db,simplify=False,pause=0)
        self.assertEqual(artist_sections.migrate(self.db,pause=0)['changed'],9)
        self.assertEqual(self.api('artist',name='周杰伦')['count'],2)
        self.assertEqual(self.api('artist',name='叶倩文')['count'],1)
        t=self.api('tracks',favorite='1',id=key)['tracks'][0]
        self.assertEqual(t['artist'],'周杰伦')
        self.assertEqual(t['title'],'一路向北 (头文字D电影插曲)')
        row=self.db.execute('SELECT artist,title,doc FROM xb_song WHERE id=?',(key,)).fetchone()
        self.assertEqual(tuple(row[:2]),(t['artist'],t['title']))
        self.assertEqual(json.loads(row['doc'])['artist'],wrong)
        m=json.loads(self.db.execute('SELECT meta FROM tracks WHERE id=?',(key,)).fetchone()[0])
        self.assertEqual((m['artist'],m['title'],m['locks']),(wrong,'头文字D电影插曲)',['artist']))
        written=self.db.total_changes
        self.assertEqual(artist_sections.migrate(self.db,pause=0)['changed'],0)
        self.assertEqual(written,self.db.total_changes)
        artist_sections.migrate(self.db,simplify=False,pause=0)
        self.assertEqual(tuple(self.db.execute('SELECT artist,title FROM xb_song WHERE id=?',(key,)).fetchone()),
                         (wrong,'头文字D电影插曲)'))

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
