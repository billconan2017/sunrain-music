"""Cover decisions, synthetic DB and metadata-only file verification. No network."""
from contextlib import contextmanager
import hashlib
import io
import json
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aiohttp import web
from PIL import Image
import cover_review as review
import projected
import reindex
import studio


KEY = 'a'*24
REV = 'b'*64
BASE = '/api/admin/covers'


class Request(dict):
    pass


class Changed(Exception):
    pass


class TestCoverReview(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        c = self.c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        c.executescript("""
            CREATE TABLE files(id TEXT PRIMARY KEY,path,sig,ver,kind,stage,size);
            CREATE TABLE tracks(id TEXT PRIMARY KEY,tab,form,search,meta,lyric_status,cover_key,has_candidate);
            CREATE TABLE lyrics(id TEXT PRIMARY KEY,doc,candidate);
            CREATE TABLE artwork(k TEXT PRIMARY KEY,bytes BLOB);
            CREATE TABLE audit(ts,event,info);
        """)
        for stmt in reindex.SCHEMA:
            c.execute(stmt)
        studio.setup(c)
        projected.setup(c)
        review.setup(c)
        app = web.Application()
        review.attach(app,c)
        self.routes = {(r.method,r.resource.canonical):r.handler for r in app.router.routes()}
        self.reads = 0

        @contextmanager
        def access(path,sig):
            self.assertEqual((path,sig),('sample.flac',[1,2,3,4,5,6]))
            self.reads += 1
            yield object()  # no read() method

        self.lib = SimpleNamespace(access=access,Changed=Changed)
        p = patch.dict(sys.modules,libdb=self.lib)
        p.start()
        self.addCleanup(p.stop)
        jpeg = io.BytesIO()
        Image.new('RGB',(4,4),'black').save(jpeg,'JPEG')
        self.raw = jpeg.getvalue()
        self.art = hashlib.sha256(self.raw).hexdigest()
        with c:
            c.execute("INSERT INTO artwork VALUES(?,?)",(self.art,self.raw))
            c.execute("INSERT INTO files VALUES(?,'sample.flac','[1,2,3,4,5,6]','v1','audio',1,3)",(KEY,))
            m = dict(id=KEY,title='Song １',artist='甲 & 乙',album='专辑',duration=222,
                     kind='audio',format='flac',tags=[],form='单曲',review=False,cover=False,
                     lyric_status='synced',lyric_revision='lyrics-1',genre='流行')
            c.execute("INSERT INTO tracks VALUES(?,'audio','单曲','',?,'synced',NULL,0)",
                      (KEY,studio.pack(m)))
            c.execute("""INSERT INTO lyrics VALUES(?,'{"status":"synced","lines":[]}',NULL)""",(KEY,))
            reindex.project(c,KEY,{},False)
            self.basis = review.basis(self.meta())
            c.execute("INSERT INTO xb_cover_review VALUES(?,?,?,?,?,?,?,?,?)",
                      (KEY,REV,self.basis,self.art,'示例来源','song1','乙；甲','专辑','署名一致'))

    def meta(self):
        return json.loads(self.c.execute('SELECT meta FROM tracks').fetchone()[0])

    def update(self, **kw):
        with self.c:
            self.c.execute('UPDATE tracks SET meta=?',(studio.pack(dict(self.meta(),**kw)),))

    async def request(self,method='GET',action=None,revision=REV,admin=True,query=None,body=None):
        r = Request(user='manager',admin=admin)
        r.match_info = dict(id=KEY,revision=revision)
        r.query = query or {}
        url = BASE
        if method=='POST':
            r['body'] = body if body is not None else dict(action=action,revision=revision)
            url += '/{id}'
        elif action=='picture':
            url += '/{id}/{revision}'
        return await self.routes[method,url](r)

    async def test_authorization_and_pagination(self):
        for method,action in [('GET',None),('GET','picture'),('POST','approve')]:
            with self.assertRaises(web.HTTPForbidden):
                await self.request(method,action,admin=False)
        with self.assertRaises(web.HTTPBadRequest):
            await self.request(query={'limit':'101'})
        with self.assertRaises(web.HTTPBadRequest):
            await self.request('POST',body={'action':'approve','revision':REV,'art':'untrusted'})
        data = json.loads((await self.request()).body)
        self.assertEqual((data['total'],data['limit'],data['page']),(1,12,1))
        self.assertEqual(set(data['items'][0]),set(
            'id title artist album provider match_title match_artist match_album reason revision'.split()))
        self.assertFalse(json.loads((await self.request(query={'page':'2'})).body)['items'])
        pic = await self.request(action='picture')
        self.assertEqual((pic.body,pic.content_type),(self.raw,'image/jpeg'))
        with self.assertRaises(web.HTTPNotFound):
            await self.request(action='picture',revision='old')

    async def test_approval_and_undo(self):
        self.update(lyric_revision='lyrics-2',lyric_status='synced')
        before = self.meta()
        old_lyrics = tuple(self.c.execute("SELECT * FROM lyrics").fetchone())
        result = json.loads((await self.request('POST','approve')).body)
        self.assertEqual(self.reads,1)
        self.assertTrue(review.decided(self.c,KEY,self.basis,self.art))
        self.assertEqual(self.c.execute('SELECT cover_key FROM tracks').fetchone()[0],self.art)
        self.assertEqual(self.meta()['cover_source'],'示例来源')
        self.assertIn('cover',self.meta()['locks'])
        self.assertEqual(self.c.execute("SELECT cover FROM xb_song").fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT count(*) FROM xb_cover_review").fetchone()[0],0)
        self.assertEqual(self.c.execute("SELECT event FROM audit").fetchone()[0],'cover_approve')
        self.assertEqual(tuple(self.c.execute("SELECT * FROM lyrics").fetchone()),old_lyrics)
        with self.assertRaises(web.HTTPConflict):
            await self.request('POST','approve')
        studio.change(self.c,'manager',dict(batch=result['batch'],request_id='undo-cover-1'),undo=True)
        self.assertEqual(self.meta(),before)
        self.assertIsNone(self.c.execute("SELECT cover_key FROM tracks").fetchone()[0])
        self.assertEqual(self.c.execute("SELECT cover FROM xb_song").fetchone()[0],0)
        self.assertEqual(tuple(self.c.execute("SELECT * FROM lyrics").fetchone()),old_lyrics)
        rev = self.c.execute("SELECT revision FROM xb_cover_review").fetchone()[0]
        self.assertNotEqual(rev,REV)
        self.assertFalse(review.decided(self.c,KEY,self.basis,self.art))
        await self.request('POST','approve',revision=rev)

    async def test_reject_does_not_touch_existing_art(self):
        with self.c:
            self.c.execute("UPDATE tracks SET cover_key='existing'")
        with self.assertRaises(web.HTTPConflict):
            await self.request('POST','approve')
        await self.request('POST','dismiss')
        self.assertTrue(review.decided(self.c,KEY,self.basis,self.art))
        self.assertEqual(self.c.execute("SELECT cover_key FROM tracks").fetchone()[0],'existing')
        self.assertEqual(self.c.execute("SELECT bytes FROM artwork").fetchone()[0],self.raw)
        self.assertEqual(self.c.execute("SELECT action FROM xb_cover_decisions").fetchone()[0],'dismiss')
        self.assertEqual(self.reads,0)

    async def test_conflicts(self):
        with self.assertRaises(web.HTTPConflict):
            await self.request('POST','approve',revision='old')
        original = self.meta()
        for field,value in [('title','song 1 (Live)'),('album','新专辑'),('artist','甲'),
                            ('form','伴奏'),('version',['翻唱']),('duration',221),
                            ('format','mp3'),('locks',['cover']),
                            ('cover',True),('review',True)]:
            with self.subTest(field=field):
                self.update(**{field:value})
                with self.assertRaises(web.HTTPConflict):
                    await self.request('POST','approve')
                with self.c:
                    self.c.execute("UPDATE tracks SET meta=?",(studio.pack(original),))
        for col,bad in [('match_title','song1 (DJ版)'),('match_artist','甲'),('match_album','现场版')]:
            with self.c:
                self.c.execute('UPDATE xb_cover_review SET '+col+'=?',(bad,))
            with self.assertRaises(web.HTTPConflict):
                await self.request('POST','approve')
            with self.c:
                self.c.execute("UPDATE xb_cover_review SET match_title='song1',match_artist='甲&乙',match_album='专辑'")
        with self.c:
            self.c.execute("UPDATE files SET stage=2")
        with self.assertRaises(web.HTTPConflict):
            await self.request('POST','approve')
        self.assertEqual(self.reads,0)

    def offer_lyrics(self):
        doc = studio.pack(dict(status='review',lines=[],reason='unstable_attachment'))
        offer = studio.pack(dict(id=KEY,revision='lyrics-2',basis='lyrics-1',
                                 status='static',lines=[dict(text='test',start_ms=None)]))
        self.update(lyric_status='review',candidate_revision='lyrics-2',
                    candidate_provider='test',candidate_status='static')
        with self.c:
            self.c.execute("UPDATE tracks SET has_candidate=1,lyric_status='review'")
            self.c.execute("UPDATE lyrics SET doc=?,candidate=?", (doc,offer))
        return doc

    async def test_dismiss_keeps_local_review_and_revision(self):
        doc = self.offer_lyrics()
        change = studio.change(self.c,'manager',dict(action='dismiss_candidate',revision=0,
            request_id='discard-candidate',basis='lyrics-1',candidate_revision='lyrics-2'),key=KEY)
        self.assertEqual(tuple(self.c.execute("SELECT doc,candidate FROM lyrics").fetchone()),(doc,None))
        self.assertEqual(tuple(self.c.execute("SELECT lyric_status,has_candidate FROM tracks").fetchone()),('review',0))
        self.assertEqual(self.meta()['lyric_revision'],'lyrics-1')
        self.assertNotIn('candidate_revision',self.meta())
        studio.change(self.c,'manager',dict(batch=change['batch'],request_id='undo-dismiss'),undo=True)
        self.assertEqual(self.meta()['candidate_revision'],'lyrics-2')
        self.assertTrue(self.c.execute("SELECT candidate FROM lyrics").fetchone()[0])

    async def test_approve_lyrics_then_cover_preserves_both_locks(self):
        self.offer_lyrics()
        studio.change(self.c,'manager',dict(action='confirm_candidate',revision=0,language='中文',
            request_id='confirm-candidate',basis='lyrics-1',candidate_revision='lyrics-2'),key=KEY)
        await self.request('POST','approve')
        self.assertEqual(set(self.meta()['locks']),{'language','lyrics','cover'})
        self.assertEqual(self.meta()['lyric_revision'],'lyrics-2')
        self.assertEqual(self.c.execute('SELECT cover_key FROM tracks').fetchone()[0],self.art)

    async def test_changed_file_rolls_back_all_writes(self):
        @contextmanager
        def changed(*args):
            yield object()
            raise Changed()
        self.lib.access = changed
        with self.assertRaises(web.HTTPConflict):
            await self.request('POST','approve')
        for name in ('studio_decision','studio_batches','studio_changes','xb_cover_decisions','audit'):
            self.assertEqual(self.c.execute('SELECT count(*) FROM '+name).fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT count(*) FROM xb_cover_review').fetchone()[0],1)
        self.assertIsNone(self.c.execute('SELECT cover_key FROM tracks').fetchone()[0])
        self.assertEqual(self.c.execute("SELECT cover FROM xb_song").fetchone()[0],0)

    async def test_missing_or_corrupt_picture(self):
        with self.c:
            self.c.execute('UPDATE artwork SET bytes=?',(b'invalid',))
        with self.assertRaises(web.HTTPNotFound):
            await self.request(action='picture')
        with self.assertRaises(web.HTTPConflict):
            await self.request('POST','approve')
        self.assertEqual(self.reads,0)

    async def test_later_edit_protects_cover(self):
        result = json.loads((await self.request('POST','approve')).body)
        edit = studio.change(self.c,'manager',dict(action='edit',patch={'genre':'民谣'},
                             revision=1,request_id='edit-genre'),key=KEY)
        with self.assertRaises(studio.Conflict):
            studio.change(self.c,'manager',dict(batch=result['batch'],request_id='undo-old-cover'),undo=True)
        studio.change(self.c,'manager',dict(batch=edit['batch'],request_id='undo-genre'),undo=True)
        self.assertEqual(self.c.execute('SELECT cover_key FROM tracks').fetchone()[0],self.art)
        self.assertEqual(self.c.execute("SELECT cover FROM xb_song").fetchone()[0],1)


if __name__=='__main__':
    unittest.main()
