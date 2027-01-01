"""Mobile and web share the listener's library, never the admin's permissions."""
import json
import secrets
import sqlite3
import unittest
from aiohttp import web
from multidict import MultiDict
import mobile_routes
from listener_store import ListenerStore
if __package__:
    from . import test_artist_aliases as source
else:
    import test_artist_aliases as source


class Request(dict):
    remote='::1'
    content_type='application/json'
    def __init__(self,token='',body=None,**query):
        self.query=MultiDict(query)
        self.method='GET' if body is None else 'POST'
        self.headers=MultiDict({'X-ND-Authorization':'Bearer '+token})
        self.body=body

    async def json(self):
        return self.body


class Mobile(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        fixture=source.ArtistAliasTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        uri=f'file:mobile-{id(self)}?mode=memory&cache=shared'
        self.w=sqlite3.connect(uri,uri=True)
        self.addCleanup(self.w.close)
        fixture.db.backup(self.w)
        self.w.executescript("""
            CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY,v TEXT);
            INSERT OR REPLACE INTO state VALUES('purpose','isolated-listen-065');
            CREATE TABLE history(user TEXT,id TEXT,at INTEGER,PRIMARY KEY(user,id));
            CREATE TABLE lists(list_id INTEGER PRIMARY KEY,owner TEXT,name TEXT,UNIQUE(owner,name));
            CREATE TABLE list_tracks(list_id INTEGER,track TEXT,PRIMARY KEY(list_id,track));
            DELETE FROM facet_member WHERE axis='source';
            DELETE FROM facet_count WHERE axis='source';
        """)
        with self.w:
            for i in range(1,17):
                name='%02d 目录%d'%(i,i)
                self.w.execute("INSERT INTO facet_count VALUES('audio','source',?,1)",(name,))
                self.w.execute("INSERT INTO facet_member VALUES(?,'audio','source',?)",(f'{i%7:024x}',name))
        self.reader=sqlite3.connect(uri,uri=True)
        self.addCleanup(self.reader.close)
        self.reader.row_factory=sqlite3.Row
        self.reader.execute('PRAGMA query_only=1')
        self.role={'listener':1,'other':1}
        async def verify(*args):return True
        self.store=ListenerStore.__new__(ListenerStore)
        self.store.db=self.w
        app=web.Application()
        mobile_routes.attach(app,self.reader,verify,lambda:None,roles=self.role.get,writer=self.w,store=self.store)
        self.handlers={(r.method,r.resource.canonical):r.handler for r in app.router.routes()}

    async def request(self,path,token='',body=None,**query):
        req=Request(token,body,**query)
        res=await self.handlers[req.method,path](req)
        self.assertEqual(res.status,200)
        return json.loads(res.body)

    async def login(self,user='listener'):
        return (await self.request('/auth/login',body=dict(username=user,password=secrets.token_urlsafe(12))))['token']

    async def test_account_boundary_and_web_parity(self):
        a=await self.login()
        b=await self.login('other')
        path='/studio/api/mine'
        first,second=f'{0:024x}',f'{1:024x}'
        self.assertEqual(await self.request(path,a,dict(action='new',name='通勤',id=first)),dict(ok=True))
        data=await self.request(path,a)
        target=data['lists'][0]['id']
        self.assertEqual((await self.request(path,b))['lists'],[])
        with self.assertRaises(web.HTTPNotFound):await self.request(path,b,view='list',list=str(target))
        with self.assertRaises(web.HTTPNotFound):await self.request(path,b,dict(action='remove',list=target,id=first))
        with self.assertRaises(web.HTTPBadRequest):await self.request(path,b,dict(action='played',id=first,user='listener'))
        with self.assertRaises(web.HTTPNotFound):await self.request(path,a,dict(action='played',id=f'{7:024x}'))
        for key in (first,second):
            await self.request(path,a,dict(action='add',list=target,id=key))
            await self.request(path,a,dict(action='played',id=key))
        # A clock tick may cover more than one play. Both clients must break
        # ties by insertion order, including after a session refresh.
        self.w.execute('UPDATE history SET at=1 WHERE user=?',('listener',))
        self.w.commit()
        data=await self.request(path,a,view='list',list=str(target))
        self.assertEqual([s['starred'] for s in data['songs']],[True,False])
        self.assertEqual((await self.request(path,a,view='recent',_start='0',_end='1'))['songs'][0]['id'],second)
        self.assertEqual((await self.request(path,a,view='favorites'))['songs'][0]['id'],first)
        await self.request(path,a,dict(action='remove',list=target,id=first))
        webreq=Request()
        webreq['user']='listener'
        self.assertEqual(await self.request(path,a),json.loads((await self.store.mine(webreq)).body))
        self.assertEqual((await self.request(path,a))['lists'][0]['ids'],[second])
        self.role['listener']=2
        with self.assertRaises(web.HTTPUnauthorized):await self.request(path,a)

    async def test_sixteen_source_directories_with_indexed_pages(self):
        a=await self.login()
        logs=[]
        self.reader.set_trace_callback(logs.append)
        labels=(await self.request('/studio/api/genres',a))['genres']
        self.assertEqual([i['name'] for i in labels],['目录%d'%i for i in range(1,17)])
        self.assertFalse(any('JOIN tracks' in s or 'GROUP BY' in s for s in logs))
        for i,row in enumerate(labels,1):
            tracks=await self.request('/api/song',a,sunrainGenre=row['id'],_start='0',_end='2')
            self.assertEqual([k['id'] for k in tracks],[f'{i%7:024x}'])
        self.assertEqual(await self.request('/api/song',a,sunrainGenre=labels[1]['id'],_start='1',_end='2'),[])
        self.assertEqual(len(await self.request('/api/song',a,sunrainGenre=labels[1]['id'],title='样本')),1)
        self.assertEqual(await self.request('/api/song',a,sunrainGenre='source:不存在'),[])
        self.assertEqual(await self.request('/api/song',a,sunrainGenre=labels[1]['id'],title='没有'),[])
        with self.assertRaises(web.HTTPUnauthorized):await self.request('/studio/api/genres')
