# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic SQLite projections only, including authenticated native handlers."""
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import web
from multidict import MultiDict
import native
if __package__:
    from . import test_artist_aliases as source
else:
    import test_artist_aliases as source


class NativeFastTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.case=source.ArtistAliasTest()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.db=self.case.db
        self.enterContext(patch.dict('sys.modules',fast_api=source.fast_api))

    def test_sampling_keeps_draw_order_and_uses_primary_keys(self):
        db=self.db
        keys=[r[0] for r in db.execute('SELECT rowid FROM xb_song ORDER BY rowid DESC')]
        log=[]
        db.set_trace_callback(log.append)
        with patch.object(native.random,'sample',return_value=keys):
            rows=native._random_songs(db,3,True)
        db.set_trace_callback(None)
        self.assertEqual([r['id'] for r in rows],[f'{n:024x}' for n in (6,5,4)])
        self.assertFalse(any('random()' in sql.lower() for sql in log))
        probes=[sql for sql in log if 's.rowid IN' in sql]
        self.assertTrue(probes)
        for sql in probes:
            plan=[r[3] for r in db.execute('EXPLAIN QUERY PLAN '+sql)]
            self.assertTrue(any('INTEGER PRIMARY KEY' in p for p in plan),plan)
            self.assertFalse(any('SCAN ' in p for p in plan),plan)

    def test_sparse_library_and_legacy_preserve_all_eligible_songs(self):
        db=self.db
        db.execute('UPDATE xb_song SET rowid=? WHERE id=?',(2**55,f'{0:024x}'))
        db.execute('UPDATE files SET stage=0 WHERE id=?',(f'{1:024x}',))
        db.execute("UPDATE files SET kind='video' WHERE id=?",(f'{2:024x}',))
        db.execute("UPDATE tracks SET meta=json_set(meta,'$.review',json('true')) WHERE id=?",
                   (f'{3:024x}',))
        db.execute('DELETE FROM tracks WHERE id=?',(f'{4:024x}',))
        db.execute("UPDATE tracks SET meta=json_set(meta,'$.id','wrong') WHERE id=?",(f'{5:024x}',))
        for studio in (True,False):
            rows=native._random_songs(db,300,studio)
            self.assertCountEqual([r['id'] for r in rows],[f'{n:024x}' for n in (0,6)])
        db.execute('DELETE FROM xb_song')
        self.assertEqual(native._random_songs(db,60,True),[])

    def test_video_order_matches_original_join_across_carrier_and_review_gaps(self):
        with self.db:
            for n in range(10,85):
                self.case.add(n,'Example','video',title='Title %d'%(n%13))
            self.db.execute("UPDATE files SET stage=0 WHERE rowid%7=0")
            self.db.execute("UPDATE tracks SET meta=json_set(meta,'$.review',json('true')) WHERE rowid%5=0")
        for lang in ('','en','zh','other','unknown'):
            for start,count in ((0,1),(4,10),(35,22),(60,30),(100,2)):
                self.assertEqual(native._video_page(self.db,start,count,lang),
                    native._rows(self.db,'video',start,count,studio=True,mv_lang=lang))

    def make_app(self):
        uri=f'file:fixture-{id(self)}?mode=memory&cache=shared'
        self.writer=sqlite3.connect(uri,uri=True)
        self.addCleanup(self.writer.close)
        self.db.backup(self.writer)
        self.writer.executescript("""
            CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY,v TEXT);
            INSERT OR REPLACE INTO state VALUES('purpose','isolated-listen-065');
        """)
        reader=sqlite3.connect(uri,uri=True)
        self.addCleanup(reader.close)
        reader.row_factory=sqlite3.Row
        reader.execute('PRAGMA query_only=1')
        self.role={'listener':1,'other':1}
        async def verify(*args):return True
        app=web.Application()
        native.attach(app,reader,verify,lambda:None,roles=self.role.get,writer=self.writer)
        self.handler={r.resource.canonical:r.handler for r in app.router.routes()}
        return uri

    async def login(self,user):
        async def form():return dict(username=user,password='synthetic')
        req=SimpleNamespace(remote='127.0.0.1',content_type='application/json',json=form)
        return json.loads((await self.handler['/auth/login'](req)).body)

    async def call(self,route,session,**params):
        rest=route=='getRandomSongs'
        if rest:
            params.update(u=session['username'],t=session['subsonicToken'],s=session['subsonicSalt'])
        req=SimpleNamespace(remote='127.0.0.1',query=MultiDict(params),method='GET',
            headers=MultiDict({'X-ND-Authorization':'Bearer '+session['token']}),
            match_info={'method':route})
        path='/rest/{method}.view' if rest else '/studio/api/'+route
        res=await self.handler[path](req)
        self.assertEqual(res.headers['Cache-Control'],'private, no-store')
        return json.loads(res.body)

    async def test_windows_paginate_invalidate_and_require_current_credentials(self):
        uri=self.make_app()
        token=await self.login('listener')
        with patch.object(native,'_directory',wraps=native._directory) as directory:
            first=await self.call('artists',token,sort='popular')
            part=await self.call('artists',token,sort='popular',_start='1',_end='2')
            self.assertEqual(first['artists'][1:2],part['artists'])
            self.assertEqual(directory.call_count,1)
            await self.call('artists',token,sort='popular',title='test')
            await self.call('artists',token,sort='popular',title='test')
            self.assertEqual(directory.call_count,3)
            with self.writer:self.writer.execute('DELETE FROM xb_artist_members')
            self.assertEqual(await self.call('artists',token,sort='popular'),dict(artists=[]))
            self.assertEqual(directory.call_count,4)
        with patch.object(native,'_video_page',wraps=native._video_page) as videos:
            first=await self.call('videos',token)
            self.assertTrue(first['videos'])
            self.assertEqual(first,await self.call('videos',token))
            self.assertEqual(videos.call_count,1)
            external=sqlite3.connect(uri,uri=True)
            self.addCleanup(external.close)
            with external:external.execute("UPDATE files SET stage=0 WHERE kind='video'")
            self.assertEqual(await self.call('videos',token),dict(videos=[]))
            self.assertEqual(videos.call_count,2)
            self.role['listener']=2
            with self.assertRaises(web.HTTPUnauthorized):await self.call('videos',token)

    async def test_random_songs_favorites_stay_private_and_roles_are_rechecked(self):
        self.make_app()
        first=await self.login('listener')
        second=await self.login('other')
        for session,stars in ((first,1),(second,0)):
            res=await self.call('getRandomSongs',session,size='60')
            songs=res['subsonic-response']['randomSongs']['song']
            self.assertEqual(sum(t['starred'] for t in songs),stars)
            self.assertEqual(len(set(t['id'] for t in songs)),7)
        with self.assertRaises(web.HTTPBadRequest):await self.call('getRandomSongs',first,size='301')
        def revoke(*args):
            self.role['listener']=3
            return []
        with patch.object(native,'_random_songs',side_effect=revoke):
            with self.assertRaises(web.HTTPUnauthorized):await self.call('getRandomSongs',first)
