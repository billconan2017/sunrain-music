"""In-memory tests against both new and pre-section SQL projections."""
import json
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from aiohttp import web
from multidict import MultiDict
import artist_sections
import library_api
import projected
import reindex

# libdb opens Linux-only mount handles. These tests supply SQLite directly.
with patch.dict(sys.modules,libdb=SimpleNamespace(connect=None)):
    import fast_api


class Request(dict):
    pass


class TestArtistSections(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        self.c.executescript("""
            CREATE TABLE files(id TEXT PRIMARY KEY,path);
            CREATE TABLE favorites(user,id);
        """)
        for stmt in reindex.SCHEMA:
            self.c.execute(stmt)
        projected.setup(self.c)
        with self.c:
            for i,n in enumerate(['王菲','王菲','张三','五月天','交响乐团','华语群星','合辑',
                                  '180 BPM','佚名','王菲 & 中央合唱团','周杰伦','凤凰传奇']):
                self.add(i,n)
            self.add(12,'','01. 群星 - 曲名.flac')

    def add(self,i,name,path='样本.flac'):
        key = f'{i:024x}'
        self.c.execute("INSERT OR REPLACE INTO files VALUES(?,?)",(key,path))
        m = dict(id=key,title='样本',artist=name,album='专辑',kind='audio',format='flac',
                 review=False,form='单曲',tags=[],artist_role='团体' if '团' in name else '个人')
        row = dict(id=key,tab='audio',form='单曲',meta=json.dumps(m),path=path,lyric_status='none',
                   cover_key='a' if i==1 else None,has_candidate=0)
        projected.write_index(self.c,key,'audio',library_api.entry(row))
        return key

    def api(self,resource='artists',**query):
        req=Request(user='listener')
        req.query=MultiDict(query)
        return fast_api.build(self.c,req,resource)

    def test_group_names(self):
        for name in ('中央乐团合唱团','中国人民解放军军乐团','市歌舞团','合唱队','城市交响乐团',
                     '中国爱乐乐团','民乐队','上海民族乐团','Shanghai Symphony Orchestra',
                     'City Choir','华语群星','群星','合辑','Various Artists'):
            self.assertEqual(artist_sections.classify(name),'ensemble',name)
        for name in ('五月天','凤凰传奇','信乐团','飞儿乐团','S.H.E','Beyond','U2','黑豹乐队','少女时代'):
            self.assertEqual(artist_sections.classify(name),'band',name)
        for name in ('佚名','180 BPM','180bpm','未知艺术家','002','纯音乐','无名氏','unknown'):
            self.assertEqual(artist_sections.classify(name),'',name)
        self.assertEqual(artist_sections.classify('王菲'),'solo')

    def test_sections_counts_and_detail(self):
        page=self.api()
        self.assertEqual(page['artist_counts'],dict(solo=3,band=2,ensemble=5))
        self.assertEqual(page['total'],3)
        self.assertEqual((page['artists'][0]['name'],page['artists'][0]['count']),('王菲',3))
        self.assertEqual(page['artists'][0]['cover_id'],f'{1:024x}')
        self.assertEqual(self.api(artist_type='all')['total'],10)
        self.assertEqual(self.api(artist_type='band',page='5',limit='1')['total'],2)
        self.assertEqual(self.api(artist_type='band',page='5',limit='1')['artists'],[])
        for section in ('solo','band','ensemble'):
            group=self.api(artist_type=section)
            for a in group['artists']:
                self.assertEqual(a['artist_type'],section)
                detail=self.api('artist',name=a['name'])
                self.assertEqual((detail['artist_type'],detail['count']),(section,a['count']))
                self.assertEqual(self.api('tracks',artist=a['name'])['total'],a['count'])
        self.assertTrue(all(a['artist_type']=='solo' for a in self.api('explore')['artists']))
        with self.assertRaises(web.HTTPBadRequest):
            self.api(artist_type='wrong')

    def test_filters(self):
        self.assertEqual(self.api(q='群星')['artist_counts'],dict(solo=0,band=0,ensemble=2))
        self.assertEqual(self.api(artist_type='band',initial='W')['total'],1)
        self.c.execute("INSERT INTO favorites VALUES('listener',?)",(f'{3:024x}',))
        self.assertEqual(self.api(artist_type='all',favorite='1')['artist_counts'],
                         dict(solo=0,band=1,ensemble=0))

    def test_incremental_and_upgrade(self):
        expected=self.api(artist_type='all')
        self.c.execute('DROP TABLE xb_artist_members')
        artist_sections.setup(self.c)
        self.assertEqual(self.api(artist_type='all'),expected)
        before=self.c.total_changes
        artist_sections.setup(self.c)
        self.assertEqual(self.c.total_changes,before)
        with self.c:
            key=self.add(3,'更名歌手')
        self.assertEqual(self.api()['artist_counts'],dict(solo=4,band=1,ensemble=5))
        with self.c:
            projected.write_index(self.c,key,'review',None)
        self.assertEqual(self.api()['artist_counts'],dict(solo=3,band=1,ensemble=5))


if __name__=='__main__':
    unittest.main()
