# SPDX-License-Identifier: GPL-3.0-only
"""Real SQLite and synthetic documents, no media or external domains."""
import unittest
import asyncio
import json
from multidict import MultiDict
if __package__:
    from . import test_artist_aliases as source
else:
    import test_artist_aliases as source

fast=source.fast_api
projected=source.projected


class BrowseTests(unittest.TestCase):
    def setUp(self):
        case=source.ArtistAliasTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.db=case.db
        self.api=case.api
        self.add=case.add

    def test_known_first_and_letter_secondary(self):
        with self.db:
            for i in range(22,38):self.add(i,'陈测试')
        names=lambda **p:[r['name'] for r in self.api('artists',limit='48',**p)['artists']]
        self.assertLess(names(sort='popular').index('陈奕迅'),names(sort='popular').index('陈测试'))
        self.assertLess(names(sort='name').index('陈奕迅'),names(sort='name').index('陈测试'))
        self.assertEqual(names(sort='count')[0],'陈测试')
        self.assertEqual(len(names(sort='popular')),len(names(sort='count')))

    def test_public_page_keeps_user_specific_state_private(self):
        b=fast.browse_cache
        result=self.api('queue',limit='60')
        page=b.sanitize(result)
        self.assertNotIn('user',page)
        self.assertNotIn('favorite',page['tracks'][0])
        restored=b.personalize(self.db,json.loads(b.encode(page)),'queue','listener')
        self.assertEqual(sum(t['favorite'] for t in restored['tracks']),1)
        other=b.personalize(self.db,json.loads(b.encode(page)),'queue','new')
        self.assertEqual(sum(t['favorite'] for t in other['tracks']),0)
        for param in [dict(favorite='1'),dict(tab='review'),dict(ids='x'),dict(q='y')]:
            self.assertIsNone(b.shareable('queue',MultiDict(**param)))
        self.assertIsNone(b.shareable('queue',MultiDict([('limit','60'),('limit','7')])))
        with self.db:self.db.execute("UPDATE xb_song SET tab='review' WHERE id=?",(page['tracks'][0]['id'],))
        self.assertIsNone(b.personalize(self.db,page,'queue','new'))

    def test_remote_cache_works_after_memory_eviction(self):
        b=fast.browse_cache
        class FakeRedis:
            raw=None
            async def transfer(self,key,data=None):
                if data is not None:self.raw=data
                return self.raw
        async def run():
            p=b.Pages()
            p.backend=FakeRedis()
            key=b.shareable('artists',MultiDict(page='1',sort='popular',limit='48'))
            self.assertIsNotNone(key)
            doc={'user':'local-user','artists':[{'name':'歌手'}]}
            await p.save(key,doc)
            self.assertNotIn(b'local-user',p.backend.raw)
            self.assertEqual((await p.get(key))[1],'memory')
            p.memory.clear()
            self.assertEqual((await p.get(key))[1],'redis')
            p.memory.clear()
            p.backend.raw=b.encode([b.time.time()+2,{'artists':[]}])
            self.assertEqual((await p.get(key))[1],'redis')
            self.assertLessEqual(p.memory[key][0]-b.time.monotonic(),2)
            p.memory.clear()
            p.backend=None
            self.assertIsNone((await p.get(key))[0])
        asyncio.run(run())

    def test_compact_is_a_subset_and_never_groups_albums(self):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO facet_member VALUES(?,?,?,?)",(f'{0:024x}','audio','genre','流行'))
            self.db.execute("UPDATE xb_song SET cover=1 WHERE id=?",(f'{0:024x}',))
            self.db.execute('DROP TABLE xb_card_art')
        projected.setup_cards(self.db)
        log=[]
        self.db.set_trace_callback(log.append)
        compact=self.api('explore',compact='1')
        self.db.set_trace_callback(None)
        self.assertEqual(set(compact),{'groups','total'})
        self.assertFalse(any('GROUP BY a.name' in q or 'GROUP BY s.album' in q for q in log))
        self.assertEqual(compact['groups'],self.api('explore')['groups'])
        art=[item['cover_id'] for g in compact['groups'] for item in g['items'] if item['value']=='流行']
        self.assertEqual(art,[f'{0:024x}'])
        with self.db:
            projected.write_index(self.db,f'{0:024x}','review',None)
        self.assertEqual(self.db.execute('select count(*) from xb_card_art').fetchone()[0],0)

    def test_bounded_reads_and_favorites(self):
        with self.db:
            for i in range(10,82):self.add(i,'听众样本',title='测试曲目')
        log=[]
        self.db.set_trace_callback(log.append)
        rows=self.api('queue',limit='60')['tracks']
        self.db.set_trace_callback(None)
        self.assertEqual(sum(t['favorite'] for t in rows),1)
        self.assertEqual(len([s for s in log if 'GROUP BY bucket' in s]),1)
        self.assertEqual(len(rows),60)
        self.assertTrue(any(t['version_count']>=72 for t in rows))

    def test_only_aggregate_public_pages_are_shared(self):
        key=fast.shared_summary_key
        for resource in ['tracks','queue','works','artist','enjoy','explore']:
            self.assertIsNone(key(resource,MultiDict(limit='12')))
        self.assertEqual(key('artists',MultiDict(limit='12')),
                         key('artists',MultiDict(limit='12',artist_type='solo',order='desc',sort='count')))
        self.assertEqual(key('artists',MultiDict(limit='48',page='1',artist_type='solo')),('artists',48))
        self.assertIsNone(key('albums',MultiDict(limit='48',page='2')))
        for extra in [dict(favorite='1'),dict(tab='review'),dict(q='abc'),dict(sort='artist')]:
            self.assertIsNone(key('artists',MultiDict(limit='12',**extra)))
        self.assertIsNone(key('albums',MultiDict([('limit','12'),('limit','1')])))
