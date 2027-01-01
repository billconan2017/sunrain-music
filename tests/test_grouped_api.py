# SPDX-License-Identifier: GPL-3.0-only
"""Grouped listener filters against real facets in a synthetic in-memory library."""
import json
import sqlite3
import unittest

from multidict import MultiDict

if __package__:
    from . import test_artist_aliases as source
else:
    import test_artist_aliases as source

fast=source.fast_api
UNKNOWN=source.library_api.UNKNOWN
PENDING='风格待核实'


class GroupedApiTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE favorites(user,id)")
        for statement in source.reindex.SCHEMA:
            self.db.execute(statement)
        source.projected.setup(self.db)
        with self.db:
            # Sixteen directories, many synonyms, untrusted and absent tags.
            for i,tag in enumerate(['Pop','J-POP','流行','Rock','', '回帖分享',
                                    'POP','摇滚']+['Other']*8,1):
                self.add(i,tag)
            self.add(17,'J-POP','review')
            self.add(18,'Rock','video')

    def add(self,i,tag,tab='audio'):
        key=f'{i:024x}'
        meta=dict(id=key,artist='歌手甲',album='测试专辑' if i<5 else '另一专辑',
                  title=f'试听样本{i}',kind=tab,genre=tag,review=tab=='review',
                  artist_role='个人',format='flac',language='cmn' if i%2 else 'yue')
        row=dict(id=key,tab=tab,form='单曲',meta=json.dumps(meta),
                 path=f'音频/目录{i:02d}/测试.flac',lyric_status='none',
                 cover_key='cover' if i==2 else None,has_candidate=0)
        item=source.library_api.entry(row)
        self.db.executemany('INSERT INTO facet_member VALUES(?,?,?,?)',
                            ((key,tab,axis,v) for axis,vs in item.facets.items() for v in vs))
        source.projected.write_index(self.db,key,tab,item)

    def api(self,endpoint,*,admin=False,**params):
        req=source.Request(user='test',admin=admin)
        req.query=MultiDict((k,v) for k,value in params.items()
                            for v in (value if isinstance(value,list) else [value]))
        return fast.build(self.db,req,endpoint)

    def test_shelves_counts_art_and_source_first(self):
        facets=self.api('facets')['facets']
        expected=[('流行','流行',4),('摇滚','摇滚',2),(UNKNOWN,PENDING,10)]
        self.assertEqual([(r['value'],r['label'],r['count']) for r in facets['genre']],expected)
        board=self.api('explore',compact='1')['groups']
        self.assertEqual(board[0]['axis'],'source')
        self.assertEqual([r['value'] for r in board[0]['items']],
                         [f'目录{i:02d}' for i in range(1,17)])
        genre=next(g for g in board if g['axis']=='genre')
        self.assertEqual(genre['items'][0]['cover_id'],f'{2:024x}')
        self.assertEqual([{k:v for k,v in r.items() if k!='cover_id'}
                          for r in genre['items']],facets['genre'])
        # Same album tagged Pop, J-POP and 流行 must only count once.
        chart=self.api('genres')
        self.assertEqual([(r['value'],r['label'],r['song_count']) for r in chart],expected)
        self.assertEqual(chart[0]['album_count'],2)
        self.assertEqual(self.api('artist',name='歌手甲')['genres'],facets['genre'])

    def test_drill_down_and_original_keys(self):
        for key,expected in [('流行',[1,2,3,7]),('Pop',[1]),('J-POP',[2]),
                             ('摇滚',[4,8]),('Rock',[4]),('Other',list(range(9,17))),
                             (UNKNOWN,[5,6,*range(9,17)]),(PENDING,[5,6,*range(9,17)]),
                             (['流行','Pop','摇滚'],[1,2,3,4,7,8]),('missing',[])]:
            with self.subTest(key=key):
                ids=[f'{i:024x}' for i in expected]
                tracks=self.api('tracks',genre=key)
                self.assertEqual(self.api('facets',genre=key)['total'],len(ids))
                self.assertEqual(tracks['total'],len(ids))
                self.assertCountEqual([r['id'] for r in tracks['tracks']],ids)
                self.assertCountEqual(self.api('queue',genre=key)['ids'],ids)
                mix=self.api('enjoy',genre=key,seed='abc')
                self.assertCountEqual([r['id'] for r in mix['items']],ids)
                self.assertEqual(mix['mode'],'genre')
        self.assertEqual(self.api('tracks',genre='Pop')['tracks'][0]['genre'],'流行')
        self.assertEqual(self.api('tracks',genre=UNKNOWN)['tracks'][0]['genre'],PENDING)
        self.assertEqual(self.api('tracks',genre='流行',source='目录02')['total'],1)
        self.assertEqual(self.api('tracks',genre='流行',source='目录04')['total'],0)
        self.assertEqual(self.api('artist',name='歌手甲',genre='流行')['count'],4)
        self.assertEqual(self.api('albums',genre='流行')['total'],2)
        self.assertEqual(self.api('artists',genre='流行')['artists'][0]['count'],4)
        self.assertEqual(self.api('explore',genre='流行',compact='1')['total'],4)

    def test_facets_exclude_only_their_own_filter(self):
        result=self.api('facets',genre='流行',lang='cmn')
        self.assertEqual(result['total'],3)
        dims=result['facets']
        self.assertEqual({r['value']:r['count'] for r in dims['lang']},{'cmn':3,'yue':1})
        self.assertEqual({r['value']:r['count'] for r in dims['genre']},{'流行':3,UNKNOWN:5})

    def test_catalog_isolation_and_no_writes(self):
        self.db.execute('PRAGMA query_only=ON')
        self.assertEqual(self.api('tracks',genre='摇滚',tab='video')['total'],1)
        self.assertEqual(self.api('tracks',genre='流行',tab='video')['total'],0)
        with self.assertRaises(fast.web.HTTPForbidden):
            self.api('facets',tab='review')
        review=self.api('facets',admin=True,tab='review')
        self.assertEqual(review['facets']['genre'],[dict(value='J-POP',label='J-POP',count=1)])
        self.assertEqual(self.api('tracks',admin=True,tab='review',genre='J-POP')
                         ['tracks'][0]['genre'],'J-POP')
        self.assertEqual(self.api('tracks',admin=True,tab='review',genre='流行')['total'],0)
        original=self.db.execute('SELECT doc FROM xb_song WHERE id=?',(f'{2:024x}',)).fetchone()[0]
        self.assertEqual(json.loads(original)['genre'],'J-POP')
        self.assertCountEqual(fast.genre_keys(self.db,'流行'),['Pop','POP','J-POP','流行'])

    def test_large_mixed_unverified_shelf(self):
        with self.db:
            for i in range(100,510):
                self.add(i,f'无效标记{i}')
        self.assertEqual(self.api('tracks',genre=UNKNOWN)['total'],420)
        self.assertEqual(self.api('queue',genre=UNKNOWN,limit='10')['total'],420)
        self.assertEqual(self.api('enjoy',genre=UNKNOWN,count='10')['total'],10)


if __name__=='__main__':
    unittest.main()
