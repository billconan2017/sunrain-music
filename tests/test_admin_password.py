# SPDX-License-Identifier: GPL-3.0-only
"""Exercise real password, cookie and native handlers without a server or media."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aiohttp import web
from multidict import MultiDict
import listener_store


class Request(dict):
    """Only the request fields consumed by the JSON handlers."""
    remote = '::1'
    host = 'fixture.invalid'
    content_type = 'application/json'
    query_string = ''
    match_info = {}

    async def json(self):
        return self.payload

    async def iter_chunked(self, size):
        yield json.dumps(self.payload).encode('utf8')


class AdminPassword(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.old, self.new = secrets.token_hex(10), secrets.token_hex(12)
        salt = secrets.token_hex(16)
        auth = dict(username='ownerFixture', salt=salt, digest=listener_store.derive(self.old, salt))
        for name in ('owner.json', 'auth.json'):
            (self.config/name).write_text(json.dumps(auth), encoding='utf8')
        self.uri = 'file:fixture-'+secrets.token_hex(8)+'?mode=memory&cache=shared'
        self.db = self.connect()
        self.db.executescript("""
            CREATE TABLE files(id TEXT PRIMARY KEY);
            CREATE TABLE audit(ts INTEGER,event TEXT,info TEXT);
            CREATE TABLE state(k TEXT PRIMARY KEY,v TEXT);
            INSERT INTO state VALUES('purpose','music-library');
        """)
        self.start()
        self.user = self.db.execute("SELECT user FROM listeners WHERE admin=1").fetchone()[0]
        self.data = dict(current_password=self.old, new_password=self.new)

    def connect(self, readonly=False):
        c = sqlite3.connect(self.uri, uri=True)
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        if readonly:
            c.execute('PRAGMA query_only=1')
        return c

    def start(self):
        # Keep auth and middleware real; skip filesystem scans and unrelated routes.
        stub = SimpleNamespace(attach=lambda *_: None, attach_actions=lambda *_: None)
        db = SimpleNamespace(connect=self.connect, guard=lambda: None, access=None,
                             state=lambda *_: 'music-library', Changed=OSError)
        queue = listener_store.Registrations(self.config)
        with patch.dict(os.environ, LAB_STUDIO='1', LAB_NATIVE='1', LAB_ORIGIN='http://'+Request.host), \
                patch.object(listener_store,'Registrations',return_value=queue), \
                patch.dict(sys.modules, libdb=db, studio=stub, fast_api=stub, local_jobs=stub, online=stub):
            sys.modules.pop('fullserver', None)
            import fullserver
            fullserver.CONFIG = self.config
            app = fullserver.build()
        self.cookie = fullserver.COOKIE
        self.policy = app.middlewares[0]
        self.routes = {(r.method,r.resource.canonical):r.handler for r in app.router.routes()}

    async def request(self, path, body=None, cookie='', **overrides):
        req = Request()
        req.content = req
        req.path, req.payload = path, body
        req.method = 'POST' if body is not None else 'GET'
        req.headers = MultiDict(Origin='http://'+req.host)
        req.query = MultiDict()
        req.cookies = {self.cookie:cookie}
        vars(req).update(overrides)
        try:
            return await self.policy(req,self.routes[req.method,path])
        except web.HTTPException as exc:
            return exc

    async def login(self, user=None, value=None):
        r = await self.request('/api/login', dict(username=user or self.user,password=value or self.old))
        self.assertEqual(r.status,200)
        return r.cookies[self.cookie].value

    def identity(self):
        return tuple(self.db.execute("SELECT salt,digest,revision FROM listeners WHERE user=?",
                                     (self.user,)).fetchone())

    async def test_invalid_and_self_only(self):
        original = self.identity()
        cookie = await self.login()
        path = '/api/password'
        self.assertEqual((await self.request(path,self.data)).status,401)
        self.assertEqual((await self.request(path,self.data,cookie,headers={})).status,403)
        self.assertEqual((await self.request(path,self.data,cookie,query_string='a=b')).status,400)
        self.assertEqual((await self.request(path,self.data,cookie,content_type='text/plain')).status,403)
        for bad in ({}, dict(self.data, username='another'), dict(self.data,current_password=None),
                    dict(self.data,current_password=chr(0xdfff)),dict(self.data,current_password='wrong')):
            self.assertEqual((await self.request(path,bad,cookie)).status,400)
        for bad in (False, self.old, 'a'*5, 'a'*129, ' '+self.new, self.new+' ', self.new+'\x00'):
            self.assertEqual((await self.request(path,dict(self.data,new_password=bad),cookie)).status,400)
        self.assertEqual((await self.request('/api/me',cookie=cookie)).status,200)
        self.assertEqual(self.identity(),original)
        self.assertEqual(self.db.execute("SELECT count(*) FROM audit").fetchone()[0],0)

    async def test_password_bounds_apply_to_change_create_and_reset(self):
        cookie = await self.login()
        listener = 'boundaryFixture'
        six = ''.join(secrets.choice('0123456789') for _ in range(6))
        for action in ('add','reset'):
            for invalid in (six[:5], ' '*6, six+' ', '\t'+six, 'a'*129):
                body = dict(action=action,username=listener,password=invalid)
                self.assertEqual((await self.request('/api/users',body,cookie)).status,400)
            value = six if action=='add' else six[::-1]
            body = dict(action=action,username=listener,password=value)
            self.assertEqual((await self.request('/api/users',body,cookie)).status,200)
            await self.login(listener,value)
        change = dict(current_password=self.old,new_password=six)
        self.assertEqual((await self.request('/api/password',change,cookie)).status,200)
        cookie = await self.login(value=six)
        longest = secrets.token_hex(64)
        change = dict(current_password=six,new_password=longest)
        self.assertEqual((await self.request('/api/password',change,cookie)).status,200)
        await self.login(value=longest)

    async def test_reset_cannot_target_admin_or_escalate_listener(self):
        cookie = await self.login()
        reset = dict(action='reset',username=self.user,password=self.new)
        self.assertEqual((await self.request('/api/users',reset,cookie)).status,403)
        add = dict(action='add',username='listenerFixture',password=self.old)
        self.assertEqual((await self.request('/api/users',add,cookie)).status,200)
        other = await self.login(add['username'])
        self.assertEqual((await self.request('/api/password',self.data,other)).status,403)
        self.assertEqual((await self.request('/api/password',self.data,cookie)).status,200)
        self.assertEqual((await self.request('/api/me',cookie=other)).status,200)

    async def test_application_uses_only_applicants_password_and_reset_revokes_login(self):
        cookie = await self.login()
        name = 'listenerChosen'
        credentials = dict(username=name,password=secrets.token_hex(3))
        for invalid in (dict(username=name),dict(credentials,password='a'*5),
                        dict(credentials,password=' '+self.old),dict(credentials,admin=True)):
            self.assertEqual((await self.request('/api/register',invalid)).status,400)
        self.assertEqual((await self.request('/api/register',credentials)).status,200)
        self.assertEqual((await self.request('/api/login',credentials)).status,401)
        duplicate = dict(username=name.upper(),password=self.new)
        self.assertEqual((await self.request('/api/register',duplicate)).status,409)
        info = json.loads((await self.request('/api/users',cookie=cookie)).body)
        pending, = info['pending']
        self.assertEqual(set(pending),{'username','id','createdAt','hasPassword'})
        self.assertIs(pending['hasPassword'],True)
        with sqlite3.connect(self.config/'registrations.sqlite3') as db:
            self.addCleanup(db.close)
            salt,digest = db.execute("SELECT salt,digest FROM pending WHERE id=?",(pending['id'],)).fetchone()
            self.assertEqual(digest,listener_store.derive(credentials['password'],salt))
        decision = dict(username=name,request=pending['id'],action='add')
        override = dict(decision,password=self.new)
        self.assertEqual((await self.request('/api/users',override,cookie)).status,400)
        self.assertEqual((await self.request('/api/users',decision,cookie)).status,200)
        self.assertEqual((await self.request('/api/users',decision,cookie)).status,404)
        self.assertEqual((await self.request('/api/register',duplicate)).status,409)
        self.assertEqual(self.db.execute('SELECT admin FROM listeners WHERE user=?',(name,)).fetchone()[0],0)
        other = await self.login(name,credentials['password'])
        reset = dict(username=name,password=self.new,action='reset')
        self.assertEqual((await self.request('/api/users',reset,other)).status,403)
        self.assertEqual((await self.request('/api/users',reset,cookie)).status,200)
        self.assertEqual((await self.request('/api/me',cookie=other)).status,401)
        self.assertEqual((await self.request('/api/login',credentials)).status,401)
        await self.login(name,self.new)
        with sqlite3.connect(self.config/'registrations.sqlite3') as db:
            self.addCleanup(db.close)
            self.assertEqual(db.execute('SELECT count(*) FROM pending').fetchone()[0],0)

    async def test_existing_username_only_application_and_rejection(self):
        name = 'legacyFixture'
        with sqlite3.connect(self.config/'registrations.sqlite3') as db:
            self.addCleanup(db.close)
            db.execute("""CREATE TABLE pending(
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                createdAt TEXT NOT NULL DEFAULT 'fixture')""")
            db.execute("INSERT INTO pending(username) VALUES(?)",(name,))
        cookie = await self.login()
        info = json.loads((await self.request('/api/users',cookie=cookie)).body)
        pending, = info['pending']
        self.assertIs(pending['hasPassword'],False)
        decision = dict(username=name,request=pending['id'],action='add')
        self.assertEqual((await self.request('/api/users',decision,cookie)).status,400)
        self.assertEqual((await self.request('/api/users',dict(decision,password=self.old),cookie)).status,200)
        await self.login(name)
        credentials = dict(username='rejectFixture',password=self.new)
        self.assertEqual((await self.request('/api/register',credentials)).status,200)
        info = json.loads((await self.request('/api/users',cookie=cookie)).body)
        request, = info['pending']
        self.assertGreater(request['id'],pending['id'])
        body = dict(username=request['username'],request=request['id'],action='reject')
        self.assertEqual((await self.request('/api/users',body,cookie)).status,200)
        self.assertEqual((await self.request('/api/login',credentials)).status,401)
        self.assertFalse(json.loads((await self.request('/api/users',cookie=cookie)).body)['pending'])

    async def test_reset_default_listener_uses_normal_account_rules(self):
        name = 'lab'
        cookie = await self.login()
        if not self.db.execute('SELECT 1 FROM listeners WHERE user=?',(name,)).fetchone():
            body = dict(username=name,password=self.old,action='add')
            self.assertEqual((await self.request('/api/users',body,cookie)).status,200)
        body = dict(username=name,password=self.new,action='reset')
        self.assertEqual((await self.request('/api/users',body,cookie)).status,200)
        self.start()
        await self.login(name,self.new)

    async def test_attempt_limit_is_shared_between_sessions_and_expires(self):
        sessions = [await self.login(),await self.login()]
        wrong = dict(self.data,current_password='wrong')
        with patch.object(listener_store,'time',wraps=listener_store.time) as clock:
            clock.monotonic.return_value=200
            for i in range(5):
                r = await self.request('/api/password',wrong,sessions[i%2])
                self.assertEqual(r.status,400)
            self.assertEqual((await self.request('/api/password',self.data,sessions[1])).status,429)
            clock.monotonic.return_value=260
            self.assertEqual((await self.request('/api/password',self.data,sessions[1])).status,200)

    async def test_change_revokes_all_handles_and_survives_restart(self):
        original = self.identity()
        cookies = [await self.login(),await self.login()]
        login = dict(username=self.user,password=self.old)
        auth = json.loads((await self.request('/auth/login',login)).body)
        async def native():
            params = MultiDict(u=self.user,t=auth['subsonicToken'],s=auth['subsonicSalt'])
            return await self.request('/rest/{method}.view',query=params,match_info={'method':'getUser'})
        self.assertEqual((await native()).status,200)
        r = await self.request('/api/password',self.data,cookies[0])
        self.assertEqual(r.status,200)
        self.assertEqual(json.loads(r.body),{'ok':True})
        self.assertEqual(str(r.cookies[self.cookie]['max-age']),'0')
        for key in cookies:
            self.assertEqual((await self.request('/api/me',cookie=key)).status,401)
        self.assertEqual((await native()).status,401)
        salt,digest,revision = self.identity()
        self.assertNotEqual(salt,original[0])
        self.assertNotEqual(digest,original[1])
        self.assertEqual(revision,original[2]+1)
        audit = self.db.execute('SELECT event,info FROM audit').fetchall()
        self.assertEqual([(row[0],json.loads(row[1])) for row in audit],
                         [('user_password_changed',[self.user])])
        self.start()
        self.assertEqual((await self.request('/api/login',login)).status,401)
        await self.login(value=self.new)

    async def test_race_only_one_change_can_succeed(self):
        key = await self.login()
        results = await asyncio.gather(self.request('/api/password',self.data,key),
                                       self.request('/api/password',self.data,key))
        self.assertCountEqual([r.status for r in results],[200,401])
        self.assertEqual(self.identity()[-1],2)

    async def test_failed_audit_rolls_back_credentials(self):
        key = await self.login()
        original = self.identity()
        self.db.execute("""CREATE TRIGGER reject_audit BEFORE INSERT ON audit
                         BEGIN SELECT RAISE(ABORT,'fixture error'); END""")
        self.assertEqual((await self.request('/api/password',self.data,key)).status,503)
        self.assertEqual(self.identity(),original)
        self.assertEqual((await self.request('/api/me',cookie=key)).status,200)
        await self.login()
